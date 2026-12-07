"""Check the fixed 16-location average and the archived Chilean gasoline run."""

import unittest
from collections import Counter
from datetime import date
from decimal import Decimal

from collect.CL.process_CL_gasoline import equal_weight_price, process_cl_gasoline


class ChileGasolineTests(unittest.TestCase):
    def test_each_location_has_equal_weight(self):
        """A one-peso increase at one location adds exactly 1/16 peso to the mean."""
        prices = [800] * 15 + [801]
        self.assertEqual(equal_weight_price(prices), Decimal("800.0625"))

    def test_incomplete_or_invalid_panel_has_no_price(self):
        """A fixed-panel mean requires 16 positive, finite, numeric prices."""
        self.assertIsNone(equal_weight_price([800] * 15))
        for bad in (None, 0, -1, True, "N/A", float("nan"), float("inf")):
            with self.subTest(bad=bad):
                self.assertIsNone(equal_weight_price([800] * 15 + [bad]))

    def test_archived_grade_prices(self):
        """Compare all six endpoint averages with the published CNE workbook."""
        tables = process_cl_gasoline(export_csv=False, run_id="20261203T102900108576Z")
        self.assertEqual(
            set(tables), {"data_sources", "price_series", "price_observations"}
        )
        self.assertEqual(len(tables["data_sources"]), 1)
        series = tables["price_series"]
        self.assertEqual(len(series), 3)
        grades = {row["series_id"]: row["original_grade"] for row in series}
        expected = {
            "Gasolina 93 sp": ("768.59", "1605.68"),
            "Gasolina 95 sp": ("797.37", "1639.58"),
            "Gasolina 97 sp": ("826.40", "1674.07"),
        }
        self.assertEqual(set(grades.values()), set(expected))
        for row in series:
            self.assertEqual(row["price_type"], "public_pump_price_equal_weight")
            self.assertEqual(row["market_scope"], "monitored_locations")
            self.assertEqual((row["currency"], row["unit"]), ("CLP", "litre"))

        rows = tables["price_observations"]
        self.assertEqual(len(rows), 213)
        counts = Counter(row["series_id"] for row in rows)
        self.assertEqual(counts, {series_id: 71 for series_id in grades})
        values = {
            (grades[row["series_id"]], row["month"]): row["value"] for row in rows
        }
        self.assertEqual(len(values), len(rows))
        months = (date(2021, 1, 1), date(2026, 11, 1))
        for grade, endpoints in expected.items():
            for month, amount in zip(months, endpoints):
                with self.subTest(grade=grade, month=month):
                    value = values[(grade, month)]
                    self.assertIsInstance(value, Decimal)
                    self.assertEqual(value.quantize(Decimal("0.01")), Decimal(amount))
