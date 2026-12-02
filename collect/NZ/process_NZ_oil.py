import argparse
import csv
import json
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from .collect_NZ_oil import (
    PROJECT_ROOT,
    RAW_DIR,
    SOURCE_ID,
    SOURCE_URL,
)


OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "NZ" / "oil"

PRICE_VARIABLE = "Price excluding tax"

PRODUCTS = {
    "Regular Petrol": {
        "series_id": "NZ_gasoline_Regular_Petrol",
        "normalized_grade": "regular",
        "octane_value": None,
        "octane_system": None,
    },
    "Premium Petrol 95R": {
        "series_id": "NZ_gasoline_Premium_Petrol_95R",
        "normalized_grade": "premium",
        "octane_value": 95,
        "octane_system": "RON",
    },
}

CSV_FIELDS = {
    "data_sources": [
        "source_id",
        "source_name",
        "source_url",
        "access_method",
    ],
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
    "gasoline_grade_mapping": [
        "series_id",
        "normalized_grade",
        "classification_basis",
        "reference_url",
    ],
    "price_observations": [
        "series_id",
        "month",
        "value",
        "source_updated_at",
        "fetched_at",
    ],
}


def read_raw_data(run_id=None):
    """Read one saved collection run without making network requests."""
    if run_id is None:
        latest = json.loads(
            (RAW_DIR / "latest_run.json").read_text(encoding="utf-8")
        )
        run_id = latest["run_id"]

    run_dir = RAW_DIR / "runs" / run_id

    manifest = json.loads(
        (run_dir / "manifest.json").read_text(encoding="utf-8")
    )

    # Check that collection finished before reading its downloaded file.
    if manifest["status"] != "complete":
        raise RuntimeError(
            "Collection is incomplete. Finish collection before processing."
        )

    with (run_dir / manifest["raw_file"]).open(
        encoding="utf-8-sig",
        newline="",
    ) as file:
        rows = list(csv.DictReader(file))

    return manifest, rows


def prepare_metadata():
    """Prepare source, series, and gasoline classification records."""
    data_sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": (
                "Ministry of Business, Innovation and Employment"
            ),
            "source_url": SOURCE_URL,
            "access_method": "csv_download",
        }
    ]

    price_series = []
    gasoline_grade_mapping = []

    for fuel, settings in PRODUCTS.items():
        price_series.append(
            {
                "series_id": settings["series_id"],
                "series_name": (
                    f"NZ_gasoline_{settings['normalized_grade']}"
                ),
                "source_id": SOURCE_ID,
                "source_series_id": None,
                "country_code": "NZ",
                "market_name": "New Zealand",
                "market_scope": "national",
                "product_family": "OIL",
                "product": "gasoline",
                "carbon_group": None,
                "original_grade": fuel,
                "octane_value": settings["octane_value"],
                "octane_system": settings["octane_system"],
                "ethanol_label": None,
                "currency": "NZD",
                "unit": "litre",
                "frequency": "monthly",
                "price_type": "retail",
            }
        )

        gasoline_grade_mapping.append(
            {
                "series_id": settings["series_id"],
                "normalized_grade": settings["normalized_grade"],
                "classification_basis": (
                    f"Mapped from MBIE's published fuel category: {fuel}. "
                    "Regular and premium describe the source categories; "
                    "they do not establish identical specifications "
                    "across countries."
                ),
                "reference_url": SOURCE_URL,
            }
        )

    return data_sources, price_series, gasoline_grade_mapping


def prepare_observations(manifest, rows):
    """Convert weekly NZ cents/litre to monthly mean NZ dollars/litre."""
    start_month = date.fromisoformat(manifest["start_month"] + "-01")
    end_month = date.fromisoformat(manifest["end_month"] + "-01")
    fetched_at = datetime.fromisoformat(manifest["fetched_at"])

    monthly_values = defaultdict(list)

    for row in rows:
        fuel = row["Fuel"]

        if fuel not in PRODUCTS:
            continue

        if row["Variable"] != PRICE_VARIABLE:
            continue

        observation_date = date.fromisoformat(row["Date"])
        month = observation_date.replace(day=1)

        if not start_month <= month <= end_month:
            continue

        raw_value = row["Value"].strip()

        # Processing rule: missing prices remain missing, not zero.
        if raw_value in {"", "NA", "N/A", ".."}:
            continue

        value_nzd_per_litre = Decimal(raw_value) / Decimal("100")
        series_id = PRODUCTS[fuel]["series_id"]

        monthly_values[(series_id, month)].append(value_nzd_per_litre)

    observations = []

    for (series_id, month), values in sorted(monthly_values.items()):
        monthly_mean = sum(values, Decimal("0")) / Decimal(len(values))

        observations.append(
            {
                "series_id": series_id,
                "month": month,
                "value": monthly_mean,
                "source_updated_at": None,
                "fetched_at": fetched_at,
            }
        )

    return observations


def write_csv(name, records):
    """Export records using the agreed field order."""
    path = OUTPUT_DIR / f"{name}.csv"

    with path.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=CSV_FIELDS[name],
        )
        writer.writeheader()
        writer.writerows(records)


def process_nz_oil(export_csv=False, run_id=None):
    """Return database-ready records, optionally exporting four CSVs."""
    manifest, rows = read_raw_data(run_id=run_id)

    data_sources, price_series, gasoline_grade_mapping = prepare_metadata()

    price_observations = prepare_observations(
        manifest,
        rows,
    )

    if export_csv:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

        datasets = {
            "data_sources": data_sources,
            "price_series": price_series,
            "gasoline_grade_mapping": gasoline_grade_mapping,
            "price_observations": price_observations,
        }

        for name, records in datasets.items():
            write_csv(name, records)

    return {
    "data_sources": data_sources,
    "price_series": price_series,
    "gasoline_grade_mapping": gasoline_grade_mapping,
    "price_observations": price_observations,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--export-csv", action="store_true")
    parser.add_argument("--run-id", default=None)
    args = parser.parse_args()

    sources, series, mapping, observations = process_nz_oil(
        export_csv=args.export_csv,
        run_id=args.run_id,
    )

    print(f"Sources: {len(sources)}")
    print(f"Series: {len(series)}")
    print(f"Grade mappings: {len(mapping)}")
    print(f"Monthly observations: {len(observations)}")

    if args.export_csv:
        print(f"CSV files saved to: {OUTPUT_DIR}")