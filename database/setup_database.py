import argparse

from collect.process_all import process_all
from collect.collect_exchange_rates import get_nzd_monthly_rates
from database.initialize_database import create_database_engine
from database.create_tables import create_tables
from database.create_views import create_views
from database.load_data import load_data


def setup_database(fx_run_id=None):
    """Process saved prices, obtain monthly FX, and load PostgreSQL."""
    result = process_all()
    sources = result["data_sources"]
    series = result["price_series"]
    mapping = result["gasoline_grade_mapping"]
    observations = result["price_observations"]

    currency_by_series = {
        row["series_id"]: row["currency"] for row in series
    }
    # Report currencies whose FX collector is not configured yet.
    unsupported = set(currency_by_series.values()) - {"NZD", "USD"}
    if unsupported:
        raise ValueError(
            "FX collection is not yet configured for: "
            + ", ".join(sorted(unsupported))
        )

    nzd_months = sorted({
        row["month"] for row in observations
        if currency_by_series[row["series_id"]] == "NZD"
    })
    fx_sources, exchange_rates = get_nzd_monthly_rates(
        months=nzd_months, run_id=fx_run_id,
    )

    sources_by_id = {row["source_id"]: row for row in sources}
    for source in fx_sources:
        source_id = source["source_id"]
        existing = sources_by_id.get(source_id)
        # Do not silently overwrite conflicting source metadata.
        if existing is not None and existing != source:
            raise ValueError(f"Conflicting source metadata: {source_id}")
        sources_by_id[source_id] = source

    engine = create_database_engine()
    try:
        create_tables(engine)
        load_data(
            engine=engine,
            data_sources=list(sources_by_id.values()),
            price_series=series,
            price_observations=observations,
            gasoline_grade_mapping=mapping,
            exchange_rates=exchange_rates,
        )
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
        "--fx-run-id", default=None,
        help="Reuse a saved FX snapshot instead of calling the API.",
    )
    args = parser.parse_args()
    setup_database(fx_run_id=args.fx_run_id)
