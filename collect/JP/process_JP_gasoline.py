"""Transform local Japan gasoline snapshots into monthly database records."""

import argparse
import csv
import json
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from .collect_JP_gasoline import (
    PRODUCTS,
    PROJECT_ROOT,
    RAW_DIR,
    SOURCE_ID,
    SOURCE_URL,
)

OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "JP" / "gasoline"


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
    "price_observations": [
        "series_id",
        "month",
        "value",
        "source_updated_at",
        "fetched_at",
    ],
    "monthly_coverage": [
        "series_id",
        "month",
        "weekly_observation_count",
        "last_survey_date",
        "coverage_status",
    ],
}


def read_raw_snapshot(run_id=None):
    """Return a local run's manifest dictionary and weekly CSV row list.

    A missing run_id uses latest_run.json. Require a complete manifest
    and read its referenced CSV using UTF-8 with optional byte-order mark
    handling. No network requests are made.
    """

    if run_id is None:
        run_id = json.loads((RAW_DIR / "latest_run.json").read_text(encoding="utf-8"))[
            "run_id"
        ]

    manifest = json.loads(
        (RAW_DIR / "runs" / run_id / "manifest.json").read_text(encoding="utf-8")
    )

    if manifest["status"] != "complete":
        raise RuntimeError("Finish collection before processing.")

    with (RAW_DIR / manifest["snapshot_path"]).open(
        encoding="utf-8-sig", newline=""
    ) as file:
        rows = list(csv.DictReader(file))

    return manifest, rows


def prepare_metadata():
    """Return source and price-series record lists from the module constants.

    No inputs are required. Records describe the source, products, units,
    and price measures used by the shared database interface.
    """

    sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": "Gasoline-kakaku.com, based on ANRE survey",
            "source_url": SOURCE_URL,
            "access_method": "csv_download",
        }
    ]

    series = []

    for grade, settings in PRODUCTS.items():
        original_grade = settings["column_name"]

        series.append(
            {
                "series_id": settings["series_id"],
                "series_name": f"JP_gasoline_{grade}",
                "source_id": SOURCE_ID,
                "source_series_id": None,
                "country_code": "JP",
                "market_name": "Japan",
                "market_scope": "national",
                "product_family": "OIL",
                "product": "gasoline",
                "carbon_group": None,
                "original_grade": original_grade,
                "octane_value": None,
                "octane_system": None,
                "ethanol_label": None,
                "currency": "JPY",
                "unit": "litre",
                "frequency": "monthly",
                "price_type": "retail",
            }
        )

    return sources, series


def adjust_tax(price, survey_date):
    """Return an approximate pretax Decimal price in JPY per litre.

    price is a tax-inclusive Decimal; survey_date is a date. Divide price
    by 1.10, then deduct 53.8 before 2025-12-31 or 28.7 from that date.
    These configured tax parameters require official-source verification.
    """

    gasoline_tax = (
        Decimal("53.8") if survey_date < date(2025, 12, 31) else Decimal("28.7")
    )

    return price / Decimal("1.10") - gasoline_tax


def prepare_observations(manifest, rows):
    """Convert a raw manifest and weekly row list to prices and coverage.

    Use survey months from January 2021 through the month before fetched_at.
    Reject duplicate survey dates in that period. Skip missing, non-finite,
    or nonpositive prices. Adjust each valid weekly price for tax, then
    calculate an unweighted Decimal mean for each grade and month.
    Return observation and coverage lists; flag the latest source month
    as unverified and do not fill missing months.
    """

    fetched_at = datetime.fromisoformat(manifest["fetched_at"])
    cutoff_month = fetched_at.date().replace(day=1)
    latest_source_month = date.fromisoformat(manifest["latest_survey_date"]).replace(
        day=1
    )

    monthly_values = defaultdict(list)
    seen_dates = set()

    for row in rows:
        survey_date = date.fromisoformat(row["調査日"])
        month = survey_date.replace(day=1)

        if not date(2021, 1, 1) <= month < cutoff_month:
            continue

        if survey_date in seen_dates:
            raise ValueError(f"Duplicate survey date: {survey_date}")
        seen_dates.add(survey_date)

        for settings in PRODUCTS.values():
            raw_price = row[settings["column_name"]].strip()
            if raw_price in {"", "NA", "N/A", ".."}:
                continue

            price = Decimal(raw_price)
            if not price.is_finite() or price <= 0:
                continue

            adjusted_price = adjust_tax(price, survey_date)
            key = (settings["series_id"], month)
            monthly_values[key].append((survey_date, adjusted_price))

    observations = []
    coverage = []

    for (series_id, month), entries in sorted(monthly_values.items()):
        mean_price = sum((value for _, value in entries), Decimal("0")) / Decimal(
            len(entries)
        )

        observations.append(
            {
                "series_id": series_id,
                "month": month,
                "value": mean_price,
                "source_updated_at": None,
                "fetched_at": fetched_at,
            }
        )

        coverage.append(
            {
                "series_id": series_id,
                "month": month,
                "weekly_observation_count": len(entries),
                "last_survey_date": max(day for day, _ in entries),
                "coverage_status": (
                    "latest_source_month_unverified"
                    if month == latest_source_month
                    else "historical"
                ),
            }
        )

    return observations, coverage


def write_csv(output_dir, table, rows):
    """Write a list of row dictionaries for table to output_dir; return None.

    output_dir must be an existing Path. Use CSV_FIELDS[table] for column
    order and UTF-8 with a byte-order mark for spreadsheet compatibility.
    """

    with (output_dir / f"{table}.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as file:
        writer = csv.DictWriter(file, fieldnames=CSV_FIELDS[table])
        writer.writeheader()
        writer.writerows(rows)


def process_jp_gasoline(export_csv=False, run_id=None, export_json=False):
    """Return source, series, and monthly price records for a local run_id.

    A missing run_id selects the latest completed run. Read the raw CSV,
    prepare metadata, and aggregate adjusted weekly prices without network
    or database access. Return a dictionary containing data_sources,
    price_series, and price_observations. When export_csv or export_json
    is True, also export monthly coverage under that run ID.
    """

    manifest, rows = read_raw_snapshot(run_id)
    sources, series = prepare_metadata()
    observations, coverage = prepare_observations(manifest, rows)

    result = {
        "data_sources": sources,
        "price_series": series,
        "price_observations": observations,
    }

    uncertain_months = sorted(
        {
            str(row["month"])[:7]
            for row in coverage
            if row["coverage_status"] == "latest_source_month_unverified"
        }
    )
    if uncertain_months:
        print(
            "Coverage note: latest source month may be incomplete: "
            + ", ".join(uncertain_months)
        )

    if export_csv or export_json:
        output_dir = OUTPUT_DIR / "runs" / manifest["run_id"]
        output_dir.mkdir(parents=True, exist_ok=True)
        export_data = {**result, "monthly_coverage": coverage}

        if export_csv:
            for table, records in export_data.items():
                write_csv(output_dir, table, records)

        if export_json:
            (output_dir / "processed.json").write_text(
                json.dumps(
                    {
                        "run_id": manifest["run_id"],
                        "latest_survey_date": manifest["latest_survey_date"],
                        **export_data,
                    },
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                ),
                encoding="utf-8",
            )

        print(f"Export directory: {output_dir}")

    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--export-csv", action="store_true")
    parser.add_argument("--export-json", action="store_true")
    args = parser.parse_args()

    result = process_jp_gasoline(
        export_csv=args.export_csv,
        run_id=args.run_id,
        export_json=args.export_json,
    )

    for table, records in result.items():
        print(f"{table}: {len(records)} records")
