import csv
from datetime import datetime
from decimal import Decimal
import os

from sqlalchemy import text

from initialize_database import create_database_engine


# project root directory and the path to the processed CSV file
DATA_DIR = os.path.join("data", "processed")
DATA_FILE = os.path.join(
    DATA_DIR,
    "monthly_prices.csv"
)

# series information to be inserted into the price_series table
SERIES = [
    {
        "series_id": "MCOILBRENTEU",
        "series_name": "Brent crude oil spot price",
        "source": "EIA",
        "source_series_id": "RBRTE",
        "unit": "USD per barrel",
    },
    {
        "series_id": "PCU3241103241101",
        "series_name": "Gasoline PPI",
        "source": "BLS",
        "source_series_id": "PCU3241103241101",
        "unit": "Index, June 1985 = 100",
    },
    {
        "series_id": "WPU0614",
        "series_name": "Basic organic chemicals PPI",
        "source": "BLS",
        "source_series_id": "WPU0614",
        "unit": "Index, 1982 = 100",
    },
    {
        "series_id": "PCU3256113256114",
        "series_name": "Household detergents PPI",
        "source": "BLS",
        "source_series_id": "PCU3256113256114",
        "unit": "Index, June 1983 = 100",
    },
    {
        "series_id": "WPU06751501",
        "series_name": "Other cosmetics and toiletries PPI",
        "source": "BLS",
        "source_series_id": "WPU06751501",
        "unit": "Index, June 1999 = 100",
    },
    {
        "series_id": "WPU02",
        "series_name": "Processed foods and feeds PPI",
        "source": "BLS",
        "source_series_id": "WPU02",
        "unit": "Index, 1982 = 100",
    },
    {
        "series_id": "WPU071201",
        "series_name": "Tires PPI",
        "source": "BLS",
        "source_series_id": "WPU071201",
        "unit": "Index, 1982 = 100",
    },
]

# Read the processed CSV and prepare rows for PostgreSQL.
def read_prices(file_path):

    prices = []

    with open(
    file_path,
    mode="r",
    encoding="utf-8-sig",
    newline="",
    ) as file:
        reader = csv.DictReader(file)

        for row in reader:
            prices.append(
                {
                    "series_id": row["series_id"],
                    "month": datetime.strptime(
                        row["month"],
                        "%Y/%m/%d",
                    ).date(),
                    "value": Decimal(row["value"]),
                }
            )

    return prices

# Insert the series information and monthly prices.
def load_data(engine, prices):
    
    insert_series = text("""
        INSERT INTO public.price_series
            (
                series_id,
                series_name,
                source,
                source_series_id,
                unit
            )
        VALUES
            (
                :series_id,
                :series_name,
                :source,
                :source_series_id,
                :unit
            )
        ON CONFLICT (series_id) DO NOTHING
    """)

    insert_prices = text("""
        INSERT INTO public.monthly_prices
            (series_id, month, value)
        VALUES
            (:series_id, :month, :value)
        ON CONFLICT (series_id, month) DO NOTHING
    """)

    # Insert series information first, then monthly prices.    
    with engine.begin() as connection:
        connection.execute(insert_series, SERIES)
        connection.execute(insert_prices, prices)

    print("Data import completed.")

# Display the number and date range of imported records.
def check_import(engine):    
    query = text("""
        SELECT
            s.series_id,
            s.series_name,
            COUNT(p.month) AS months,
            MIN(p.month) AS first_month,
            MAX(p.month) AS last_month
        FROM public.price_series AS s
        LEFT JOIN public.monthly_prices AS p
            ON s.series_id = p.series_id
        GROUP BY
            s.series_id,
            s.series_name
        ORDER BY s.series_id
    """)
    with engine.connect() as connection:
        result = connection.execute(query)

        for row in result:
            print(row)

def main():
    """Read the processed data, load it, and display a summary."""

    prices = read_prices(DATA_FILE)
    engine = create_database_engine()

    load_data(engine, prices)
    check_import(engine)


if __name__ == "__main__":
    main()