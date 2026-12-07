import json
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from collect.FR import collect_FR_crude_oil_and_natural_gas as collect
from collect.FR import process_FR_crude_oil_and_natural_gas as process
from database.load_data import TABLE_FIELDS


def sample_metadata():
    """Return an official-shaped monthly metadata record for the selected columns."""
    return {
        "rid": collect.DATAFILE_ID,
        "millesime": "2026-11",
        "last_modified": "2026-11-06T09:18:52.522Z",
        "dataset": {"frequency": "monthly", "spatial": {"zones": ["country:fr"]}},
        "columns": [
            {"name": "PMI_BRUT_DB", "unit": "$/bl"},
            {"name": "PRIXG_GAZ_PEG", "unit": "€/MWh"},
        ],
    }


def sample_manifest():
    """Return an explicitly bounded run with an aware collection timestamp."""
    return {
        "status": "complete",
        "start_month": "2021-01",
        "end_month": "2021-02",
        "fetched_at": "2026-12-03T12:00:00+00:00",
    }


def sample_rows():
    """Return distinct French and foreign benchmarks plus one missing import price."""
    return [
        {
            "PERIODE": "2021-01",
            "PMI_BRUT_DB": "57.05",
            "PRIXG_GAZ_PEG": "20.84",
            "PRIXG_BRUT": "54.77",
            "PRIXG_GAZ": "22.68",
        },
        {"PERIODE": "2021-02", "PMI_BRUT_DB": None, "PRIXG_GAZ_PEG": "17.29"},
        {"PERIODE": "2021-03", "PMI_BRUT_DB": "67.16", "PRIXG_GAZ_PEG": "17.43"},
    ]


class FranceProcessingTests(unittest.TestCase):
    def test_selected_prices_and_nulls_preserve_market_basis(self):
        """Use French prices, exclude out-of-range months, and never fill nulls."""
        rows = process.prepare_observations(
            sample_manifest(), sample_metadata(), sample_rows()
        )
        actual = {(row["series_id"], row["month"]): row["value"] for row in rows}
        self.assertEqual(
            actual,
            {
                ("FR_crude_oil_import", date(2021, 1, 1)): Decimal("57.05"),
                ("FR_natural_gas_PEG_spot", date(2021, 1, 1)): Decimal("20.84"),
                ("FR_natural_gas_PEG_spot", date(2021, 2, 1)): Decimal("17.29"),
            },
        )
        self.assertEqual(rows[0]["source_updated_at"].year, 2026)
        self.assertEqual(rows[0]["month"].year, 2021)

    def test_wrong_units_require_review(self):
        """EUR/tonne crude data cannot be relabeled as USD/barrel."""
        metadata = sample_metadata()
        metadata["columns"][0]["unit"] = "€/t"
        with self.assertRaisesRegex(ValueError, "unit"):
            process.prepare_metadata(metadata)

    def test_wrong_geography_or_frequency_rejected(self):
        """The source must represent France and retain monthly frequency."""
        metadata = sample_metadata()
        metadata["dataset"]["frequency"] = "annual"
        with self.assertRaisesRegex(ValueError, "monthly"):
            process.prepare_metadata(metadata)
        metadata = sample_metadata()
        metadata["dataset"]["spatial"]["zones"] = ["country:gb"]
        with self.assertRaisesRegex(ValueError, "France"):
            process.prepare_metadata(metadata)

    def test_duplicate_month_is_not_silently_overwritten(self):
        """Conflicting monthly source rows stop processing."""
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            process.prepare_observations(
                sample_manifest(), sample_metadata(), [sample_rows()[0]] * 2
            )

    def test_three_lists_without_network_or_csv(self):
        """Default processing returns typed database fields without creating files."""
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            with (
                patch.object(process, "OUTPUT_DIR", folder),
                patch.object(
                    process,
                    "read_run",
                    return_value=(sample_manifest(), sample_metadata(), sample_rows()),
                ),
                patch.object(
                    collect, "fetch_json", side_effect=AssertionError("network")
                ),
            ):
                result = process.process_fr_crude_oil_and_natural_gas()
            self.assertEqual(
                set(result), {"data_sources", "price_series", "price_observations"}
            )
            self.assertEqual(list(folder.iterdir()), [])
            for table, records in result.items():
                self.assertTrue(
                    all(set(row) == set(TABLE_FIELDS[table]) for row in records)
                )
            series = {row["product"]: row for row in result["price_series"]}
            self.assertEqual(series["natural_gas"]["currency"], "EUR")
            self.assertEqual(series["natural_gas"]["unit"], "MWh")
            self.assertIsInstance(result["price_observations"][0]["value"], Decimal)

    def test_optional_export_has_only_the_three_agreed_files(self):
        """CSV export is optional and produces no grade-mapping file."""
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            with (
                patch.object(process, "OUTPUT_DIR", folder),
                patch.object(
                    process,
                    "read_run",
                    return_value=(sample_manifest(), sample_metadata(), sample_rows()),
                ),
            ):
                process.process_fr_crude_oil_and_natural_gas(export_csv=True)
            self.assertEqual(
                {p.name for p in folder.iterdir()},
                {
                    "data_sources.csv",
                    "price_series.csv",
                    "price_observations.csv",
                },
            )


class FranceCollectionTests(unittest.TestCase):
    def test_release_is_discovered_and_pinned_for_both_series(self):
        """A newer release is queried without changing the collector's source code."""
        metadata = sample_metadata()
        metadata["millesime"] = "2027-04"
        parameters = parse_qs(urlsplit(collect.data_url(metadata, "2021-01")).query)
        self.assertEqual(parameters["millesime"], ["2027-04"])
        self.assertEqual(parameters["columns"], ["PERIODE,PMI_BRUT_DB,PRIXG_GAZ_PEG"])

    def test_failed_export_keeps_successful_pointer(self):
        """A network failure after metadata collection cannot publish a new run."""
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            pointer = base / "latest_run.json"
            pointer.write_text('{"run_id":"previous"}')
            metadata = sample_metadata()
            with (
                patch.object(collect, "RAW_DIR", base),
                patch.object(collect.time, "sleep"),
                patch.object(
                    collect,
                    "fetch_json",
                    side_effect=[
                        (json.dumps(metadata).encode(), metadata),
                        RuntimeError("HTTP 403"),
                    ],
                ) as api,
            ):
                with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
                    collect.collect_fr_crude_oil_and_natural_gas(end_month="2021-02")
            self.assertEqual(api.call_count, 2)
            self.assertEqual(json.loads(pointer.read_text())["run_id"], "previous")
            manifest = json.loads(
                next((base / "runs").glob("*/manifest.json")).read_text()
            )
            self.assertEqual(manifest["status"], "failed")


if __name__ == "__main__":
    unittest.main()
