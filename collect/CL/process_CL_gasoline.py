"""Average Chilean gasoline pump prices across the 16 locations monitored by CNE."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import load_workbook

from .collect_CL_gasoline import PROJECT_ROOT, SOURCE_URL, WORKBOOK_NAME, read_oil_run
from .schema_CL import write_tables

OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "CL" / "oil"
REVIEW_CSV = OUTPUT_DIR.parent / "oil_review" / "regional_pump_prices.csv"
GRADES = {"Gasolina 93 sp": 93, "Gasolina 95 sp": 95, "Gasolina 97 sp": 97}
LOCATIONS = (
    "METROPOLITANA",
    "ARICA",
    "IQUIQUE",
    "ANTOFAGASTA",
    "COPIAPÓ",
    "LA SERENA",
    "VALPARAÍSO",
    "RANCAGUA",
    "TALCA",
    "CHILLÁN",
    "CONCEPCIÓN",
    "TEMUCO",
    "VALDIVIA",
    "PUERTO MONTT",
    "COYHAIQUE",
    "PUNTA ARENAS",
)
REGIONAL_FIELDS = (
    "source_date",
    "month",
    "location",
    "market_scope",
    "original_grade",
    "price_basis",
    "value",
    "currency",
    "unit",
    "run_id",
)


def prepare_metadata():
    """Return CNE's shared source record and one pump-price series per grade."""
    sources = [
        {
            "source_id": "cl_cne",
            "source_name": "Chile Comisión Nacional de Energía (CNE)",
            "source_url": SOURCE_URL,
            "access_method": "xlsx_download",
        }
    ]
    series = []
    for grade, ron in GRADES.items():
        series.append(
            {
                "series_id": f"CL_gasoline_{ron}_equal_weight",
                "series_name": (
                    f"Chile {grade} - equal-weight public pump price, "
                    "16 monitored locations"
                ),
                "source_id": "cl_cne",
                "source_series_id": grade,
                "country_code": "CL",
                "market_name": "Chile - 16 CNE monitored locations",
                "market_scope": "monitored_locations",
                "product_family": "OIL",
                "product": "gasoline",
                "carbon_group": None,
                "original_grade": grade,
                "octane_value": ron,
                "octane_system": "RON",
                "ethanol_label": None,
                "currency": "CLP",
                "unit": "litre",
                "frequency": "monthly",
                "price_type": "public_pump_price_equal_weight",
            }
        )
    return sources, series


