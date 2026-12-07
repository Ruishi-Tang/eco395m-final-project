"""Process archived U.S. import values and net weights offline."""

import argparse
import json
from datetime import datetime
from decimal import Decimal

from ._common import (
    OUTPUT_ROOT,
    month_range,
    observation,
    read_json,
    result_records,
    run_manifest,
    series_record,
)
from .collect_US_gas_derivatives_C1_C2_C3_C4 import (
    ETHANE_CODE,
    KINDS,
    PRODUCTS,
    RAW_DIR,
    SOURCE_ID,
    SOURCE_URL,
)


def nonnegative_decimal(value):
    """Parse a nonnegative finite trade input or return None for missing data."""
    if value is None or value == "":
        return None
    number = Decimal(str(value))
    if number.is_finite() and number >= 0:
        return number
    return None


def import_value_and_weight(rows):
    """Use all usable lines; do not calculate a price for only part of a month."""
    if not rows:
        return None, "source_returned_no_rows"

    cif_total = Decimal(0)
    net_total = Decimal(0)
    for row in rows:
        cif = nonnegative_decimal(row.get("cifvalue"))
        net = nonnegative_decimal(row.get("netWgt"))
        if cif == 0 and net == 0:
            continue  # A zero-activity line contributes to neither total.
        if not cif or not net:
            return None, "missing_or_nonpositive_cif_or_net_weight"
        cif_total += cif
        net_total += net
    if net_total == 0:
        return None, "source_rows_with_zero_activity"
    return (cif_total, net_total), None


def read_snapshot(item):
    """Validate and read the saved U.S. import rows for one request."""
    snapshot = read_json(RAW_DIR / item["path"])
    if snapshot["period"] != item["period"] or snapshot["kind"] != item["kind"]:
        raise ValueError(f"Snapshot and manifest disagree: {item['path']}")
    payload = json.loads(snapshot["response_text"], parse_float=Decimal)
    if payload.get("error") or payload.get("count") != len(payload["data"]):
        raise ValueError(f"Invalid stored Comtrade response: {item['path']}")
    for row in payload["data"]:
        if (str(row["period"]), row["reporterCode"], row["flowCode"]) != (
            item["period"],
            842,
            "M",
        ):
            raise ValueError(f"Unexpected trade record scope: {item['path']}")
    return payload["data"], datetime.fromisoformat(snapshot["fetched_at"])


def group_rows(rows, kind):
    """Group valid World totals or tariff-line detail by commodity."""
    if kind == "ethane_tariffline":
        if len(rows) >= 500:
            return {ETHANE_CODE: []}, "tariffline_preview_limit"
        for row in rows:
            if str(row["cmdCode"]) != ETHANE_CODE or int(row["partnerCode"]) <= 0:
                raise ValueError("Unexpected ethane tariff line or partner.")
            # The U.S. tariffline observations used here have unclassified secondary
            # dimensions. Mixed detail/subtotal dimensions could double-count trade.
            if tuple(
                str(row[name]) for name in ("partner2Code", "customsCode", "motCode")
            ) != ("-1", "-1", "-1"):
                return {ETHANE_CODE: []}, "unexpected_tariffline_breakdown"
        return {ETHANE_CODE: rows}, None

    grouped = {code: [] for code in PRODUCTS if code != ETHANE_CODE}
    for row in rows:
        code = str(row["cmdCode"])
        dimensions = (
            row["partnerCode"],
            row["partner2Code"],
            row["customsCode"],
            row["motCode"],
        )
        if code not in grouped or dimensions != (0, 0, "C00", 0):
            raise ValueError("Unexpected Comtrade product or World-total dimensions.")
        if grouped[code]:
            raise ValueError(f"Duplicate World total for {code}, {row['period']}.")
        grouped[code].append(row)
    return grouped, None


def read_us_gas_derivatives(run_id=None):
    """Read one run and retain details for the standalone availability report."""
    manifest = run_manifest(RAW_DIR, run_id, allow_explicit_partial=True)
    months = month_range(manifest["start_month"], manifest["end_month"])
    expected = {(month.strftime("%Y%m"), kind) for month in months for kind in KINDS}
    actual = {(item["period"], item["kind"]) for item in manifest["snapshots"]}
    missing_requests = manifest.get("missing_requests", [])
    missing = {(item["period"], item["kind"]) for item in missing_requests}
    if (
        actual | missing != expected
        or actual & missing
        or len(actual) != len(manifest["snapshots"])
        or len(missing) != len(missing_requests)
        or (missing and manifest["status"] != "partial")
    ):
        raise ValueError(
            "The manifest must account for each month and response type once."
        )

    observations = []
    audit = []
    for period, kind in sorted(missing):
        month = datetime.strptime(period, "%Y%m").date()
        for code, (series_id, _, _, _) in PRODUCTS.items():
            if (code == ETHANE_CODE) == (kind == "ethane_tariffline"):
                audit.append(
                    {
                        "series_id": series_id,
                        "month": month,
                        "issue": "response_not_fetched",
                        "net_weight_estimated": False,
                    }
                )
    for item in manifest["snapshots"]:
        rows, fetched_at = read_snapshot(item)
        by_product, scope_issue = group_rows(rows, item["kind"])
        month = datetime.strptime(item["period"], "%Y%m").date()
        for code, records in by_product.items():
            series_id = PRODUCTS[code][0]
            inputs, issue = import_value_and_weight(records)
            audit.append(
                {
                    "series_id": series_id,
                    "month": month,
                    "issue": scope_issue or issue,
                    "net_weight_estimated": any(
                        row.get("isNetWgtEstimated") is True for row in records
                    ),
                }
            )
            if inputs is not None:
                cif, net = inputs
                observations.append(
                    observation(series_id, month, cif / net, fetched_at)
                )

    return observations, audit


def process_us_gas_derivatives_c1_c2_c3_c4(export_csv=False, run_id=None):
    """Read saved import observations and return the three project datasets."""
    sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": "United Nations Comtrade",
            "source_url": SOURCE_URL,
            "access_method": "api",
        }
    ]
    series = [
        series_record(
            series_id,
            name,
            SOURCE_ID,
            code,
            "GAS",
            product,
            "kg",
            "import_unit_value",
            carbon_group=carbon_group,
        )
        for code, (series_id, name, product, carbon_group) in PRODUCTS.items()
    ]
    observations, _ = read_us_gas_derivatives(run_id)
    return result_records(
        sources, series, observations, OUTPUT_ROOT / "gas", export_csv
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-csv", action="store_true")
    parser.add_argument("--run-id")
    args = parser.parse_args()
    for table, rows in process_us_gas_derivatives_c1_c2_c3_c4(
        args.export_csv, args.run_id
    ).items():
        print(f"{table}: {len(rows)} records")
