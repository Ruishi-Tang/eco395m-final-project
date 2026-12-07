"""Regression checks for the archived U.S. gasoline series and tax estimates."""

from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from collect.US import process_US_gasoline as gasoline


class USGasolineTests(TestCase):
    """Check the saved retail and derived series without contacting EIA."""

    def test_saved_grades_and_tax_coverage(self):
        """Keep three observed and three estimated grade series separate."""
        result = gasoline.process_us_gasoline(run_id="20261203T220656566024Z")
        self.assertEqual(
            set(result), {"data_sources", "price_series", "price_observations"}
        )
        meta = {row["series_id"]: row for row in result["price_series"]}
        counts = Counter(
            meta[row["series_id"]]["price_type"] for row in result["price_observations"]
        )
        self.assertEqual(
            counts,
            {
                gasoline.RETAIL_PRICE_TYPE: 213,
                gasoline.ESTIMATE_PRICE_TYPE: 207,
            },
        )
        self.assertEqual(
            {row["original_grade"] for row in meta.values()},
            {"Regular", "Midgrade", "Premium"},
        )

    def test_regular_tax_amount_and_missing_month(self):
        """Apply the saved regular tax estimate and preserve a missing tax month."""
        rows = gasoline.process_us_gasoline(run_id="20261203T220656566024Z")
        values = {
            (row["series_id"], row["month"]): row["value"]
            for row in rows["price_observations"]
        }
        september = date(2026, 9, 1)
        november = date(2026, 11, 1)
        for grade in ("regular", "midgrade", "premium"):
            prefix = f"US_gasoline_{grade}"
            observed = f"{prefix}_tax_inclusive"
            estimated = f"{prefix}_pretax_estimated"
            self.assertEqual(
                values[observed, september] - values[estimated, september],
                Decimal("0.523"),
            )
            self.assertIn((observed, november), values)
            self.assertNotIn((estimated, november), values)

    def test_default_processing_does_not_export_csv(self):
        """Leave the requested output directory untouched by default."""
        with TemporaryDirectory() as temporary:
            output = Path(temporary) / "gasoline"
            with patch.object(gasoline, "OUTPUT_DIR", output):
                result = gasoline.process_us_gasoline(run_id="20261203T220656566024Z")
            self.assertEqual(len(result["price_observations"]), 420)
            self.assertFalse(output.exists())
