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
    """Return conventionally named processors for the selected countries."""
    selected = tuple(countries) if countries is not None else COUNTRIES
    unknown = set(selected) - set(COUNTRIES)
    if unknown:
        raise ValueError("Unsupported country codes: " + ", ".join(sorted(unknown)))
    processors = []
    for country in dict.fromkeys(selected):
        paths = sorted((COLLECT_DIR / country).glob(f"process_{country}_*.py"))
        if not paths:
            raise ValueError(f"No processors found for {country}.")
        for path in paths:
            module = importlib.import_module(f"collect.{country}.{path.stem}")
            name = path.stem.lower()
            processor = getattr(module, name, None)
            if not callable(processor):
                raise ValueError(f"{path.name} must expose function {name}.")
            processors.append(processor)
    return processors


def discover_pipelines(countries=None):
    """Pair each discovered processor with its matching collect function."""
    pipelines = []
    for processor in discover_processors(countries):
        module_name = processor.__module__.replace(".process_", ".collect_", 1)
        module = importlib.import_module(module_name)
        name = processor.__name__.replace("process_", "collect_", 1)
        collector = getattr(module, name, None)
        if not callable(collector):
            raise ValueError(f"{module_name} must expose function {name}.")
        pipelines.append((collector, processor))
    return pipelines


def process_all(countries=None, run_ids=None, start_month=None, end_month=None):
    """Merge processor records, optionally binding them to this collection run."""
    merged = {table: {} for table in PRIMARY_KEYS}
    for processor in discover_processors(countries):
        options = {"export_csv": False}
        if run_ids is not None:
            options["run_id"] = run_ids[processor.__module__]
        try:
            result = processor(**options)
        except Exception as error:
            raise RuntimeError(
                f"Processing failed: {processor.__module__}: {error}"
            ) from error
        for table, key_fields in PRIMARY_KEYS.items():
            for record in result[table]:
                if table == "price_observations":
                    month = record["month"]
                    if start_month is not None and month < start_month:
                        continue
                    if end_month is not None and month > end_month:
                        continue
                key = tuple(record[field] for field in key_fields)
                existing = merged[table].get(key)
                if existing is not None and existing != record:
                    raise ValueError(
                        f"Conflicting records in {table}: {key}. "
                        f"Encountered in {processor.__name__}."
                    )
                merged[table][key] = record
    return {table: list(records.values()) for table, records in merged.items()}


def prepare_fx_months(series, observations, countries):
    """Return required currency-month pairs and require selected-country data."""
    series_by_id = {row["series_id"]: row for row in series}
    observed_countries = set()
    months = {}
    for row in observations:
        settings = series_by_id[row["series_id"]]
        observed_countries.add(settings["country_code"])
        currency = settings["currency"]
        if currency != "USD":
            months.setdefault(currency, set()).add(row["month"])
    missing = set(countries) - observed_countries
    if missing:
        raise ValueError("No processed observations for: " + ", ".join(sorted(missing)))
    return {currency: sorted(values) for currency, values in months.items()}


def merge_sources(price_sources, fx_sources):
    """Combine source lists, rejecting conflicting definitions of a source ID."""
    merged = {}
    for source in [*price_sources, *fx_sources]:
        source_id = source["source_id"]
        existing = merged.get(source_id)
        if existing is not None and existing != source:
            raise ValueError(f"Conflicting source metadata: {source_id}")
        merged[source_id] = source
    return list(merged.values())
