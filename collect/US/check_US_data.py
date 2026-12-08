"""Report coverage and check the U.S. four-table output, entirely offline."""

import argparse
import json
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal

from ._common import TABLE_FIELDS, month_range, run_manifest, save_json
from .collect_US_derivatives_C1_C2_C3_C4 import RAW_DIR as GAS_DIR
from .collect_US_gasoline import GRADES, TAX_HISTORY_URL
from .collect_US_gasoline import RAW_DIR as GASOLINE_DIR
from .collect_US_crude_oil_Brent import BRENT_CODE
from .collect_US_crude_oil_Brent import RAW_DIR as OIL_DIR
from .process_US_derivatives_C1_C2_C3_C4 import (
    process_us_derivatives_c1_c2_c3_c4,
    read_us_derivatives,
)
from .process_US_gasoline import (
    ESTIMATE_PRICE_TYPE,
    LITRES_PER_US_GALLON,
    RETAIL_PRICE_TYPE,
    process_us_gasoline,
)
from .process_US_crude_oil_Brent import process_us_crude_oil_brent, read_brent_history


def series_coverage(result, manifest, gas_audit=()):
    """Validate metadata and observations, then summarize monthly coverage."""
    if set(result) != set(TABLE_FIELDS):
        raise ValueError("Unexpected three-table U.S. result.")
    for table, rows in result.items():
        for row in rows:
            if set(row) != set(TABLE_FIELDS[table]):
                raise ValueError(f"Unexpected fields in {table}.")

    window = set(month_range(manifest["start_month"], manifest["end_month"]))
    sources = {row["source_id"] for row in result["data_sources"]}
    metadata = {row["series_id"]: row for row in result["price_series"]}
    if len(sources) != len(result["data_sources"]) or len(metadata) != len(
        result["price_series"]
    ):
        raise ValueError("Duplicate source or series key.")
    if any(row["source_id"] not in sources for row in metadata.values()):
        raise ValueError("Unknown source in series metadata.")
    observations = defaultdict(set)
    for row in result["price_observations"]:
        series_id, month, value = row["series_id"], row["month"], row["value"]
        if series_id not in metadata or type(month) is not date or month not in window:
            raise ValueError(f"Unexpected observation key: {series_id}, {month}")
        if month in observations[series_id]:
            raise ValueError(f"Duplicate observation: {series_id}, {month}")
        if not isinstance(value, Decimal) or not value.is_finite():
            raise ValueError(f"Invalid observation value: {series_id}, {month}")
        for key in ("source_updated_at", "fetched_at"):
            timestamp = row[key]
            if key == "source_updated_at" and timestamp is None:
                continue
            if not isinstance(timestamp, datetime) or timestamp.utcoffset() is None:
                raise ValueError(f"Expected timezone-aware datetime for {key}.")
        observations[series_id].add(month)

    audit_by_series = defaultdict(dict)
    for row in gas_audit:
        series_id, month = row["series_id"], row["month"]
        if month in audit_by_series[series_id]:
            raise ValueError(f"Duplicate gas audit row: {series_id}, {month}")
        audit_by_series[series_id][month] = row

    rows = []
    for series_id, meta in metadata.items():
        observed = sorted(observations[series_id])
        missing = sorted(window - set(observed))
        details = audit_by_series[series_id]
        if gas_audit and (
            set(details) != window
            or {m for m, row in details.items() if row["issue"]} != set(missing)
        ):
            raise ValueError(f"Inconsistent gas audit for {series_id}.")
        record = {
            "series_id": series_id,
            "series_name": meta["series_name"],
            "source_series_id": meta["source_series_id"],
            "unit": f"{meta['currency']}/{meta['unit']}",
            "valid_months": len(observed),
            "requested_months": len(window),
            "first_month": observed[0].strftime("%Y-%m") if observed else None,
            "last_month": observed[-1].strftime("%Y-%m") if observed else None,
            "missing_months": [month.strftime("%Y-%m") for month in missing],
        }
        if gas_audit:
            record["missing_by_reason"] = dict(
                Counter(details[m]["issue"] for m in missing)
            )
            record["missing_reasons_by_month"] = {
                m.strftime("%Y-%m"): details[m]["issue"] for m in missing
            }
            record["observed_months_with_estimated_net_weight"] = sum(
                details[m]["net_weight_estimated"] for m in observed
            )
        if meta["product"] == "gasoline":
            record.update(
                original_grade=meta["original_grade"], price_type=meta["price_type"]
            )
        rows.append(record)
    return rows


