import argparse

from collect.process_all import process_all

from database.initialize_database import create_database_engine
from database.create_tables import create_tables
from database.create_views import create_views
from database.load_data import load_data
from collect.collect_exchange_rates import get_nzd_monthly_rates


def setup_database(fx_run_id=None):
    """Process registered datasets, obtain NZD FX, and load PostgreSQL."""

    # 1. Process all registered datasets without exporting CSV files.
    result = process_all()

    sources = result["data_sources"]
    series = result["price_series"]
    mapping = result["gasoline_grade_mapping"]
    observations = result["price_observations"]

    # 2. Identify the original currency of each price series.
    currency_by_series = {
        row["series_id"]: row["currency"]
        for row in series
    }

    # Stop explicitly if a future country needs an unsupported FX currency.
    unsupported_currencies = (
        set(currency_by_series.values()) - {"NZD", "USD"}
    )

    if unsupported_currencies:
        raise ValueError(
            "FX collection is not yet configured for: "
            + ", ".join(sorted(unsupported_currencies))
        )

    # 3. Request FX only for months with NZD price observations.
    nzd_months = sorted(
        {
            row["month"]
            for row in observations
            if currency_by_series[row["series_id"]] == "NZD"
        }
    )

    # USD prices use a rate of one in the database view.
    fx_sources, exchange_rates = get_nzd_monthly_rates(
        months=nzd_months,
        run_id=fx_run_id,
    )

    # Merge source metadata before loading.
    sources_by_id = {
        row["source_id"]: row
        for row in sources
    }

    for source in fx_sources:
        source_id = source["source_id"]
        existing = sources_by_id.get(source_id)

        # Prevent conflicting descriptions of the same source.
        if existing is not None and existing != source:
            raise ValueError(
                f"Conflicting source metadata: {source_id}"
            )

        sources_by_id[source_id] = source

    # 4. Create the connection engine.
    engine = create_database_engine()

    try:
        # 5. Create the five database tables.
        create_tables(engine)

        # 6. Load metadata, prices, mappings, and FX in one transaction.
        load_data(
            engine=engine,
            data_sources=list(sources_by_id.values()),
            price_series=series,
            price_observations=observations,
            gasoline_grade_mapping=mapping,
            exchange_rates=exchange_rates,
        )

        # 7. Create the integrated view.
        create_views(engine)

        print("Database setup completed.")
        print(f"Data sources: {len(sources_by_id)}")
        print(f"Price series: {len(series)}")
        print(f"Gasoline grade mappings: {len(mapping)}")
        print(f"Monthly prices: {len(observations)}")
        print(f"Monthly NZD/USD rates: {len(exchange_rates)}")
        print("View: energy.v_monthly_prices")

    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--fx-run-id",
        default=None,
        help="Reuse a saved FX snapshot instead of calling the API.",
    )

    args = parser.parse_args()

    setup_database(
        fx_run_id=args.fx_run_id,
    )