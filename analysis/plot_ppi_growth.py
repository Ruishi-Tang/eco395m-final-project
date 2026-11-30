"""Plot pre-event and post-event average monthly PPI growth."""

from math import isfinite
from pathlib import Path
from textwrap import fill

import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

from analysis.ppi_growth import (
    PRODUCTS,
    WINDOWS,
    fetch_window_prices,
    save_summary,
    summarize_growth,
)


def plot_growth(summary):
    """Return a horizontal comparison figure from product/window summaries."""
    lookup = {
        (r["series_id"], r["window"]): r["average_monthly_growth_pct"]
        for r in summary
    }
    fig, ax = plt.subplots(figsize=(12, 7))
    fig.subplots_adjust(left=0.32, right=0.95, top=0.73, bottom=0.10)
    height = 0.28

    for index, (window, dates) in enumerate(WINDOWS.items()):
        positions = [
            y + (index - 0.5) * 0.36 for y in range(len(PRODUCTS))
        ]
        values = [lookup.get((series_id, window)) for series_id in PRODUCTS]

        # Keep incomplete results as gaps rather than zero-length bars.
        widths = [v if v is not None else float("nan") for v in values]
        bars = ax.barh(
            positions,
            widths,
            height=height,
            color=("#80A7C1", "#E77C4F")[index],
            label=f"{window}: {dates[0]} to {dates[1]}",
        )
        ax.bar_label(
            bars,
            labels=[f"{v:.2f}%" if isfinite(v) else "" for v in widths],
            padding=7,
            fontsize=12,
            color="#243750",
        )

        for y, value in zip(positions, widths):
            if not isfinite(value):
                ax.text(
                    0.02, y, "Incomplete",
                    va="center",
                    transform=ax.get_yaxis_transform(),
                )

    ax.set_yticks(
        range(len(PRODUCTS)),
        [fill(name, width=26) for name in PRODUCTS.values()],
        fontsize=12,
        color="#243750",
    )
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(PercentFormatter(xmax=100))
    ax.set_xlabel("Average monthly PPI change (%)")
    ax.set_axisbelow(True)
    ax.grid(axis="x", color="#DDE3EB")
    ax.spines[["top", "right", "left", "bottom"]].set_visible(False)
    ax.tick_params(axis="both", length=0)
    ax.axvline(0, color="#DDE3EB", linewidth=1)
    ax.margins(x=0.16, y=0.12)

    fig.text(
        0.04, 0.94, "Average monthly PPI growth before and after February 2022",
        fontsize=20, weight="bold", color="#192D49",
    )
    fig.text(
        0.04, 0.88, "U.S. Producer Price Index (PPI) | 12 months per window",
        fontsize=13, color="#536580",
    )
    fig.legend(
        *ax.get_legend_handles_labels(),
        loc="upper left",
        bbox_to_anchor=(0.04, 0.84),
        ncol=2,
        frameon=False,
        fontsize=11,
    )
    return fig


def main():
    """Query prices, calculate summaries, and save the CSV and chart."""
    summary = summarize_growth(fetch_window_prices())
    output_dir = Path("outputs")
    save_summary(summary, output_dir / "ppi_growth_summary.csv")

    fig = plot_growth(summary)
    output_path = output_dir / "ppi_growth_comparison.png"
    fig.savefig(output_path, dpi=300)
    plt.close(fig)
    print(f"Saved: {output_path}")


if __name__ == "__main__":
    main()