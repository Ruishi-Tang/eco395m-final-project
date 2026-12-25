"""Process saved U.S. gasoline prices and estimate pre-tax prices, offline."""

import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from openpyxl import load_workbook

from ._common import atomic_write, month_range, observation, result_records, run_manifest, series_record
from ._eia import MISSING, HistoryTableParser, read_history, read_prices, tax_cache
from .collect_US_gasoline import (
    GRADES,
    PRICE_TABLE_URL,
    RAW_DIR,
    TAX_CODE,
    TAX_HISTORY_URL,
)

RETAIL_SOURCE_ID = "eia_us_gasoline_retail"
ESTIMATE_SOURCE_ID = "us_gasoline_pretax_estimate"
RETAIL_PRICE_TYPE = "retail_tax_inclusive"
ESTIMATE_PRICE_TYPE = "retail_pretax_estimated"
LITRES_PER_US_GALLON = Decimal("3.785411784")
PRICE_PRECISION = Decimal("0.001")
MONTH_NAMES = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def read_tax_inputs(html, months):
    """Read the pump table's paired regular price and tax share in percent."""
    if "WHAT WE PAY FOR IN A GALLON OF REGULAR GASOLINE" not in html:
        raise ValueError("The EIA regular gasoline pump components table is missing.")
    parser = HistoryTableParser()
    parser.feed(html)
    rows = iter(parser.rows)
    for header in rows:
        if header and header[0] == "Mon-yr":
            retail_column = header.index("Retail Price (Dollars per gallon)")
            tax_column = header.index("Taxes (percentage)")
            break
    else:
        raise ValueError("EIA pump components table headers are missing.")

    inputs = {}
    seen = set()
    for row in rows:
        match = re.fullmatch(r"([A-Za-z]+)[-–](\d{2}|\d{4})", row[0]) if row else None
        if not match:
            break
        month_name, year_text = match.groups()
        year = int(year_text)
        if len(year_text) == 2:
            year += 2000 if year < 70 else 1900
        month = date(year, MONTH_NAMES.index(month_name[:3].lower()) + 1, 1)
        if month in seen or len(row) != len(header):
            raise ValueError(f"Duplicate or malformed EIA pump row for {month:%Y-%m}.")
        seen.add(month)
        if (
            month not in months
            or row[retail_column] in MISSING
            or row[tax_column] in MISSING
        ):
            continue
        price, percent = Decimal(row[retail_column]), Decimal(row[tax_column])
        if (
            not price.is_finite()
            or price <= 0
            or not percent.is_finite()
            or not 0 <= percent <= 100
        ):
            raise ValueError(f"Invalid EIA pump component for {month:%Y-%m}.")
        inputs[month] = (price, percent)
    if not seen:
        raise ValueError("No dated values found in the EIA pump components table.")
    return inputs


def read_inputs(manifest, months):
    """Read grade histories, tax inputs, and fetch times from a saved run."""
    snapshots = {item["code"]: item for item in manifest["snapshots"]}
    if set(snapshots) != set(GRADES) | {TAX_CODE} or len(snapshots) != len(
        manifest["snapshots"]
    ):
        raise ValueError("Expected one snapshot for each EIA gasoline source.")
    prices = {}
    tax_inputs = {}
    fetched_at = {}
    for code, item in snapshots.items():
        html = (
            (RAW_DIR / item["path"]).read_bytes().decode("utf-8-sig", errors="replace")
        )
        fetched_at[code] = datetime.fromisoformat(item["fetched_at"])
        if code == TAX_CODE:
            tax_inputs = read_tax_inputs(html, months)
        else:
            grade = GRADES[code][0]
            title = f"U.S. {grade} All Formulations Retail Gasoline Prices"
            prices[code], _ = read_history(html, title, "Dollars per Gallon")
    return prices, tax_inputs, fetched_at


def read_fuel_taxes(path, months):
    """Use the national State & Federal gasoline amount for each half-year."""
    periods = {(m.year, 1 if m.month <= 6 else 7) for m in months}
    rates = {}
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in workbook:
            match = re.match(r"(January|July)\s+(\d{4})", sheet.title.strip(), re.I)
            if not match:
                continue
            period = (int(match[2]), 1 if match[1].lower() == "january" else 7)
            if period not in periods:
                continue
            rows = list(sheet.iter_rows(max_row=20, values_only=True))
            for i, row in enumerate(rows):
                if str(row[0]).strip().lower() == "average state tax" and i:
                    headers = [str(v).strip().lower() for v in rows[i - 1]]
                    # Gasoline is the first fuel group, before diesel.
                    column = headers.index("state & federal")
                    if "gasoline" not in str(rows[1][1]).lower() or column != 4:
                        raise ValueError(f"Unexpected gasoline columns in {sheet.title}")
                    amount = Decimal(str(row[column]))
                    if not amount.is_finite() or not 0 < amount < 2 or period in rates:
                        raise ValueError(f"Invalid or duplicate EIA tax in {sheet.title}")
                    rates[period] = amount.quantize(PRICE_PRECISION, rounding=ROUND_HALF_UP)
                    break
            else:
                raise ValueError(f"Missing national tax row in {sheet.title}")
    finally:
        workbook.close()
    result = {}
    for month in months:
        period = (month.year, 1 if month.month <= 6 else 7)
        if period in rates:
            result[month] = rates[period]
    return result


