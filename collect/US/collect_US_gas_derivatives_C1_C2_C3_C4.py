"""Snapshot U.S. monthly imports from public UN Comtrade endpoints."""

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Event, Lock
from urllib.error import HTTPError
from urllib.parse import urlencode

from ._common import (
    RAW_ROOT,
    collection_months,
    fetch_bytes,
    finish_run,
    now_utc,
    save_json,
    start_run,
)

RAW_DIR = RAW_ROOT / "gas"

# Use exactly the NZ metadata for the shared source ID.
SOURCE_ID = "un_comtrade"
SOURCE_URL = "https://comtrade.un.org/en/api-docs"
FINAL_URL = "https://comtradeapi.un.org/public/v1/preview/C/M/HS"
TARIFF_URL = "https://comtradeapi.un.org/public/v1/previewTariffline/C/M/HS"
AUTH_FINAL_URL = "https://comtradeapi.un.org/data/v1/get/C/M/HS"
AUTH_TARIFF_URL = "https://comtradeapi.un.org/data/v1/getTariffline/C/M/HS"
ETHANE_CODE = "2711190010"
KINDS = ("world", "ethane_tariffline")

PRODUCTS = {
    "271111": ("US_lng", "U.S. LNG imports", "lng", "C1"),
    "271121": (
        "US_natural_gas_gaseous",
        "U.S. gaseous natural gas imports",
        "natural_gas_gaseous",
        "C1",
    ),
    ETHANE_CODE: (
        "US_ethane",
        "U.S. ethane imports (HTSUS 2711190010)",
        "ethane",
        "C2",
    ),
    "271112": ("US_propane", "U.S. propane imports", "propane", "C3"),
    "271113": ("US_butanes", "U.S. butanes imports", "butanes", "C4"),
}


_request_lock = Lock()
_next_request_at = 0.0


def pace_requests():
    """Space public API requests while allowing slow responses to overlap."""
    global _next_request_at
    with _request_lock:
        remaining = _next_request_at - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)
        _next_request_at = time.monotonic() + 1.25


def cached_snapshot(period, kind):
    """Return the latest saved response for the month and request type."""
    folder = RAW_DIR / "snapshots" / kind / period
    return max(folder.glob("*.json"), default=None)


def fetch_month(period, kind, refresh, access_stopped, key):
    """Reuse or download one monthly trade response and return its path."""
    cached = cached_snapshot(period, kind)
    if cached is not None and not refresh:
        return cached
    parameters = {"period": period, "reporterCode": "842", "flowCode": "M"}
    if kind == "world":
        parameters.update(
            cmdCode=",".join(code for code in PRODUCTS if code != ETHANE_CODE),
            partnerCode="0",
            partner2Code="0",
            customsCode="C00",
            motCode="0",
            maxRecords="20",
        )
        endpoint = AUTH_FINAL_URL if key else FINAL_URL
    else:
        # Tariff-line data supplies partner detail for the U.S. ethane code.
        parameters.update(cmdCode=ETHANE_CODE, maxRecords="500")
        endpoint = AUTH_TARIFF_URL if key else TARIFF_URL

    url = f"{endpoint}?{urlencode(parameters)}"

    def before_attempt():
        """Pace the next request and stop if the API has denied access."""
        if access_stopped.is_set():
            raise RuntimeError(
                "Comtrade access stopped after an authorization or quota response."
            )
        pace_requests()
        if access_stopped.is_set():
            raise RuntimeError(
                "Comtrade access stopped after an authorization or quota response."
            )

    headers = {"Ocp-Apim-Subscription-Key": key} if key else None
    try:
        response_text = fetch_bytes(
            url, before_attempt=before_attempt, headers=headers
        ).decode("utf-8-sig")
    except HTTPError as error:
        if error.code in {401, 403}:
            access_stopped.set()
        raise
    payload = json.loads(response_text)
    if not isinstance(payload.get("data"), list) or payload.get("error"):
        raise ValueError(
            f"Invalid Comtrade response for {kind}, {period}: {payload.get('error')!r}"
        )
    if len(payload["data"]) != payload.get("count"):
        raise ValueError(f"Comtrade response count mismatch for {kind}, {period}.")

    fetched_at = now_utc()
    path = RAW_DIR / "snapshots" / kind / period / f"{fetched_at:%Y%m%dT%H%M%S%fZ}.json"
    save_json(
        path,
        {
            "period": period,
            "kind": kind,
            "fetched_at": fetched_at.isoformat(),
            "request_url": url,
            "parameters": parameters,
            "response_text": response_text,
        },
    )
    return path


def collect_us_gas_derivatives_c1_c2_c3_c4(
    start_month="2021-01",
    end_month=None,
    refresh_all=False,
    jobs=3,
    *,
    cached_only=False,
):
    """Collect monthly World totals and separately query ethane tariff-line data."""
    if not 1 <= jobs <= 6:
        raise ValueError("Choose between 1 and 6 concurrent requests.")
    months = collection_months(start_month, end_month)
    manifest = start_run(RAW_DIR, months)
    log = RAW_DIR / "runs" / manifest["run_id"] / "manifest.json"
    periods = [month.strftime("%Y%m") for month in months]

    def add_snapshot(period, kind, path):
        """Record the saved relative response path in the current manifest."""
        manifest["snapshots"].append(
            {
                "period": period,
                "kind": kind,
                "path": path.relative_to(RAW_DIR).as_posix(),
            }
        )

    if cached_only:
        manifest["missing_requests"] = []
        for period in periods:
            for kind in KINDS:
                path = cached_snapshot(period, kind)
                if path is None:
                    manifest["missing_requests"].append(
                        {"period": period, "kind": kind}
                    )
                else:
                    add_snapshot(period, kind, path)
        if manifest["missing_requests"]:
            manifest["status"] = "partial"
            manifest["assembled_at"] = now_utc().isoformat()
            save_json(log, manifest)
            return manifest["run_id"]
        return finish_run(RAW_DIR, manifest)

    recent = set(periods[-3:])
    access_stopped = Event()
    key = os.environ.get("COMTRADE_API_KEY")
    errors = []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        requests = {
            pool.submit(
                fetch_month,
                period,
                kind,
                refresh_all or period in recent,
                access_stopped,
                key,
            ): (period, kind)
            for period in periods
            for kind in KINDS
        }
        for request in as_completed(requests):
            period, kind = requests[request]
            try:
                path = request.result()
            except (OSError, ValueError, RuntimeError) as error:
                errors.append(f"{period} {kind}: {error}")
                print(f"Failed {period} {kind}: {error}", flush=True)
            else:
                add_snapshot(period, kind, path)
                print(f"Saved {period} {kind}", flush=True)

    manifest["snapshots"].sort(key=lambda row: (row["period"], row["kind"]))
    if errors:
        manifest["status"] = "incomplete"
        manifest["errors"] = errors
        save_json(log, manifest)
        raise RuntimeError(
            f"{len(errors)} request(s) failed. "
            "Successful responses are saved for the next run."
        )
    return finish_run(RAW_DIR, manifest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2021-01")
    parser.add_argument("--end")
    parser.add_argument("--refresh-all", action="store_true")
    parser.add_argument(
        "--cached-only",
        action="store_true",
        help="Assemble cached responses without the network.",
    )
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    if args.cached_only and args.refresh_all:
        parser.error("--cached-only and --refresh-all are mutually exclusive.")
    run_id = collect_us_gas_derivatives_c1_c2_c3_c4(
        args.start, args.end, args.refresh_all, args.jobs, cached_only=args.cached_only
    )
    print(f"Run ID: {run_id}")
