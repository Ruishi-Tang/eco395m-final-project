"""Run the correlation section directly from PostgreSQL."""

import argparse
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from analysis.yoy_mom.calculations import SERIES_IDS, load_changes
from analysis.correlation.calculations import analyze_correlations
from analysis.correlation.plots import plot_correlations


def run_analysis(start_month, end_month, series_ids, output):
    """Query selected calendar months and write only this section's results."""
    changes = load_changes(series_ids, start_month, end_month)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    correlations = analyze_correlations(changes)
    correlations.to_csv(output / "correlations.csv", index=False, date_format="%Y-%m-%d")
    plot_correlations(changes, correlations, output / "mom_correlations.png")
    columns = ["series_id", "metric", "n_pairs", "pearson_r", "spearman_r"]
    print(correlations[columns].to_string(index=False))
    print(f"\nSaved correlation results to {output}")


def main():
    """Parse product/date filters and run this section from the repository root."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2021-01", help="First month, YYYY-MM")
    parser.add_argument("--end", default="2023-12", help="Last month, YYYY-MM")
    parser.add_argument("--series", nargs="+", choices=SERIES_IDS, default=list(SERIES_IDS))
    parser.add_argument("--output", type=Path, default=Path("analysis/correlation/results"))
    args = parser.parse_args()
    if "MCOILBRENTEU" not in args.series or len(set(args.series)) < 2:
        parser.error("Select Brent (MCOILBRENTEU) and at least one downstream series.")
    try:
        run_analysis(args.start, args.end, args.series, args.output)
    except SQLAlchemyError:
        raise SystemExit("PostgreSQL query failed. Check the local service and .env.") from None
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
