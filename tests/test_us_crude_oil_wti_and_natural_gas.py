import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from collect.US import collect_US_crude_oil_WTI_and_natural_gas as collector
from collect.US import process_US_crude_oil_WTI_and_natural_gas as processor


def api_payload(code, periods=("2021-01", "2021-02")):
    """Return a small monthly API fixture for the requested series and periods."""
    return {
        "response": {
            "frequency": "monthly",
            "total": str(len(periods)),
            "data": [
                {
                    "period": period,
                    "series": code,
                    "units": collector.SERIES[code]["api_unit"],
                    "value": "52.00" if code == "RWTC" else "2.71",
                }
                for period in periods
            ],
        }
    }


class USCollectionTests(unittest.TestCase):
    """Verify collection boundaries, pagination, credentials, and failed runs."""

    def test_key_selection_prefers_personal_and_falls_back_when_empty(self):
        """Select the configured key or public key without loading private files."""
        cases = {
            "": "DEMO_KEY",
            "   ": "DEMO_KEY",
            "  personal-test-key  ": "personal-test-key",
        }
        with patch.object(collector, "load_dotenv"):
            for configured, expected in cases.items():
                with self.subTest(configured=configured):
                    with patch.dict(collector.os.environ, {"EIA_API_KEY": configured}):
                        self.assertEqual(collector.get_api_key(), expected)

    def test_end_is_capped_at_completed_month(self):
        """A future ending month must not include the current partial month."""
        _, end = collector.month_bounds("2021-01", "2099-12")
        previous = datetime.now(timezone.utc).date().replace(day=1) - timedelta(days=1)
        self.assertEqual(end, previous.strftime("%Y-%m"))

    def test_pagination_preserves_all_rows(self):
        """A truncated first page must trigger a second offset request."""
        first = api_payload("RWTC")
        first["response"]["total"] = "3"
        second = api_payload("RWTC", ("2021-03",))
        second["response"]["total"] = "3"
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(
                collector,
                "request_page",
                side_effect=[json.dumps(first), json.dumps(second)],
            ) as request:
                pages = collector.collect_series(
                    "RWTC", Path(folder), "2021-01", "2021-03", "unused", 0
                )
        self.assertEqual(
            [call.args[1]["offset"] for call in request.call_args_list], [0, 2]
        )
        self.assertEqual(sum(page["row_count"] for page in pages), 3)

    def test_failed_run_keeps_successful_pointer(self):
        """Failure of the second series must leave the previous latest run intact."""
        with tempfile.TemporaryDirectory() as folder:
            raw = Path(folder)
            pointer = raw / "latest_run.json"
            pointer.write_text('{"run_id": "previous"}')
            with patch.object(collector, "RAW_DIR", raw):
                with patch.object(
                    collector,
                    "request_page",
                    side_effect=[
                        json.dumps(api_payload("RWTC")),
                        RuntimeError("HTTP 429"),
                    ],
                ):
                    with self.assertRaises(RuntimeError):
                        collector.collect_us_crude_oil_wti_and_natural_gas(
                            "2021-01", "2021-02", interval=0
                        )
            self.assertEqual(json.loads(pointer.read_text())["run_id"], "previous")

    def test_response_credentials_are_redacted(self):
        """An echoed key must never reach the saved response text."""
        from io import BytesIO

        key = "private-test-key-not-a-real-credential"
        payload = api_payload("RWTC")
        payload["request"] = {"api_key": key}
        with patch.object(
            collector, "urlopen", return_value=BytesIO(json.dumps(payload).encode())
        ):
            result = collector.request_page("https://example.invalid/", {}, key)
        self.assertNotIn(key, result)
        self.assertIn("[REDACTED]", result)


class USProcessingTests(unittest.TestCase):
    """Verify the three-table contract and missing-value handling without network."""

    def setUp(self):
        """Create a completed two-series raw run in a temporary directory."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(patch.stopall)
        self.raw = Path(self.temp.name) / "raw"
        self.output = Path(self.temp.name) / "processed"
        folder = self.raw / "runs" / "sample"
        folder.mkdir(parents=True)
        entries = []
        for code in collector.SERIES:
            filename = f"{code}.json"
            (folder / filename).write_text(json.dumps(api_payload(code)))
            entries.append(
                {
                    "code": code,
                    "file": filename,
                    "fetched_at": "2026-12-03T12:00:00+00:00",
                }
            )
        self.manifest = {
            "status": "complete",
            "start_month": "2021-01",
            "end_month": "2021-02",
            "snapshots": entries,
        }
        (folder / "manifest.json").write_text(json.dumps(self.manifest))
        (self.raw / "latest_run.json").write_text('{"run_id": "sample"}')
        patch.object(processor, "RAW_DIR", self.raw).start()
        patch.object(processor, "OUTPUT_DIR", self.output).start()

    def test_three_lists_typed_values_no_export(self):
        """Processing returns typed records without requiring CSVs or API access."""
        with patch.object(
            collector, "urlopen", side_effect=AssertionError("no network")
        ):
            result = processor.process_us_crude_oil_wti_and_natural_gas()
        self.assertEqual(
            set(result), {"data_sources", "price_series", "price_observations"}
        )
        self.assertEqual(len(result["price_observations"]), 4)
        self.assertFalse(self.output.exists())
        record = result["price_observations"][0]
        self.assertIsInstance(record["month"], date)
        self.assertIsInstance(record["value"], Decimal)
        self.assertIsNotNone(record["fetched_at"].tzinfo)
        for series in result["price_series"]:
            self.assertEqual(series["market_scope"], "benchmark")

    def test_optional_export_has_exactly_three_files(self):
        """Export adds only the agreed CSVs and preserves processing results."""
        first = processor.process_us_crude_oil_wti_and_natural_gas()
        second = processor.process_us_crude_oil_wti_and_natural_gas(export_csv=True)
        self.assertEqual(first, second)
        self.assertEqual(
            {p.name for p in self.output.iterdir()}, {table + ".csv" for table in first}
        )

    def test_missing_value_is_not_replaced_with_zero(self):
        """An absent source price must not create a fabricated observation."""
        payload = api_payload("RWTC")["response"]
        payload["data"][0]["value"] = None
        entry = self.manifest["snapshots"][0]
        records = processor.page_observations(
            entry, payload, date(2021, 1, 1), date(2021, 2, 1)
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["month"], date(2021, 2, 1))

    def test_wrong_unit_is_not_silently_relabelled(self):
        """A changed source unit must stop processing instead of corrupting values."""
        payload = api_payload("RWTC")["response"]
        payload["data"][0]["units"] = "$/GAL"
        with self.assertRaises(ValueError):
            processor.page_observations(
                self.manifest["snapshots"][0],
                payload,
                date(2021, 1, 1),
                date(2021, 2, 1),
            )


if __name__ == "__main__":
    unittest.main()
