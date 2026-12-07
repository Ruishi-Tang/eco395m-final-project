import argparse
import csv
import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from math import prod

from .collect_FR_gas_derivatives_C3_C4 import (
    PRODUCTS,
    PROJECT_ROOT,
    RAW_DIR,
    SOURCE_ID,
    SOURCE_URL,
)

OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "FR" / "gas"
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


def month_sequence(start, end):
    """Yield first-of-month dates between inclusive YYYY-MM strings."""
    first = date.fromisoformat(start + "-01")
    last = date.fromisoformat(end + "-01")
    if first > last:
        raise ValueError("Start month must not follow end month.")
    for number in range(first.year * 12 + first.month - 1, last.year * 12 + last.month):
        year, month = divmod(number, 12)
        yield date(year, month + 1, 1)


def timestamp(value):
    """Parse an ISO timestamp and return a timezone-aware datetime."""
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError("Source timestamps must include a timezone.")
    return result


def read_run(raw_dir, run_id=None):
    """Read a saved run and verify file hashes; return its path and manifest."""
    if run_id is None:
        latest = json.loads((raw_dir / "latest_run.json").read_text(encoding="utf-8"))
        run_id = latest["run_id"]
    run_dir = raw_dir / "runs" / run_id
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    if manifest["status"] != "complete":
        raise ValueError(f"Incomplete France collection: {run_id}")
    for name, metadata in manifest["files"].items():
        checksum = hashlib.sha256((run_dir / name).read_bytes()).hexdigest()
        if checksum != metadata["sha256"]:
            raise ValueError(f"France snapshot checksum changed: {name}")
    return run_dir, manifest


def export_tables(output_dir, result, manifest, quality_flags=()):
    """Write three record lists and their monthly coverage audit to output_dir."""
    expected = set(month_sequence(manifest["start_month"], manifest["end_month"]))
    coverage = {}
    for series in result["price_series"]:
        months = [
            row["month"]
            for row in result["price_observations"]
            if row["series_id"] == series["series_id"]
        ]
        if len(months) != len(set(months)):
            raise ValueError(f"Duplicate series/month: {series['series_id']}")
        coverage[series["series_id"]] = {
            "observations": len(months),
            "first_month": min(months) if months else None,
            "last_month": max(months) if months else None,
            "missing_months": sorted(expected - set(months)),
        }
    output_dir.mkdir(parents=True, exist_ok=True)
    for table, fields in CSV_FIELDS.items():
        with (output_dir / f"{table}.csv").open(
            "w", encoding="utf-8-sig", newline=""
        ) as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(result[table])
    audit = {
        "run_id": manifest["run_id"],
        "coverage": coverage,
        "quality_flags": list(quality_flags),
        "original_currency": "EUR",
    }
    (output_dir / "audit.json").write_text(
        json.dumps(audit, default=str, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def prepare_metadata():
    """Return source and series records for the configured import products."""
    sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": "Eurostat Comext - international trade in goods",
            "source_url": SOURCE_URL,
            "access_method": "api",
        }
    ]
    series = []
    for code, (product, carbon) in PRODUCTS.items():
        series.append(
            {
                "series_id": f"FR_{product}",
                "series_name": f"France {product} imports",
                "source_id": SOURCE_ID,
                "source_series_id": (
                    f"DS-045409|M|FR|WORLD|{code}|IMPORT|"
                    "VALUE_IN_EUROS/QUANTITY_IN_100KG"
                ),
                "country_code": "FR",
                "market_name": (
                    "France (Eurostat statistical territory, "
                    "including overseas departments)"
                ),
                "market_scope": "national",
                "product_family": "GAS",
                "product": product,
                "carbon_group": carbon,
                "original_grade": (
                    "Propane, liquefied"
                    if carbon == "C3"
                    else (
                        "Butanes, liquefied "
                        "(excluding >=95% pure n-butane or isobutane)"
                    )
                ),
                "octane_value": None,
                "octane_system": None,
                "ethanol_label": None,
                "currency": "EUR",
                "unit": "kg",
                "frequency": "monthly",
                "price_type": "import_unit_value",
            }
        )
    return sources, series


