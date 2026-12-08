import argparse
import json
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "US" / "energy"
SOURCE_ID = "eia_open_data"
SOURCE_URL = "https://www.eia.gov/opendata/"
API_URL = "https://api.eia.gov/v2/"
PAGE_SIZE = 5000

SERIES = {
    "RWTC": {
        "series_id": "US_crude_oil_WTI_spot",
        "source_series_id": "PET.RWTC.M",
        "series_name": "Cushing, OK WTI Spot Price FOB",
        "route": "petroleum/pri/spt/data/",
        "product_family": "OIL",
        "product": "crude_oil",
        "carbon_group": None,
        "market_name": "Cushing, Oklahoma (WTI)",
        "original_grade": "WTI",
        "unit": "barrel",
        "api_unit": "$/BBL",
    },
    "RNGWHHD": {
        "series_id": "US_natural_gas_Henry_Hub_spot",
        "source_series_id": "NG.RNGWHHD.M",
        "series_name": "Henry Hub Natural Gas Spot Price",
        "route": "natural-gas/pri/fut/data/",
        "product_family": "GAS",
        "product": "natural_gas",
        "carbon_group": "c1",
        "market_name": "Henry Hub, Louisiana",
        "original_grade": "Henry Hub",
        "unit": "MMBtu",
        "api_unit": "$/MMBTU",
    },
}


def save_json(path, content):
    """Write JSON content to path without serializing credentials."""
    path.write_text(json.dumps(content, indent=2), encoding="utf-8")


def month_bounds(start_month, end_month=None):
    """Return YYYY-MM bounds capped at the last completed UTC calendar month."""
    start = date.fromisoformat(start_month + "-01")
    today = datetime.now(timezone.utc).date()
    last_complete = today.replace(day=1) - timedelta(days=1)
    end = date.fromisoformat(end_month + "-01") if end_month else last_complete
    end = min(end, last_complete).replace(day=1)
    if start > end:
        raise ValueError("Starting month must not exceed the completed ending month.")
    return start.strftime("%Y-%m"), end.strftime("%Y-%m")


def request_parameters(code, start, end, offset):
    """Return one monthly API page query without an API key."""
    return {
        "frequency": "monthly",
        "data[0]": "value",
        "facets[series][]": code,
        "start": start,
        "end": end,
        "sort[0][column]": "period",
        "sort[0][direction]": "asc",
        "offset": offset,
        "length": PAGE_SIZE,
    }


def request_page(endpoint, parameters, api_key):
    """Fetch an EIA page and return a credential-redacted JSON response string."""
    query = urlencode({**parameters, "api_key": api_key})
    try:
        with urlopen(endpoint + "?" + query, timeout=60) as response:
            response_text = response.read().decode("utf-8")
    except HTTPError as error:
        raise RuntimeError(
            f"EIA request failed with HTTP {error.code}; no automatic retry."
        ) from None
    except URLError:
        raise RuntimeError("EIA network request failed; no automatic retry.") from None
    payload = json.loads(response_text)
    if "response" not in payload:
        raise RuntimeError("EIA returned an API error instead of price data.")
    return response_text.replace(api_key, "[REDACTED]")


def collect_series(code, folder, start, end, api_key, interval):
    """Save all pages for code and return their public manifest entries."""
    endpoint = API_URL + SERIES[code]["route"]
    pages = []
    offset = 0
    while True:
        parameters = request_parameters(code, start, end, offset)
        response_text = request_page(endpoint, parameters, api_key)
        payload = json.loads(response_text)["response"]
        rows = payload["data"]
        total = int(payload["total"])
        if not rows and offset < total:
            raise RuntimeError(f"EIA returned an incomplete page for {code}.")
        filename = f"{code}_{offset}.json"
        (folder / filename).write_text(response_text, encoding="utf-8")
        pages.append(
            {
                "code": code,
                "file": filename,
                "request_url": endpoint + "?" + urlencode(parameters),
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "row_count": len(rows),
            }
        )
        offset += len(rows)
        if offset >= total:
            return pages
        time.sleep(interval)


def get_api_key():
    """Return a configured personal EIA key, or the public demonstration key."""
    load_dotenv(PROJECT_ROOT / ".env")
    return os.getenv("EIA_API_KEY", "").strip() or "DEMO_KEY"


def collect_us_crude_oil_wti_and_natural_gas(
    start_month="2021-01", end_month=None, interval=10
):
    """Fetch two monthly series and return the completed raw run ID."""
    start, end = month_bounds(start_month, end_month)
    if interval < 0:
        raise ValueError("Request interval cannot be negative.")
    api_key = get_api_key()
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%S%fZ")
    folder = RAW_DIR / "runs" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {
        "run_id": run_id,
        "status": "collecting",
        "start_month": start,
        "end_month": end,
        "source_url": SOURCE_URL,
        "access_method": "api",
        "key_type": "demo" if api_key == "DEMO_KEY" else "personal",
        "started_at": now.isoformat(),
        "snapshots": [],
    }
    save_json(folder / "manifest.json", manifest)
    for index, code in enumerate(SERIES):
        if index:
            time.sleep(interval)
        pages = collect_series(code, folder, start, end, api_key, interval)
        manifest["snapshots"].extend(pages)
        save_json(folder / "manifest.json", manifest)
        print(f"Collected {code}: {sum(page['row_count'] for page in pages)} months")
    manifest["status"] = "complete"
    manifest["completed_at"] = datetime.now(timezone.utc).isoformat()
    save_json(folder / "manifest.json", manifest)
    # Publish the pointer only after both series have been saved successfully.
    save_json(RAW_DIR / "latest_run.json", {"run_id": run_id})
    print(f"Raw run: {run_id}")
    return run_id


def main():
    """Collect the requested online range and optionally process that exact run."""
    parser = argparse.ArgumentParser(
        description="Collect EIA U.S. crude oil and natural gas prices."
    )
    parser.add_argument("--start", default="2021-01")
    parser.add_argument("--end", default=None)
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--process", action="store_true")
    parser.add_argument("--export-csv", action="store_true")
    args = parser.parse_args()
    if args.export_csv and not args.process:
        parser.error("--export-csv requires --process")
    run_id = collect_us_crude_oil_wti_and_natural_gas(
        args.start, args.end, args.interval
    )
    if args.process:
        from .process_US_crude_oil_WTI_and_natural_gas import (
            process_us_crude_oil_wti_and_natural_gas,
            print_coverage,
        )

        result = process_us_crude_oil_wti_and_natural_gas(
            run_id=run_id, export_csv=args.export_csv
        )
        print_coverage(result, run_id)


if __name__ == "__main__":
    main()
