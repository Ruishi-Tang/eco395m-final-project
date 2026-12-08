"""Snapshot EIA's published monthly Brent FOB spot price table."""

import argparse

from ._common import RAW_ROOT
from ._eia import HISTORY_URL, collect_html_run

RAW_DIR = RAW_ROOT / "oil"
BRENT_CODE = "RBRTE"
BRENT_TITLE = "Europe Brent Spot Price FOB"


def collect_us_crude_oil_brent(start_month="2021-01", end_month=None):
    """Collect the supplementary Brent series, retaining the source table."""
    sources = {BRENT_CODE: HISTORY_URL + BRENT_CODE}
    return collect_html_run(RAW_DIR, sources, start_month, end_month)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2021-01")
    parser.add_argument("--end")
    args = parser.parse_args()
    run_id = collect_us_crude_oil_brent(args.start, args.end)
    print(f"Run ID: {run_id}")
