"""Check fixed-base indices and endpoint changes with hand-calculable prices."""

from datetime import date
from decimal import Decimal
import unittest

import pandas as pd

from analysis.price_comparison.calculations import (
    calculate_fixed_base,
    calculate_window_change,
)


def observation(series_id, month, value):
    """Build a price record with the shared CSV and PostgreSQL fields."""
    return {"series_id": series_id, "month": month, "value": value}


class FixedBaseTests(unittest.TestCase):
    def test_base_is_100_for_each_series(self):
        """Check that each series uses its own January price as its base."""
        records = [
            observation("A", "2022/1/1", 40),
            observation("A", "2022/2/1", 50),
            observation("B", date(2022, 1, 1), Decimal("400")),
            observation("B", date(2022, 2, 1), Decimal("300")),
        ]
        result = calculate_fixed_base(records, "2022-01", "2022-02")
        self.assertEqual(result["index_value"].tolist(), [100, 125, 100, 75])

    def test_display_range_does_not_change_base(self):
        """Use the January base even when only later observations are displayed."""
        records = [
            observation("A", "2022/1/1", 40),
            observation("A", "2022/2/1", 50),
        ]
        result = calculate_fixed_base(records, "2022-02", "2022-02")
        self.assertEqual(result["month"].tolist(), [pd.Timestamp("2022-02-01")])
        self.assertEqual(result["index_value"].tolist(), [125])

    def test_missing_or_zero_bases_are_reported(self):
        """Identify a series even if it is missing the base month entirely."""
        for base_records in (
            [],
            [observation("A", "2022/1/1", None)],
            [observation("A", "2022/1/1", 0)],
        ):
            with self.subTest(base_records=base_records):
                records = base_records + [observation("A", "2022/2/1", 50)]
                with self.assertRaisesRegex(
                    ValueError, "base value is missing or zero for: A"
                ):
                    calculate_fixed_base(records, "2022-02", "2022-02")

    def test_duplicate_month_is_rejected_after_date_parsing(self):
        """Treat differently formatted dates in the same month as duplicates."""
        records = [
            observation("A", "2022/1/1", 40),
            observation("A", "2022-01-01", 50),
        ]
        with self.assertRaisesRegex(ValueError, "Duplicate series/month"):
            calculate_fixed_base(records, "2022-01", "2022-02")


class WindowChangeTests(unittest.TestCase):
    def test_exact_endpoints_measure_the_whole_window(self):
        """Verify that intervening prices and other calendar months are ignored."""
        records = [
            observation("A", "2021/12/1", 75),
            observation("A", "2022/1/1", 80),
            observation("A", "2022/2/1", 200),
            observation("A", "2022/4/1", 100),
        ]
        result = calculate_window_change(records, "2022-01", "2022-04").iloc[0]
        self.assertEqual(result["status"], "ok")
        self.assertAlmostEqual(result["change_pct"], 25)

    def test_missing_or_zero_endpoints_stay_unavailable(self):
        """Preserve a row for each series and describe unavailable rates."""
        records = [
            observation("NO_END", "2022/1/1", 20),
            observation("NO_START", "2022/2/1", 10),
            observation("ZERO_START", "2022/1/1", 0),
            observation("ZERO_START", "2022/2/1", 10),
            observation("ZERO_END", "2022/1/1", 10),
            observation("ZERO_END", "2022/2/1", 0),
        ]
        result = calculate_window_change(records, "2022-01", "2022-02")
        self.assertEqual(
            result["status"].tolist(),
            ["missing_end", "missing_start", "ok", "zero_start"],
        )
        self.assertEqual(
            result["change_pct"].isna().tolist(), [True, True, False, True]
        )
        self.assertEqual(result.loc[2, "change_pct"], -100)

    def test_one_month_window_and_reversed_range(self):
        """An observed nonzero endpoint compared with itself gives zero percent."""
        records = [observation("A", "2022/1/1", 80)]
        result = calculate_window_change(records, "2022-01", "2022-01").iloc[0]
        self.assertEqual(result["change_pct"], 0)
        with self.assertRaisesRegex(ValueError, "Starting month must not be later"):
            calculate_window_change(records, "2022-02", "2022-01")