def gasoline_metadata(is_api=True):
    """Define six gasoline series and map grade codes to their series IDs."""
    sources = [
        {
            "source_id": RETAIL_SOURCE_ID,
            "source_name": "U.S. Energy Information Administration",
            "source_url": PRICE_TABLE_URL if is_api else "https://www.eia.gov/dnav/pet/pet_pri_gnd_dcus_nus_m.htm",
            "access_method": "api" if is_api else "html_download",
        },
        {
            "source_id": ESTIMATE_SOURCE_ID,
            "source_name": (
                "Project estimate using EIA retail prices and semiannual fuel taxes"
                if is_api else "Project estimate using EIA retail and regular gasoline pump components"
            ),
            "source_url": TAX_HISTORY_URL if is_api else "https://www.eia.gov/petroleum/gasdiesel/gaspump_hist.php",
            "access_method": "derived_from_api_and_xlsx" if is_api else "derived_from_html_snapshots",
        },
    ]
    series, series_ids = [], {}
    for code, (grade, aki) in GRADES.items():
        normalized = grade.lower()
        retail_id = f"US_gasoline_{normalized}_tax_inclusive"
        estimated_id = f"US_gasoline_{normalized}_pretax_estimated"
        series_ids[code] = (retail_id, estimated_id)
        for series_id, source_id, source_code, price_type, label in (
            (
                retail_id,
                RETAIL_SOURCE_ID,
                code,
                RETAIL_PRICE_TYPE,
                "official tax-inclusive retail",
            ),
            (
                estimated_id,
                ESTIMATE_SOURCE_ID,
                None,
                ESTIMATE_PRICE_TYPE,
                "estimated pre-tax retail",
            ),
        ):
            metadata = series_record(
                series_id,
                f"U.S. {grade} gasoline, {label}",
                source_id,
                source_code,
                "OIL",
                "gasoline",
                "US_gallon",
                price_type,
            )
            metadata.update(original_grade=grade, octane_value=aki, octane_system="AKI")
            series.append(metadata)
    return sources, series, series_ids


def process_us_gasoline(run_id=None):
    """Return official and estimated monthly prices from archived EIA inputs."""
    manifest = run_manifest(RAW_DIR, run_id)
    months = month_range(manifest["start_month"], manifest["end_month"])
    snapshots = {item["code"]: item for item in manifest["snapshots"]}
    if "prices" in snapshots:
        price_file = snapshots["prices"]
        prices = read_prices(RAW_DIR / price_file["path"], GRADES, "$/GAL")
        fetched_at = {code: datetime.fromisoformat(price_file["fetched_at"]) for code in GRADES}
        tax_usd = {}
        if "tax_error" not in manifest:
            tax_file = snapshots["fueltaxes"]
            workbook = RAW_DIR / tax_file["path"]
            cache = tax_cache()
            # Only cache a workbook once it includes the current half-year.
            if cache and not cache.exists():
                period = date.fromisoformat(cache.stem)
                tax_usd = read_fuel_taxes(workbook, set(months) | {period})
                if period in tax_usd:
                    atomic_write(cache, workbook.read_bytes())
            else:
                tax_usd = read_fuel_taxes(workbook, months)
            fetched_at[TAX_CODE] = datetime.fromisoformat(tax_file["fetched_at"])
    else:
        # Resume runs that downloaded the original HTML before the API migration.
        prices, tax_inputs, fetched_at = read_inputs(manifest, set(months))
        tax_usd = {
            month: (price * percent / 100).quantize(PRICE_PRECISION, rounding=ROUND_HALF_UP)
            for month, (price, percent) in tax_inputs.items()
        }
    sources, series, series_ids = gasoline_metadata("prices" in snapshots)
    observations = []
    for code in GRADES:
        retail_id, estimated_id = series_ids[code]
        for month in months:
            retail = prices[code].get(month)
            estimated_tax = tax_usd.get(month)
            if retail is not None:
                observations.append(
                    observation(retail_id, month, retail, fetched_at[code])
                )
                if estimated_tax is not None and estimated_tax < retail:
                    estimated = retail - estimated_tax
                    observations.append(
                        observation(
                            estimated_id,
                            month,
                            estimated,
                            max(fetched_at[code], fetched_at[TAX_CODE]),
                        )
                    )
    result = result_records(sources, series, observations)
    if "tax_error" in manifest:
        result["tax_error"] = manifest["tax_error"]
    return result
