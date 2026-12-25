"""Archive EIA national gasoline retail price and semiannual fuel taxes."""


from ._common import RAW_ROOT
from ._eia import API_URL, collect_prices

RAW_DIR = RAW_ROOT / "gasoline"
PRICE_TABLE_URL = API_URL + "petroleum/pri/gnd/data/"
TAX_HISTORY_URL = "https://www.eia.gov/petroleum/marketing/monthly/xls/fueltaxes.xlsx"
TAX_CODE = "pump_components"
GRADES = {
    "EMM_EPMR_PTE_NUS_DPG": ("Regular", "85 <= AKI < 88"),
    "EMM_EPMM_PTE_NUS_DPG": ("Midgrade", "88 <= AKI <= 90"),
    "EMM_EPMP_PTE_NUS_DPG": ("Premium", "AKI > 90"),
}


def collect_us_gasoline(start_month="2021-01", end_month=None, allow_partial=False):
    """Archive all three grades in one request and the EIA tax workbook."""
    return collect_prices(
        RAW_DIR, start_month, end_month, PRICE_TABLE_URL, GRADES,
        TAX_HISTORY_URL, allow_partial=allow_partial,
    )
