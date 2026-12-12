from sqlalchemy import text

from database.collection_progress import save_collection_progress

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


def upsert_records(connection, table, records, update_existing=True):
    """Write records in a transaction; update_existing=False preserves conflicts."""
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

    if update_existing:
        conflict_action = f"DO UPDATE SET {updates} {revision_condition}"
    else:
        conflict_action = "DO NOTHING"

    query = text(f"""
        INSERT INTO energy.{table} AS current_record
            ({columns})
        VALUES
            ({parameters})
        ON CONFLICT ({conflict_columns})
            {conflict_action}
        """)

    connection.execute(query, records)


def load_data(
    engine,
    data_sources,
    price_series,
    price_observations,
    exchange_rates=None,
    new_prices_only=False,
    collection_progress=None,
):
    """Load prices and checkpoints atomically, optionally keeping existing prices."""
    datasets = {
        "data_sources": data_sources,
        "price_series": price_series,
        "price_observations": price_observations,
        "exchange_rates": exchange_rates or [],
    }

    with engine.begin() as connection:
        for table, records in datasets.items():
            update_existing = not (new_prices_only and table == "price_observations")
            upsert_records(connection, table, records, update_existing=update_existing)

        save_collection_progress(connection, collection_progress)


def load_data_in_batches(engine, data, runtime, batch_size=100):
    """Resume local loading at committed batches; interrupted batches replay safely.

    Unlike the atomic scheduled updater, an interactive initial load commits each
    batch so pausing never holds a transaction or database connection open.
    Publish collection coverage only after every price and FX batch succeeds.
    """
    runtime.bind_database(engine.url)
    datasets = {table: data.get(table, []) for table in TABLE_FIELDS}
    offsets = runtime.state["loaded_rows"]
    for table, rows in datasets.items():
        if not 0 <= offsets.get(table, 0) <= len(rows):
            raise ValueError(f"Invalid saved database position for {table}.")
    total = sum(len(rows) for rows in datasets.values())
    done = sum(offsets.get(table, 0) for table in datasets)
    runtime.progress("Database: committed records", done, total)
    for table, rows in datasets.items():
        start = offsets.get(table, 0)
        while start < len(rows):
            runtime.checkpoint()
            end = min(start + batch_size, len(rows))
            with engine.begin() as connection:
                upsert_records(connection, table, rows[start:end])
            # Crash after commit but before saving replays at most this batch.
            # Existing primary-key upserts prevent duplicate rows on that replay.
            runtime.loaded(table, end)
            done += end - start
            start = end
            runtime.progress("Database: committed records", done, total)
    runtime.checkpoint()
    with engine.begin() as connection:
        save_collection_progress(connection, data.get("collection_progress"))
