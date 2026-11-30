"""Compare pre-event and post-event monthly PPI growth."""

from collections import Counter

from database.query_data import query_prices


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
    """Return database price records grouped by comparison window."""
    return {
        window: query_prices(
            series_ids=list(PRODUCTS),
            start_month=start,
            end_month=end,
        )
        for window, (start, end) in WINDOWS.items()
    }


def main():
    """Retrieve prices and display record counts for each product."""
    window_prices = fetch_window_prices()

    for window, records in window_prices.items():
        print(f"\n{window}: {len(records)} records")
        counts = Counter(record["series_id"] for record in records)

        for series_id, name in PRODUCTS.items():
            print(f"  {name}: {counts[series_id]} months")


if __name__ == "__main__":
    main()

