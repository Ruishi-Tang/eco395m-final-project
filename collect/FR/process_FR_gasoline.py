import argparse
import csv
import hashlib
import json
from datetime import date, datetime
from decimal import Decimal

from openpyxl import load_workbook

from .collect_FR_gasoline import PROJECT_ROOT, RAW_DIR, SOURCE_ID, SOURCE_URL

OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "FR" / "gasoline"
SOURCE_GRADES = ("Super SP95-E5", "Super SP95-E10", "Super SP98")
REGULAR_SERIES_ID = "FR_gasoline_SP95_composite"
PREMIUM_SERIES_ID = "FR_gasoline_Super_SP98"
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
    """Return DGEC source and Regular/Premium series metadata."""
    sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": "France DGEC - petroleum product prices",
            "source_url": SOURCE_URL,
            "access_method": "xlsx_download",
        }
    ]
    common = {
        "source_id": SOURCE_ID,
        "country_code": "FR",
        "market_name": "France metropolitaine hors Corse",
        "market_scope": "national",
        "product_family": "OIL",
        "product": "gasoline",
        "carbon_group": None,
        "octane_system": "RON",
        "currency": "EUR",
        "unit": "litre",
        "frequency": "monthly",
        "price_type": "retail",
    }
    series = [
        {
            **common,
            "series_id": REGULAR_SERIES_ID,
            "series_name": "France gasoline - Regular (SP95 composite)",
            "source_series_id": (
                "Carburants routiers|HTT|"
                "mean_available(Super SP95-E5,Super SP95-E10)|MOYENNES MENSUELLES"
            ),
            "original_grade": "Super SP95-E5 / Super SP95-E10 (composite)",
            "octane_value": 95,
            "ethanol_label": None,
        },
        {
            **common,
            "series_id": PREMIUM_SERIES_ID,
            "series_name": "France gasoline - Premium (Super SP98)",
            "source_series_id": (
                "Carburants routiers|HTT|Super SP98|MOYENNES MENSUELLES"
            ),
            "original_grade": "Super SP98",
            "octane_value": 98,
            "ethanol_label": "E5",
        },
    ]
    return sources, series


def parse_gasoline(path, meta, start, end):
    """Read the workbook at path and return monthly prices and quality flags.

    Use meta for timestamps and include months between start and end.
    """

    book = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = list(book["Carburants routiers"].values)
        header = str(rows[0][1])
        if "H.T.T." not in header or "euro par litre" not in header:
            raise ValueError("Expected DGEC HTT EUR/litre columns")
        if tuple(rows[1][2:5]) != SOURCE_GRADES:
            raise ValueError("DGEC gasoline product columns changed")

        labels = [row[0] for row in rows]
        first = labels.index("MOYENNES MENSUELLES") + 1
        last = labels.index("MOYENNES ANNUELLES")
        fetched_at = timestamp(meta["fetched_at"])
        source_updated_at = (
            timestamp(meta["source_updated_at"])
            if meta.get("source_updated_at")
            else None
        )
        observations, quality = [], []
        seen = set()
        for row in rows[first:last]:
            if not isinstance(row[0], datetime):
                continue
            month = row[0].date().replace(day=1)
            if not start <= month <= end:
                continue
            if month in seen:
                raise ValueError(f"Duplicate DGEC month: {month}")
            seen.add(month)
            prices = {}
            for column, grade in enumerate(SOURCE_GRADES, 2):
                if row[column] in (None, "", "..", "NA", "N/A"):
                    continue
                value = Decimal(str(row[column]))
                if not value.is_finite() or value <= 0:
                    raise ValueError(f"Invalid gasoline price: {month}")
                prices[grade] = value

            components = {
                grade: prices[grade] for grade in SOURCE_GRADES[:2] if grade in prices
            }
            if len(components) == 2:
                flag = "equal_weight_mean"
            elif components:
                flag = "single_grade_fallback"
            else:
                flag = "both_grades_missing"
            weight = Decimal("1") / len(components) if components else Decimal("0")
            regular = (
                sum(components.values(), Decimal("0")) * weight
                if components
                else None
            )
            quality.append(
                {
                    "series_id": REGULAR_SERIES_ID,
                    "month": month,
                    "quality_flag": flag,
                    "component_prices": {
                        grade: prices.get(grade) for grade in SOURCE_GRADES[:2]
                    },
                    "weights": {
                        grade: weight if grade in components else Decimal("0")
                        for grade in SOURCE_GRADES[:2]
                    },
                }
            )
            monthly_prices = {
                REGULAR_SERIES_ID: regular,
                PREMIUM_SERIES_ID: prices.get("Super SP98"),
            }
            for series_id, value in monthly_prices.items():
                if value is None:
                    continue
                observations.append(
                    {
                        "series_id": series_id,
                        "month": month,
                        "value": value,
                        "source_updated_at": source_updated_at,
                        "fetched_at": fetched_at,
                    }
                )
        observations.sort(key=lambda row: (row["series_id"], row["month"]))
        return observations, quality
    finally:
        book.close()


def process_fr_gasoline(export_csv=False, run_id=None):
    """Read run_id and return three record lists; export CSVs if requested."""
    run_dir, manifest = read_run(RAW_DIR, run_id)
    start = date.fromisoformat(manifest["start_month"] + "-01")
    end = date.fromisoformat(manifest["end_month"] + "-01")
    sources, series = prepare_metadata()
    observations, quality = parse_gasoline(
        run_dir / "gasoline.xlsx",
        manifest["files"]["gasoline.xlsx"],
        start,
        end,
    )
    result = {
        "data_sources": sources,
        "price_series": series,
        "price_observations": observations,
    }
    if export_csv:
        export_tables(OUTPUT_DIR, result, manifest, quality)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-csv", action="store_true")
    parser.add_argument("--run-id", default=None)
    args = parser.parse_args()

    result = process_fr_gasoline(export_csv=args.export_csv, run_id=args.run_id)
    for table, records in result.items():
        print(f"{table}: {len(records)} records")
    if args.export_csv:
        print(f"CSV directory: {OUTPUT_DIR}")
