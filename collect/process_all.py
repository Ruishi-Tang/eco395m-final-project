from collect.NZ.process_NZ_gas import process_nz_gas
from collect.NZ.process_NZ_oil import process_nz_oil


PROCESSORS = [process_nz_gas, process_nz_oil]

PRIMARY_KEYS = {
    "data_sources": ("source_id",),
    "price_series": ("series_id",),
    "gasoline_grade_mapping": ("series_id",),
    "price_observations": ("series_id", "month"),
}


def process_all():
    """Merge registered processors' database-ready records without CSVs."""
    merged = {table: {} for table in PRIMARY_KEYS}
    for processor in PROCESSORS:
        result = processor(export_csv=False)
        for table, key_fields in PRIMARY_KEYS.items():
            for record in result[table]:
                key = tuple(record[field] for field in key_fields)
                # Merge identical shared records without hiding conflicts.
                existing = merged[table].get(key)
                if existing is not None and existing != record:
                    raise ValueError(
                        f"Conflicting records in {table}: {key}. "
                        f"Encountered in {processor.__name__}."
                    )
                merged[table][key] = record
    return {
        table: list(records.values())
        for table, records in merged.items()
    }


if __name__ == "__main__":
    for table, records in process_all().items():
        print(f"{table}: {len(records)} records")
