import argparse
import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen


PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "JP" / "gasoline"

SOURCE_ID = "jp_gasoline_kakaku"
SOURCE_URL = "https://gasoline-kakaku.com/data/"

OFFICIAL_SOURCE_URL = (
    "https://www.enecho.meti.go.jp/"
    "statistics/petroleum_and_lpgas/pl007/results.html"
)

DOWNLOAD_URL = (
    "https://raw.githubusercontent.com/"
    "velonica999/japan-gasoline-prices/main/data/national_weekly.csv"
)

PRODUCTS = {
    "regular": {
        "series_id": "JP_regular",
        "column_name": "レギュラー",
    },
    "premium": {
        "series_id": "JP_premium",
        "column_name": "ハイオク",
    },
}


def save_json(path, content):
    """Save data or metadata as JSON."""

    path.write_text(
        json.dumps(content, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def fetch_snapshot(refresh=False):
    """Download the weekly CSV or reuse the latest saved snapshot."""

    snapshot_dir = RAW_DIR / "snapshots"
    saved = sorted(snapshot_dir.glob("*/metadata.json"))

    if saved and not refresh:
        return saved[-1].parent / "national_weekly.csv"

    with urlopen(DOWNLOAD_URL, timeout=30) as response:
        content = response.read()

    reader = csv.DictReader(
        io.StringIO(content.decode("utf-8-sig"))
    )
    required = {"調査日"} | {
        settings["column_name"] for settings in PRODUCTS.values()
    }

    if not required.issubset(reader.fieldnames or []):
        raise ValueError("Required date or gasoline columns are missing.")

    rows = list(reader)
    if not rows:
        raise ValueError("The downloaded CSV contains no observations.")

    latest_date = max(
        datetime.strptime(row["調査日"], "%Y-%m-%d").date()
        for row in rows
    )

    timestamp = datetime.now(timezone.utc)
    folder = snapshot_dir / timestamp.strftime("%Y%m%dT%H%M%S%fZ")
    folder.mkdir(parents=True, exist_ok=True)

    snapshot_path = folder / "national_weekly.csv"
    snapshot_path.write_bytes(content)

    save_json(
        folder / "metadata.json",
        {
            "source_id": SOURCE_ID,
            "source_url": SOURCE_URL,
            "official_source_url": OFFICIAL_SOURCE_URL,
            "download_url": DOWNLOAD_URL,
            "fetched_at": timestamp.isoformat(),
            "latest_survey_date": latest_date.isoformat(),
            "row_count": len(rows),
        },
    )

    return snapshot_path


def collect_jp_gasoline(refresh=False):
    """Collect a snapshot and record it in a completed run manifest."""

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    snapshot_path = fetch_snapshot(refresh=refresh)

    metadata = json.loads(
        snapshot_path.with_name("metadata.json").read_text(
            encoding="utf-8"
        )
    )

    run_dir = RAW_DIR / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    save_json(
        run_dir / "manifest.json",
        {
            "run_id": run_id,
            "status": "complete",
            "snapshot_path": str(snapshot_path.relative_to(RAW_DIR)),
            **metadata,
        },
    )
    save_json(RAW_DIR / "latest_run.json", {"run_id": run_id})

    print(f"Latest survey date: {metadata['latest_survey_date']}")
    print(f"Raw rows: {metadata['row_count']}")
    return run_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Collect Japan regular and premium gasoline prices."
    )
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()

    run_id = collect_jp_gasoline(refresh=args.refresh)
    print(f"Collection completed. Run ID: {run_id}")
