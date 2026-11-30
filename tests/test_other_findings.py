"""Check the counts and means in the exploratory oil-direction groups."""

import unittest

import pandas as pd

from analysis.other_findings.calculations import summarize_oil_direction


class OtherFindingsTests(unittest.TestCase):
    def test_direction_counts_and_means(self):
        """Check positive/negative group summaries and missing empty-group averages."""
        months = pd.date_range("2021-01-01", periods=4, freq="MS")
        frame = pd.DataFrame({
            "month": list(months) * 2,
            "series_id": ["MCOILBRENTEU"] * 4 + ["TEST"] * 4,
            "series_name": ["Brent"] * 4 + ["Test product"] * 4,
            "mom_pct": [-2, 1, -1, 2, -4, 2, -2, 4],
        })
        result = summarize_oil_direction(frame).set_index("oil_direction")
        self.assertEqual(result.loc["oil_up", "n_pairs"], 2)
        self.assertEqual(result.loc["oil_down", "mean_product_mom_pct"], -3)
        self.assertEqual(result.loc["oil_up", "product_up_share_pct"], 100)
        self.assertEqual(result.loc["oil_unchanged", "n_pairs"], 0)
        self.assertTrue(pd.isna(result.loc["oil_unchanged", "mean_product_mom_pct"]))

    def test_missing_comparison_series_is_reported(self):
        """Require both Brent and a downstream product before grouping months."""
        for series_id, message in (
            ("MCOILBRENTEU", "downstream series"), ("TEST", "Include Brent"),
        ):
            frame = pd.DataFrame({
                "month": pd.to_datetime(["2021-01-01"]),
                "series_id": [series_id], "series_name": [series_id], "mom_pct": [1],
            })
            with self.subTest(series_id=series_id):
                with self.assertRaisesRegex(ValueError, message):
                    summarize_oil_direction(frame)


if __name__ == "__main__":
    unittest.main()
