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
DATASETS_URL = API_URL.split("datafiles/")[0] + "datasets/"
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


def is_open(release, now):
    """Return whether an SDES release's diffusion date has already passed."""
    diffusion = release.get("date_diffusion")
    if not diffusion:
        return True
    return datetime.fromisoformat(diffusion.replace("Z", "+00:00")) <= now


def open_release(folder, manifest, metadata, interval):
    """Return metadata bytes and dict for the newest SDES release already open.

    SDES lists a new release (millesime) before its data can be downloaded, and
    requesting it early returns HTTP 400. In that window, use the newest release
    of the same datafile whose diffusion date has passed.
    """
    now = datetime.now(timezone.utc)
    dataset_url = DATASETS_URL + metadata["dataset"]["id"]
    time.sleep(interval)
    content, dataset = fetch_json(dataset_url)
    (folder / "dataset.json").write_bytes(content)
    manifest["snapshots"].append({"file": "dataset.json", "request_url": dataset_url})
    datafiles = [f for f in dataset.get("datafiles", []) if f.get("rid") == DATAFILE_ID]
    if not datafiles:
        raise ValueError("SDES dataset listing does not contain the expected datafile.")
    releases = [r for r in datafiles[0].get("millesimes", []) if is_open(r, now)]
    if not releases:
        raise ValueError("No listed SDES release of this datafile is open yet.")
    millesime = max(release["millesime"] for release in releases)
    manifest["skipped_millesime"] = {
        "millesime": metadata["millesime"],
        "date_diffusion": metadata["date_diffusion"],
    }
    print(
        f"France SDES release {metadata['millesime']} opens "
        f"{metadata['date_diffusion']}; using release {millesime}."
    )
    url = API_URL + "?" + urlencode({"millesime": millesime})
    time.sleep(interval)
    content, metadata = fetch_json(url)
    return content, metadata, url


def data_url(metadata, start):
    """Build an unpaginated JSON export URL pinned to the selected open release."""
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
    metadata_url = API_URL
    if not is_open(metadata, datetime.now(timezone.utc)):
        content, metadata, metadata_url = open_release(
            folder, manifest, metadata, interval
        )
    (folder / "metadata.json").write_bytes(content)
    manifest["snapshots"].append({"file": "metadata.json", "request_url": metadata_url})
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


def collect_fr_crude_oil_and_natural_gas(start_month="2021-01", end_month=None, interval=10):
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

        result = process_fr_crude_oil_and_natural_gas(run_id=run_id, export_csv=args.export_csv)
        print_coverage(result)


if __name__ == "__main__":
    main()
