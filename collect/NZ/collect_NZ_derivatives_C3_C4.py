import argparse
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from collect.comtrade import get_comtrade_key


PROJECT_ROOT = Path(__file__).resolve().parents[2]

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "NZ" / "gas"

SOURCE_ID = "un_comtrade"
SOURCE_URL = "https://comtrade.un.org/en/api-docs"

API_URL = "https://comtradeapi.un.org/data/v1/get/C/M/HS"

PRODUCTS = {
    "271112": {
        "series_id": "NZ_propane",
        "product": "propane",
        "carbon_group": "C3",
    },
    "271113": {
        "series_id": "NZ_butanes",
        "product": "butanes",
        "carbon_group": "C4",
    },
}


def month_sequence(start_month, end_month):
    """Generate inclusive YYYYMM month identifiers."""

    start = datetime.strptime(start_month, "%Y-%m").date()
    end = datetime.strptime(end_month, "%Y-%m").date()

    first = start.year * 12 + start.month - 1
    last = end.year * 12 + end.month - 1

    for number in range(first, last + 1):
        year, month_index = divmod(number, 12)
        yield f"{year}{month_index + 1:02d}"


def save_json(path, content):
    """Save JSON metadata."""

    path.write_text(
        json.dumps(content, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def fetch_month(period, refresh=False, delay=10):
    """Download one month or reuse its latest saved snapshot."""

    month_dir = RAW_DIR / "snapshots" / period
    month_dir.mkdir(parents=True, exist_ok=True)

    snapshots = sorted(month_dir.glob("*.json"))

    # Cache selection, not data-quality checking.
    if snapshots and not refresh:
        return snapshots[-1]

    parameters = {
        "period": period,
        "reporterCode": "554",
        "cmdCode": "271112,271113",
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

    timestamp = datetime.now(timezone.utc)

    snapshot = {
        "period": period,
        "fetched_at": timestamp.isoformat(),
        "parameters": parameters,
        "response_text": response_text,
    }

    snapshot_path = month_dir / (
        f"{timestamp:%Y%m%dT%H%M%S%fZ}.json"
    )

    save_json(snapshot_path, snapshot)

    time.sleep(delay)

    return snapshot_path


def collect_nz_derivatives_c3_c4(
    start_month="2021-01",
    end_month=None,
    refresh_all=False,
    refresh_months=12,
    delay=10,
):
    """Collect raw NZ propane and butanes import data."""

    RAW_DIR.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc)
    run_id = timestamp.strftime("%Y%m%dT%H%M%S%fZ")

    run_dir = RAW_DIR / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    today = timestamp.date()
    last_complete_month = (
        today.replace(day=1) - timedelta(days=1)
    )

    end_month = (
        end_month
        or last_complete_month.strftime("%Y-%m")
    )

    refresh_from = (
        today.year * 12
        + today.month
        - 1
        - refresh_months
        + 1
    )

    manifest_path = run_dir / "manifest.json"

    manifest = {
        "run_id": run_id,
        "status": "collecting",
        "start_month": start_month,
        "end_month": end_month,
        "snapshots": [],
    }

    save_json(manifest_path, manifest)
    save_json(
        RAW_DIR / "latest_run.json",
        {"run_id": run_id},
    )

    for period in month_sequence(start_month, end_month):
        year = int(period[:4])
        month = int(period[4:])

        month_number = year * 12 + month - 1

        refresh = (
            refresh_all
            or month_number >= refresh_from
        )

        snapshot_path = fetch_month(
            period,
            refresh=refresh,
            delay=delay,
        )

        manifest["snapshots"].append(
            {
                "period": period,
                "path": str(
                    snapshot_path.relative_to(RAW_DIR)
                ),
            }
        )

        save_json(manifest_path, manifest)
        print(f"Saved raw data: {period}")

    manifest["status"] = "complete"
    save_json(manifest_path, manifest)

    return run_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument("--start", default="2021-01")
    parser.add_argument("--end", default=None)
    parser.add_argument(
        "--refresh-all",
        action="store_true",
    )

    args = parser.parse_args()

    run_id = collect_nz_derivatives_c3_c4(
        start_month=args.start,
        end_month=args.end,
        refresh_all=args.refresh_all,
    )

    print(f"Collection completed. Run ID: {run_id}")