def _price(value):
    """Return a positive finite Excel price as a Decimal, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    number = Decimal(str(value))
    return number if number.is_finite() and number > 0 else None


def equal_weight_price(prices):
    """Return the mean in CLP/litre if all 16 prices are valid, otherwise None."""
    values = [_price(price) for price in prices]
    if len(values) != len(LOCATIONS) or None in values:
        return None
    return sum(values, Decimal(0)) / len(LOCATIONS)


def _panel_rows(directory, manifest):
    """Yield the local grade, source date, and one price cell per monitored location."""
    start = date.fromisoformat(manifest["start_month"] + "-01")
    end = date.fromisoformat(manifest["end_month"] + "-01")
    with closing(
        load_workbook(directory / WORKBOOK_NAME, read_only=True, data_only=True)
    ) as workbook:
        for grade in GRADES:
            rows = iter(workbook[grade].values)
            for row in rows:
                if len(row) > 1 and str(row[1]).strip().casefold() == "fecha":
                    break
            else:
                raise ValueError(f"Missing Fecha header in {grade}.")

            columns = [
                (i, name.strip())
                for i, name in enumerate(row[2:], start=2)
                if isinstance(name, str) and name.strip()
            ]
            names = [name for _, name in columns]
            if len(names) != len(LOCATIONS) or set(names) != set(LOCATIONS):
                raise ValueError(f"The published locations have changed in {grade}.")

            seen = set()
            for row in rows:
                if len(row) < 2 or not isinstance(row[1], date):
                    continue
                source_date = row[1].date() if isinstance(row[1], datetime) else row[1]
                month = source_date.replace(day=1)
                if not start <= month <= end:
                    continue
                if month in seen:
                    raise ValueError(f"Duplicate source month in {grade}: {month}")
                seen.add(month)
                yield grade, source_date, {name: row[i] for i, name in columns}


def process_cl_gasoline(export_csv=False, run_id=None):
    """Return the three shared tables for a saved CNE run, using the latest by default.

    Average across locations separately for each grade and calendar month.
    Set export_csv to True to write the tables under data/processed/CL/oil.
    """
    directory, manifest = read_oil_run(run_id)
    sources, series = prepare_metadata()
    ids = {s["original_grade"]: s["series_id"] for s in series}
    fetched = datetime.fromisoformat(manifest["fetched_at"])
    if fetched.utcoffset() is None:
        raise ValueError("The snapshot retrieval time must include its timezone.")
    observations = []
    for grade, source_date, prices in _panel_rows(directory, manifest):
        average = equal_weight_price(prices.values())
        if average is not None:
            observations.append(
                {
                    "series_id": ids[grade],
                    "month": source_date.replace(day=1),
                    "value": average,
                    "source_updated_at": None,
                    "fetched_at": fetched,
                }
            )
    observations.sort(key=lambda row: (row["series_id"], row["month"]))
    result = {
        "data_sources": sources,
        "price_series": series,
        "price_observations": observations,
    }
    if export_csv:
        write_tables(OUTPUT_DIR, result, tables=result.keys())
    return result


def export_regional_pump_prices(run_id=None):
    """Write dated location prices and return the CSV path and row count."""
    directory, manifest = read_oil_run(run_id)
    REVIEW_CSV.parent.mkdir(parents=True, exist_ok=True)
    handle = NamedTemporaryFile(
        dir=REVIEW_CSV.parent,
        prefix=".regional-",
        suffix=".tmp",
        delete=False,
        mode="w",
        encoding="utf-8-sig",
        newline="",
    )
    temporary = Path(handle.name)
    count = 0
    try:
        with handle as stream:
            writer = csv.DictWriter(stream, fieldnames=REGIONAL_FIELDS)
            writer.writeheader()
            for grade, day, prices in _panel_rows(directory, manifest):
                for name, value in prices.items():
                    price = _price(value)
                    if price is None:
                        continue
                    writer.writerow(
                        {
                            "source_date": day,
                            "month": day.replace(day=1),
                            "location": name,
                            "market_scope": "subnational",
                            "original_grade": grade,
                            "price_basis": "public_pump_price",
                            "value": price,
                            "currency": "CLP",
                            "unit": "litre",
                            "run_id": manifest["run_id"],
                        }
                    )
                    count += 1
        temporary.replace(REVIEW_CSV)
    finally:
        temporary.unlink(missing_ok=True)
    return REVIEW_CSV, count


def inspect_cl_oil(run_id=None):
    """Summarize a local run's period, eligible months and usable prices by grade."""
    directory, manifest = read_oil_run(run_id)
    grades = {}
    dates = {grade: [] for grade in GRADES}
    complete = {grade: set() for grade in GRADES}
    counts = {grade: Counter() for grade in GRADES}
    for grade, day, prices in _panel_rows(directory, manifest):
        valid = [name for name, value in prices.items() if _price(value) is not None]
        counts[grade].update(valid)
        if valid:
            dates[grade].append(day)
        if len(valid) == len(LOCATIONS):
            complete[grade].add(day.strftime("%Y-%m"))

    first = date.fromisoformat(manifest["start_month"] + "-01")
    last = date.fromisoformat(manifest["end_month"] + "-01")
    requested = {
        f"{year:04}-{month:02}"
        for year in range(first.year, last.year + 1)
        for month in range(1, 13)
        if first <= date(year, month, 1) <= last
    }
    for grade in GRADES:
        days = sorted(dates[grade])
        grades[grade] = {
            "first_month": days[0].strftime("%Y-%m") if days else None,
            "last_month": days[-1].strftime("%Y-%m") if days else None,
            "last_source_date": days[-1].isoformat() if days else None,
            "months_with_prices": len(days),
            "source_cells_with_prices": sum(counts[grade].values()),
            "months_dated_after_first_day": sum(day.day != 1 for day in days),
            "months_per_location": {name: counts[grade][name] for name in LOCATIONS},
            "complete_months": len(complete[grade]),
            "incomplete_months": sorted(requested - complete[grade]),
        }
    tax_name = "rm_price_structure.xlsx"
    tax_sheets = []
    if tax_name in manifest["files"]:
        path = directory / tax_name
        if (
            hashlib.sha256(path.read_bytes()).hexdigest()
            != manifest["files"][tax_name]["sha256"]
        ):
            raise ValueError("The archived tax workbook differs from its manifest.")
        with closing(load_workbook(path, read_only=True, data_only=True)) as tax:
            tax_sheets = [name for name in tax.sheetnames if "GASOLINA" in name.upper()]
    return {
        "run_id": manifest["run_id"],
        "start_month": manifest["start_month"],
        "end_month": manifest["end_month"],
        "fetched_at": manifest["fetched_at"],
        "source_urls": {
            name: entry["url"] for name, entry in manifest["files"].items()
        },
        "grades": grades,
        "market_scope": "16 CNE monitored locations",
        "price_scope": "Regional/city station samples, public pump price in CLP/litre",
        "source_date_basis": "Each CNE date is grouped by calendar month.",
        "tax_scope": "Región Metropolitana" if tax_sheets else None,
        "tax_gasoline_sheets": tax_sheets,
        "national_tax_exclusive_observations": 0,
        "limitation": (
            "Equal weights across locations. No sales weighting or tax adjustment."
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", help="use a saved run (default: latest)")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--export-csv", action="store_true", help="write the three tables"
    )
    modes.add_argument(
        "--regional-csv", action="store_true", help="write location prices"
    )
    modes.add_argument("--inspect", action="store_true", help="show source coverage")
    args = parser.parse_args()
    if args.regional_csv:
        path, count = export_regional_pump_prices(args.run_id)
        print(f"Wrote {count} observed location prices to {path}")
    elif args.inspect:
        print(json.dumps(inspect_cl_oil(args.run_id), indent=2, ensure_ascii=False))
    else:
        result = process_cl_gasoline(export_csv=args.export_csv, run_id=args.run_id)
        rows = result["price_observations"]
        for series_id, count in sorted(Counter(r["series_id"] for r in rows).items()):
            print(f"{series_id}: {count} months")
        print(f"Total: {len(rows)} monthly observations")
        if args.export_csv:
            print(f"CSV files: {OUTPUT_DIR}")
