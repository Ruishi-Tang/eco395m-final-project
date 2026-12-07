"""Archive monthly Chilean propane and butanes import records from UN Comtrade."""

import argparse
import json
import os
import time
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "CL" / "gas"
SOURCE_ID = "un_comtrade"
SOURCE_URL = "https://comtrade.un.org/en/api-docs"
API_URL = "https://comtradeapi.un.org/public/v1/preview/C/M/HS"
PRODUCTS = {
    "271112": ("CL_propane", "propane", "C3"),
    "271113": ("CL_butanes", "butanes", "C4"),
}


def month_sequence(start_month, end_month):
    """Return inclusive YYYYMM identifiers for a nonempty range of YYYY-MM months."""
    start = datetime.strptime(start_month, "%Y-%m").date()
    end = datetime.strptime(end_month, "%Y-%m").date()
    if start > end:
        raise ValueError("The first month must be on or before the last month.")
    periods = []
    for index in range(start.year * 12 + start.month - 1, end.year * 12 + end.month):
        year, month_index = divmod(index, 12)
        periods.append(f"{year}{month_index + 1:02d}")
    return periods


def save_json(path, content):
    """Atomically publish a complete JSON file on the same filesystem."""
    with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as f:
        temporary_path = Path(f.name)
        try:
            json.dump(content, f, ensure_ascii=False, indent=2)
            f.close()
            os.replace(temporary_path, path)
        finally:
            temporary_path.unlink(missing_ok=True)


def parse_response(text, max_records):
    """Reject API error envelopes and truncated previews before treating a month as fetched."""
    response = json.loads(text, parse_float=Decimal)
    if response.get("error") or not isinstance(response.get("data"), list):
        raise ValueError(f"Invalid UN Comtrade response: {str(response.get('error'))[:250]}")
    if response.get("count") != len(response["data"]) or len(response["data"]) >= max_records:
        raise ValueError("Unexpected or truncated UN Comtrade result count.")
    return response


def download_response(request_url, period):
    """Retry brief server and rate-limit errors, leaving long quota waits to a later run."""
    for attempt in range(3):
        try:
            with urlopen(request_url, timeout=60) as response:
                return response.read().decode("utf-8")
        except HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504):
                raise
            wait = error.headers.get("Retry-After", "")
            wait_seconds = int(wait) if wait.isdigit() else 15 * (attempt + 1)
            if attempt == 2 or wait_seconds > 60:
                raise RuntimeError(
                    f"UN Comtrade returned HTTP {error.code} for {period}. "
                    f"Retry later; Retry-After: {wait or 'unspecified'}."
                ) from error
            time.sleep(max(1, wait_seconds))
        except (TimeoutError, URLError):
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))


def fetch_month(period):
    """Archive an exact response and its query for Chile's world-total monthly imports."""
    parameters = {
        "period": period,
        "reporterCode": "152",
        "cmdCode": ",".join(PRODUCTS),
        "flowCode": "M",
        "partnerCode": "0",
        "partner2Code": "0",
        "customsCode": "C00",
        "motCode": "0",
        "maxRecords": "20",
    }
    request_url = API_URL + "?" + urlencode(parameters)
    text = download_response(request_url, period)
    parse_response(text, int(parameters["maxRecords"]))
    now = datetime.now(timezone.utc)
    month_dir = RAW_DIR / "snapshots" / period
    month_dir.mkdir(parents=True, exist_ok=True)
    path = month_dir / f"{now:%Y%m%dT%H%M%S%fZ}.json"
    save_json(
        path,
        {
            "period": period,
            "fetched_at": now.isoformat(),
            "parameters": parameters,
            "request_url": request_url,
            "response_text": text,
        },
    )
    return path


def collect_cl_gas(
    start_month="2021-01",
    end_month=None,
    refresh_all=False,
    refresh_months=12,
    delay=10,
    verbose=False,
):
    """Collect one request per month and publish a run only after all requested months return.

    Recent months are revisited for revisions. A snapshot from the current UTC day
    is reused on retry unless refresh_all is explicitly requested. A failed run keeps
    its manifest and snapshots; readers of the latest run keep the prior completed run.
    """
    if delay < 0 or refresh_months < 0:
        raise ValueError("delay and refresh_months must be nonnegative.")
    now = datetime.now(timezone.utc)
    last_month = now.date().replace(day=1) - timedelta(days=1)
    end_month = end_month or last_month.strftime("%Y-%m")
    periods = month_sequence(start_month, end_month)
    if periods[0] < "202101" or periods[-1] > last_month.strftime("%Y%m"):
        raise ValueError("Choose months from January 2021 through the last completed month.")
    refresh_from = last_month.year * 12 + last_month.month - 1 - refresh_months + 1
    run_id = now.strftime("%Y%m%dT%H%M%S%fZ")
    run_dir = RAW_DIR / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    manifest_file = run_dir / "manifest.json"
    manifest = {
        "run_id": run_id,
        "status": "collecting",
        "start_month": start_month,
        "end_month": end_month,
        "snapshots": [],
    }
    save_json(manifest_file, manifest)
    last_request_at = None
    try:
        for number, period in enumerate(periods, start=1):
            cached = max((RAW_DIR / "snapshots" / period).glob("*.json"), default=None)
            month_index = int(period[:4]) * 12 + int(period[4:]) - 1
            recent = month_index >= refresh_from
            fresh_today = cached is not None and cached.name.startswith(now.strftime("%Y%m%dT"))
            download_needed = cached is None or refresh_all or (recent and not fresh_today)
            if download_needed:
                if last_request_at is not None:
                    time.sleep(max(0, delay - (time.monotonic() - last_request_at)))
                last_request_at = time.monotonic()
                cached = fetch_month(period)
            manifest["snapshots"].append(
                {"period": period, "path": cached.relative_to(RAW_DIR).as_posix()}
            )
            save_json(manifest_file, manifest)
            if verbose:
                action = "Fetched" if download_needed else "Reused"
                print(f"{number}/{len(periods)} {action} {period}", flush=True)
    except Exception as error:
        manifest.update(status="incomplete", failed_period=period, error=str(error))
        save_json(manifest_file, manifest)
        raise RuntimeError(f"Run {run_id} stopped at {period}. {error}") from error
    manifest["status"] = "complete"
    save_json(manifest_file, manifest)
    save_json(RAW_DIR / "latest_run.json", {"run_id": run_id})
    return run_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2021-01")
    parser.add_argument("--end")
    parser.add_argument("--refresh-all", action="store_true")
    args = parser.parse_args()
    print("Completed run:", collect_cl_gas(args.start, args.end, args.refresh_all, verbose=True))
