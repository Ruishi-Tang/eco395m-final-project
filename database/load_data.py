import csv
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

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

    "gasoline_grade_mapping": [
        "series_id",
        "normalized_grade",
        "classification_basis",
        "reference_url",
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
    "gasoline_grade_mapping": ["series_id"],
    "price_observations": ["series_id", "month"],
    "exchange_rates": ["currency", "rate_date"],
}


def read_records(path, table):
    """Read an agreed CSV and convert values to Python types."""
    records = []

    with Path(path).open(
        encoding="utf-8-sig",
        newline="",
    ) as file:
        for row in csv.DictReader(file):
            record = {
                field: None if row[field] == "" else row[field]
                for field in TABLE_FIELDS[table]
            }

            for field in ("month", "rate_date"):
                if field in record and record[field] is not None:
                    record[field] = date.fromisoformat(
                        record[field]
                    )

            for field in ("value", "exchange_rate_to_usd"):
                if field in record and record[field] is not None:
                    record[field] = Decimal(record[field])

            for field in ("source_updated_at", "fetched_at"):
                if field in record and record[field] is not None:
                    record[field] = datetime.fromisoformat(
                        record[field]
                    )

            records.append(record)

    return records


def upsert_records(connection, table, records):
    """Insert new rows or update existing rows."""
    if not records:
        return

    fields = TABLE_FIELDS[table]
    keys = PRIMARY_KEYS[table]

    columns = ", ".join(fields)

    parameters = ", ".join(
        ":" + field
        for field in fields
    )

    conflict_columns = ", ".join(keys)

    updates = ", ".join(
        f"{field} = EXCLUDED.{field}"
        for field in fields
        if field not in keys
    )

    # Compare collection times so an older snapshot cannot
    # overwrite a newer price or exchange-rate record.
    revision_condition = ""

    if table in ("price_observations", "exchange_rates"):
        revision_condition = """
            WHERE EXCLUDED.fetched_at >= current_record.fetched_at
        """

    query = text(
        f"""
        INSERT INTO energy.{table} AS current_record
            ({columns})

        VALUES
            ({parameters})

        ON CONFLICT ({conflict_columns})
        DO UPDATE SET
            {updates}

        {revision_condition}
        """
    )

    connection.execute(query, records)


def load_data(
    engine,
    data_sources,
    price_series,
    price_observations,
    gasoline_grade_mapping=None,
    exchange_rates=None,
):
    """Load processor-returned records without CSV files."""
    datasets = {
        "data_sources": data_sources,
        "price_series": price_series,
        "gasoline_grade_mapping": gasoline_grade_mapping or [],
        "price_observations": price_observations,
        "exchange_rates": exchange_rates or [],
    }

    with engine.begin() as connection:
        for table, records in datasets.items():
            upsert_records(connection, table, records)


def load_processed_directory(engine, directory):
    """Load agreed CSV files recursively in foreign-key order."""
    directory = Path(directory)
    counts = {}

    with engine.begin() as connection:
        for table in TABLE_FIELDS:
            counts[table] = 0

            for path in sorted(
                directory.rglob(f"{table}.csv")
            ):
                records = read_records(path, table)

                upsert_records(
                    connection,
                    table,
                    records,
                )

                counts[table] += len(records)

    return counts