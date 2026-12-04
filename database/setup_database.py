import argparse

from collect.collect_exchange_rates import get_monthly_rates
from collect.process_all import COUNTRIES, process_all
from database.create_tables import create_tables
from database.create_views import create_views
from database.initialize_database import create_database_engine
from database.load_data import load_data


def prepare_fx_months(series, observations, countries):
    """Require selected-country observations and group their FX needs by currency."""
    series_by_id = {row["series_id"]: row for row in series}
    observed_countries = set()
    months = {}
    for row in observations:
        settings = series_by_id[row["series_id"]]
        observed_countries.add(settings["country_code"])
        currency = settings["currency"]
        if currency != "USD":
            months.setdefault(currency, set()).add(row["month"])
    missing = set(countries) - observed_countries
    if missing:
        raise ValueError(
            "No processed observations for: "
            + ", ".join(sorted(missing))
            + ". Add their process modules and collected raw data before "
            "running the five-country setup. Use --countries for an explicit subset."
        )
    return {currency: sorted(values) for currency, values in months.items()}


def merge_sources(price_sources, fx_sources):
    """Merge identical source metadata and reject conflicting definitions."""
    merged = {}
    for source in [*price_sources, *fx_sources]:
        source_id = source["source_id"]
        existing = merged.get(source_id)
        if existing is not None and existing != source:
            raise ValueError(f"Conflicting source metadata: {source_id}")
        merged[source_id] = source
    return list(merged.values())


def setup_database(fx_run_id=None, countries=None):
    """Process selected countries, obtain monthly FX, and load the shared database."""
    selected = tuple(countries) if countries is not None else COUNTRIES
    if not selected:
        raise ValueError("Select at least one country.")
    result = process_all(selected)
    series = result["price_series"]
    observations = result["price_observations"]
    fx_months = prepare_fx_months(series, observations, selected)
    fx_sources, exchange_rates = get_monthly_rates(
        fx_months,
        run_ids={"NZD": fx_run_id} if fx_run_id else None,
    )
    sources = merge_sources(result["data_sources"], fx_sources)

    engine = create_database_engine()
    try:
        create_tables(engine)
        load_data(
            engine=engine,
            data_sources=sources,
            price_series=series,
            price_observations=observations,
            exchange_rates=exchange_rates,
        )
        create_views(engine)
        print("Database setup completed for: " + ", ".join(selected))
        print(f"Data sources: {len(sources)}; price series: {len(series)}")
        print(f"Monthly prices: {len(observations)}; FX means: {len(exchange_rates)}")
        print("View: energy.v_monthly_prices")
    finally:
        engine.dispose()
    return {
        "countries": list(selected),
        "series_count": len(series),
        "price_count": len(observations),
        "fx_count": len(exchange_rates),
    }


def main():
    """Run five-country setup or an explicitly selected country subset."""
    parser = argparse.ArgumentParser(description="Load monthly five-country prices.")
    parser.add_argument("--countries", nargs="+", choices=COUNTRIES, default=None)
    parser.add_argument(
        "--fx-run-id",
        default=None,
        help="Optionally reuse an existing NZD FX snapshot.",
    )
    args = parser.parse_args()
    setup_database(fx_run_id=args.fx_run_id, countries=args.countries)


if __name__ == "__main__":
    main()
