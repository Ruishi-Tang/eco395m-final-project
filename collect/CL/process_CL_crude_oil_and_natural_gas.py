import argparse
import csv
import json
from datetime import date, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime

from openpyxl import load_workbook

from .collect_CL_crude_oil_and_natural_gas import (
    PROJECT_ROOT,
    RAW_DIR,
    SERIES,
    SOURCE_ID,
    SOURCE_URL,
)

OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "CL" / "crude_oil_and_gas"
CSV_FIELDS = {
    "data_sources": ["source_id", "source_name", "source_url", "access_method"],
    "price_series": [
        "series_id",
        "series_name",
        "source_id",
        "source_series_id",
        "country_code",
        "market_name",
        "market_scope",
        "product_family",
        "product",
        "carbon_group",
        "original_grade",
        "octane_value",
        "octane_system",
        "ethanol_label",
        "currency",
        "unit",
        "frequency",
        "price_type",
    ],
    "price_observations": [
        "series_id",
        "month",
        "value",
        "source_updated_at",
        "fetched_at",
    ],
}


def read_run(run_id=None):
    """Read a completed manifest and its workbook path without network access."""
    if run_id is None:
        run_id = json.loads((RAW_DIR / "latest_run.json").read_text())["run_id"]
    folder = RAW_DIR / "runs" / run_id
    manifest = json.loads((folder / "manifest.json").read_text())
    if manifest["status"] != "complete":
        raise RuntimeError("Finish Chile collection before processing this run.")
    return manifest, folder / "imports.xlsx"


def prepare_metadata():
    """Return source and national-import series records in their original units."""
    sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": "Chile Comisión Nacional de Energía (CNE)",
            "source_url": SOURCE_URL,
            "access_method": "xlsx_download",
        }
    ]
    series = []
    for sheet, settings in SERIES.items():
        series.append(
            {
                "series_id": settings["series_id"],
                "series_name": settings["series_name"],
                "source_id": SOURCE_ID,
                "source_series_id": sheet,
                "country_code": "CL",
                "market_name": "Chile national imports",
                "market_scope": "national",
                "product_family": settings["product_family"],
                "product": settings["product"],
                "carbon_group": settings["carbon_group"],
                "original_grade": settings["original_grade"],
                "octane_value": None,
                "octane_system": None,
                "ethanol_label": None,
                "currency": "USD",
                "unit": settings["unit"],
                "frequency": "monthly",
                "price_type": "import_unit_value_cif",
            }
        )
    return sources, series


def normalized(value):
    """Normalize workbook header whitespace and letter case."""
    return " ".join(str(value or "").upper().split())


def sheet_columns(rows, settings):
    """Locate national quantity, CIF amount and mean-price columns by their units."""
    for index, row in enumerate(rows):
        labels = [normalized(value) for value in row]
        if settings["price_header"] in labels:
            return index, {
                key: labels.index(settings[key + "_header"])
                for key in ("quantity", "amount", "price")
            }
    raise ValueError(
        f"Expected national price/unit headers for {settings['series_id']}."
    )


def number(value):
    """Return a finite Decimal or None for an empty source cell."""
    if value is None or value == "":
        return None
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError("CNE supplied a non-finite import value.")
    return result


def import_price(row, columns):
    """Return the published import price, excluding zero-volume placeholders."""
    quantity = number(row[columns["quantity"]])
    amount = number(row[columns["amount"]])
    if quantity is None or quantity <= 0 or amount is None:
        return None
    quoted = number(row[columns["price"]])
    # Formula cells can lack cached values; national CIF totals still define price.
    return quoted if quoted is not None else amount / quantity


def source_timestamp(manifest):
    """Return the HTTP file-update timestamp, leaving an absent header unknown."""
    value = manifest.get("http_last_modified")
    return parsedate_to_datetime(value) if value else None


def sheet_observations(rows, settings, manifest):
    """Return unique monthly national prices from one sheet, excluding annual totals."""
    header, columns = sheet_columns(rows, settings)
    start = date.fromisoformat(manifest["start_month"] + "-01")
    end = date.fromisoformat(manifest["end_month"] + "-01")
    fetched_at = datetime.fromisoformat(manifest["fetched_at"])
    updated_at = source_timestamp(manifest)
    records = {}
    for row in rows[header + 1 :]:
        label = row[1]
        if not isinstance(label, (datetime, date)):
            continue
        month = date(label.year, label.month, 1)
        if not start <= month <= end:
            continue
        value = import_price(row, columns)
        if value is None:
            continue
        if month in records:
            raise ValueError(f"Duplicate CNE month in {settings['series_id']}: {month}")
        records[month] = {
            "series_id": settings["series_id"],
            "month": month,
            "value": value,
            "source_updated_at": updated_at,
            "fetched_at": fetched_at,
        }
    return [records[month] for month in sorted(records)]


def prepare_observations(path, manifest):
    """Read the two workbook sheets and return monthly database-ready prices."""
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        records = []
        for sheet, settings in SERIES.items():
            rows = list(workbook[sheet].values)
            records.extend(sheet_observations(rows, settings, manifest))
        return records
    finally:
        workbook.close()


def export_tables(result):
    """Export the three agreed CSVs only when explicitly requested."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for table, records in result.items():
        with (OUTPUT_DIR / f"{table}.csv").open(
            "w", encoding="utf-8-sig", newline=""
        ) as stream:
            writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS[table])
            writer.writeheader()
            writer.writerows(records)


def process_cl_crude_oil_and_natural_gas(export_csv=False, run_id=None):
    """Return three database-ready lists; retain USD/tonne LNG without heat assumptions."""
    manifest, path = read_run(run_id)
    sources, series = prepare_metadata()
    result = {
        "data_sources": sources,
        "price_series": series,
        "price_observations": prepare_observations(path, manifest),
    }
    if export_csv:
        export_tables(result)
    return result


def print_coverage(result):
    """Print each series' actual month coverage and original unit."""
    for series in result["price_series"]:
        months = [
            row["month"]
            for row in result["price_observations"]
            if row["series_id"] == series["series_id"]
        ]
        print(series["series_id"])
        print(
            f"  Months: {len(months)}; first: {min(months) if months else None}; "
            f"last: {max(months) if months else None}; USD/{series['unit']}"
        )


def main():
    """Process the selected raw run independently of collection or checks."""
    parser = argparse.ArgumentParser(description="Process Chile crude oil and LNG.")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--export-csv", action="store_true")
    args = parser.parse_args()
    result = process_cl_crude_oil_and_natural_gas(args.export_csv, args.run_id)
    print_coverage(result)


if __name__ == "__main__":
    main()
