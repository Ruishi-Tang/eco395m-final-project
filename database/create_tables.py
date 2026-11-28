from sqlalchemy import text

from initialize_database import create_database_engine


def create_tables(engine):
    """Create the price series and monthly price tables."""

    create_price_series = text("""
        CREATE TABLE IF NOT EXISTS public.price_series (
            series_id VARCHAR(40) NOT NULL,
            series_name VARCHAR(150) NOT NULL,
            source VARCHAR(20) NOT NULL,
            source_series_id VARCHAR(40) NOT NULL,
            unit VARCHAR(100) NOT NULL,

            CONSTRAINT pk_price_series
                PRIMARY KEY (series_id)
        )
    """)

    create_monthly_prices = text("""
        CREATE TABLE IF NOT EXISTS public.monthly_prices (
            series_id VARCHAR(40) NOT NULL,
            month DATE NOT NULL,
            value NUMERIC NOT NULL,

            CONSTRAINT pk_monthly_prices
                PRIMARY KEY (series_id, month),

            CONSTRAINT fk_monthly_prices_series
                FOREIGN KEY (series_id)
                REFERENCES public.price_series (series_id),

            CONSTRAINT check_month_first_day
                CHECK (EXTRACT(DAY FROM month) = 1)
        )
    """)

    with engine.begin() as connection:
        connection.execute(create_price_series)
        connection.execute(create_monthly_prices)

    print("Tables created successfully:")
    print("- public.price_series")
    print("- public.monthly_prices")


def main():
    """Connect to the database and create the project tables."""

    engine = create_database_engine()
    create_tables(engine)


if __name__ == "__main__":
    main()