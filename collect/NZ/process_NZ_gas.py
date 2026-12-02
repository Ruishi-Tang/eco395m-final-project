import argparse
import csv
import json
from datetime import datetime
from decimal import Decimal

from .collect_NZ_gas import (
    PRODUCTS,
    PROJECT_ROOT,
    RAW_DIR,
    SOURCE_ID,
    SOURCE_URL,
)


OUTPUT_DIR = (
    PROJECT_ROOT / "data" / "processed" / "NZ" / "gas"
)

CSV_FIELDS = {
    "data_sources.csv": [
        "source_id",
        "source_name",
        "source_url",
        "access_method",
    ],
    "price_series.csv": [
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
    "price_observations.csv": [
        "series_id",
        "month",
        "value",
        "source_updated_at",
        "fetched_at",
    ],
}


def read_raw_snapshots(run_id=None):
    """Read original responses from a completed collection run."""

    if run_id is None:
        latest_run = json.loads(
            (RAW_DIR / "latest_run.json").read_text(
                encoding="utf-8"
            )
        )
        run_id = latest_run["run_id"]

    manifest = json.loads(
        (
            RAW_DIR / "runs" / run_id / "manifest.json"
        ).read_text(encoding="utf-8")
    )

    # Operational protection against processing an interrupted download.
    if manifest["status"] != "complete":
        raise RuntimeError(
            "Collection is incomplete. "
            "Finish collection before processing."
        )

    snapshots = []

    for item in manifest["snapshots"]:
        snapshot = json.loads(
            (RAW_DIR / item["path"]).read_text(
                encoding="utf-8"
            )
        )

        payload = json.loads(
            snapshot["response_text"],
            parse_float=Decimal,
        )

        snapshots.append(
            {
                "period": item["period"],
                "fetched_at": snapshot["fetched_at"],
                "records": payload["data"],
            }
        )

    return snapshots


def prepare_metadata():
    """Prepare source and series records."""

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
                "series_name": (
                    f"NZ_{settings['product']}"
                ),
                "source_id": SOURCE_ID,
                "source_series_id": hs_code,
                "country_code": "NZ",
                "market_name": "New Zealand",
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
    """Calculate monthly CIF import unit values in USD/kg."""

    observations = []

    for snapshot in snapshots:
        month = datetime.strptime(
            snapshot["period"], "%Y%m"
        ).date()

        fetched_at = datetime.fromisoformat(
            snapshot["fetched_at"]
        )

        for record in snapshot["records"]:
            code = str(record["cmdCode"])

            if code not in PRODUCTS:
                continue

            cif_value = record.get("cifvalue")
            net_weight = record.get("netWgt")

            # Missing inputs remain missing rather than becoming zero prices.
            if cif_value is None or net_weight is None:
                continue

            cif_value = Decimal(str(cif_value))
            net_weight = Decimal(str(net_weight))

            # Necessary handling before division.
            if (
                not cif_value.is_finite()
                or not net_weight.is_finite()
            ):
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
        key=lambda row: (
            row["series_id"],
            row["month"],
        ),
    )


def write_csv(filename, rows):
    """Export the specified fields and column order."""

    with (OUTPUT_DIR / filename).open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=CSV_FIELDS[filename],
        )

        writer.writeheader()
        writer.writerows(rows)


def process_nz_gas(export_csv=False, run_id=None):
    """Return database-ready data and optionally export CSV files."""

    snapshots = read_raw_snapshots(run_id=run_id)

    sources, series = prepare_metadata()
    observations = prepare_observations(snapshots)

    if export_csv:
        OUTPUT_DIR.mkdir(
            parents=True,
            exist_ok=True,
        )

        write_csv("data_sources.csv", sources)
        write_csv("price_series.csv", series)
        write_csv("price_observations.csv", observations)

    return {
    "data_sources": sources,
    "price_series": series,
    "gasoline_grade_mapping": [],
    "price_observations": observations,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--export-csv",
        action="store_true",
    )

    parser.add_argument("--run-id", default=None)

    args = parser.parse_args()

    sources, series, observations = process_nz_gas(
        export_csv=args.export_csv,
        run_id=args.run_id,
    )

    print(f"Sources: {len(sources)}")
    print(f"Series: {len(series)}")
    print(f"Observations: {len(observations)}")

    if args.export_csv:
        print(f"CSV directory: {OUTPUT_DIR}")