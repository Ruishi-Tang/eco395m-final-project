import importlib
from pathlib import Path

COUNTRIES = ("US", "FR", "CL", "JP", "NZ")
COLLECT_DIR = Path(__file__).resolve().parent


PRIMARY_KEYS = {
    "data_sources": ("source_id",),
    "price_series": ("series_id",),
    "price_observations": ("series_id", "month"),
}


def discover_processors(countries=None):
    """Find country process modules following process_XX_product.py naming."""
    selected = tuple(countries) if countries is not None else COUNTRIES
    unknown = set(selected) - set(COUNTRIES)
    if unknown:
        raise ValueError("Unsupported country codes: " + ", ".join(sorted(unknown)))
    processors = []
    for country in dict.fromkeys(selected):
        for path in sorted((COLLECT_DIR / country).glob("process_*.py")):
            module = importlib.import_module(f"collect.{country}.{path.stem}")
            name = path.stem.lower()
            processor = getattr(module, name, None)
            if not callable(processor):
                raise ValueError(f"{path.name} must expose function {name}.")
            processors.append(processor)
    return processors


def process_all(countries=None):
    """Return three merged record lists from the registered processors."""
    merged = {table: {} for table in PRIMARY_KEYS}
    for processor in discover_processors(countries):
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
    return {table: list(records.values()) for table, records in merged.items()}


if __name__ == "__main__":
    for table, records in process_all().items():
        print(f"{table}: {len(records)} records")
