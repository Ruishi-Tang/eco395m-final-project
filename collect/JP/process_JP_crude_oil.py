import argparse
import csv
import re
from datetime import date
from decimal import Decimal

from .collect_JP_crude_oil import SOURCE_URL
from .crude_common import (
    backup_values,
    export_tables,
    in_range,
    metadata,
    number,
    observation,
    print_coverage,
    read_run,
)

SETTINGS = {
    "series_id": "JP_crude_oil_import_CIF",
    "series_name": "Japan crude oil national CIF import unit value",
    "source_id": "japan_customs",
    "source_series_id": "30301",
    "product_family": "OIL",
    "product": "crude_oil",
    "carbon_group": None,
    "original_grade": "Crude oil (Customs 30301)",
    "currency": "JPY",
    "unit": "kL",
}
SOURCE = {
    "source_id": "japan_customs",
    "source_name": "Japan Ministry of Finance Customs",
    "source_url": SOURCE_URL,
    "access_method": "csv_download",
}


def crude_columns(rows):
    """Locate and verify crude quantity/value columns from the Customs headers."""
    header = next(
        index for index, row in enumerate(rows) if row and row[0] == "概況品コード"
    )
    column = [cell.strip().strip("'") for cell in rows[header]].index("30301")
    if rows[header + 1][column : column + 2] != ["数量", "金額"]:
        raise ValueError("Unexpected Customs quantity/value column order.")
    units = rows[header + 2][column : column + 2]
    if "KL" not in units[0].upper() or "千円" not in units[1]:
        raise ValueError("Expected kL and thousand JPY Customs units.")
    return column


def prepare_observations(rows, manifest):
    """Calculate monthly JPY/kL from Customs import value and volume."""
    column = crude_columns(rows)
    records = []
    for row in rows:
        label = row[0].strip() if row else ""
        if not re.fullmatch(r"\d{4}/\d{2}", label):
            continue
        month = date.fromisoformat(label.replace("/", "-") + "-01")
        if not in_range(month, manifest):
            continue
        quantity, amount = (number(value) for value in row[column : column + 2])
        if quantity is None or amount is None or quantity <= 0:
            continue
        # Customs publishes thousand yen; this is a unit value, not a spot quote.
        value = amount * Decimal("1000") / quantity
        records.append(observation(SETTINGS["series_id"], month, value, manifest))
    return records


def process_jp_crude_oil(export_csv=False, run_id=None):
    """Return three database-ready lists from a saved run; optionally export CSVs."""
    folder, manifest = read_run("crude_oil", run_id)
    result = metadata(SETTINGS, SOURCE)
    if manifest.get("provider") == "third_party":
        source = {
            "source_id": "sankyo_chemical",
            "source_name": (
                "Sankyo Chemical " "(Japan Customs-derived approximate CIF price)"
            ),
            "source_url": manifest["download_url"],
            "access_method": "html_download",
        }
        result["data_sources"] = [source]
        result["price_series"][0]["source_id"] = source["source_id"]
        result["price_series"][0]["source_series_id"] = "270900900"
        values = backup_values("crude_oil", (folder / manifest["file"]).read_bytes())
        result["price_observations"] = [
            observation(SETTINGS["series_id"], month, value, manifest)
            for month, value in sorted(values.items())
            if in_range(month, manifest)
        ]
    else:
        with (folder / manifest["file"]).open(encoding="cp932", newline="") as stream:
            rows = list(csv.reader(stream))
        result["price_observations"] = prepare_observations(rows, manifest)
    if export_csv:
        export_tables("crude_oil", result)
    return result


def main():
    """Process a selected saved run without making online requests."""
    parser = argparse.ArgumentParser(description="Process Japan crude-oil imports.")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--export-csv", action="store_true")
    args = parser.parse_args()
    print_coverage(process_jp_crude_oil(args.export_csv, args.run_id))


if __name__ == "__main__":
    main()
