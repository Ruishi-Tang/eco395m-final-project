import json
import tempfile
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from collect import collect_exchange_rates as fx
from collect.process_all import process_all
from database.create_tables import CREATE_TABLES_SQL
from database.create_views import VIEW_SQL
from database.load_data import TABLE_FIELDS
from database.query_data import list_series


class FrozenDateTime(datetime):
    """Return the test-controlled UTC clock from now()."""

    current = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)

    @classmethod
    def now(cls, tz=None):
        """Return current in tz for deterministic cache tests."""
        return cls.current.astimezone(tz) if tz else cls.current.replace(tzinfo=None)


class Response:
    """Expose supplied daily rows as an API response context manager."""

    def __init__(self, rows):
        self.body = json.dumps(rows).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        """Return the encoded daily observations."""
        return self.body


def row(day, rate):
    """Return an API-shaped NZD/USD observation for day and rate."""
    return {"date": day, "base": "NZD", "quote": "USD", "rate": rate}


class MonthlyFXTests(unittest.TestCase):
    """Exercise refresh, finalization, averaging, and replay without network calls."""

    def setUp(self):
        """Create an isolated cache and freeze its collection clock."""
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.addCleanup(patch.stopall)
        patch.object(fx, "RAW_DIR", Path(self.folder.name)).start()
        patch.object(fx, "datetime", FrozenDateTime).start()
        FrozenDateTime.current = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)

    def test_same_day_reuses_cache_and_deduplicates_dates(self):
        """Repeated runs must not refetch or count a date twice."""
        daily = [
            row("2026-12-01", "0.60"),
            row("2026-12-02", "0.62"),
            row("2026-12-02", "0.64"),
        ]
        with patch.object(fx, "urlopen", return_value=Response(daily)) as api:
            _, first = fx.get_nzd_monthly_rates([date(2026, 12, 1)])
            _, second = fx.get_nzd_monthly_rates([date(2026, 12, 1)])
        self.assertEqual(api.call_count, 1)
        self.assertEqual(first, second)
        self.assertEqual(first[0]["exchange_rate_to_usd"], Decimal("0.62"))

    def test_next_day_replaces_partial_mean(self):
        """A new UTC day recomputes the month from unique published days."""
        with patch.object(
            fx, "urlopen", return_value=Response([row("2026-12-01", "0.60")])
        ):
            fx.get_nzd_monthly_rates([date(2026, 12, 1)])
        FrozenDateTime.current = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        daily = [row("2026-12-01", "0.60"), row("2026-12-03", "0.66")]
        with patch.object(fx, "urlopen", return_value=Response(daily)) as api:
            _, records = fx.get_nzd_monthly_rates([date(2026, 12, 1)])
        self.assertEqual(api.call_count, 1)
        self.assertEqual(records[0]["exchange_rate_to_usd"], Decimal("0.63"))

    def test_rollover_finalizes_previous_month_once(self):
        """A partial month is finalized even when absent from the new selection."""
        FrozenDateTime.current = datetime(2026, 11, 20, 12, tzinfo=timezone.utc)
        with patch.object(
            fx, "urlopen", return_value=Response([row("2026-11-02", "0.60")])
        ):
            fx.get_nzd_monthly_rates([date(2026, 11, 1)])
        FrozenDateTime.current = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
        daily = [
            row("2026-11-02", "0.60"),
            row("2026-11-30", "0.64"),
            row("2026-12-01", "0.65"),
        ]
        with patch.object(fx, "urlopen", return_value=Response(daily)) as api:
            fx.get_nzd_monthly_rates([date(2026, 12, 1)])
            self.assertIn("from=2026-11-01", api.call_args.args[0])
        self.assertEqual(
            fx.calculate_monthly_rates(fx.read_fx_snapshot(), [date(2026, 11, 1)])[0][
                "exchange_rate_to_usd"
            ],
            Decimal("0.62"),
        )
        FrozenDateTime.current = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        with patch.object(
            fx, "urlopen", return_value=Response([row("2026-12-01", "0.65")])
        ) as api:
            fx.get_nzd_monthly_rates([date(2026, 11, 1)])
            self.assertIn("from=2026-12-01", api.call_args.args[0])

    def test_failed_request_preserves_latest_snapshot(self):
        """A failed refresh must not replace the last successful cache pointer."""
        with patch.object(
            fx, "urlopen", return_value=Response([row("2026-12-01", "0.60")])
        ):
            fx.get_nzd_monthly_rates([date(2026, 12, 1)])
        before = (fx.RAW_DIR / "latest_run.json").read_bytes()
        FrozenDateTime.current = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        with patch.object(fx, "urlopen", side_effect=OSError("network unavailable")):
            with self.assertRaises(OSError):
                fx.get_nzd_monthly_rates([date(2026, 12, 1)])
        self.assertEqual(before, (fx.RAW_DIR / "latest_run.json").read_bytes())

    def test_offline_replay_uses_pinned_snapshot(self):
        """Pinned runs must return saved means without accessing the API."""
        with patch.object(
            fx, "urlopen", return_value=Response([row("2026-12-01", "0.60")])
        ):
            fx.get_nzd_monthly_rates([date(2026, 12, 1)])
        run_id = fx.read_fx_snapshot()["run_id"]
        with patch.object(fx, "urlopen", side_effect=AssertionError("offline")):
            _, records = fx.get_nzd_monthly_rates([date(2026, 12, 1)], run_id=run_id)
        self.assertEqual(records[0]["exchange_rate_to_usd"], Decimal("0.60"))


class OriginalGradeTests(unittest.TestCase):
    """Verify the shared interface no longer requires grade mapping."""

    def test_processor_merge_accepts_three_tables(self):
        """Minimal processors can merge without a mapping key."""
        result = {"data_sources": [], "price_series": [], "price_observations": []}
        with patch(
            "collect.process_all.discover_processors",
            return_value=[lambda **kwargs: result],
        ):
            self.assertEqual(process_all(), result)

    def test_schema_and_view_preserve_original_grade(self):
        """Fresh tables and the view must not use normalized grades."""
        self.assertNotIn("gasoline_grade_mapping", CREATE_TABLES_SQL)
        self.assertNotIn("gasoline_grade_mapping", VIEW_SQL)
        self.assertIn("original_grade", VIEW_SQL)
        self.assertNotIn("gasoline_grade_mapping", TABLE_FIELDS)

    def test_series_query_uses_original_metadata_only(self):
        """list_series returns original grades without a mapping join."""
        from unittest.mock import MagicMock

        engine = MagicMock()
        connection = engine.connect.return_value.__enter__.return_value
        connection.execute.return_value.mappings.return_value = [
            {"original_grade": "SP95-E10"}
        ]
        self.assertEqual(list_series(engine), [{"original_grade": "SP95-E10"}])
        self.assertNotIn(
            "gasoline_grade_mapping", str(connection.execute.call_args.args[0])
        )


if __name__ == "__main__":
    unittest.main()
