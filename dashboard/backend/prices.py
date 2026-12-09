"""Prepare aligned chart series; retain gaps and the requested fixed index base."""

from datetime import date
from decimal import Decimal


def parse_month(value):
    """Convert a YYYY-MM string to the first day of that month as a date."""
    year, month = map(int, value.split("-"))
    return date(year, month, 1)


def month_range(start, end):
    """Return inclusive YYYY-MM labels between bounds spanning at most 100 years."""
    first, last = parse_month(start), parse_month(end)
    if first > last:
        raise ValueError("The start month cannot be later than the end month.")
    count = (last.year - first.year) * 12 + last.month - first.month + 1
    if count > 1200:
        raise ValueError("A request can cover at most 100 years of data.")
    offset = first.year * 12 + first.month - 1
    return [
        f"{(offset + i) // 12:04d}-{(offset + i) % 12 + 1:02d}"
        for i in range(count)
    ]


def chart_data(repository, selected, start, end, mode, base_month):
    """Return aligned monthly values and warnings for selected series metadata.

    Read observations from repository between YYYY-MM start/end bounds. Use
    native prices, standardized USD prices, or an index relative to base_month;
    retain missing observations and unavailable conversions as None.
    """
    months = month_range(start, end)
    ids = [s["id"] for s in selected]
    rows = repository.prices(ids, start, end)
    observations = {(r["series_id"], r["month"].strftime("%Y-%m")): r for r in rows}
    # The base can lie outside the displayed window. Never silently rebase.
    bases = {}
    if mode == "index":
        base_rows = (
            rows
            if start <= base_month <= end
            else repository.prices(ids, base_month, base_month)
        )
        bases = {
            r["series_id"]: r["value"]
            for r in base_rows
            if r["month"].strftime("%Y-%m") == base_month
        }
    result = []
    for series in selected:
        series_id = series["id"]
        currency = (
            series["currency"]
            if mode == "native"
            else "USD" if mode == "usd" else None
        )
        unit = (
            series["unit"]
            if mode == "native"
            else series["standard_unit"] if mode == "usd" else "index"
        )
        display_unit = (
            f"{base_month.replace('-', '.')} = 100"
            if mode == "index"
            else f"{currency} / {unit or 'unsupported unit'}"
        )
        warning = None
        base = bases.get(series_id)
        if mode == "index" and (base is None or base == 0):
            warning = (
                f"The base price for {base_month} is missing or zero; "
                "the index cannot be calculated."
            )
        values = []
        for month in months:
            row = observations.get((series_id, month))
            value = None
            if row:
                if mode == "native":
                    value = row["value"]
                elif mode == "usd":
                    value = row["value_usd_standard_unit"]
                    if value is None:
                        warning = (
                            "USD prices are left blank where exchange rates "
                            "or unit conversions are unavailable."
                        )
                elif base is not None and base != 0:
                    value = row["value"] / base * Decimal(100)
            values.append(float(value) if value is not None else None)
        result.append(
            {
                "id": series_id,
                "name": series["name"],
                "country_code": series["country_code"],
                "currency": currency,
                "unit": unit,
                "display_unit": display_unit,
                "original_currency": series["currency"],
                "original_unit": series["unit"],
                "base_value": (
                    float(base) if mode == "index" and base is not None else None
                ),
                "values": values,
                "warning": warning,
            }
        )
    return {
        "months": months,
        "mode": mode,
        "base_month": base_month if mode == "index" else None,
        "series": result,
    }
