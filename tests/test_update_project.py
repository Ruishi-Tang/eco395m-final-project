"""Offline regression tests for collection coverage and delayed publication."""

import contextlib
import io
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

import update_project as updater
from database.collection_progress import CREATE_PROGRESS_TABLE_SQL
from database.load_data import PRIMARY_KEYS, TABLE_FIELDS, load_data
from reproduce import read_prepared, write_prepared

NOW = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)
TARGET = date(2026, 11, 1)
RECENT = (date(2026, 9, 1), TARGET)


def stored_series(months=()):
    return {"ethane": {"currency": "USD", "months": set(months)}}


def checkpoint(checked_at=NOW, checked_through=TARGET, history_due=None):
    return {
        "pipeline": "test.processor",
        "checked_at": checked_at,
        "checked_through": checked_through,
        "next_history_check": history_due or NOW.date() + timedelta(days=30),
    }


class CollectionPlanTests(unittest.TestCase):
    def plan(self, stored=None, progress=None, now=NOW, target=TARGET):
        return updater.collection_plan(
            {"ethane"}, stored or stored_series(), progress, target, now
        )

    def test_legacy_sparse_series_starts_in_recent_window(self):
        ranges, state = self.plan(stored_series([date(2024, 1, 1)]))
        self.assertEqual(ranges, [RECENT])
        self.assertEqual(state["checked_through"], TARGET)
        self.assertEqual(state["next_history_check"], date(2027, 1, 10))

    def test_completed_empty_checks_do_not_repeat_on_same_day(self):
        self.assertEqual(self.plan(progress=checkpoint()), ([], None))

    def test_next_day_rechecks_recent_three_months_even_when_prices_exist(self):
        ranges, _ = self.plan(
            stored_series([date(2026, m, 1) for m in (9, 10, 11)]),
            checkpoint(), now=NOW + timedelta(days=1),
        )
        self.assertEqual(ranges, [RECENT])

    def test_new_month_rolls_window_across_year(self):
        ranges, _ = self.plan(
            progress=checkpoint(), now=datetime(2027, 1, 1, tzinfo=timezone.utc),
            target=date(2026, 12, 1),
        )
        self.assertEqual(ranges, [(date(2026, 10, 1), date(2026, 12, 1))])

    def test_scheduler_outage_does_not_skip_unchecked_months(self):
        ranges, _ = self.plan(progress=checkpoint(checked_through=date(2026, 1, 1)))
        self.assertEqual(ranges, [(date(2026, 2, 1), TARGET)])

    def test_older_gap_is_retried_when_monthly_review_is_due(self):
        months = []
        month = date(2021, 1, 1)
        gap = date(2024, 4, 1)
        while month <= TARGET:
            if month != gap:
                months.append(month)
            month = updater.next_month(month)
        ranges, state = self.plan(
            stored_series(months),
            checkpoint(checked_at=NOW - timedelta(days=1), history_due=NOW.date()),
        )
        self.assertEqual(ranges, [(gap, gap), RECENT])
        self.assertEqual(state["next_history_check"], date(2027, 1, 10))
        months.append(gap)
        ranges, _ = self.plan(
            stored_series(months), checkpoint(history_due=NOW.date())
        )
        self.assertEqual(ranges, [])

    def test_older_gap_is_not_retried_before_monthly_review(self):
        ranges, _ = self.plan(
            stored_series([date(2024, 1, 1)]),
            checkpoint(checked_at=NOW - timedelta(days=1)),
        )
        self.assertEqual(ranges, [RECENT])

    def test_empty_but_initialized_series_can_be_checked(self):
        self.assertEqual(self.plan(stored_series())[0], [RECENT])

    def test_missing_metadata_requires_initial_load(self):
        with self.assertRaisesRegex(ValueError, "Initialize"):
            updater.collection_plan({"unknown"}, {}, None, TARGET, NOW)

    def test_adjacent_ranges_merge_but_complete_months_are_not_added(self):
        self.assertEqual(
            updater.merge_ranges([
                (date(2024, 1, 1), date(2024, 1, 1)),
                (date(2024, 2, 1), date(2024, 2, 1)), RECENT,
            ]),
            [(date(2024, 1, 1), date(2024, 2, 1)), RECENT],
        )


