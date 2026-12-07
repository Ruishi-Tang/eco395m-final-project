import argparse
import re
from datetime import date

from openpyxl import load_workbook

from .collect_JP_natural_gas import SOURCE_URL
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

HEADER = "Liquefied natural gas, Japan"
SETTINGS = {
    "series_id": "JP_natural_gas_LNG_import_CIF",
    "series_name": "Japan LNG import price CIF (World Bank Pink Sheet)",
    "source_id": "world_bank_pink_sheet",
    "source_series_id": HEADER,
    "product_family": "GAS",
    "product": "natural_gas",
    "carbon_group": "c1",
    "original_grade": "LNG",
    "currency": "USD",
    "unit": "MMBtu",
}
SOURCE = {
    "source_id": "world_bank_pink_sheet",
    "source_name": "World Bank Commodity Price Data (Pink Sheet)",
    "source_url": SOURCE_URL,
    "access_method": "xlsx_download",
}


def prepare_observations(rows, manifest):
    """Return monthly USD/MMBtu Japan LNG prices, preserving published estimates."""
    header = next(index for index, row in enumerate(rows) if HEADER in row)
    column = rows[header].index(HEADER)
    if str(rows[header + 1][column]).lower() != "($/mmbtu)":
        raise ValueError("Expected World Bank Japan LNG prices in USD/MMBtu.")
    records = []
    for row in rows[header + 2 :]:
        label = str(row[0])
        if not re.fullmatch(r"\d{4}M\d{2}", label):
            continue
        month = date.fromisoformat(label.replace("M", "-") + "-01")
        if not in_range(month, manifest):
            continue
        value = number(row[column])
        if value is not None:
            records.append(observation(SETTINGS["series_id"], month, value, manifest))
    return records


def process_jp_natural_gas(export_csv=False, run_id=None):
    """Return three database-ready lists from a saved workbook; CSVs are optional."""
    folder, manifest = read_run("crude_gas", run_id)
    result = metadata(SETTINGS, SOURCE)
    if manifest.get("provider") == "third_party":
        source = {
            "source_id": "eco3min_world_bank",
            "source_name": "Eco3min (World Bank Pink Sheet redistribution)",
            "source_url": manifest["download_url"],
            "access_method": "csv_download",
        }
        result["data_sources"] = [source]
        result["price_series"][0]["source_id"] = source["source_id"]
        result["price_series"][0]["source_series_id"] = "lng_price"
        values = backup_values("crude_gas", (folder / manifest["file"]).read_bytes())
        result["price_observations"] = [
            observation(SETTINGS["series_id"], month, value, manifest)
            for month, value in sorted(values.items())
            if in_range(month, manifest)
        ]
    else:
        workbook = load_workbook(
            folder / manifest["file"], read_only=True, data_only=True
        )
        try:
            rows = list(workbook["Monthly Prices"].values)
        finally:
            workbook.close()
        result["price_observations"] = prepare_observations(rows, manifest)
    if export_csv:
        export_tables("crude_gas", result)
    return result


def main():
    """Process a saved LNG run without making online requests."""
    parser = argparse.ArgumentParser(description="Process Japan LNG import prices.")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--export-csv", action="store_true")
    args = parser.parse_args()
    print_coverage(process_jp_natural_gas(args.export_csv, args.run_id))


if __name__ == "__main__":
    main()
