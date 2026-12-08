"""Download Japan propane and butanes import data from UN Comtrade."""

import argparse
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from collect.comtrade import get_comtrade_key

PROJECT_ROOT = Path(__file__).resolve().parents[2]

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "JP" / "gas"

SOURCE_ID = "un_comtrade"
SOURCE_URL = "https://comtrade.un.org/en/api-docs"

API_URL = "https://comtradeapi.un.org/data/v1/get/C/M/HS"

PRODUCTS = {
    "271112": {
        "series_id": "JP_propane",
        "product": "propane",
        "carbon_group": "C3",
    },
    "271113": {
        "series_id": "JP_butanes",
        "product": "butanes",
        "carbon_group": "C4",
    },
}


def month_sequence(start_month, end_month):
    """Yield YYYYMM strings for an inclusive pair of YYYY-MM month strings.

    Reject a start_month later than end_month. Advance by calendar month
    so the sequence also handles year boundaries.
    """

    start = datetime.strptime(start_month, "%Y-%m").date()
    end = datetime.strptime(end_month, "%Y-%m").date()

    if start > end:
        raise ValueError("start_month must not be later than end_month.")

    first = start.year * 12 + start.month - 1
    last = end.year * 12 + end.month - 1

    for number in range(first, last + 1):
        year, month_index = divmod(number, 12)
        yield f"{year}{month_index + 1:02d}"


def save_json(path, content):
    """Write JSON-serializable content to the supplied Path; return None.

    Use UTF-8 and preserve non-ASCII characters in raw data and metadata.
    """

    path.write_text(
        json.dumps(content, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def fetch_month(period, delay=10):
    """Fetch a YYYYMM period from Comtrade; return the new raw JSON Path.

    Request Japan's total propane and butanes imports and validate the
    response data list. Save the original response with request metadata,
    then pause for delay seconds. Never reuse a local snapshot; download
    and validation errors propagate to the caller.
    """

    if delay < 0:
        raise ValueError("delay must be nonnegative.")

    month_dir = RAW_DIR / "snapshots" / period
    month_dir.mkdir(parents=True, exist_ok=True)

    parameters = {
        "period": period,
        "reporterCode": "392",
        "cmdCode": ",".join(PRODUCTS),
        "flowCode": "M",
        "partnerCode": "0",
        "partner2Code": "0",
        "customsCode": "C00",
        "motCode": "0",
        "maxRecords": "20",
    }

    key = get_comtrade_key()
    headers = {"Ocp-Apim-Subscription-Key": key}
    request_url = API_URL + "?" + urlencode(parameters)
    request = Request(request_url, headers=headers)

    with urlopen(request, timeout=30) as response:
        response_text = response.read().decode("utf-8")

    payload = json.loads(response_text)
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError(f"Invalid Comtrade response for {period}: missing data list.")
    if payload.get("error"):
        raise ValueError(f"Comtrade returned an error for {period}.")

    timestamp = datetime.now(timezone.utc)
    snapshot_path = month_dir / f"{timestamp:%Y%m%dT%H%M%S%fZ}.json"

    save_json(
        snapshot_path,
        {
            "period": period,
            "fetched_at": timestamp.isoformat(),
            "parameters": parameters,
            "request_url": request_url,
            "response_text": response_text,
        },
    )

    time.sleep(delay)
    return snapshot_path


def collect_jp_derivatives_c3_c4(
    start_month="2021-01",
    end_month=None,
    delay=10,
):
    """Collect a YYYY-MM month range and return the completed run ID string.

    end_month defaults to the previous complete UTC month; delay is the
    pause in seconds after each successful monthly request. Fetch every
    month anew and record its snapshot path in the run manifest. Mark
    download or validation failures as failed and re-raise the error.
    Update latest_run.json only after all selected months succeed.
    """

    if delay < 0:
        raise ValueError("delay must be nonnegative.")

    timestamp = datetime.now(timezone.utc)
    run_id = timestamp.strftime("%Y%m%dT%H%M%S%fZ")

    last_complete_month = timestamp.date().replace(day=1) - timedelta(days=1)
    end_month = end_month or last_complete_month.strftime("%Y-%m")
    periods = list(month_sequence(start_month, end_month))

    run_dir = RAW_DIR / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"

    manifest = {
        "run_id": run_id,
        "status": "collecting",
        "start_month": start_month,
        "end_month": end_month,
        "snapshots": [],
    }
    save_json(manifest_path, manifest)

    try:
        for period in periods:
            snapshot_path = fetch_month(period, delay=delay)
            manifest["snapshots"].append(
                {
                    "period": period,
                    "path": str(snapshot_path.relative_to(RAW_DIR)),
                }
            )
            save_json(manifest_path, manifest)
            print(f"Downloaded raw snapshot: {period}", flush=True)
    except Exception as error:
        manifest["status"] = "failed"
        manifest["error"] = str(error)
        save_json(manifest_path, manifest)
        raise

    manifest["status"] = "complete"
    save_json(manifest_path, manifest)
    save_json(RAW_DIR / "latest_run.json", {"run_id": run_id})

    return run_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Collect Japan propane and butanes import data."
    )
    parser.add_argument("--start", default="2021-01")
    parser.add_argument("--end", default=None)
    parser.add_argument("--delay", type=float, default=10)
    args = parser.parse_args()

    run_id = collect_jp_derivatives_c3_c4(
        start_month=args.start,
        end_month=args.end,
        delay=args.delay,
    )
    print(f"Collection completed. Run ID: {run_id}")