class CollectionResultTests(unittest.TestCase):
    def test_delayed_price_is_kept_and_existing_prices_are_not_revised(self):
        processor = Mock()
        processor.__module__ = "test.processor"
        processor.return_value = {
            "data_sources": [], "price_series": [{"series_id": "ethane"}],
            "price_observations": [
                {"series_id": "ethane", "month": date(2026, m, 1), "value": m}
                for m in (8, 9, 10, 11)
            ],
        }
        with patch.object(
            updater, "collect_all", return_value={"test.processor": "run"}
        ) as collect:
            result = updater.collect_new_records(
                (Mock(), processor), {"ethane"}, [RECENT],
                stored_series([date(2026, 9, 1)]), 0, 0,
            )
        self.assertEqual(
            [r["month"] for r in result["price_observations"]],
            [date(2026, 10, 1), date(2026, 11, 1)],
        )
        self.assertTrue(collect.call_args.kwargs["refresh_all"])

    def test_source_failure_never_produces_a_checkpoint(self):
        processor = Mock()
        processor.__module__ = "test.processor"
        summary = {"up_to_date": [], "no_new_data": [], "failures": []}
        with patch.object(updater, "pipeline_series_ids", return_value={"ethane"}), patch.object(
            updater, "collect_new_records", side_effect=RuntimeError("request failed")
        ), contextlib.redirect_stdout(io.StringIO()):
            prepared = updater.collect_updates(
                [(Mock(), processor)], stored_series(), {}, TARGET, 0, 0, summary
            )
        self.assertEqual(prepared, [])
        self.assertEqual(len(summary["failures"]), 1)

    def test_empty_source_result_still_carries_successful_checkpoint(self):
        processor = Mock()
        processor.__module__ = "test.processor"
        summary = {"up_to_date": [], "no_new_data": [], "failures": []}
        empty = {"data_sources": [], "price_series": [], "price_observations": []}
        with patch.object(updater, "pipeline_series_ids", return_value={"ethane"}), patch.object(
            updater, "collect_new_records", return_value=empty
        ), contextlib.redirect_stdout(io.StringIO()):
            prepared = updater.collect_updates(
                [(Mock(), processor)], stored_series(), {}, TARGET, 0, 0, summary
            )
        self.assertEqual(len(prepared), 1)
        state = prepared[0][1]["collection_progress"][0]
        self.assertEqual(state["checked_through"], TARGET)
        self.assertEqual(state["pipeline"], "test.processor")
        self.assertEqual(summary["failures"], [])

    def test_missing_fx_does_not_save_prices_or_checkpoint(self):
        summary = {"failures": [], "price_count": 0}
        data = {
            "price_series": [{"series_id": "ethane", "currency": "JPY"}],
            "price_observations": [{"series_id": "ethane", "month": TARGET}],
            "collection_progress": [checkpoint()],
        }
        with patch.object(updater, "load_data") as load, contextlib.redirect_stdout(io.StringIO()):
            updater.store_new_prices(Mock(), [("test.processor", data)], {}, set(), summary)
        load.assert_not_called()
        self.assertEqual(len(summary["failures"]), 1)

    def test_full_reproduction_preserves_checkpoint_types_in_handoff(self):
        data = {
            "collection_progress": [checkpoint()],
            "price_observations": [], "exchange_rates": [],
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "prepared.json"
            write_prepared(data, path)
            self.assertEqual(read_prepared(path), data)


class AtomicLoadTests(unittest.TestCase):
    """Exercise production upserts and rollback on an isolated in-memory database."""

    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        with self.engine.begin() as connection:
            connection.execute(text("ATTACH DATABASE ':memory:' AS energy"))
            for table, fields in TABLE_FIELDS.items():
                columns = ", ".join(f"{field} TEXT" for field in fields)
                keys = ", ".join(PRIMARY_KEYS[table])
                connection.execute(text(
                    f"CREATE TABLE energy.{table} ({columns}, PRIMARY KEY ({keys}))"
                ))
            # SQLite lacks PostgreSQL EXTRACT; retain the same columns and NOT NULL constraints.
            connection.execute(text(CREATE_PROGRESS_TABLE_SQL.replace(
                " CHECK (EXTRACT(DAY FROM checked_through) = 1)", ""
            )))

    def price(self, value):
        row = dict.fromkeys(TABLE_FIELDS["price_observations"])
        row.update(series_id="ethane", month=TARGET, value=str(value), fetched_at=NOW)
        return row

    def count(self, table):
        with self.engine.connect() as connection:
            return connection.execute(text(f"SELECT COUNT(*) FROM energy.{table}")).scalar_one()

    def test_empty_success_saves_progress_without_creating_prices(self):
        load_data(self.engine, [], [], [], collection_progress=[checkpoint()])
        self.assertEqual(self.count("collection_progress"), 1)
        self.assertEqual(self.count("price_observations"), 0)

    def test_progress_failure_rolls_back_price_insert(self):
        invalid = {**checkpoint(), "next_history_check": None}
        with self.assertRaises(IntegrityError):
            load_data(self.engine, [], [], [self.price(1)], collection_progress=[invalid])
        self.assertEqual(self.count("collection_progress"), 0)
        self.assertEqual(self.count("price_observations"), 0)

    def test_existing_price_is_preserved_while_progress_advances(self):
        load_data(self.engine, [], [], [self.price(1)])
        load_data(
            self.engine, [], [], [self.price(2)], new_prices_only=True,
            collection_progress=[checkpoint()],
        )
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text(
                "SELECT value FROM energy.price_observations"
            )).scalar_one(), "1")
        self.assertEqual(self.count("collection_progress"), 1)

    def test_older_coverage_cannot_replace_newer_checkpoint(self):
        load_data(self.engine, [], [], [], collection_progress=[checkpoint()])
        older = checkpoint(checked_at=NOW + timedelta(days=1), checked_through=date(2024, 1, 1))
        load_data(self.engine, [], [], [], collection_progress=[older])
        with self.engine.connect() as connection:
            self.assertEqual(str(connection.execute(text(
                "SELECT checked_through FROM energy.collection_progress"
            )).scalar_one()), "2026-11-01")


if __name__ == "__main__":
    unittest.main()
