from sqlalchemy import text

from database.collection_progress import CREATE_PROGRESS_TABLE_SQL

CREATE_TABLES_SQL = """
CREATE SCHEMA IF NOT EXISTS energy;

CREATE TABLE IF NOT EXISTS energy.data_sources (
    source_id TEXT PRIMARY KEY,
    source_name TEXT NOT NULL,
    source_url TEXT NOT NULL,
    access_method TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS energy.price_series (
    series_id TEXT PRIMARY KEY,
    series_name TEXT NOT NULL,
    source_id TEXT NOT NULL
        REFERENCES energy.data_sources(source_id),
    source_series_id TEXT,
    country_code TEXT,
    market_name TEXT NOT NULL,
    market_scope TEXT NOT NULL,
    product_family TEXT NOT NULL,
    product TEXT NOT NULL,
    carbon_group TEXT,
    original_grade TEXT,
    octane_value TEXT,
    octane_system TEXT,
    ethanol_label TEXT,
    currency TEXT NOT NULL,
    unit TEXT NOT NULL,
    frequency TEXT NOT NULL
        CHECK (frequency = 'monthly'),
    price_type TEXT
);

CREATE TABLE IF NOT EXISTS energy.price_observations (
    series_id TEXT NOT NULL
        REFERENCES energy.price_series(series_id),
    month DATE NOT NULL
        CHECK (EXTRACT(DAY FROM month) = 1),
    value NUMERIC NOT NULL,
    source_updated_at TIMESTAMPTZ,
    fetched_at TIMESTAMPTZ NOT NULL,

    PRIMARY KEY (series_id, month)
);

CREATE TABLE IF NOT EXISTS energy.exchange_rates (
    currency TEXT NOT NULL,
    rate_date DATE NOT NULL
        CHECK (EXTRACT(DAY FROM rate_date) = 1),
    exchange_rate_to_usd NUMERIC NOT NULL
        CHECK (exchange_rate_to_usd > 0),
    source_id TEXT NOT NULL
        REFERENCES energy.data_sources(source_id),
    fetched_at TIMESTAMPTZ NOT NULL,

    PRIMARY KEY (currency, rate_date)
);
"""


def create_tables(engine):
    """Create price tables and durable collection checkpoints."""
    with engine.begin() as connection:
        connection.execute(text(CREATE_TABLES_SQL))
        connection.execute(text(CREATE_PROGRESS_TABLE_SQL))
