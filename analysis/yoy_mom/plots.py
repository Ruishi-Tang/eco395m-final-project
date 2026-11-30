"""Static figures for database-derived price changes."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
import pandas as pd

from analysis.yoy_mom.calculations import LABELS, SERIES_IDS


def plot_changes(changes, metric, path, start_month, end_month):
    """Save one time-series panel per product, retaining gaps in monthly data."""
    series_ids = [item for item in SERIES_IDS if item in set(changes["series_id"])]
    rows = (len(series_ids) + 1) // 2
    figure, axes = plt.subplots(rows, 2, figsize=(12, 2.5 * rows + 1), squeeze=False)
    expected = pd.date_range(start_month, end_month, freq="MS")
    for axis, series_id in zip(axes.flat, series_ids):
        values = (
            changes.loc[changes["series_id"].eq(series_id)]
            .set_index("month")[metric].reindex(expected)
        )
        color = "#a35e18" if series_id == "WPU0614" else "#245a81"
        axis.plot(values.index, values, color=color, linewidth=1.8)
        axis.axhline(0, color="#8d969d", linewidth=0.8)
        if expected.min() <= pd.Timestamp("2022-02-24") <= expected.max():
            axis.axvline(pd.Timestamp("2022-02-24"), color="#bc655d", linestyle="--")
        axis.set_title(f"{LABELS[series_id]}\nValid months: {values.count()}", fontsize=10)
        axis.yaxis.set_major_formatter(PercentFormatter(xmax=100))
        axis.xaxis.set_major_locator(mdates.YearLocator())
        axis.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        axis.grid(axis="y", alpha=0.2)
        axis.spines[["top", "right"]].set_visible(False)
    for axis in list(axes.flat)[len(series_ids):]:
        axis.set_visible(False)
    title = (
        "Year-over-year price changes"
        if metric == "yoy_pct" else "Month-over-month price changes"
    )
    figure.suptitle(f"{title} | {start_month} to {end_month}", fontsize=16)
    figure.text(
        0.5, 0.015,
        "Source: project PostgreSQL; EIA Brent and BLS non-seasonally adjusted PPIs.\n"
        "Panels use separate vertical scales. Dashed line: Feb 24, 2022 "
        "(context only; no causal inference).",
        ha="center", fontsize=9,
    )
    figure.tight_layout(rect=(0, 0.06, 1, 0.95))
    figure.savefig(path, dpi=160)
    plt.close(figure)
