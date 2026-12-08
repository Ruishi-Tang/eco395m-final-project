import argparse
import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "FR" / "crude_oil_and_gas"
SOURCE_ID = "fr_sdes"
DATAFILE_ID = "8d77c639-f1a7-4a72-b8fc-49d0a834c77e"
API_URL = (
    "https://data.statistiques.developpement-durable.gouv.fr/dido/api/v1/"
    f"datafiles/{DATAFILE_ID}"
)
SOURCE_URL = (
    "https://www.statistiques.developpement-durable.gouv.fr/catalogue"
    f"?page=datafile&datafileRid={DATAFILE_ID}"
)
SERIES = {
    "PMI_BRUT_DB": {
        "series_id": "FR_crude_oil_import",
        "series_name": "France average crude oil import price",
        "product_family": "OIL",
        "product": "crude_oil",
        "carbon_group": None,
        "original_grade": "Crude oil (national import mix)",
        "currency": "USD",
        "unit": "barrel",
        "source_unit": "$/bl",
        "market_name": "France national crude oil imports",
        "market_scope": "national",
        "price_type": "import_unit_value",
    },
    "PRIXG_GAZ_PEG": {
        "series_id": "FR_natural_gas_PEG_spot",
        "series_name": "France PEG natural gas spot price",
        "product_family": "GAS",
        "product": "natural_gas",
        "carbon_group": "c1",
        "original_grade": "PEG",
        "currency": "EUR",
        "unit": "MWh",
        "source_unit": "€/MWh",
        "market_name": "PEG (France)",
        "market_scope": "benchmark",
        "price_type": "spot",
    },
}


def save_json(path, content):
    """Write a manifest dictionary to path."""
    path.write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")


def month_bounds(start_month, end_month=None):
    """Return YYYY-MM bounds excluding the current unfinished calendar month."""
    start = date.fromisoformat(start_month + "-01")
    today = datetime.now(timezone.utc).date()
    latest = today.replace(day=1) - timedelta(days=1)
    end = date.fromisoformat(end_month + "-01") if end_month else latest
    end = min(end, latest).replace(day=1)
    if start > end:
        raise ValueError("Starting month exceeds the completed ending month.")
    return start.strftime("%Y-%m"), end.strftime("%Y-%m")


def fetch_json(url):
    """Fetch one official JSON response; return raw bytes and decoded content."""
    request = Request(url, headers={"User-Agent": "EnergyPriceDashboard/1.0"})
    try:
        with urlopen(request, timeout=60) as response:
            content = response.read()
    except HTTPError as error:
        raise RuntimeError(
            f"SDES download returned HTTP {error.code}: {url}. "
            "No automatic retry or unverified source substitution."
        ) from None
    except (URLError, TimeoutError) as error:
        raise RuntimeError(f"SDES download failed: {error}") from None
    return content, json.loads(content.decode("utf-8-sig"))


def data_url(metadata, start):
    """Build an unpaginated JSON export URL pinned to the latest discovered release."""
    if metadata["rid"] != DATAFILE_ID:
        raise ValueError("Unexpected SDES datafile identifier.")
    parameters = {
        "millesime": metadata["millesime"],
        "columns": ",".join(["PERIODE", *SERIES]),
        "PERIODE": "gte:" + start,
        "orderBy": "PERIODE",
    }
    return API_URL + "/json?" + urlencode(parameters)


def begin_run(start, end):
    """Create a raw run folder and initial manifest for the requested bounds."""
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%S%fZ")
    folder = RAW_DIR / "runs" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {
        "run_id": run_id,
        "status": "collecting",
        "start_month": start,
        "end_month": end,
        "started_at": now.isoformat(),
        "source_id": SOURCE_ID,
        "source_url": SOURCE_URL,
        "access_method": "api",
        "snapshots": [],
    }
    save_json(folder / "manifest.json", manifest)
    return folder, manifest


def collect_release(folder, manifest, interval):
    """Save metadata and a JSON export pinned to that same official release."""
    content, metadata = fetch_json(API_URL)
    (folder / "metadata.json").write_bytes(content)
    manifest["snapshots"].append({"file": "metadata.json", "request_url": API_URL})
    url = data_url(metadata, manifest["start_month"])
    time.sleep(interval)
    content, rows = fetch_json(url)
    if not isinstance(rows, list):
        raise ValueError("Expected the complete SDES JSON export as a list.")
    if any(not {"PERIODE", *SERIES}.issubset(row) for row in rows):
        raise ValueError("SDES response is missing the selected price columns.")
    (folder / "prices.json").write_bytes(content)
    manifest["snapshots"].append(
        {"file": "prices.json", "request_url": url, "row_count": len(rows)}
    )
    manifest.update(
        {
            "status": "complete",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "millesime": metadata["millesime"],
            "source_updated_at_scope": "datafile last_modified, not each month",
            "notes": (
                "National crude import average and France PEG spot benchmark. "
                "Not international Brent or London NBP. "
                "Source publication lags differ; missing months are not filled."
            ),
        }
    )


def collect_fr_crude_oil_and_natural_gas(
    start_month="2021-01", end_month=None, interval=10
):
    """Fetch SDES metadata and two monthly series; return the completed raw run ID."""
    if interval < 0:
        raise ValueError("Request interval cannot be negative.")
    start, end = month_bounds(start_month, end_month)
    folder, manifest = begin_run(start, end)
    try:
        collect_release(folder, manifest, interval)
    except Exception as error:
        manifest.update({"status": "failed", "error": str(error)})
        save_json(folder / "manifest.json", manifest)
        raise
    save_json(folder / "manifest.json", manifest)
    # A failed collection cannot replace the last successful run's pointer.
    save_json(RAW_DIR / "latest_run.json", {"run_id": manifest["run_id"]})
    return manifest["run_id"]


def main():
    """Collect online and optionally process that exact run without CSV exports."""
    parser = argparse.ArgumentParser(description="Collect France crude oil and gas.")
    parser.add_argument("--start", default="2021-01")
    parser.add_argument("--end", default=None)
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--process", action="store_true")
    parser.add_argument("--export-csv", action="store_true")
    args = parser.parse_args()
    if args.export_csv and not args.process:
        parser.error("--export-csv requires --process")
    run_id = collect_fr_crude_oil_and_natural_gas(args.start, args.end, args.interval)
    print(f"Raw run: {run_id}")
    if args.process:
        from .process_FR_crude_oil_and_natural_gas import (
            print_coverage,
            process_fr_crude_oil_and_natural_gas,
        )

        result = process_fr_crude_oil_and_natural_gas(
            run_id=run_id, export_csv=args.export_csv
        )
        print_coverage(result)


if __name__ == "__main__":
    main()
