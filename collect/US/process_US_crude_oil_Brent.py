"""Process the supplementary Brent series from an archived EIA table."""

import argparse
from datetime import datetime

from ._common import (
    OUTPUT_ROOT,
    month_range,
    observation,
    result_records,
    run_manifest,
    series_record,
)
from ._eia import read_history
from .collect_US_crude_oil_Brent import BRENT_CODE, BRENT_TITLE, RAW_DIR

SOURCE_ID = "eia_crude_oil_spot"
SERIES_ID = "US_crude_oil_Brent"


def read_brent_history(manifest):
    """Read Brent values, release date, and fetch time from a saved run."""
    snapshots = [item for item in manifest["snapshots"] if item["code"] == BRENT_CODE]
    if len(snapshots) != 1:
        raise ValueError("Expected exactly one Brent snapshot in the EIA manifest.")
    # Older manifests also contain WTI. The existing main-branch module now owns WTI.
    snapshot = snapshots[0]
    html = (
        (RAW_DIR / snapshot["path"]).read_bytes().decode("utf-8-sig", errors="replace")
    )
    values, release_date = read_history(html, BRENT_TITLE)
    return values, release_date, datetime.fromisoformat(snapshot["fetched_at"])


def process_us_crude_oil_brent(export_csv=False, run_id=None):
    """Return the supplementary Brent series from the selected EIA snapshot."""
    manifest = run_manifest(RAW_DIR, run_id)
    months = set(month_range(manifest["start_month"], manifest["end_month"]))
    sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": "U.S. Energy Information Administration",
            "source_url": "https://www.eia.gov/dnav/pet/pet_pri_spt_s1_m.htm",
            "access_method": "html_download",
        }
    ]
    series = [
        series_record(
            SERIES_ID,
            BRENT_TITLE,
            SOURCE_ID,
            BRENT_CODE,
            "OIL",
            "crude_oil",
            "barrel",
            "spot",
            market_name="Europe Brent",
            market_scope="international_benchmark",
        )
    ]
    values, _, fetched_at = read_brent_history(manifest)
    observations = [
        observation(SERIES_ID, month, value, fetched_at)
        for month, value in values.items()
        if month in months
    ]
    return result_records(
        sources, series, observations, OUTPUT_ROOT / "oil", export_csv
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-csv", action="store_true")
    parser.add_argument("--run-id")
    args = parser.parse_args()
    for table, rows in process_us_crude_oil_brent(args.export_csv, args.run_id).items():
        print(f"{table}: {len(rows)} records")
