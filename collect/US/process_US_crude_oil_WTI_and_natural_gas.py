import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from .collect_US_crude_oil_WTI_and_natural_gas import RAW_DIR, SERIES, SOURCE_ID, SOURCE_URL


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


def process_us_crude_oil_wti_and_natural_gas(run_id=None):
    """Return source, series and monthly price records from a saved run."""
    manifest, snapshots = read_run(run_id)
    sources, series = prepare_metadata()
    result = {
        "data_sources": sources,
        "price_series": series,
        "price_observations": prepare_observations(manifest, snapshots),
    }
    return result
