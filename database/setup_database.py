from initialize_database import create_database_engine
from create_tables import create_tables
from load_data import DATA_FILE, read_prices, load_data

def main():
    """Create tables and load the processed price data."""

    # 1. create a database engine
    engine = create_database_engine()

    # 2. create the price series and monthly prices tables
    create_tables(engine)

    # 3. read the processed CSV and prepare rows for PostgreSQL
    prices = read_prices(DATA_FILE)

    # 4. load the series information and monthly prices into the database
    load_data(engine, prices)


if __name__ == "__main__":
    main()