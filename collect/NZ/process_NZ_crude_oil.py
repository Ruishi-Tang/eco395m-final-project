import argparse
import csv
import json
import re
from datetime import date, datetime
from decimal import Decimal

from openpyxl import load_workbook

from .collect_NZ_crude_oil import HEADER, PROJECT_ROOT, RAW_DIR, SOURCE_URL

OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "NZ" / "crude_oil"
SERIES_ID = "BENCHMARK_crude_oil_Dubai_spot"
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
    """Return the completed raw-run manifest and workbook path without networking."""
    if run_id is None:
        run_id = json.loads((RAW_DIR / "latest_run.json").read_text())["run_id"]
    folder = RAW_DIR / "runs" / run_id
    manifest = json.loads((folder / "manifest.json").read_text())
    if manifest["status"] != "complete":
        raise RuntimeError("Finish Dubai collection before processing this run.")
    return manifest, folder / "pink_sheet_monthly.xlsx"


def prepare_metadata():
    """Return international benchmark metadata, without labeling it as NZ data."""
    sources = [
        {
            "source_id": "world_bank_pink_sheet",
            "source_name": "World Bank Commodity Price Data (Pink Sheet)",
            "source_url": SOURCE_URL,
            "access_method": "xlsx_download",
        }
    ]
    series = [
        {
            "series_id": SERIES_ID,
            "series_name": "Dubai crude oil spot benchmark (World Bank Pink Sheet)",
            "source_id": "world_bank_pink_sheet",
            "source_series_id": HEADER,
            "country_code": None,
            "market_name": "Dubai crude international benchmark",
            "market_scope": "benchmark",
            "product_family": "OIL",
            "product": "crude_oil",
            "carbon_group": None,
            "original_grade": "Dubai Fateh 32 API",
            "octane_value": None,
            "octane_system": None,
            "ethanol_label": None,
            "currency": "USD",
            "unit": "barrel",
            "frequency": "monthly",
            "price_type": "spot",
        }
    ]
    return sources, series


def prepare_observations(rows, manifest):
    """Extract Dubai USD/barrel prices; do not substitute Brent or the crude average."""
    header = next(index for index, row in enumerate(rows) if HEADER in row)
    column = rows[header].index(HEADER)
    if str(rows[header + 1][column]).lower() != "($/bbl)":
        raise ValueError("Expected World Bank Dubai prices in USD/barrel.")
    start = date.fromisoformat(manifest["start_month"] + "-01")
    end = date.fromisoformat(manifest["end_month"] + "-01")
    fetched_at = datetime.fromisoformat(manifest["fetched_at"])
    records = {}
    for row in rows[header + 2 :]:
        label = str(row[0])
        if not re.fullmatch(r"\d{4}M\d{2}", label):
            continue
        month = date.fromisoformat(label.replace("M", "-") + "-01")
        if not start <= month <= end:
            continue
        value = row[column]
        if value is None or str(value).strip() in {"", "…", "...", "-"}:
            continue
        value = Decimal(str(value))
        if not value.is_finite():
            raise ValueError("World Bank supplied a non-finite Dubai price.")
        if month in records:
            raise ValueError(f"Duplicate World Bank Dubai month: {month}")
        records[month] = {
            "series_id": SERIES_ID,
            "month": month,
            "value": value,
            "source_updated_at": None,
            "fetched_at": fetched_at,
        }
    return [records[month] for month in sorted(records)]


def export_tables(result):
    """Export the three database-format CSVs only when explicitly requested."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for table, records in result.items():
        with (OUTPUT_DIR / f"{table}.csv").open(
            "w", encoding="utf-8-sig", newline=""
        ) as stream:
            writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS[table])
            writer.writeheader()
            writer.writerows(records)


def process_nz_crude_oil(export_csv=False, run_id=None):
    """Return Dubai benchmark records from a raw run, with optional CSV export."""
    manifest, path = read_run(run_id)
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = list(workbook["Monthly Prices"].values)
    finally:
        workbook.close()
    sources, series = prepare_metadata()
    result = {
        "data_sources": sources,
        "price_series": series,
        "price_observations": prepare_observations(rows, manifest),
    }
    if export_csv:
        export_tables(result)
    return result


def print_coverage(result):
    """Print the Dubai benchmark's actual monthly coverage."""
    months = [row["month"] for row in result["price_observations"]]
    print(SERIES_ID)
    print(
        f"  Months: {len(months)}; first: {min(months) if months else None}; "
        f"last: {max(months) if months else None}; USD/barrel"
    )
    print("  International benchmark; not a New Zealand national crude price.")


def main():
    """Process a saved Dubai run independently of collection or check programs."""
    parser = argparse.ArgumentParser(description="Process Dubai monthly crude prices.")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--export-csv", action="store_true")
    args = parser.parse_args()
    result = process_nz_crude_oil(args.export_csv, args.run_id)
    print_coverage(result)


if __name__ == "__main__":
    main()
