"""Compare monthly prices on a fixed base or across a common window."""

from datetime import date

import pandas as pd


BASE_MONTH = pd.Timestamp("2022-01-01")
PRICE_COLUMNS = ["series_id", "month", "value"]


def _monthly_prices(records):
    """Normalize CSV or SQL observations and require unique series/month pairs."""
    frame = pd.DataFrame(records)
    if frame.empty:
        raise ValueError("No monthly price observations were provided.")
    missing_columns = sorted(set(PRICE_COLUMNS).difference(frame.columns))
    if missing_columns:
        raise ValueError("Missing price columns: " + ", ".join(missing_columns))

    prices = frame[PRICE_COLUMNS].copy()
    if prices["series_id"].isna().any() or prices["series_id"].eq("").any():
        raise ValueError("Every price observation must have a series ID.")
    prices["month"] = pd.to_datetime(prices["month"], format="mixed").dt.normalize()
    if not prices["month"].dt.is_month_start.all():
        raise ValueError("Monthly observations must be dated on the first day.")
    if prices.duplicated(["series_id", "month"]).any():
        raise ValueError("Duplicate series/month observations.")

    prices["value"] = pd.to_numeric(prices["value"], errors="raise").astype(float)
    if prices["value"].isin([float("inf"), -float("inf")]).any():
        raise ValueError("Monthly prices must be finite.")
    return prices


def _month_range(start_month, end_month):
    """Parse and validate an inclusive pair of YYYY-MM dates."""
    try:
        start = pd.Timestamp(date.fromisoformat(f"{start_month}-01"))
        end = pd.Timestamp(date.fromisoformat(f"{end_month}-01"))
    except ValueError:
        raise ValueError("Use YYYY-MM for both months.") from None
    if start > end:
        raise ValueError("Starting month must not be later than ending month.")
    return start, end


def calculate_fixed_base(records, start_month, end_month):
    """Return the displayed observations indexed to January 2022 per series.

    Input records must include each series' base month even if it falls outside
    the inclusive YYYY-MM display range. Missing or zero bases raise an error.
    """
    start, end = _month_range(start_month, end_month)
    prices = _monthly_prices(records)
    bases = (
        prices.loc[prices["month"].eq(BASE_MONTH)]
        .set_index("series_id")["value"]
        .reindex(prices["series_id"].unique())
    )
    invalid_bases = bases.index[bases.isna() | bases.eq(0)]
    if len(invalid_bases):
        raise ValueError(
            "January 2022 base value is missing or zero for: "
            + ", ".join(sorted(invalid_bases))
        )

    result = prices.loc[prices["month"].between(start, end)].copy()
    if result.empty:
        raise ValueError("No observations in the selected display range.")
    result["base_month"] = BASE_MONTH
    result["base_value"] = result["series_id"].map(bases)
    result["index_value"] = result["value"].div(result["base_value"]).mul(100)
    return result.sort_values(["series_id", "month"], ignore_index=True)


def calculate_window_change(records, start_month, end_month):
    """Return each series' endpoint change in percent and its availability status.

    The exact YYYY-MM endpoints are used. Interior months are not needed.
    """
    start, end = _month_range(start_month, end_month)
    prices = _monthly_prices(records)
    endpoints = pd.DatetimeIndex([start, end]).unique()
    selected = prices.loc[prices["month"].isin(endpoints)]
    values = selected.pivot(index="series_id", columns="month", values="value")
    values = values.reindex(index=prices["series_id"].unique(), columns=endpoints)
    start_values = values[start]
    end_values = values[end]

    status = (
        pd.Series("ok", index=values.index)
        .mask(end_values.isna(), "missing_end")
        .mask(start_values.eq(0), "zero_start")
        .mask(start_values.isna(), "missing_start")
    )
    change_pct = end_values.div(start_values.where(status.eq("ok"))).sub(1).mul(100)
    return (
        pd.DataFrame(
            {
                "start_month": start,
                "end_month": end,
                "start_value": start_values,
                "end_value": end_values,
                "change_pct": change_pct,
                "status": status,
            }
        )
        .sort_index()
        .reset_index()
    )
