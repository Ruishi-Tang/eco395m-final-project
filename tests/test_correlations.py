"""Verify correlation pairing, known coefficients and undefined cases."""

import unittest

import pandas as pd

from analysis.correlation.calculations import (
    analyze_correlations, correlation_stats,
)


def changes_fixture():
    """Build four monthly pairs with known perfect positive correlation."""
    rows = []
    for series_id, values in (
        ("MCOILBRENTEU", [-2, 1, -1, 2]), ("TEST", [-4, 2, -2, 4]),
    ):
        for month, value in zip(pd.date_range("2021-01-01", periods=4, freq="MS"), values):
            rows.append({
                "series_id": series_id, "series_name": series_id, "scope": "core",
                "month": month, "mom_pct": value, "yoy_pct": value * 2,
            })
    return pd.DataFrame(rows)


class CorrelationTests(unittest.TestCase):
    def test_month_alignment_and_known_perfect_correlation(self):
        """Recover known correlations after reversing the input row order."""
        result = analyze_correlations(changes_fixture().iloc[::-1])
        self.assertTrue(result["n_pairs"].eq(4).all())
        self.assertTrue(result["pearson_r"].sub(1).abs().lt(1e-12).all())
        self.assertTrue(result["spearman_r"].sub(1).abs().lt(1e-12).all())

    def test_missing_months_are_paired_by_date_not_row_position(self):
        """Pair by calendar month when one product has a missing observation."""
        frame = changes_fixture()
        frame = frame.loc[~(frame["series_id"].eq("TEST") & frame["month"].dt.month.eq(2))]
        result = analyze_correlations(frame)
        self.assertTrue(result["n_pairs"].eq(3).all())
        self.assertTrue(result["pearson_r"].sub(1).abs().lt(1e-12).all())

    def test_constant_series_is_undefined(self):
        """Leave correlations unavailable when one series has no variation."""
        pair = pd.DataFrame({"x": [1, 2, 3], "y": [5, 5, 5]})
        result = correlation_stats(pair)
        self.assertEqual(result["status"], "constant_series")
        self.assertTrue(pd.isna(result["pearson_r"]))

    def test_two_pairs_are_not_reported_as_evidence(self):
        """Report the sample count without a coefficient for fewer than three pairs."""
        pair = pd.DataFrame({"x": [1, 2, None], "y": [2, 4, 6]})
        result = correlation_stats(pair)
        self.assertEqual(result["n_pairs"], 2)
        self.assertTrue(pd.isna(result["pearson_r"]))

    def test_missing_downstream_is_reported(self):
        """Give a clear error instead of passing an empty table to plotting."""
        frame = changes_fixture()
        with self.assertRaisesRegex(ValueError, "downstream series"):
            analyze_correlations(frame.loc[frame["series_id"].eq("MCOILBRENTEU")])


if __name__ == "__main__":
    unittest.main()
