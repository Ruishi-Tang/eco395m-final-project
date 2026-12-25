import importlib
import inspect
from pathlib import Path
from urllib.error import HTTPError, URLError

from reproduction_runtime import checkpoint, progress, wait

COUNTRIES = ("US", "FR", "CL", "JP", "NZ")
COLLECT_DIR = Path(__file__).resolve().parent
RETRYABLE_STATUS = {429, 500, 502, 503, 504}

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
    processors = discover_processors(countries)
    for index, processor in enumerate(processors):
        checkpoint()
        progress("Processing", index, len(processors))
        options = {}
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
    progress("Processing", len(processors), len(processors))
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


def retry_request(function, options, interval, retries):
    """Call a network operation with bounded retries for transient failures."""
    for attempt in range(retries + 1):
        try:
            return function(**options)
        except HTTPError as error:
            error.close()
            if error.code not in RETRYABLE_STATUS or attempt == retries:
                raise
        except (URLError, TimeoutError, ConnectionError):
            if attempt == retries:
                raise
        delay = max(interval, 10) * (attempt + 1)
        print(f"Temporary request failure; retrying in {delay:g}s.", flush=True)
        wait(delay)


def collect_all(
    pipelines, start, end, interval, retries, series_ids=None, refresh_all=True,
    completed=None, on_complete=None, allow_partial=False,
):
    """Collect each pipeline online and return its exact processor run ID."""
    run_ids = dict(completed or {})
    options = {
        "start_month": start.strftime("%Y-%m"),
        "end_month": end.strftime("%Y-%m"),
        "interval": interval,
        "delay": interval,
        "refresh_all": refresh_all,
        "allow_partial": allow_partial,
        "jobs": 1,
    }
    if series_ids is not None:
        options["series_ids"] = series_ids
    for index, (collector, processor) in enumerate(pipelines):
        checkpoint()
        progress("Collection", index, len(pipelines))
        if processor.__module__ in run_ids:
            print(f"Restored completed collection: {processor.__module__}", flush=True)
            continue
        if index:
            wait(interval)
        print(f"Collecting {collector.__module__}", flush=True)
        parameters = inspect.signature(collector).parameters
        accepted = {key: value for key, value in options.items() if key in parameters}
        try:
            run_id = retry_request(collector, accepted, interval, retries)
        except Exception as error:
            raise RuntimeError(
                f"Collection failed: {collector.__module__}: {error}"
            ) from error
        if not run_id:
            raise ValueError(f"{collector.__module__} did not return a run ID.")
        run_ids[processor.__module__] = run_id
        if on_complete is not None:
            on_complete(processor.__module__, run_id)
    checkpoint()
    progress("Collection", len(pipelines), len(pipelines))
    return run_ids
