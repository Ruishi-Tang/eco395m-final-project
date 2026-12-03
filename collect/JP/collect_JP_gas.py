import argparse
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen


PROJECT_ROOT = Path(__file__).resolve().parents[2]

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "JP" / "gas"

SOURCE_ID = "un_comtrade"
SOURCE_URL = "https://comtrade.un.org/en/api-docs"

API_URL = "https://comtradeapi.un.org/public/v1/preview/C/M/HS"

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
    """Generate inclusive YYYYMM month identifiers."""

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
    """Save JSON data or metadata to a file."""

    path.write_text(
        json.dumps(content, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def fetch_month(period, refresh=False, delay=10):
    """Download one month or reuse its latest saved snapshot."""

    month_dir = RAW_DIR / "snapshots" / period
    month_dir.mkdir(parents=True, exist_ok=True)

    snapshots = sorted(month_dir.glob("*.json"))
    if snapshots and not refresh:
        return snapshots[-1]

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

    request_url = API_URL + "?" + urlencode(parameters)

    with urlopen(request_url, timeout=30) as response:
        response_text = response.read().decode("utf-8")

    timestamp = datetime.now(timezone.utc)
    snapshot_path = month_dir / f"{timestamp:%Y%m%dT%H%M%S%fZ}.json"

    save_json(
        snapshot_path,
        {
            "period": period,
            "fetched_at": timestamp.isoformat(),
            "parameters": parameters,
            "response_text": response_text,
        },
    )

    time.sleep(delay)
    return snapshot_path


def collect_jp_gas(
    start_month="2021-01",
    end_month=None,
    refresh_all=False,
    refresh_months=12,
    delay=10,
):
    """Collect monthly Japan propane and butanes import data."""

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

    refresh_from = (
        last_complete_month.year * 12
        + last_complete_month.month
        - refresh_months
    )

    for period in periods:
        month_number = int(period[:4]) * 12 + int(period[4:]) - 1
        snapshot_path = fetch_month(
            period,
            refresh=refresh_all or month_number >= refresh_from,
            delay=delay,
        )

        manifest["snapshots"].append(
            {
                "period": period,
                "path": str(snapshot_path.relative_to(RAW_DIR)),
            }
        )
        save_json(manifest_path, manifest)
        print(f"Raw snapshot ready: {period}", flush=True)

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
    parser.add_argument("--refresh-all", action="store_true")
    args = parser.parse_args()

    run_id = collect_jp_gas(
        start_month=args.start,
        end_month=args.end,
        refresh_all=args.refresh_all,
    )
    print(f"Collection completed. Run ID: {run_id}") 