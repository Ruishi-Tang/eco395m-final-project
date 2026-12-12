from database.create_tables import create_tables
from database.create_views import create_views
from database.initialize_database import create_database_engine
from database.load_data import load_data, load_data_in_batches


def setup_database(data, runtime=None):
    """Load prepared price and FX records without collection or processing."""
    engine = create_database_engine()
    try:
        create_tables(engine)
        if runtime is not None:
            load_data_in_batches(engine, data, runtime)
            runtime.checkpoint()
        else:
            load_data(
                engine=engine,
                data_sources=data["data_sources"],
                price_series=data["price_series"],
                price_observations=data["price_observations"],
                exchange_rates=data["exchange_rates"],
                collection_progress=data.get("collection_progress"),
            )
        create_views(engine)
    finally:
        engine.dispose()
    summary = {
        "countries": data["countries"],
        "series_count": len(data["price_series"]),
        "price_count": len(data["price_observations"]),
        "fx_count": len(data["exchange_rates"]),
    }
    print("Database setup completed for: " + ", ".join(data["countries"]))
    print(
        f"Price series: {summary['series_count']}; "
        f"monthly prices: {summary['price_count']}; "
        f"FX means: {summary['fx_count']}"
    )
    print("View: energy.v_monthly_prices")
    return summary
