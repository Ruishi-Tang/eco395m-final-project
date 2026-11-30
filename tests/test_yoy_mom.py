"""Check formulas and missing-period behavior with hand-calculable examples."""

from datetime import date
from decimal import Decimal
import unittest
from unittest.mock import patch

from analysis.yoy_mom.calculations import calculate_changes, load_changes, summarize_coverage


def record(month, value, previous_month, previous_year):
    """Build one query-shaped observation with explicit comparison values."""
    return {
        "series_id": "TEST", "series_name": "Test series", "month": month,
        "value": value, "previous_month_value": previous_month,
        "previous_year_value": previous_year,
    }


class PriceChangeTests(unittest.TestCase):
    def test_hand_calculated_percentages(self):
        """Check both rate formulas against simple Decimal inputs."""
        result = calculate_changes([
            record(date(2021, 1, 1), Decimal("110"), Decimal("100"), Decimal("80"))
        ]).iloc[0]
        self.assertAlmostEqual(result["mom_pct"], 10)
        self.assertAlmostEqual(result["yoy_pct"], 37.5)

    def test_missing_and_zero_denominators_are_not_zero_growth(self):
        """Keep undefined rates missing and report the correct reason."""
        result = calculate_changes([
            record(date(2021, 1, 1), 100, None, 0),
            record(date(2021, 2, 1), None, 100, 100),
        ])
        self.assertTrue(result[["mom_pct", "yoy_pct"]].isna().all().all())
        self.assertEqual(result.loc[0, "mom_status"], "missing_previous")
        self.assertEqual(result.loc[0, "yoy_status"], "zero_previous")
        self.assertEqual(result.loc[1, "mom_status"], "missing_current")

    def test_gap_does_not_turn_previous_row_into_previous_month(self):
        """A missing calendar month must not become a previous-row comparison."""
        result = calculate_changes([
            record(date(2021, 1, 1), 100, 90, 80),
            record(date(2021, 3, 1), 120, None, 100),
        ])
        self.assertTrue(result.loc[1:1, "mom_pct"].isna().all())
        coverage = summarize_coverage(result, ["TEST"], "2021-01", "2021-03")
        self.assertEqual(coverage.iloc[0]["missing_months"], "2021-02")

    def test_duplicate_keys_are_rejected(self):
        """Reject duplicate series/month rows before calculating rates."""
        row = record(date(2021, 1, 1), 110, 100, 80)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            calculate_changes([row, row])

    @patch("analysis.yoy_mom.calculations.query_prices")
    @patch("analysis.yoy_mom.calculations.create_database_engine")
    def test_missing_requested_series_is_reported(self, create_engine, query):
        """Name a missing requested product and release the database engine."""
        query.return_value = [record(date(2021, 1, 1), 110, 100, 80)]
        with self.assertRaisesRegex(ValueError, "requested series: MISSING"):
            load_changes(["TEST", "MISSING"], "2021-01", "2021-12")
        create_engine.return_value.execution_options.return_value.dispose.assert_called_once()


if __name__ == "__main__":
    unittest.main()
