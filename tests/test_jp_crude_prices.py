import io
import json
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from collect.JP import crude_common
from collect.JP.collect_JP_natural_gas import collect_jp_natural_gas, discover_monthly_url
from collect.JP.collect_JP_crude_oil import collect_jp_crude_oil
from collect.JP.process_JP_natural_gas import process_jp_natural_gas
from collect.JP.process_JP_crude_oil import prepare_observations, process_jp_crude_oil

REFERENCE = json.loads(
    Path(crude_common.__file__).with_name("fallback_reference.json").read_text()
)
MANIFEST = {
    "start_month": "2021-01",
    "end_month": "2026-11",
    "fetched_at": "2026-12-03T12:00:00+00:00",
}


def reference_csv():
    """Return a synthetic LNG CSV matching the checked official reference."""
    prices = REFERENCE["crude_gas"]["official_values"]
    return (
        "date,lng_price\n" + "\n".join(f"{m},{v}" for m, v in prices.items())
    ).encode()


def reference_html():
    """Return an oil-price table with the same units and annual layout as the backup."""
    values = REFERENCE["crude_oil"]["official_values"]
    header = (
        "<tr><th></th>" + "".join(f"<th>{m}月</th>" for m in range(1, 13)) + "</tr>"
    )
    rows = []
    for year in range(2021, 2027):
        cells = [values.get(f"{year}-{month:02d}-01", "–") for month in range(1, 13)]
        rows.append(
            f"<tr><td>{year}年</td>" + "".join(f"<td>{v}</td>" for v in cells) + "</tr>"
        )
    return ("<table>" + header + "".join(rows) + "</table>").encode()


class JapanCrudePricesTests(unittest.TestCase):
    def test_customs_scaling_and_missing_quantity(self):
        """Thousand yen must be scaled; a missing or zero denominator is not a price."""
        rows = [
            ["概況品コード", "'30301'", ""],
            ["", "数量", "金額"],
            ["Years/Months", "(単位：KL)", "(千円)"],
            ["2021/01", "2", "123"],
            ["2021/02", "0", "123"],
            ["2021/03", "-", "-"],
            ["2027/01", "1", "999"],
        ]
        result = prepare_observations(rows, MANIFEST)
        self.assertEqual(
            [(r["month"], r["value"]) for r in result],
            [(date(2021, 1, 1), Decimal("61500"))],
        )

    def test_dynamic_official_workbook_link(self):
        """Discover a changed official document ID without hardcoding a year."""
        url = (
            "https://thedocs.worldbank.org/en/doc/new-2027/related/"
            "CMO-Historical-Data-Monthly.xlsx"
        )
        page = f'<a href="{url}">Monthly prices</a><a href="other.xlsx">Annual</a>'
        self.assertEqual(discover_monthly_url(page.encode()), url)

    def test_ambiguous_monthly_links_fail(self):
        """Reject ambiguous workbook links."""
        urls = [
            f"https://thedocs.worldbank.org/{x}/CMO-Historical-Data-Monthly.xlsx"
            for x in ("a", "b")
        ]
        with self.assertRaises(ValueError):
            discover_monthly_url(
                "".join(f'<a href="{url}">file</a>' for url in urls).encode()
            )

    def test_changed_backup_value_rejected(self):
        """Reject a substantially corrupted historical value."""
        content = reference_csv().replace(b"2021-01-01,", b"2021-01-01,9", 1)
        with self.assertRaisesRegex(ValueError, "exceeds"):
            crude_common.verify_backup("crude_gas", content, MANIFEST)

    def test_stale_backup_rejected(self):
        """A previously valid CSV cannot remain an automatic fallback indefinitely."""
        manifest = {**MANIFEST, "end_month": "2027-03"}
        with self.assertRaisesRegex(ValueError, "behind"):
            crude_common.verify_backup("crude_gas", reference_csv(), manifest)

    def test_http_error_is_actionable(self):
        """A denied download raises an explicit error and is attempted once."""
        error = HTTPError("https://example.com", 403, "Forbidden", {}, io.BytesIO())
        with patch.object(crude_common, "urlopen", side_effect=error) as request:
            with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
                crude_common.download("https://example.com")
        error.close()
        self.assertEqual(request.call_count, 1)

    def test_both_sources_fail_preserves_pointer(self):
        """A failed run must not silently substitute the previous successful run."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            base = root / "data/raw/JP/crude_oil"
            base.mkdir(parents=True)
            pointer = base / "latest_run.json"
            pointer.write_text('{"run_id":"previous"}')
            with (
                patch.object(crude_common, "PROJECT_ROOT", root),
                patch(
                    "collect.JP.collect_JP_crude_oil.download",
                    side_effect=RuntimeError("HTTP 403"),
                ),
                patch.object(
                    crude_common,
                    "download",
                    side_effect=RuntimeError("Backup unavailable"),
                ),
                patch("collect.JP.collect_JP_crude_oil.time.sleep"),
            ):
                with self.assertRaisesRegex(RuntimeError, "Backup unavailable"):
                    collect_jp_crude_oil(end_month="2026-11")
            self.assertEqual(json.loads(pointer.read_text())["run_id"], "previous")
            manifest = json.loads(
                next((base / "runs").glob("*/manifest.json")).read_text()
            )
            self.assertEqual(manifest["status"], "failed")

    def test_lng_fallback_returns_database_fields_without_csv(self):
        """The 403 path returns typed rows and the actual third-party provenance."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with (
                patch.object(crude_common, "PROJECT_ROOT", root),
                patch(
                    "collect.JP.collect_JP_natural_gas.download",
                    side_effect=RuntimeError("HTTP 403"),
                ),
                patch.object(crude_common, "download", return_value=reference_csv()),
                patch("collect.JP.collect_JP_natural_gas.time.sleep"),
            ):
                with self.assertWarnsRegex(RuntimeWarning, "third-party"):
                    run_id = collect_jp_natural_gas(end_month="2026-11")
                result = process_jp_natural_gas(run_id=run_id)
            self.assertEqual(len(result["price_observations"]), 71)
            self.assertEqual(
                result["price_series"][0]["source_id"], "eco3min_world_bank"
            )
            for table, fields in crude_common.FIELDS.items():
                self.assertEqual(set(result[table][0]), set(fields))
            self.assertIsInstance(result["price_observations"][0]["value"], Decimal)
            self.assertIsNotNone(result["price_observations"][0]["fetched_at"].tzinfo)
            self.assertFalse((root / "data/processed").exists())

    def test_oil_fallback_preserves_local_currency_and_source(self):
        """The approximate oil backup must retain JPY/kL and third-party attribution."""
        with tempfile.TemporaryDirectory() as temporary:
            with (
                patch.object(crude_common, "PROJECT_ROOT", Path(temporary)),
                patch(
                    "collect.JP.collect_JP_crude_oil.download",
                    side_effect=RuntimeError("HTTP 403"),
                ),
                patch.object(crude_common, "download", return_value=reference_html()),
                patch("collect.JP.collect_JP_crude_oil.time.sleep"),
            ):
                with self.assertWarns(RuntimeWarning):
                    run_id = collect_jp_crude_oil(end_month="2026-11")
                result = process_jp_crude_oil(run_id=run_id)
            series = result["price_series"][0]
            self.assertEqual((series["currency"], series["unit"]), ("JPY", "kL"))
            self.assertEqual(series["source_id"], "sankyo_chemical")
            self.assertEqual(len(result["price_observations"]), 70)


if __name__ == "__main__":
    unittest.main()
