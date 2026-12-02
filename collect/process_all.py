from collect.NZ.process_NZ_gas import process_nz_gas
from collect.NZ.process_NZ_oil import process_nz_oil


# Add other countries' processing functions here later.
PROCESSORS = [
    process_nz_gas,
    process_nz_oil,
]


PRIMARY_KEYS = {
    "data_sources": ("source_id",),
    "price_series": ("series_id",),
    "gasoline_grade_mapping": ("series_id",),
    "price_observations": ("series_id", "month"),
}


def process_all():
    """Process registered datasets and return merged database-ready records."""
    merged = {
        table: {}
        for table in PRIMARY_KEYS
    }

    for processor in PROCESSORS:
        result = processor(export_csv=False)

        for table, key_fields in PRIMARY_KEYS.items():
            for record in result[table]:
                key = tuple(
                    record[field]
                    for field in key_fields
                )

                # Identical shared records are merged once.
                # Conflicting records must not silently overwrite each other.
                existing = merged[table].get(key)

                if existing is not None and existing != record:
                    raise ValueError(
                        f"Conflicting records in {table}: {key}. "
                        f"Encountered while running {processor.__name__}."
                    )

                merged[table][key] = record

    return {
        table: list(records.values())
        for table, records in merged.items()
    }


if __name__ == "__main__":
    result = process_all()

    for table, records in result.items():
        print(f"{table}: {len(records)} records")