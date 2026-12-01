"""Compare fixed-base indices and window changes from the repository's CSV."""

import argparse
from pathlib import Path

import pandas as pd

from analysis.price_comparison.calculations import (
    calculate_fixed_base,
    calculate_window_change,
)
from analysis.yoy_mom.calculations import LABELS, SERIES_IDS


SNAPSHOT = Path("data/processed/monthly_prices.csv")


def run_analysis(start, end, window_start, window_end, series_ids, output):
    """Calculate both comparisons, print the window, and optionally export CSVs."""
    snapshot = pd.read_csv(SNAPSHOT)
    prices = snapshot.loc[snapshot["series_id"].isin(series_ids)]
    missing = sorted(set(series_ids).difference(prices["series_id"]))
    if missing:
        raise ValueError(
            "Requested series missing from the snapshot: " + ", ".join(missing)
        )

    index = calculate_fixed_base(prices, start, end)
    window = calculate_window_change(prices, window_start, window_end)
    for result in (index, window):
        result.insert(1, "series_name", result["series_id"].map(LABELS))

    print(f"Fixed base (January 2022 = 100): {len(index)} rows, {start} to {end}")
    print("Last displayed observation by series")
    latest = index.groupby("series_id", sort=False).tail(1)
    latest = latest[["series_name", "month", "index_value"]]
    latest = latest.assign(index_value=latest["index_value"].round(2))
    print(latest.to_string(index=False))

    print(f"\nWindow change (%): {window_start} to {window_end}")
    summary = window[["series_name", "change_pct", "status"]].round(2)
    print(summary.to_string(index=False))

    if output is not None:
        output.mkdir(parents=True, exist_ok=True)
        index.to_csv(output / "fixed_base_index.csv", index=False)
        window.to_csv(output / "window_change.csv", index=False)
        print(f"Saved both tables to {output}")


def main():
    """Run the analysis with independent display and comparison ranges."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--start", default="2021-01", help="First display month, YYYY-MM"
    )
    parser.add_argument("--end", default="2023-12", help="Last display month, YYYY-MM")
    parser.add_argument(
        "--window-start", default="2022-01", help="Window start, YYYY-MM"
    )
    parser.add_argument("--window-end", default="2022-06", help="Window end, YYYY-MM")
    parser.add_argument("--series", nargs="+", choices=SERIES_IDS, default=SERIES_IDS)
    parser.add_argument("--output", type=Path, help="Directory for the two result CSVs")
    args = parser.parse_args()
    try:
        run_analysis(
            args.start,
            args.end,
            args.window_start,
            args.window_end,
            args.series,
            args.output,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
