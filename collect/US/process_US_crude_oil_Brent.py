"""Process the supplementary Brent series from an archived EIA table."""

from datetime import datetime

from ._common import month_range, observation, result_records, run_manifest, series_record
from ._eia import read_history, read_prices
from .collect_US_crude_oil_Brent import BRENT_CODE, BRENT_TITLE, BRENT_URL, RAW_DIR

SOURCE_ID = "eia_crude_oil_spot"
SERIES_ID = "US_crude_oil_Brent"


def read_brent_history(manifest):
    """Read Brent values, release date, and fetch time from a saved run."""
    item = manifest["snapshots"][0]
    if item["code"] == "prices":
        prices = read_prices(RAW_DIR / item["path"], [BRENT_CODE], "$/BBL")
        return prices[BRENT_CODE], None, datetime.fromisoformat(item["fetched_at"])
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


def process_us_crude_oil_brent(run_id=None):
    """Return the supplementary Brent series from the selected EIA snapshot."""
    manifest = run_manifest(RAW_DIR, run_id)
    months = set(month_range(manifest["start_month"], manifest["end_month"]))
    is_api = manifest["snapshots"][0]["code"] == "prices"
    sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": "U.S. Energy Information Administration",
            "source_url": BRENT_URL if is_api else "https://www.eia.gov/dnav/pet/pet_pri_spt_s1_m.htm",
            "access_method": "api" if is_api else "html_download",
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
    return result_records(sources, series, observations)
