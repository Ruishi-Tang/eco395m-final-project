import csv
import json
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from .collect_NZ_gasoline import RAW_DIR, SOURCE_ID, SOURCE_URL


PRICE_VARIABLE = "Price excluding tax"

PRODUCTS = {
    "Regular Petrol": {
        "series_id": "NZ_gasoline_Regular_Petrol",
        "octane_value": None,
        "octane_system": None,
    },
    "Premium Petrol 95R": {
        "series_id": "NZ_gasoline_Premium_Petrol_95R",
        "octane_value": 95,
        "octane_system": "RON",
    },
}


def read_raw_data(run_id=None):
    """Read run_id (or the latest run) and return its manifest and CSV rows."""
    if run_id is None:
        latest = json.loads((RAW_DIR / "latest_run.json").read_text(encoding="utf-8"))
        run_id = latest["run_id"]

    run_dir = RAW_DIR / "runs" / run_id

    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))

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
    """Return source and series metadata with the original MBIE fuel names."""
    data_sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": ("Ministry of Business, Innovation and Employment"),
            "source_url": SOURCE_URL,
            "access_method": "csv_download",
        }
    ]

    price_series = []

    for fuel, settings in PRODUCTS.items():
        price_series.append(
            {
                "series_id": settings["series_id"],
                "series_name": (f"New Zealand gasoline - {fuel}"),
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

    return data_sources, price_series


def prepare_observations(manifest, rows):
    """Convert manifest-selected weekly rows into monthly NZD/litre records."""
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


def process_nz_gasoline(run_id=None):
    """Return source, series and monthly price records from a saved run."""
    manifest, rows = read_raw_data(run_id=run_id)

    data_sources, price_series = prepare_metadata()

    price_observations = prepare_observations(
        manifest,
        rows,
    )


    return {
        "data_sources": data_sources,
        "price_series": price_series,
        "price_observations": price_observations,
    }