def parse_eurostat(data, meta, code, start, end):
    """Convert a product's JSON-stat data to EUR/kg rows and audit flags."""
    dimensions = data.get("id", [])
    expected = {
        "freq": "M",
        "reporter": "FR",
        "partner": "WORLD",
        "product": code,
        "flow": "1",
    }
    if data.get("class") != "dataset" or set(dimensions) != set(expected) | {
        "indicators",
        "time",
    }:
        raise ValueError("Unexpected Eurostat dataset/dimensions")
    categories = {
        key: data["dimension"][key]["category"]["index"] for key in dimensions
    }
    for key, value in expected.items():
        if categories[key] != {value: 0}:
            raise ValueError(f"Unexpected Eurostat selection: {key}")
    if set(categories["indicators"]) != {"VALUE_IN_EUROS", "QUANTITY_IN_100KG"}:
        raise ValueError("Expected EUR value and net mass in 100kg")
    if data["size"] != [len(categories[key]) for key in dimensions]:
        raise ValueError("Eurostat dimension sizes do not match labels")
    strides = {
        key: prod(data["size"][index + 1 :]) for index, key in enumerate(dimensions)
    }

    def cell(container, index):
        """Return a JSON-stat cell from sparse, dense, or uniform values."""
        if isinstance(container, dict):
            return container.get(str(index))
        if isinstance(container, list):
            return container[index] if index < len(container) else None
        return container

    fetched_at = timestamp(meta["fetched_at"])
    source_updated_at = (
        timestamp(meta["source_updated_at"]) if meta.get("source_updated_at") else None
    )
    series_id = f"FR_{PRODUCTS[code][0]}"
    rows, flags = [], []
    times = categories["time"]
    for month in month_sequence(start, end):
        label = month.strftime("%Y-%m")
        value = mass100 = value_status = mass_status = None
        if label in times:
            base = times[label] * strides["time"]
            value_index = (
                base
                + categories["indicators"]["VALUE_IN_EUROS"] * strides["indicators"]
            )
            mass_index = (
                base
                + categories["indicators"]["QUANTITY_IN_100KG"] * strides["indicators"]
            )
            value = cell(data["value"], value_index)
            mass100 = cell(data["value"], mass_index)
            value_status = cell(data.get("status"), value_index)
            mass_status = cell(data.get("status"), mass_index)
        flag = "missing_or_nonpositive_value_or_net_mass"
        weight = None
        if value is not None and mass100 is not None:
            value = Decimal(str(value))
            weight = Decimal(str(mass100)) * 100
            if value.is_finite() and weight.is_finite() and value > 0 and weight > 0:
                rows.append(
                    {
                        "series_id": series_id,
                        "month": month,
                        "value": value / weight,
                        "source_updated_at": source_updated_at,
                        "fetched_at": fetched_at,
                    }
                )
                flag = "derived_from_published_cif_and_net_mass"
        flags.append(
            {
                "series_id": series_id,
                "month": month,
                "quality_flag": flag,
                "cif_eur": value,
                "net_mass_kg": weight,
                "source_value_status": value_status,
                "source_mass_status": mass_status,
                "source_url": meta["url"],
            }
        )
    return rows, flags


def process_fr_gas_derivatives_c3_c4(export_csv=False, run_id=None):
    """Read run_id and return three record lists; export CSVs if requested."""
    run, manifest = read_run(RAW_DIR, run_id)
    sources, series = prepare_metadata()
    observations, quality = [], []
    for code in PRODUCTS:
        name = f"eurostat_{code}.json"
        data = json.loads((run / name).read_text(encoding="utf-8"), parse_float=Decimal)
        rows, flags = parse_eurostat(
            data,
            manifest["files"][name],
            code,
            manifest["start_month"],
            manifest["end_month"],
        )
        observations.extend(rows)
        quality.extend(flags)
    result = {
        "data_sources": sources,
        "price_series": series,
        "price_observations": sorted(
            observations, key=lambda row: (row["series_id"], row["month"])
        ),
    }
    if export_csv:
        export_tables(OUTPUT_DIR, result, manifest, quality)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-csv", action="store_true")
    parser.add_argument("--run-id")
    args = parser.parse_args()
    result = process_fr_gas_derivatives_c3_c4(args.export_csv, args.run_id)
    for table, records in result.items():
        print(f"{table}: {len(records)} records")
    if args.export_csv:
        print(f"CSV directory: {OUTPUT_DIR}")
