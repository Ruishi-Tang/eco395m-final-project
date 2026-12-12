import json
from datetime import date, datetime
from decimal import Decimal

from .collect_FR_crude_oil_and_natural_gas import RAW_DIR, SERIES, SOURCE_ID, SOURCE_URL


def read_run(run_id=None):
    """Read the selected completed raw run, without network access."""
    if run_id is None:
        run_id = json.loads((RAW_DIR / "latest_run.json").read_text())["run_id"]
    folder = RAW_DIR / "runs" / run_id
    manifest = json.loads((folder / "manifest.json").read_text())
    if manifest["status"] != "complete":
        raise RuntimeError("Finish France collection before processing this run.")
    metadata = json.loads((folder / "metadata.json").read_text())
    rows = json.loads((folder / "prices.json").read_text(), parse_float=Decimal)
    return manifest, metadata, rows


def prepare_metadata(metadata):
    """Return source and series records after confirming the official units."""
    columns = {column["name"]: column for column in metadata["columns"]}
    if metadata["dataset"]["frequency"] != "monthly":
        raise ValueError("Expected the SDES monthly energy dataset.")
    if "country:fr" not in metadata["dataset"]["spatial"]["zones"]:
        raise ValueError("Expected France data, not a different geographic area.")
    sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": "France SDES",
            "source_url": SOURCE_URL,
            "access_method": "api",
        }
    ]
    series = []
    for code, settings in SERIES.items():
        if columns[code]["unit"] != settings["source_unit"]:
            raise ValueError(f"Unexpected SDES unit for {code}.")
        series.append(
            {
                "series_id": settings["series_id"],
                "series_name": settings["series_name"],
                "source_id": SOURCE_ID,
                "source_series_id": code,
                "country_code": "FR",
                "market_name": settings["market_name"],
                "market_scope": settings["market_scope"],
                "product_family": settings["product_family"],
                "product": settings["product"],
                "carbon_group": settings["carbon_group"],
                "original_grade": settings["original_grade"],
                "octane_value": None,
                "octane_system": None,
                "ethanol_label": None,
                "currency": settings["currency"],
                "unit": settings["unit"],
                "frequency": "monthly",
                "price_type": settings["price_type"],
            }
        )
    return sources, series


def price_value(value):
    """Return a finite Decimal, leaving official null prices absent."""
    if value is None or value == "":
        return None
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError("SDES supplied a non-finite price.")
    return result


def source_timestamp(metadata):
    """Return the datafile update timestamp, or None when it is not supplied."""
    timestamp = metadata.get("last_modified")
    if timestamp is None:
        return None
    parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("SDES source update timestamp lacks a timezone.")
    return parsed


def prepare_observations(manifest, metadata, rows):
    """Return unique monthly raw-currency prices, without FX or unit conversion."""
    start = date.fromisoformat(manifest["start_month"] + "-01")
    end = date.fromisoformat(manifest["end_month"] + "-01")
    fetched_at = datetime.fromisoformat(manifest["fetched_at"])
    updated_at = source_timestamp(metadata)
    records = {}
    for row in rows:
        month = date.fromisoformat(row["PERIODE"] + "-01")
        if not start <= month <= end:
            continue
        for code, settings in SERIES.items():
            value = price_value(row[code])
            if value is None:
                continue
            key = (settings["series_id"], month)
            if key in records:
                raise ValueError(f"Duplicate SDES monthly price: {key}")
            records[key] = {
                "series_id": settings["series_id"],
                "month": month,
                "value": value,
                "source_updated_at": updated_at,
                "fetched_at": fetched_at,
            }
    return [records[key] for key in sorted(records)]


def process_fr_crude_oil_and_natural_gas(run_id=None):
    """Return source, series and monthly price records from a saved run."""
    manifest, metadata, rows = read_run(run_id)
    sources, series = prepare_metadata(metadata)
    result = {
        "data_sources": sources,
        "price_series": series,
        "price_observations": prepare_observations(manifest, metadata, rows),
    }
    return result
