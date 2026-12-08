import argparse
import csv
import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from .collect_US_crude_oil_WTI_and_natural_gas import (
    PROJECT_ROOT,
    RAW_DIR,
    SERIES,
    SOURCE_ID,
    SOURCE_URL,
)

OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "US" / "energy"
CSV_FIELDS = {
    "data_sources": ["source_id", "source_name", "source_url", "access_method"],
    "price_series": [
        "series_id",
        "series_name",
        "source_id",
        "source_series_id",
        "country_code",
        "market_name",
        "market_scope",
        "product_family",
        "product",
        "carbon_group",
        "original_grade",
        "octane_value",
        "octane_system",
        "ethanol_label",
        "currency",
        "unit",
        "frequency",
        "price_type",
    ],
    "price_observations": [
        "series_id",
        "month",
        "value",
        "source_updated_at",
        "fetched_at",
    ],
}


def read_run(run_id=None):
    """Return a completed run's manifest and saved EIA page snapshots."""
    if run_id is None:
        run_id = json.loads((RAW_DIR / "latest_run.json").read_text())["run_id"]
    folder = RAW_DIR / "runs" / run_id
    manifest = json.loads((folder / "manifest.json").read_text())
    if manifest["status"] != "complete":
        raise RuntimeError("Finish collecting both U.S. series before processing.")
    snapshots = [
        (entry, json.loads((folder / entry["file"]).read_text())["response"])
        for entry in manifest["snapshots"]
    ]
    return manifest, snapshots


def prepare_metadata():
    """Return source and series metadata, preserving the two benchmark markets."""
    sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": "U.S. Energy Information Administration",
            "source_url": SOURCE_URL,
            "access_method": "api",
        }
    ]
    series = []
    for settings in SERIES.values():
        series.append(
            {
                "series_id": settings["series_id"],
                "series_name": settings["series_name"],
                "source_id": SOURCE_ID,
                "source_series_id": settings["source_series_id"],
                "country_code": "US",
                "market_name": settings["market_name"],
                "market_scope": "benchmark",
                "product_family": settings["product_family"],
                "product": settings["product"],
                "carbon_group": settings["carbon_group"],
                "original_grade": settings["original_grade"],
                "octane_value": None,
                "octane_system": None,
                "ethanol_label": None,
                "currency": "USD",
                "unit": settings["unit"],
                "frequency": "monthly",
                "price_type": "spot",
            }
        )
    return sources, series


def parse_value(value):
    """Return a finite Decimal, or None for EIA's missing-value markers."""
    if value is None or str(value).strip().upper() in {"", "NA", "N/A", "W", "-", "--"}:
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Unexpected nonnumeric EIA price value.") from None
    return number if number.is_finite() else None


def page_observations(entry, payload, start, end):
    """Return typed monthly price records from one selected EIA response page."""
    code = entry["code"]
    settings = SERIES[code]
    if payload["frequency"] != "monthly":
        raise ValueError("Expected EIA monthly observations, not daily or weekly data.")
    records = []
    for row in payload["data"]:
        if row["series"] != code or row["units"].upper() != settings["api_unit"]:
            raise ValueError(f"Unexpected EIA series or unit in {code} response.")
        month = date.fromisoformat(row["period"] + "-01")
        value = parse_value(row["value"])
        if start <= month <= end and value is not None:
            records.append(
                {
                    "series_id": settings["series_id"],
                    "month": month,
                    "value": value,
                    "source_updated_at": None,
                    "fetched_at": datetime.fromisoformat(entry["fetched_at"]),
                }
            )
    return records


def prepare_observations(manifest, snapshots):
    """Return unique monthly observations within the collected completed range."""
    start = date.fromisoformat(manifest["start_month"] + "-01")
    end = date.fromisoformat(manifest["end_month"] + "-01")
    records = {}
    for entry, payload in snapshots:
        for record in page_observations(entry, payload, start, end):
            key = (record["series_id"], record["month"])
            if key in records and records[key]["value"] != record["value"]:
                raise ValueError(f"Conflicting EIA observations: {key}")
            records[key] = record
    return [records[key] for key in sorted(records)]


def export_tables(datasets):
    """Write the three record lists as optional CSVs under OUTPUT_DIR."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for table, records in datasets.items():
        with (OUTPUT_DIR / f"{table}.csv").open(
            "w", encoding="utf-8-sig", newline=""
        ) as file:
            writer = csv.DictWriter(file, fieldnames=CSV_FIELDS[table])
            writer.writeheader()
            writer.writerows(records)


def process_us_crude_oil_wti_and_natural_gas(export_csv=False, run_id=None):
    """Return three database-ready lists from run_id, optionally exporting CSVs."""
    manifest, snapshots = read_run(run_id)
    sources, series = prepare_metadata()
    result = {
        "data_sources": sources,
        "price_series": series,
        "price_observations": prepare_observations(manifest, snapshots),
    }
    if export_csv:
        export_tables(result)
    return result


def print_coverage(result, run_id=None):
    """Print per-series coverage and missing months for a processed run."""
    manifest, _ = read_run(run_id)
    start = date.fromisoformat(manifest["start_month"] + "-01")
    end = date.fromisoformat(manifest["end_month"] + "-01")
    first = start.year * 12 + start.month - 1
    last = end.year * 12 + end.month - 1
    expected = {
        date(number // 12, number % 12 + 1, 1) for number in range(first, last + 1)
    }
    for series in result["price_series"]:
        months = {
            row["month"]
            for row in result["price_observations"]
            if row["series_id"] == series["series_id"]
        }
        print(series["series_name"])
        print(f"  Months: {len(months)}; latest: {max(months) if months else None}")
        print(
            "  Missing:",
            ", ".join(str(month)[:7] for month in sorted(expected - months)) or "none",
        )


def main():
    """Process a saved run selected by CLI and display its monthly coverage."""
    parser = argparse.ArgumentParser(
        description="Process saved EIA crude oil and natural gas prices."
    )
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--export-csv", action="store_true")
    args = parser.parse_args()
    result = process_us_crude_oil_wti_and_natural_gas(
        export_csv=args.export_csv, run_id=args.run_id
    )
    print_coverage(result, args.run_id)


if __name__ == "__main__":
    main()
