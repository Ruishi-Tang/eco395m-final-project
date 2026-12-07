"""Transform local Japan gas snapshots into database records."""

import argparse
import csv
import json
from datetime import datetime
from decimal import Decimal

from .collect_JP_gas_derivatives_C3_C4 import (
    PRODUCTS,
    PROJECT_ROOT,
    RAW_DIR,
    SOURCE_ID,
    SOURCE_URL,
)

OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "JP" / "gas"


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
}


def read_raw_snapshots(run_id=None):
    """Return parsed monthly snapshot dictionaries for a local run_id.

    A missing run_id uses latest_run.json. Require a complete manifest,
    then read its referenced snapshots and parse decimal JSON numbers as
    Decimal. Each result contains period, fetched_at, and trade records;
    no network requests are made.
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

    snapshots = []

    for item in manifest["snapshots"]:
        snapshot = json.loads((RAW_DIR / item["path"]).read_text(encoding="utf-8"))
        payload = json.loads(snapshot["response_text"], parse_float=Decimal)

        snapshots.append(
            {
                "period": item["period"],
                "fetched_at": snapshot["fetched_at"],
                "records": payload["data"],
            }
        )

    return snapshots


def prepare_metadata():
    """Return source and price-series record lists from the module constants.

    No inputs are required. Records describe the source, products, units,
    and price measures used by the shared database interface.
    """

    sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": "United Nations Comtrade",
            "source_url": SOURCE_URL,
            "access_method": "api",
        }
    ]

    series = []

    for hs_code, settings in PRODUCTS.items():
        series.append(
            {
                "series_id": settings["series_id"],
                "series_name": f"JP_{settings['product']}",
                "source_id": SOURCE_ID,
                "source_series_id": hs_code,
                "country_code": "JP",
                "market_name": "Japan",
                "market_scope": "national",
                "product_family": "GAS",
                "product": settings["product"],
                "carbon_group": settings["carbon_group"],
                "original_grade": None,
                "octane_value": None,
                "octane_system": None,
                "ethanol_label": None,
                "currency": "USD",
                "unit": "kg",
                "frequency": "monthly",
                "price_type": "import_unit_value",
            }
        )

    return sources, series


def prepare_observations(snapshots):
    """Convert parsed monthly snapshot dictionaries to observation records.

    Select the configured HS products and skip missing, non-finite, or
    nonpositive CIF values and net weights. Divide CIF USD by net kg using
    Decimal, assign the first day of the month, and retain fetched_at.
    Return records sorted by series_id and month without filling gaps.
    """

    observations = []

    for snapshot in snapshots:
        month = datetime.strptime(snapshot["period"], "%Y%m").date()
        fetched_at = datetime.fromisoformat(snapshot["fetched_at"])

        for record in snapshot["records"]:
            code = str(record["cmdCode"])
            if code not in PRODUCTS:
                continue

            cif_value = record.get("cifvalue")
            net_weight = record.get("netWgt")
            if cif_value is None or net_weight is None:
                continue

            cif_value = Decimal(str(cif_value))
            net_weight = Decimal(str(net_weight))

            if not cif_value.is_finite() or not net_weight.is_finite():
                continue
            if cif_value <= 0 or net_weight <= 0:
                continue

            observations.append(
                {
                    "series_id": PRODUCTS[code]["series_id"],
                    "month": month,
                    "value": cif_value / net_weight,
                    "source_updated_at": None,
                    "fetched_at": fetched_at,
                }
            )

    return sorted(
        observations,
        key=lambda row: (row["series_id"], row["month"]),
    )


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


def process_jp_gas_derivatives_c3_c4(export_csv=False, run_id=None, export_json=False):
    """Return source, series, and monthly price records for a local run_id.

    A missing run_id selects the latest completed run. Read raw snapshots,
    prepare metadata, and calculate import unit values without network or
    database access. Return a dictionary containing data_sources,
    price_series, and price_observations. Write files under that run ID
    only when export_csv or export_json is True.
    """

    if run_id is None:
        run_id = json.loads((RAW_DIR / "latest_run.json").read_text(encoding="utf-8"))[
            "run_id"
        ]

    snapshots = read_raw_snapshots(run_id)
    sources, series = prepare_metadata()

    result = {
        "data_sources": sources,
        "price_series": series,
        "price_observations": prepare_observations(snapshots),
    }

    if export_csv or export_json:
        output_dir = OUTPUT_DIR / "runs" / run_id
        output_dir.mkdir(parents=True, exist_ok=True)

        if export_csv:
            for table in CSV_FIELDS:
                write_csv(output_dir, table, result[table])

        if export_json:
            (output_dir / "processed.json").write_text(
                json.dumps(
                    {"run_id": run_id, **result},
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

    result = process_jp_gas_derivatives_c3_c4(
        export_csv=args.export_csv,
        run_id=args.run_id,
        export_json=args.export_json,
    )

    for table, records in result.items():
        print(f"{table}: {len(records)} records")
