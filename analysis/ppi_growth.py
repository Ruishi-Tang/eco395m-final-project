"""Compare pre-event and post-event monthly PPI growth."""

from database.query_data import query_prices

from math import isfinite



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


def main():
    """Take no arguments; print coverage and sample monthly growth calculations."""
    for window, records in fetch_window_prices().items():
        print(f"\n{window}: {len(records)} records")

        for series_id, name in PRODUCTS.items():
            rows = [r for r in records if r["series_id"] == series_id]
            growth = [
                monthly_growth(r["value"], r["previous_month_value"])
                for r in rows
            ]
            valid_count = sum(g is not None for g in growth)
            print(f"  {name}: {len(rows)} months, {valid_count} valid changes")

            if rows:
                sample = rows[0]
                example = (
                    f"{growth[0]:.4f}%" if growth[0] is not None else "missing"
                )
                print(
                    f"    {sample['month']:%Y-%m}: "
                    f"current={sample['value']}, "
                    f"previous={sample['previous_month_value']}, growth={example}"
                )
                

if __name__ == "__main__":
    main()