def check_us_gasoline(run_id=None):
    """Check all saved gasoline grades, tax variants, and their coverage."""
    manifest = run_manifest(GASOLINE_DIR, run_id)
    result = process_us_gasoline(run_id=manifest["run_id"])
    coverage = series_coverage(result, manifest)
    expected = {
        (grade, price_type)
        for grade, _ in GRADES.values()
        for price_type in (RETAIL_PRICE_TYPE, ESTIMATE_PRICE_TYPE)
    }
    actual = {(row["original_grade"], row["price_type"]) for row in coverage}
    if actual != expected or len(coverage) != len(expected):
        raise ValueError("Missing or duplicate gasoline grade and tax treatment.")

    keys = {
        row["series_id"]: (row["original_grade"], row["price_type"]) for row in coverage
    }
    values = defaultdict(dict)
    for row in result["price_observations"]:
        values[keys[row["series_id"]]][row["month"]] = row["value"]
    tax_by_month = {}
    for grade, _ in GRADES.values():
        retail = values[(grade, RETAIL_PRICE_TYPE)]
        estimated = values[(grade, ESTIMATE_PRICE_TYPE)]
        for month, value in estimated.items():
            if month not in retail or not 0 < value <= retail[month]:
                raise ValueError(
                    f"Invalid gasoline pre-tax estimate for {grade}, {month}."
                )
            tax = retail[month] - value
            if tax_by_month.setdefault(month, tax) != tax:
                raise ValueError(f"Inconsistent per-gallon estimated tax for {month}.")
    return {
        "run_id": manifest["run_id"],
        "run_status": manifest["status"],
        "start_month": manifest["start_month"],
        "end_month": manifest["end_month"],
        "series": coverage,
        "tax_component_source": TAX_HISTORY_URL,
        "litres_per_us_gallon": str(LITRES_PER_US_GALLON),
    }


def check_us_data(
    gas_run_id=None, oil_run_id=None, gasoline_run_id=None, energy_run_id=None
):
    """Check saved imports and Brent, with optional gasoline and benchmark runs."""
    gas = run_manifest(GAS_DIR, gas_run_id, allow_explicit_partial=True)
    oil = run_manifest(OIL_DIR, oil_run_id)
    _, audit = read_us_derivatives(gas["run_id"])

    reports = {}
    for name, manifest, processor, details in (
        ("gas", gas, process_us_derivatives_c1_c2_c3_c4, audit),
        ("oil", oil, process_us_crude_oil_brent, ()),
    ):
        reports[name] = {
            "run_id": manifest["run_id"],
            "run_status": manifest["status"],
            "start_month": manifest["start_month"],
            "end_month": manifest["end_month"],
            "series": series_coverage(
                processor(run_id=manifest["run_id"]), manifest, details
            ),
        }

    _, release_date, _ = read_brent_history(oil)
    reports["oil"]["source_release_dates_eia"] = {BRENT_CODE: release_date}
    if gasoline_run_id is not None:
        reports["gasoline"] = check_us_gasoline(gasoline_run_id)
    if energy_run_id is not None:
        from .collect_US_crude_oil_WTI_and_natural_gas import RAW_DIR as ENERGY_DIR
        from .process_US_crude_oil_WTI_and_natural_gas import (
            process_us_crude_oil_wti_and_natural_gas,
        )

        energy = run_manifest(ENERGY_DIR, energy_run_id)
        reports["energy"] = {
            "run_id": energy["run_id"],
            "run_status": energy["status"],
            "start_month": energy["start_month"],
            "end_month": energy["end_month"],
            "series": series_coverage(
                process_us_crude_oil_wti_and_natural_gas(run_id=energy["run_id"]),
                energy,
            ),
        }
    return reports


if __name__ == "__main__":
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gas-run-id")
    parser.add_argument("--oil-run-id")
    parser.add_argument("--gasoline-run-id")
    parser.add_argument(
        "--energy-run-id", help="Include the main-branch WTI and Henry Hub run."
    )
    parser.add_argument("--gasoline-only", action="store_true")
    parser.add_argument(
        "--json", type=Path, help="Also save the report to this JSON file."
    )
    args = parser.parse_args()
    if args.gasoline_only:
        report = {"gasoline": check_us_gasoline(args.gasoline_run_id)}
    else:
        report = check_us_data(
            args.gas_run_id, args.oil_run_id, args.gasoline_run_id, args.energy_run_id
        )
    if args.json is not None:
        save_json(args.json, report)
    print(json.dumps(report, indent=2, ensure_ascii=False))
