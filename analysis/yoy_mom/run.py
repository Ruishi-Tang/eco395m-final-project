"""Run the yoy_mom section directly from PostgreSQL."""

import argparse
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from analysis.yoy_mom.calculations import (
    SERIES_IDS, load_changes, summarize_changes, summarize_coverage,
)
from analysis.yoy_mom.plots import plot_changes


def run_analysis(start_month, end_month, series_ids, output):
    """Query selected calendar months and write only this section's results."""
    changes = load_changes(series_ids, start_month, end_month)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    coverage = summarize_coverage(changes, series_ids, start_month, end_month)
    yearly = summarize_changes(changes)
    for frame, name in (
        (changes, "monthly_changes"), (coverage, "coverage"), (yearly, "yearly_summary"),
    ):
        frame.to_csv(output / f"{name}.csv", index=False, date_format="%Y-%m-%d")
    for metric in ("mom_pct", "yoy_pct"):
        plot_changes(changes, metric, output / f"{metric}.png", start_month, end_month)
    print(coverage.to_string(index=False))
    print(f"\nSaved yoy_mom results to {output}")


def main():
    """Parse product/date filters and run this section from the repository root."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2021-01", help="First month, YYYY-MM")
    parser.add_argument("--end", default="2023-12", help="Last month, YYYY-MM")
    parser.add_argument("--series", nargs="+", choices=SERIES_IDS, default=list(SERIES_IDS))
    parser.add_argument("--output", type=Path, default=Path("analysis/yoy_mom/results"))
    args = parser.parse_args()
    try:
        run_analysis(args.start, args.end, args.series, args.output)
    except SQLAlchemyError:
        raise SystemExit("PostgreSQL query failed. Check the local service and .env.") from None
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
