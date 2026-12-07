"""Archive EIA national gasoline retail price and pump tax component tables."""

import argparse

from ._common import RAW_ROOT
from ._eia import HISTORY_URL, collect_html_run

RAW_DIR = RAW_ROOT / "gasoline"
PRICE_TABLE_URL = "https://www.eia.gov/dnav/pet/pet_pri_gnd_dcus_nus_m.htm"
TAX_HISTORY_URL = "https://www.eia.gov/petroleum/gasdiesel/gaspump_hist.php"
TAX_CODE = "pump_components"
GRADES = {
    "EMM_EPMR_PTE_NUS_DPG": ("Regular", "85 <= AKI < 88"),
    "EMM_EPMM_PTE_NUS_DPG": ("Midgrade", "88 <= AKI <= 90"),
    "EMM_EPMP_PTE_NUS_DPG": ("Premium", "AKI > 90"),
}


def collect_us_gasoline(start_month="2021-01", end_month=None):
    """Archive the three grade histories and the regular-grade tax inputs."""
    sources = {code: HISTORY_URL + code for code in GRADES}
    sources[TAX_CODE] = TAX_HISTORY_URL
    return collect_html_run(RAW_DIR, sources, start_month, end_month)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2021-01")
    parser.add_argument("--end")
    args = parser.parse_args()
    print(f"Run ID: {collect_us_gasoline(args.start, args.end)}")
