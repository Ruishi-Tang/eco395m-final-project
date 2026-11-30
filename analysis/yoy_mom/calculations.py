"""Calculate percentage changes from the team's calendar-matched SQL results."""

import pandas as pd

from database.initialize_database import create_database_engine
from database.query_data import query_prices


SERIES_IDS = (
    "MCOILBRENTEU",
    "PCU3241103241101",
    "WPU02",
    "WPU071201",
    "PCU3256113256114",
    "WPU06751501",
    "WPU0614",
)
LABELS = {
    "MCOILBRENTEU": "Brent crude oil",
    "PCU3241103241101": "Gasoline PPI",
    "WPU02": "Processed foods and feeds PPI",
    "WPU071201": "Tires PPI",
    "PCU3256113256114": "Household detergents PPI",
    "WPU06751501": "Other cosmetics and toiletries PPI",
    "WPU0614": "Basic organic chemicals PPI (supplementary)",
}


def calculate_changes(records):
    """Return SQL rows with MoM/YoY percentages and explicit unavailable reasons."""
    frame = pd.DataFrame(records).copy()
    if frame.empty:
        raise ValueError("The database query returned no observations.")
    frame["month"] = pd.to_datetime(frame["month"])
    if frame.duplicated(["series_id", "month"]).any():
        raise ValueError("Duplicate series/month observations in query results.")
    if not frame["month"].dt.is_month_start.all():
        raise ValueError("Monthly observations must be dated on the first day.")
    for column in ("value", "previous_month_value", "previous_year_value"):
        frame[column] = pd.to_numeric(frame[column], errors="raise").astype(float)
        if frame[column].isin([float("inf"), -float("inf")]).any():
            raise ValueError(f"Non-finite numeric input in {column}.")

    for metric, column in (
        ("mom", "previous_month_value"),
        ("yoy", "previous_year_value"),
    ):
        prior = frame[column]
        usable = frame["value"].notna() & prior.notna() & prior.ne(0)
        frame[f"{metric}_pct"] = (frame["value"] / prior.where(usable) - 1) * 100
        frame[f"{metric}_status"] = (
            pd.Series("ok", index=frame.index)
            .mask(prior.isna(), "missing_previous")
            .mask(prior.eq(0), "zero_previous")
            .mask(frame["value"].isna(), "missing_current")
        )
    frame["scope"] = frame["series_id"].map(
        lambda series_id: "supplementary" if series_id == "WPU0614" else "core"
    )
    return frame.sort_values(["series_id", "month"]).reset_index(drop=True)


def summarize_coverage(changes, series_ids, start_month, end_month):
    """Report requested versus observed calendar months and usable changes."""
    expected = pd.date_range(start_month, end_month, freq="MS")
    rows = []
    for series_id in series_ids:
        subset = changes.loc[changes["series_id"].eq(series_id)]
        missing = expected.difference(pd.DatetimeIndex(subset["month"]))
        rows.append({
            "series_id": series_id,
            "expected_months": len(expected),
            "observed_months": len(subset),
            "missing_months": ";".join(missing.strftime("%Y-%m")),
            "valid_mom": int(subset["mom_pct"].notna().sum()),
            "valid_yoy": int(subset["yoy_pct"].notna().sum()),
        })
    return pd.DataFrame(rows)


def summarize_changes(changes):
    """Summarize each calendar year's available monthly percentage changes."""
    rows = []
    for (series_id, year), subset in changes.groupby(
        ["series_id", changes["month"].dt.year], sort=True
    ):
        december = subset.loc[subset["month"].dt.month.eq(12), "yoy_pct"]
        rows.append({
            "series_id": series_id,
            "series_name": subset["series_name"].iloc[0],
            "scope": subset["scope"].iloc[0],
            "year": year,
            "n_mom": subset["mom_pct"].count(),
            "n_yoy": subset["yoy_pct"].count(),
            "mean_mom_pct": subset["mom_pct"].mean(),
            "mean_yoy_pct": subset["yoy_pct"].mean(),
            "min_mom_pct": subset["mom_pct"].min(),
            "max_mom_pct": subset["mom_pct"].max(),
            "december_yoy_pct": december.iloc[0] if len(december) else float("nan"),
        })
    return pd.DataFrame(rows)


def load_changes(series_ids, start_month, end_month):
    """Query selected PostgreSQL prices read-only and return calendar-matched rates."""
    engine = create_database_engine().execution_options(postgresql_readonly=True)
    try:
        records = query_prices(series_ids, start_month, end_month, engine=engine)
    finally:
        engine.dispose()
    returned_series = {row["series_id"] for row in records}
    missing_series = sorted(set(series_ids) - returned_series)
    if missing_series:
        raise ValueError(
            "No observations in the selected period for requested series: "
            + ", ".join(missing_series)
        )
    return calculate_changes(records)
