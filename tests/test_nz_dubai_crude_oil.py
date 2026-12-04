import json
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook

from collect.NZ import collect_NZ_crude_oil as collect
from collect.NZ import process_NZ_crude_oil as process
from database.load_data import TABLE_FIELDS


def sample_manifest():
    """Return a bounded raw run with an aware fetch timestamp."""
    return {
        "status": "complete",
        "start_month": "2021-01",
        "end_month": "2021-02",
        "fetched_at": "2026-12-03T12:00:00+00:00",
    }


def sample_rows():
    """Return distinguishable crude benchmarks, a missing Dubai month and later data."""
    return [
        [None, "Crude oil, average", "Crude oil, Brent", "Crude oil, Dubai"],
        [None, "($/bbl)", "($/bbl)", "($/bbl)"],
        ["2021M01", 100, 90, 60],
        ["2021M02", 105, 95, "…"],
        ["2021M03", 110, 100, 70],
    ]


class DubaiProcessingTests(unittest.TestCase):
    def test_dubai_column_and_missing_months(self):
        """Extract Dubai, not Brent or the crude average, without filling a missing price."""
        result = process.prepare_observations(sample_rows(), sample_manifest())
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["month"], date(2021, 1, 1))
        self.assertEqual(result[0]["value"], Decimal("60"))

    def test_international_benchmark_is_not_labeled_new_zealand(self):
        """Country metadata must not imply a New Zealand national observation."""
        _, series = process.prepare_metadata()
        self.assertIsNone(series[0]["country_code"])
        self.assertEqual(series[0]["market_scope"], "benchmark")
        self.assertEqual(series[0]["source_series_id"], "Crude oil, Dubai")

    def test_changed_unit_and_duplicate_month_stop_processing(self):
        """Do not silently relabel a price unit or replace a repeated month."""
        rows = sample_rows()
        rows[1][3] = "($/mt)"
        with self.assertRaisesRegex(ValueError, "unit|USD/barrel"):
            process.prepare_observations(rows, sample_manifest())
        rows = sample_rows()
        rows.append(rows[2])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            process.prepare_observations(rows, sample_manifest())

    def test_three_lists_without_network_and_optional_csv(self):
        """Process saved XLSX independently; export exactly three CSVs only on request."""
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            path = folder / "workbook.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Monthly Prices"
            for row in sample_rows():
                sheet.append(row)
            workbook.save(path)
            workbook.close()
            output = folder / "processed"
            with (
                patch.object(
                    process, "read_run", return_value=(sample_manifest(), path)
                ),
                patch.object(process, "OUTPUT_DIR", output),
                patch.object(
                    collect, "fetch_bytes", side_effect=AssertionError("network")
                ),
            ):
                result = process.process_nz_crude_oil()
                self.assertFalse(output.exists())
                for table, records in result.items():
                    self.assertTrue(
                        all(set(row) == set(TABLE_FIELDS[table]) for row in records)
                    )
                self.assertEqual(process.process_nz_crude_oil(export_csv=True), result)
            self.assertEqual(
                {p.name for p in output.iterdir()},
                {
                    "data_sources.csv",
                    "price_series.csv",
                    "price_observations.csv",
                },
            )


class DubaiCollectionTests(unittest.TestCase):
    def test_new_release_document_is_discovered(self):
        """A future document ID is found without pinning today's workbook URL."""
        url = (
            "https://thedocs.worldbank.org/en/doc/new-release/related/"
            "CMO-Historical-Data-Monthly.xlsx"
        )
        page = f'<a href="{url}">Monthly prices</a>'
        self.assertEqual(collect.discover_workbook_url(page.encode()), url)

    def test_failed_download_leaves_previous_run_available(self):
        """A denied official request must raise an error and preserve the raw pointer."""
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            pointer = folder / "latest_run.json"
            pointer.write_text('{"run_id":"previous"}')
            page = (
                '<a href="https://thedocs.worldbank.org/current/'
                'CMO-Historical-Data-Monthly.xlsx">Monthly</a>'
            ).encode()
            with (
                patch.object(collect, "RAW_DIR", folder),
                patch.object(collect.time, "sleep") as wait,
                patch.object(
                    collect, "fetch_bytes", side_effect=[page, RuntimeError("HTTP 403")]
                ) as api,
            ):
                with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
                    collect.collect_nz_crude_oil(end_month="2021-02")
            wait.assert_called_once_with(10)
            self.assertEqual(api.call_count, 2)
            self.assertEqual(json.loads(pointer.read_text())["run_id"], "previous")
            manifest = json.loads(
                next((folder / "runs").glob("*/manifest.json")).read_text()
            )
            self.assertEqual(manifest["status"], "failed")


if __name__ == "__main__":
    unittest.main()
