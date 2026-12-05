"""Download the published Japan weekly gasoline CSV and record its source."""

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
    "https://www.enecho.meti.go.jp/" "statistics/petroleum_and_lpgas/pl007/results.html"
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
    """Write JSON-serializable content to the supplied Path; return None.

    Use UTF-8 and preserve non-ASCII characters in raw data and metadata.
    """

    path.write_text(
        json.dumps(content, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def fetch_snapshot():
    """Download the configured weekly CSV and return its new local Path.

    No inputs are required. Validate date and grade columns, nonempty
    rows, and survey dates before saving the CSV and source metadata.
    Always download from the third-party GitHub URL; never reuse a local
    snapshot or fall back to one if downloading or validation fails.
    """

    snapshot_dir = RAW_DIR / "snapshots"

    with urlopen(DOWNLOAD_URL, timeout=30) as response:
        content = response.read()

    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    required = {"調査日"} | {settings["column_name"] for settings in PRODUCTS.values()}

    if not required.issubset(reader.fieldnames or []):
        raise ValueError("Required date or gasoline columns are missing.")

    rows = list(reader)
    if not rows:
        raise ValueError("The downloaded CSV contains no observations.")

    latest_date = max(
        datetime.strptime(row["調査日"], "%Y-%m-%d").date() for row in rows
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


def collect_jp_gasoline():
    """Collect a fresh weekly CSV and return the completed run ID string.

    No inputs are required. Save the new snapshot path and source metadata
    in the run manifest. Mark download or validation failures as failed
    and re-raise the error. Update latest_run.json only after success.
    """

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run_dir = RAW_DIR / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    manifest = {"run_id": run_id, "status": "collecting"}
    save_json(manifest_path, manifest)

    try:
        snapshot_path = fetch_snapshot()
        metadata = json.loads(
            snapshot_path.with_name("metadata.json").read_text(encoding="utf-8")
        )
    except Exception as error:
        manifest["status"] = "failed"
        manifest["error"] = str(error)
        save_json(manifest_path, manifest)
        raise

    manifest.update(
        {
            "status": "complete",
            "snapshot_path": str(snapshot_path.relative_to(RAW_DIR)),
            **metadata,
        }
    )
    save_json(manifest_path, manifest)
    save_json(RAW_DIR / "latest_run.json", {"run_id": run_id})

    print(f"Latest survey date: {metadata['latest_survey_date']}")
    print(f"Raw rows: {metadata['row_count']}")
    return run_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Collect Japan regular and premium gasoline prices."
    )
    parser.parse_args()

    run_id = collect_jp_gasoline()
    print(f"Collection completed. Run ID: {run_id}")
