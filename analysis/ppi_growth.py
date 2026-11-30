"""Compare pre-event and post-event monthly PPI growth."""

from database.query_data import query_prices

from math import isfinite

from statistics import mean

import csv

from pathlib import Path


PRODUCTS = {
    "WPU02": "Processed foods and feeds",
    "WPU071201": "Tires",
    "PCU3256113256114": "Household detergents",
    "WPU06751501": "Other cosmetics and toilet preparations",
}

WINDOWS = {
    "Pre-event": ("2021-02", "2022-01"),
    "Post-event": ("2022-03", "2023-02"),
}


def fetch_window_prices():
    """Return price records by window using the configured products and dates."""
    return {
        window: query_prices(
            series_ids=list(PRODUCTS),
            start_month=start,
            end_month=end,
        )
        for window, (start, end) in WINDOWS.items()
    }


def monthly_growth(current, previous):
    """Calculate monthly growth (%) from two prices; return None if invalid."""
    # Keep unavailable changes missing rather than replacing them with zero.
    if current is None or previous is None:
        return None

    current, previous = float(current), float(previous)
    if not (isfinite(current) and isfinite(previous)) or previous == 0:
        return None

    growth = (current / previous - 1) * 100
    return growth if isfinite(growth) else None


def summarize_growth(window_prices):
    """Return product/window averages and coverage counts from price records."""
    summary = []

    for window, records in window_prices.items():
        start, end = WINDOWS[window]
        start_year, start_month = map(int, start.split("-"))
        end_year, end_month = map(int, end.split("-"))

        # Consecutive month numbers handle windows that cross calendar years.
        expected = set(range(
            start_year * 12 + start_month - 1,
            end_year * 12 + end_month,
        ))

        for series_id, name in PRODUCTS.items():
            rows = [r for r in records if r["series_id"] == series_id]
            months = [
                r["month"].year * 12 + r["month"].month - 1
                for r in rows
            ]
            if len(months) != len(set(months)):
                raise ValueError(f"{window}, {series_id}: duplicate months")
            if set(months) - expected:
                raise ValueError(f"{window}, {series_id}: unexpected months")

            growth = [
                monthly_growth(r["value"], r["previous_month_value"])
                for r in rows
            ]
            valid = [g for g in growth if g is not None]
            complete = set(months) == expected and len(valid) == len(expected)

            # Publish an average only when the full window is valid.
            summary.append({
                "series_id": series_id,
                "product": name,
                "window": window,
                "average_monthly_growth_pct": mean(valid) if complete else None,
                "valid_count": len(valid),
                "expected_count": len(expected),
                "missing_month_count": len(expected - set(months)),
            })

    return summary


def save_summary(summary, output_path):
    """Write summary records to a CSV at the supplied Path."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)


def main():
    """Take no arguments; print product/window averages and coverage counts."""
    summary = summarize_growth(fetch_window_prices())
    output_path = Path("outputs") / "ppi_growth_summary.csv"
    save_summary(summary, output_path)
    print(f"Saved: {output_path}")

    for row in summary:
        average = row["average_monthly_growth_pct"]
        result = f"{average:.4f}%" if average is not None else "incomplete"
        print(
            f"{row['window']} | {row['product']} | "
            f"average={result} | "
            f"valid={row['valid_count']}/{row['expected_count']} | "
            f"missing months={row['missing_month_count']}"
        )


if __name__ == "__main__":
    main()

