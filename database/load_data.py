from sqlalchemy import text

TABLE_FIELDS = {
    "data_sources": [
        "source_id",
        "source_name",
        "source_url",
        "access_method",
    ],
    "price_series": [
        "series_id",
        "series_name",
        "source_id",
        "source_series_id",
        "country_code",
        "market_name",
        "market_scope",
        "product_family",
        "product",
        "carbon_group",
        "original_grade",
        "octane_value",
        "octane_system",
        "ethanol_label",
        "currency",
        "unit",
        "frequency",
        "price_type",
    ],
    "price_observations": [
        "series_id",
        "month",
        "value",
        "source_updated_at",
        "fetched_at",
    ],
    "exchange_rates": [
        "currency",
        "rate_date",
        "exchange_rate_to_usd",
        "source_id",
        "fetched_at",
    ],
}


PRIMARY_KEYS = {
    "data_sources": ["source_id"],
    "price_series": ["series_id"],
    "price_observations": ["series_id", "month"],
    "exchange_rates": ["currency", "rate_date"],
}


def upsert_records(connection, table, records):
    """Upsert records into table through the supplied transaction connection."""
    if not records:
        return

    fields = TABLE_FIELDS[table]
    keys = PRIMARY_KEYS[table]

    columns = ", ".join(fields)

    parameters = ", ".join(":" + field for field in fields)

    conflict_columns = ", ".join(keys)

    updates = ", ".join(
        f"{field} = EXCLUDED.{field}" for field in fields if field not in keys
    )

    # Compare collection times so an older snapshot cannot
    # overwrite a newer price or exchange-rate record.
    revision_condition = ""

    if table in ("price_observations", "exchange_rates"):
        revision_condition = """
            WHERE EXCLUDED.fetched_at >= current_record.fetched_at
        """

    query = text(f"""
        INSERT INTO energy.{table} AS current_record
            ({columns})

        VALUES
            ({parameters})

        ON CONFLICT ({conflict_columns})
        DO UPDATE SET
            {updates}

        {revision_condition}
        """)

    connection.execute(query, records)


def load_data(
    engine,
    data_sources,
    price_series,
    price_observations,
    exchange_rates=None,
):
    """Write source, series, price, and optional FX records in one transaction."""
    datasets = {
        "data_sources": data_sources,
        "price_series": price_series,
        "price_observations": price_observations,
        "exchange_rates": exchange_rates or [],
    }

    with engine.begin() as connection:
        for table, records in datasets.items():
            upsert_records(connection, table, records)
