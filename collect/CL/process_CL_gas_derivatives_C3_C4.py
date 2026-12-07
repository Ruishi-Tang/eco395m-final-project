"""Build Chile's monthly propane and butanes records from a saved Comtrade run."""

import argparse
import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from .collect_CL_gas_derivatives_C3_C4 import (
    PRODUCTS,
    PROJECT_ROOT,
    RAW_DIR,
    SOURCE_ID,
    SOURCE_URL,
    month_sequence,
    parse_response,
)
from .schema_CL import write_tables

OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "CL" / "gas"


def prepare_metadata():
    """Return two lists of metadata records for the source and Chilean gas series."""
    sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": "United Nations Comtrade",
            "source_url": SOURCE_URL,
            "access_method": "api",
        }
    ]
    series = []
    for code, (series_id, product, carbon_group) in PRODUCTS.items():
        series.append(
            {
                "series_id": series_id,
                "series_name": series_id,
                "source_id": SOURCE_ID,
                "source_series_id": code,
                "country_code": "CL",
                "market_name": "Chile",
                "market_scope": "national",
                "product_family": "GAS",
                "product": product,
                "carbon_group": carbon_group,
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


def read_snapshots(run_id):
    """Yield (YYYYMM period, fetched_at timestamp, raw records) for each month.

    Read the completed run named by run_id, or the latest one if run_id is None.
    """
    if run_id is None:
        latest_path = RAW_DIR / "latest_run.json"
        latest_run = json.loads(latest_path.read_text(encoding="utf-8"))
        run_id = latest_run["run_id"]
    if Path(run_id).name != run_id or run_id in ("", ".", ".."):
        raise ValueError("Expected a run ID, not a path.")
    manifest_path = RAW_DIR / "runs" / run_id / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["status"] != "complete" or manifest["run_id"] != run_id:
        raise ValueError(f"Expected a completed collection manifest for {run_id}.")
    expected = month_sequence(manifest["start_month"], manifest["end_month"])
    if [row["period"] for row in manifest["snapshots"]] != expected:
        raise ValueError("Snapshot months do not match the manifest range.")
    for item in manifest["snapshots"]:
        path = (RAW_DIR / item["path"]).resolve()
        if not path.is_relative_to(RAW_DIR.resolve() / "snapshots" / item["period"]):
            raise ValueError("Snapshot path does not belong to this month.")
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        if (
            snapshot["period"] != item["period"]
            or snapshot["parameters"]["period"] != item["period"]
        ):
            raise ValueError(f"Inconsistent snapshot month in {path.name}.")
        payload = parse_response(
            snapshot["response_text"], int(snapshot["parameters"]["maxRecords"])
        )
        fetched_at = datetime.fromisoformat(snapshot["fetched_at"])
        if fetched_at.utcoffset() is None:
            raise ValueError("A snapshot timestamp must include its timezone.")
        yield item["period"], fetched_at, payload["data"]


def prepare_observations(snapshots):
    """Return monthly price records from the input (period, fetched_at, rows) tuples.

    Divide CIF import value in USD by net weight in kg for each product.
    Skip observations when either input is missing, non-finite, or nonpositive.
    """
    observations = []
    for period, fetched_at, records in snapshots:
        month = datetime.strptime(period, "%Y%m").date()
        expected = {
            "typeCode": "C",
            "freqCode": "M",
            "period": period,
            "reporterCode": "152",
            "flowCode": "M",
            "partnerCode": "0",
            "partner2Code": "0",
            "customsCode": "C00",
            "motCode": "0",
        }
        seen = set()
        for record in records:
            code = str(record.get("cmdCode"))
            if code not in PRODUCTS or any(
                str(record.get(field)) != value for field, value in expected.items()
            ):
                raise ValueError(
                    f"Unexpected trade dimensions in snapshot for {period}."
                )
            if code in seen:
                raise ValueError(f"Duplicate World total for {code} in {period}.")
            seen.add(code)
            cif, kg = record.get("cifvalue"), record.get("netWgt")
            if cif is None or kg is None:
                continue
            cif, kg = Decimal(str(cif)), Decimal(str(kg))
            if not cif.is_finite() or not kg.is_finite() or cif <= 0 or kg <= 0:
                continue
            observations.append(
                {
                    "series_id": PRODUCTS[code][0],
                    "month": month,
                    "value": cif / kg,
                    "source_updated_at": None,
                    "fetched_at": fetched_at,
                }
            )
    return sorted(observations, key=lambda row: (row["series_id"], row["month"]))


def process_cl_gas_derivatives_c3_c4(export_csv=False, run_id=None):
    """Return a dictionary of source, series, and observation lists for a saved run.

    Use the latest successful run when run_id is None. If export_csv is True,
    also write the three tables to CSV. Processing reads only local snapshots.
    """
    sources, series = prepare_metadata()
    observations = prepare_observations(read_snapshots(run_id))
    result = {
        "data_sources": sources,
        "price_series": series,
        "price_observations": observations,
    }
    if export_csv:
        write_tables(OUTPUT_DIR, result, tables=result.keys())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id")
    parser.add_argument("--export-csv", action="store_true")
    args = parser.parse_args()
    for name, rows in process_cl_gas_derivatives_c3_c4(
        args.export_csv, args.run_id
    ).items():
        print(f"{name}: {len(rows)} records")
