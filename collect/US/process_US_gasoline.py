"""Process saved U.S. gasoline prices and estimate pre-tax prices, offline."""

import argparse
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from ._common import (
    OUTPUT_ROOT,
    month_range,
    observation,
    result_records,
    run_manifest,
    series_record,
    write_csv,
)
from ._eia import MISSING, HistoryTableParser, read_history
from .collect_US_gasoline import (
    GRADES,
    PRICE_TABLE_URL,
    RAW_DIR,
    TAX_CODE,
    TAX_HISTORY_URL,
)

OUTPUT_DIR = OUTPUT_ROOT / "gasoline"
RETAIL_SOURCE_ID = "eia_us_gasoline_retail"
ESTIMATE_SOURCE_ID = "us_gasoline_pretax_estimate"
RETAIL_PRICE_TYPE = "retail_tax_inclusive"
ESTIMATE_PRICE_TYPE = "retail_pretax_estimated"
LITRES_PER_US_GALLON = Decimal("3.785411784")
PRICE_PRECISION = Decimal("0.001")
MONTH_NAMES = "jan feb mar apr may jun jul aug sep oct nov dec".split()
COMPARISON_FIELDS = (
    "month",
    "grade",
    "retail_tax_inclusive_usd_per_us_gallon",
    "estimated_tax_usd_per_us_gallon",
    "retail_pretax_estimated_usd_per_us_gallon",
    "retail_tax_inclusive_usd_per_litre",
    "retail_pretax_estimated_usd_per_litre",
)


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


def gasoline_metadata():
    """Define six gasoline series and map grade codes to their series IDs."""
    sources = [
        {
            "source_id": RETAIL_SOURCE_ID,
            "source_name": "U.S. Energy Information Administration",
            "source_url": PRICE_TABLE_URL,
            "access_method": "html_download",
        },
        {
            "source_id": ESTIMATE_SOURCE_ID,
            "source_name": (
                "Project estimate using EIA retail and regular gasoline pump components"
            ),
            "source_url": TAX_HISTORY_URL,
            "access_method": "derived_from_html_snapshots",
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


def process_us_gasoline(export_csv=False, run_id=None):
    """Return official and estimated monthly prices from archived EIA inputs."""
    manifest = run_manifest(RAW_DIR, run_id)
    months = month_range(manifest["start_month"], manifest["end_month"])
    prices, tax_inputs, fetched_at = read_inputs(manifest, set(months))
    tax_usd = {
        month: (regular_price * percent / 100).quantize(
            PRICE_PRECISION, rounding=ROUND_HALF_UP
        )
        for month, (regular_price, percent) in tax_inputs.items()
    }
    sources, series, series_ids = gasoline_metadata()
    observations, comparison = [], []
    for code, (grade, _) in GRADES.items():
        retail_id, estimated_id = series_ids[code]
        for month in months:
            retail = prices[code].get(month)
            estimated_tax = tax_usd.get(month)
            estimated = None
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
            if export_csv:
                comparison.append(
                    dict(
                        zip(
                            COMPARISON_FIELDS,
                            (
                                month,
                                grade,
                                retail,
                                estimated_tax,
                                estimated,
                                (
                                    None
                                    if retail is None
                                    else retail / LITRES_PER_US_GALLON
                                ),
                                (
                                    None
                                    if estimated is None
                                    else estimated / LITRES_PER_US_GALLON
                                ),
                            ),
                            strict=True,
                        )
                    )
                )
    result = result_records(sources, series, observations, OUTPUT_DIR, export_csv)
    if export_csv:
        write_csv(OUTPUT_DIR / "monthly_gasoline.csv", COMPARISON_FIELDS, comparison)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-csv", action="store_true")
    parser.add_argument("--run-id")
    args = parser.parse_args()
    for table, rows in process_us_gasoline(args.export_csv, args.run_id).items():
        print(f"{table}: {len(rows)} records")
