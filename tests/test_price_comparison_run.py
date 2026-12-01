"""Check the published command against the repository price snapshot."""

import csv
from datetime import datetime
from decimal import Decimal
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class PriceComparisonCommandTests(unittest.TestCase):
    def test_exports_a_filtered_trend_and_an_independent_window(self):
        """Verify that the display filter leaves the base and window unchanged."""
        repository = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as output:
            result = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "analysis.price_comparison.run",
                    "--start", "2023-01",
                    "--end", "2023-12",
                    "--window-start", "2022-06",
                    "--window-end", "2022-12",
                    "--series", "MCOILBRENTEU", "PCU3241103241101",
                    "--output", output,
                ],
                cwd=repository,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("Last displayed observation by series", result.stdout)
            self.assertIn("Window change (%): 2022-06 to 2022-12", result.stdout)
            with (Path(output) / "fixed_base_index.csv").open(newline="") as source:
                index = list(csv.DictReader(source))
            with (Path(output) / "window_change.csv").open(newline="") as source:
                changes = list(csv.DictReader(source))

        self.assertEqual(len(index), 24)
        self.assertEqual({row["base_month"] for row in index}, {"2022-01-01"})
        self.assertTrue(all(row["month"].startswith("2023-") for row in index))
        index_by_month = {(row["series_id"], row["month"]): row for row in index}
        prices = {}
        snapshot = repository / "data/processed/monthly_prices.csv"
        with snapshot.open(newline="") as source:
            for row in csv.DictReader(source):
                month_text = row["month"].replace("/", "-")
                month = datetime.strptime(month_text, "%Y-%m-%d").date()
                prices[row["series_id"], month.isoformat()] = Decimal(row["value"])
        for (series_id, month), row in index_by_month.items():
            expected = prices[series_id, month] / prices[series_id, "2022-01-01"] * 100
            self.assertAlmostEqual(float(row["index_value"]), float(expected))
        self.assertEqual(len(changes), 2)
        self.assertEqual({row["status"] for row in changes}, {"ok"})
        self.assertEqual({row["start_month"] for row in changes}, {"2022-06-01"})
        self.assertEqual({row["end_month"] for row in changes}, {"2022-12-01"})
        for row in changes:
            series_id = row["series_id"]
            start = prices[series_id, row["start_month"]]
            end = prices[series_id, row["end_month"]]
            expected = (end / start - 1) * 100
            self.assertAlmostEqual(float(row["change_pct"]), float(expected))
