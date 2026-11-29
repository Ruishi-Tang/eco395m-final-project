from datetime import datetime

from sqlalchemy import bindparam, text

from database.initialize_database import create_database_engine


# Select monthly prices and their previous-period values.
PRICE_QUERY = text("""
    SELECT
        p.series_id,
        s.series_name,
        s.source,
        s.unit,
        p.month,
        p.value,

        previous_month.value AS previous_month_value,
        previous_year.value AS previous_year_value

    FROM public.monthly_prices AS p

    JOIN public.price_series AS s
        ON s.series_id = p.series_id

    LEFT JOIN public.monthly_prices AS previous_month
        ON previous_month.series_id = p.series_id
        AND previous_month.month =
            p.month - INTERVAL '1 month'

    LEFT JOIN public.monthly_prices AS previous_year
        ON previous_year.series_id = p.series_id
        AND previous_year.month =
            p.month - INTERVAL '12 months'

    WHERE p.series_id IN :series_ids
      AND p.month BETWEEN :start_month AND :end_month

    ORDER BY p.series_id, p.month
""").bindparams(
    bindparam("series_ids", expanding=True)
)

# Convert a YYYY-MM string to the first day of that month.
def parse_month(month_text):


    return datetime.strptime(
        month_text,
        "%Y-%m",
    ).date()

# Return monthly prices for the selected series and date range.
def query_prices(
    series_ids,
    start_month,
    end_month,
    engine=None,
):
   
    if not series_ids:
        raise ValueError("Select at least one series ID.")

    start_date = parse_month(start_month)
    end_date = parse_month(end_month)

    if start_date > end_date:
        raise ValueError(
            "Starting month must not be later than ending month."
        )

    # Reuse an existing engine if the caller provides one.
    owns_engine = engine is None

    if owns_engine:
        engine = create_database_engine()

    try:
        with engine.connect() as connection:
            results = connection.execute(
                PRICE_QUERY,
                {
                    "series_ids": series_ids,
                    "start_month": start_date,
                    "end_month": end_date,
                },
            )

            return [
                dict(row)
                for row in results.mappings()
            ]

    finally:
        if owns_engine:
            engine.dispose()


def list_series(engine):
    """Return the available series IDs and names from the database."""

    query = text("""
        SELECT
            series_id,
            series_name
        FROM public.price_series
        ORDER BY series_id
    """)

    with engine.connect() as connection:
        results = connection.execute(query)

        return [
            dict(row)
            for row in results.mappings()
        ]