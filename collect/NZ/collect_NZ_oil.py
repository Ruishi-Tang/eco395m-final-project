import argparse
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.request import urlopen


PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "NZ" / "oil"

# MBIE remains the original data provider.
SOURCE_ID = "mbie_weekly_fuel"

SOURCE_URL = (
    "https://www.mbie.govt.nz/building-and-energy/"
    "energy-and-natural-resources/energy-statistics-and-modelling/"
    "energy-statistics/weekly-fuel-price-monitoring"
)

# Figure.NZ hosts a copy of the original MBIE CSV.
DOWNLOAD_URL = (
    "https://figure.nz/table/iojOhrNyYOwt9Syp/"
    "download-source-dataset"
)


def save_json(path, content):
    """Save collection metadata as JSON."""
    path.write_text(
        json.dumps(content, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def collect_nz_oil(start_month="2021-01", end_month=None):
    """Download an MBIE CSV snapshot via Figure.NZ."""
    if end_month is None:
        last_complete_month = (
            date.today().replace(day=1) - timedelta(days=1)
        )
        end_month = last_complete_month.strftime("%Y-%m")

    run_id = datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%S%fZ"
    )

    run_dir = RAW_DIR / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    manifest = {
        "run_id": run_id,
        "status": "collecting",
        "start_month": start_month,
        "end_month": end_month,
        "source_url": SOURCE_URL,
        "download_url": DOWNLOAD_URL,
        "download_provider": "Figure.NZ",
        "raw_file": "weekly-table.csv",
        "fetched_at": None,
    }

    save_json(run_dir / "manifest.json", manifest)
    save_json(
        RAW_DIR / "latest_run.json",
        {"run_id": run_id},
    )

    # Download the original CSV without processing or checking its contents.
    # HTTP and network errors propagate; the run remains incomplete.
    with urlopen(DOWNLOAD_URL, timeout=60) as response:
        csv_content = response.read()

    raw_path = run_dir / manifest["raw_file"]
    raw_path.write_bytes(csv_content)

    manifest["fetched_at"] = datetime.now(
        timezone.utc
    ).isoformat()
    manifest["status"] = "complete"

    save_json(run_dir / "manifest.json", manifest)

    print(f"Collection completed: {run_id}")
    print("Original data provider: MBIE")
    print("Downloaded via: Figure.NZ")
    print(f"Requested months: {start_month} to {end_month}")
    print(f"Raw file: {raw_path}")

    return run_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Download New Zealand gasoline data via Figure.NZ."
    )

    parser.add_argument(
        "--start",
        default="2021-01",
        help="Starting month, for example 2021-01.",
    )
    parser.add_argument(
        "--end",
        default=None,
        help="Ending month; defaults to the previous calendar month.",
    )

    args = parser.parse_args()

    collect_nz_oil(
        start_month=args.start,
        end_month=args.end,
    )