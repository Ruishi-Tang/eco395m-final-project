"""Scatterplots of same-month price changes."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from analysis.yoy_mom.calculations import LABELS, SERIES_IDS


def plot_correlations(changes, correlations, path):
    """Save MoM scatterplots, using year colors to reveal sample composition."""
    benchmark = "MCOILBRENTEU"
    wide = changes.pivot(index="month", columns="series_id", values="mom_pct")
    targets = [item for item in SERIES_IDS if item != benchmark and item in wide]
    figure, axes = plt.subplots(
        (len(targets) + 1) // 2, 2, figsize=(12, 3 * ((len(targets) + 1) // 2) + 1),
        squeeze=False,
    )
    stats = correlations.loc[correlations["metric"].eq("mom_pct")].set_index("series_id")
    years = sorted(wide.index.year.unique())
    palette = plt.get_cmap("tab10")
    colors = {year: palette(index % 10) for index, year in enumerate(years)}
    legend_items = {}
    for axis, series_id in zip(axes.flat, targets):
        pair = wide[[benchmark, series_id]].dropna()
        for year, subset in pair.groupby(pair.index.year):
            points = axis.scatter(
                subset[benchmark], subset[series_id], label=str(year),
                color=colors[year], s=30, alpha=0.85,
            )
            legend_items[year] = points
        result = stats.loc[series_id]
        axis.set_title(
            f"{LABELS[series_id]}\nPearson r = {result['pearson_r']:.3f}; "
            f"n = {int(result['n_pairs'])}", fontsize=10,
        )
        axis.axhline(0, color="#8d969d", linewidth=0.7)
        axis.axvline(0, color="#8d969d", linewidth=0.7)
        axis.set_xlabel("Brent MoM (%)")
        axis.set_ylabel("Product MoM (%)")
        axis.spines[["top", "right"]].set_visible(False)
        axis.grid(alpha=0.15)
    for axis in list(axes.flat)[len(targets):]:
        axis.set_visible(False)
    if legend_items:
        legend_years = sorted(legend_items)
        figure.legend(
            [legend_items[year] for year in legend_years],
            [str(year) for year in legend_years], loc="upper center",
            bbox_to_anchor=(0.5, 0.95), ncol=len(legend_years), frameon=False,
        )
    figure.suptitle("Oil and downstream prices: same-month changes", fontsize=16)
    figure.text(
        0.5, 0.015,
        "Source: project PostgreSQL; monthly pairs, not seasonally adjusted.\n"
        "Panels use separate vertical scales. Correlation does not identify causation.",
        ha="center", fontsize=9,
    )
    figure.tight_layout(rect=(0, 0.06, 1, 0.92))
    figure.savefig(path, dpi=160)
    plt.close(figure)
