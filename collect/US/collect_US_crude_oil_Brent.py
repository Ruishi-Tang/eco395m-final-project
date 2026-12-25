"""Snapshot EIA's monthly Brent FOB spot prices via API."""


from ._common import RAW_ROOT
from ._eia import API_URL, collect_prices

RAW_DIR = RAW_ROOT / "oil"
BRENT_CODE = "RBRTE"
BRENT_TITLE = "Europe Brent Spot Price FOB"


BRENT_URL = API_URL + "petroleum/pri/spt/data/"


def collect_us_crude_oil_brent(start_month="2021-01", end_month=None):
    """Archive monthly Brent prices from EIA Open Data."""
    return collect_prices(RAW_DIR, start_month, end_month, BRENT_URL, [BRENT_CODE])
