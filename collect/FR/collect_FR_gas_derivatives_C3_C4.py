import argparse
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[2]

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "FR" / "gas"
SOURCE_ID = "eurostat_comext"
SOURCE_URL = "https://ec.europa.eu/eurostat/databrowser/view/DS-045409/default/table"
API_URL = (
    "https://ec.europa.eu/eurostat/api/comext/dissemination/"
    "statistics/1.0/data/DS-045409"
)
PRODUCTS = {"271112": ("propane", "C3"), "271113": ("butanes", "C4")}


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


def collect_fr_gas_derivatives_c3_c4(start_month="2021-01", end_month=None):
    """Save Eurostat snapshots for the requested months and return their run ID."""
    run, manifest = start_run(start_month, end_month)
    try:
        for code in PRODUCTS:
            params = [
                ("format", "JSON"),
                ("lang", "EN"),
                ("freq", "M"),
                ("reporter", "FR"),
                ("partner", "WORLD"),
                ("product", code),
                ("flow", "1"),
                ("indicators", "VALUE_IN_EUROS"),
                ("indicators", "QUANTITY_IN_100KG"),
                ("sinceTimePeriod", start_month),
            ]
            url = API_URL + "?" + urlencode(params)
            with urlopen(url, timeout=60) as response:
                content = response.read()
                source_url = response.geturl()
            fetched_at = datetime.now(timezone.utc).isoformat()
            data = json.loads(content)
            if (
                data.get("error")
                or data.get("class") != "dataset"
                or "value" not in data
            ):
                raise ValueError(f"Eurostat did not return a dataset for {code}")
            name = f"eurostat_{code}.json"
            (run / name).write_bytes(content)
            manifest["files"][name] = {
                "url": source_url,
                "fetched_at": fetched_at,
                "source_updated_at": data.get("updated"),
                "sha256": hashlib.sha256(content).hexdigest(),
            }
        manifest["status"] = "complete"
        save_json(run / "manifest.json", manifest)
        save_json(RAW_DIR / "latest_run.json", {"run_id": manifest["run_id"]})
    except Exception:
        manifest["status"] = "failed"
        save_json(run / "manifest.json", manifest)
        raise
    return manifest["run_id"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2021-01")
    parser.add_argument("--end", help="Last month; defaults to the previous month.")
    args = parser.parse_args()
    print(collect_fr_gas_derivatives_c3_c4(args.start, args.end))
