"""Run the other_findings section directly from PostgreSQL."""

import argparse
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from analysis.yoy_mom.calculations import SERIES_IDS, load_changes
from analysis.other_findings.calculations import summarize_oil_direction


def run_analysis(start_month, end_month, series_ids, output):
    """Query selected calendar months and write only this section's results."""
    changes = load_changes(series_ids, start_month, end_month)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    direction = summarize_oil_direction(changes)
    direction.to_csv(output / "oil_direction.csv", index=False)
    columns = ["series_id", "oil_direction", "n_pairs", "product_up_months"]
    print(direction[columns].to_string(index=False))
    print(f"\nSaved other_findings results to {output}")


def main():
    """Parse product/date filters and run this section from the repository root."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2021-01", help="First month, YYYY-MM")
    parser.add_argument("--end", default="2023-12", help="Last month, YYYY-MM")
    parser.add_argument("--series", nargs="+", choices=SERIES_IDS, default=list(SERIES_IDS))
    parser.add_argument("--output", type=Path, default=Path("analysis/other_findings/results"))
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
