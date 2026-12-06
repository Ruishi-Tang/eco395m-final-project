import argparse
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.request import urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[2]

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "FR" / "gasoline"
SOURCE_ID = "dgec"
SOURCE_URL = (
    "https://www.ecologie.gouv.fr/politiques-publiques/prix-produits-petroliers"
)
DOWNLOAD_URL = (
    "https://www.ecologie.gouv.fr/sites/default/files/documents/"
    "Prix%20HTT%20et%20TTC%20depuis%20janvier%202020_0.xlsx"
)


def save_json(path, value):
    """Write value to a UTF-8 JSON file, serializing dates and decimals as text."""
    path.write_text(
        json.dumps(value, default=str, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def start_run(start, end):
    """Create a snapshot for YYYY-MM bounds and return its path and manifest."""
    now = datetime.now(timezone.utc)
    end = end or (now.date().replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    first = date.fromisoformat(start + "-01")
    last = date.fromisoformat(end + "-01")
    if first > last:
        raise ValueError("Start month must not follow end month.")
    if last >= now.date().replace(day=1):
        raise ValueError("Only completed calendar months may be requested.")
    run_id = now.strftime("%Y%m%dT%H%M%S%fZ")
    run_dir = RAW_DIR / "runs" / run_id
    run_dir.mkdir(parents=True)
    manifest = {
        "run_id": run_id,
        "status": "collecting",
        "start_month": start,
        "end_month": end,
        "prepared_at": now.isoformat(),
        "files": {},
    }
    save_json(run_dir / "manifest.json", manifest)
    return run_dir, manifest


def collect_fr_gasoline(start_month="2021-01", end_month=None):
    """Save a DGEC workbook for the requested months and return its run ID."""
    run_dir, manifest = start_run(start_month, end_month)
    try:
        with urlopen(DOWNLOAD_URL, timeout=60) as response:
            content = response.read()
            source_url = response.geturl()
            modified = response.headers.get("Last-Modified")
        if not content.startswith(b"PK"):
            raise ValueError("DGEC response is not an XLSX archive")

        (run_dir / "gasoline.xlsx").write_bytes(content)
        manifest["files"]["gasoline.xlsx"] = {
            "url": source_url,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "source_updated_at": (
                parsedate_to_datetime(modified).isoformat() if modified else None
            ),
            "sha256": hashlib.sha256(content).hexdigest(),
        }
        manifest["status"] = "complete"
        save_json(run_dir / "manifest.json", manifest)
        save_json(RAW_DIR / "latest_run.json", {"run_id": manifest["run_id"]})
    except Exception:
        manifest["status"] = "failed"
        save_json(run_dir / "manifest.json", manifest)
        raise
    return manifest["run_id"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2021-01")
    parser.add_argument("--end", default=None)
    args = parser.parse_args()

    run_id = collect_fr_gasoline(start_month=args.start, end_month=args.end)
    print(f"Collection completed. Run ID: {run_id}")
