import json
import tempfile
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook

from collect.CL import collect_CL_crude_oil_and_natural_gas as collect
from collect.CL import process_CL_crude_oil_and_natural_gas as process
from database.load_data import TABLE_FIELDS


def manifest():
    """Return a bounded run manifest with an HTTP update timestamp."""
    return {
        "status": "complete",
        "start_month": "2021-01",
        "end_month": "2021-03",
        "fetched_at": "2026-12-03T12:00:00+00:00",
        "http_last_modified": "Thu, 01 Oct 2026 12:00:00 GMT",
    }


def lng_rows():
    """Return regional data and national totals with different regional unit prices."""
    return [
        [
            None,
            None,
            "II REGION",
            "V REGION",
            "II REGION",
            "V REGION",
            "PAIS, TONELADAS",
            "PAIS, US$",
            "LICUADO US$/TONELADAS",
        ],
        [None, datetime(2021, 1, 5), 100, 300, 1000, 6000, 400, 7000, 17.5],
        [None, datetime(2021, 2, 1), None, None, None, None, 0, 0, 0],
        [None, "TOTAL 2021", 100, 300, 1000, 6000, 400, 7000, 17.5],
        [None, datetime(2021, 4, 1), 100, 300, 1000, 6000, 400, 7000, 17.5],
    ]


def write_workbook(path):
    """Create a two-sheet input fixture with the official national unit headers."""
    workbook = Workbook()
    crude = workbook.active
    crude.title = "CRUDO"
    crude.append([None, None, "BARRIL", "M3", "US$", "DE CRUDO, US$/BARRIL"])
    crude.append([None, datetime(2021, 1, 1), 100, 15.9, 5100, 51])
    gas = workbook.create_sheet("GAS NATURAL LICUADO")
    for row in lng_rows():
        gas.append(row)
    workbook.save(path)
    workbook.close()


class ChileProcessingTests(unittest.TestCase):
    def test_national_price_not_average_of_regional_prices(self):
        """Use the national LNG price and exclude totals, placeholders and other months."""
        rows = process.sheet_observations(
            lng_rows(), collect.SERIES["GAS NATURAL LICUADO"], manifest()
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["month"], date(2021, 1, 1))
        self.assertEqual(rows[0]["value"], Decimal("17.5"))
        self.assertNotEqual(rows[0]["value"], Decimal("15"))
        self.assertIsNotNone(rows[0]["source_updated_at"].tzinfo)

    def test_missing_formula_cache_uses_national_totals(self):
        """An uncached price formula can be derived from the original CIF totals."""
        rows = lng_rows()
        rows[1][8] = None
        result = process.sheet_observations(
            rows, collect.SERIES["GAS NATURAL LICUADO"], manifest()
        )
        self.assertEqual(result[0]["value"], Decimal("17.5"))

    def test_wrong_units_stop_processing(self):
        """A changed mass unit cannot be mislabeled as tonnes."""
        rows = lng_rows()
        rows[0][8] = "LICUADO US$/KG"
        with self.assertRaisesRegex(ValueError, "headers"):
            process.sheet_observations(
                rows, collect.SERIES["GAS NATURAL LICUADO"], manifest()
            )

    def test_duplicate_month_is_rejected(self):
        """One sheet cannot silently replace a repeated monthly price."""
        rows = lng_rows()
        rows.append(rows[1])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            process.sheet_observations(
                rows, collect.SERIES["GAS NATURAL LICUADO"], manifest()
            )

    def test_database_contract_and_raw_units_without_csv_or_network(self):
        """Default processing returns typed records and preserves raw LNG USD/tonne."""
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            workbook = folder / "imports.xlsx"
            write_workbook(workbook)
            output = folder / "processed"
            with (
                patch.object(process, "read_run", return_value=(manifest(), workbook)),
                patch.object(process, "OUTPUT_DIR", output),
                patch.object(
                    collect, "fetch_bytes", side_effect=AssertionError("network")
                ),
            ):
                result = process.process_cl_crude_oil_and_natural_gas()
            self.assertFalse(output.exists())
            self.assertEqual(
                set(result), {"data_sources", "price_series", "price_observations"}
            )
            for table, records in result.items():
                self.assertTrue(
                    all(set(row) == set(TABLE_FIELDS[table]) for row in records)
                )
            series = {row["product"]: row for row in result["price_series"]}
            self.assertEqual(series["natural_gas"]["unit"], "tonne")
            self.assertEqual(series["natural_gas"]["currency"], "USD")
            prices = {
                row["series_id"]: row["value"] for row in result["price_observations"]
            }
            self.assertEqual(prices["CL_natural_gas_LNG_import_CIF"], Decimal("17.5"))

    def test_export_is_optional_and_has_exactly_three_files(self):
        """Explicit export produces only the agreed source, series and observation CSVs."""
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            workbook = folder / "imports.xlsx"
            write_workbook(workbook)
            output = folder / "processed"
            with (
                patch.object(process, "read_run", return_value=(manifest(), workbook)),
                patch.object(process, "OUTPUT_DIR", output),
            ):
                process.process_cl_crude_oil_and_natural_gas(export_csv=True)
            self.assertEqual(
                {path.name for path in output.iterdir()},
                {
                    "data_sources.csv",
                    "price_series.csv",
                    "price_observations.csv",
                },
            )


class ChileCollectionTests(unittest.TestCase):
    def test_dynamic_link_uses_the_current_upload_location(self):
        """A changed upload month does not require changing the collector code."""
        url = "https://www.cne.cl/wp-content/uploads/2027/02/importaciones-web.xlsx"
        html = f'<a href="{url}">Descargar</a><a href="other.xlsx">Other</a>'
        self.assertEqual(collect.discover_workbook_url(html.encode()), url)

    def test_ambiguous_or_unofficial_link_is_not_selected(self):
        """Do not guess which workbook is current or silently switch publishers."""
        urls = [
            "https://www.cne.cl/one/importaciones-web.xlsx",
            "https://www.cne.cl/two/importaciones-web.xlsx",
        ]
        with self.assertRaises(ValueError):
            collect.discover_workbook_url(
                "".join(f'<a href="{u}">file</a>' for u in urls).encode()
            )
        with self.assertRaises(ValueError):
            collect.discover_workbook_url(
                b'<a href="https://example.com/importaciones-web.xlsx">file</a>'
            )

    def test_failed_download_preserves_the_successful_pointer(self):
        """A failure after discovering the workbook must not publish a new run."""
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            pointer = folder / "latest_run.json"
            pointer.write_text('{"run_id":"previous"}')
            page = (
                b'<a href="https://www.cne.cl/uploads/importaciones-web.xlsx">file</a>'
            )
            with (
                patch.object(collect, "RAW_DIR", folder),
                patch.object(collect.time, "sleep"),
                patch.object(
                    collect,
                    "fetch_bytes",
                    side_effect=[(page, None), RuntimeError("HTTP 403")],
                ) as api,
            ):
                with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
                    collect.collect_cl_crude_oil_and_natural_gas(end_month="2021-03")
            self.assertEqual(api.call_count, 2)
            self.assertEqual(json.loads(pointer.read_text())["run_id"], "previous")
            failed = json.loads(
                next((folder / "runs").glob("*/manifest.json")).read_text()
            )
            self.assertEqual(failed["status"], "failed")


if __name__ == "__main__":
    unittest.main()
