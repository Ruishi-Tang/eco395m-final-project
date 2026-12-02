from datetime import datetime

from sqlalchemy import bindparam, text

from database.initialize_database import create_database_engine


PRICE_QUERY = text("""
    SELECT *
    FROM energy.v_monthly_prices

    WHERE series_id IN :series_ids
      AND month BETWEEN :start_month AND :end_month

    ORDER BY series_id, month
""").bindparams(
    bindparam("series_ids", expanding=True)
)


def parse_month(month_text):
    """Convert YYYY-MM into the first day of the month."""
    return datetime.strptime(
        month_text,
        "%Y-%m",
    ).date()


def query_prices(
    series_ids,
    start_month,
    end_month,
    engine=None,
):
    """Return integrated monthly prices for selected series."""
    if isinstance(series_ids, str):
        series_ids = [series_ids]

    # Check the caller's selection, not the collected source data.
    if not series_ids:
        raise ValueError("Select at least one series ID.")

    start_date = parse_month(start_month)
    end_date = parse_month(end_month)

    # Check that the requested time range is not reversed.
    if start_date > end_date:
        raise ValueError(
            "Starting month must not be later than ending month."
        )

    owns_engine = engine is None

    if owns_engine:
        engine = create_database_engine()

    try:
        with engine.connect() as connection:
            result = connection.execute(
                PRICE_QUERY,
                {
                    "series_ids": list(series_ids),
                    "start_month": start_date,
                    "end_month": end_date,
                },
            )

            return [
                dict(row)
                for row in result.mappings()
            ]

    finally:
        if owns_engine:
            engine.dispose()


def list_series(engine=None):
    """Return series metadata for analysis or dashboard selectors."""
    owns_engine = engine is None

    if owns_engine:
        engine = create_database_engine()

    query = text("""
        SELECT
            s.*,
            g.normalized_grade

        FROM energy.price_series AS s

        LEFT JOIN energy.gasoline_grade_mapping AS g
            ON g.series_id = s.series_id

        ORDER BY
            s.country_code,
            s.product,
            s.series_id
    """)

    try:
        with engine.connect() as connection:
            result = connection.execute(query)

            return [
                dict(row)
                for row in result.mappings()
            ]

    finally:
        if owns_engine:
            engine.dispose()