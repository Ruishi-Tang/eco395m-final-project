"""Collect, process, and load online energy data in one reproduction run."""

import json
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text

from reproduction_runtime import ReproductionRuntime, checkpoint, wait

from collect.collect_exchange_rates import get_monthly_rates
from collect.process_all import (
    COUNTRIES,
    collect_all,
    discover_pipelines,
    merge_sources,
    prepare_fx_months,
    process_all,
    retry_request,
)
from database.collection_progress import HISTORY_RECHECK_DAYS
from database.initialize_database import create_database_engine
from database.setup_database import setup_database

PROJECT_ROOT = Path(__file__).resolve().parent
PREPARED_PATH = PROJECT_ROOT / "data" / "processed" / "prepared_data.json"
FIELD_TYPES = {
    "collection_progress": {
        "checked_through": date.fromisoformat,
        "checked_at": datetime.fromisoformat,
        "next_history_check": date.fromisoformat,
    },
    "price_observations": {
        "month": date.fromisoformat,
        "value": Decimal,
        "source_updated_at": datetime.fromisoformat,
        "fetched_at": datetime.fromisoformat,
    },
    "exchange_rates": {
        "rate_date": date.fromisoformat,
        "exchange_rate_to_usd": Decimal,
        "fetched_at": datetime.fromisoformat,
    },
}


def month_bounds(start_month, end_month=None):
    """Return inclusive month dates, defaulting to the previous full month."""
    end_month = end_month or (date.today().replace(day=1) - timedelta(days=1)).strftime(
        "%Y-%m"
    )
    start = datetime.strptime(start_month, "%Y-%m").date()
    end = datetime.strptime(end_month, "%Y-%m").date()
    if start > end:
        raise ValueError("Starting month must not be later than ending month.")
    if end > date.today().replace(day=1):
        raise ValueError("Ending month must not be in the future.")
    return start, end


def encode_value(value):
    """Encode dates and exact decimal numbers without losing price precision."""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"Unsupported prepared-data value: {type(value).__name__}")


def write_prepared(data, path):
    """Publish one complete handoff file after all price and FX steps succeed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    try:
        temporary.write_text(
            json.dumps(data, ensure_ascii=False, default=encode_value, indent=2),
            encoding="utf-8",
        )
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def read_prepared(path):
    """Read the handoff file and restore database-ready dates and decimals."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for table, fields in FIELD_TYPES.items():
        for record in data.get(table, []):
            for field, convert in fields.items():
                if record[field] is not None:
                    record[field] = convert(record[field])
    return data


def prepare_data(
    start_month="2021-01",
    end_month=None,
    countries=None,
    interval=10,
    retries=2,
    output=PREPARED_PATH,
    runtime=None,
):
    """Collect, process, and fetch monthly FX, returning one prepared dataset."""
    if interval < 0 or retries < 0:
        raise ValueError("Request interval and retry count must be nonnegative.")
    selected = tuple(dict.fromkeys(countries if countries is not None else COUNTRIES))
    if not selected:
        raise ValueError("Select at least one country.")
    start, end = month_bounds(start_month, end_month)
    pipelines = discover_pipelines(selected)
    output = Path(output)
    # An interrupted fresh preparation must not leave older data ready to load.
    output.unlink(missing_ok=True)
    options = {}
    if runtime is not None:
        options = {"completed": runtime.state["run_ids"], "on_complete": runtime.collected}
    run_ids = collect_all(pipelines, start, end, interval, retries, **options)
    result = process_all(selected, run_ids=run_ids, start_month=start, end_month=end)
    fx_months = prepare_fx_months(
        result["price_series"], result["price_observations"], selected
    )
    print("Retrieving monthly average exchange rates online.", flush=True)
    if fx_months:
        wait(interval)
    sources, rates = retry_request(
        get_monthly_rates,
        {"months_by_currency": fx_months, "fresh": True},
        interval,
        retries,
    )
    checked_at = datetime.now(timezone.utc)
    data = {
        "collection_progress": [
            {
                "pipeline": processor.__module__,
                "checked_through": end,
                "checked_at": checked_at,
                "next_history_check": checked_at.date() + timedelta(days=HISTORY_RECHECK_DAYS),
            }
            for _, processor in pipelines
        ],
        "countries": list(selected),
        **result,
        "data_sources": merge_sources(result["data_sources"], sources),
        "exchange_rates": rates,
    }
    write_prepared(data, output)
    if runtime is not None:
        runtime.mark_prepared(output)
    print(
        f"Prepared {len(data['price_series'])} series, "
        f"{len(data['price_observations'])} prices, and {len(rates)} FX means.",
        flush=True,
    )
    print(f"Ready for database loading: {output}", flush=True)
    return data


def load_prepared(path=PREPARED_PATH, runtime=None):
    """Load prepared records and delete the handoff only after database success."""
    path = Path(path)
    data = read_prepared(path)
    summary = setup_database(data, runtime=runtime)
    if runtime is None:
        path.unlink()
    return summary


def check_database_connection(runtime=None):
    """Confirm the configured database accepts a connection and a query."""
    engine = create_database_engine()
    try:
        if runtime is not None:
            runtime.bind_database(engine.url)
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    finally:
        engine.dispose()
    print("Database connection successful. Starting online preparation.", flush=True)


def run_project(
    start_month="2021-01",
    end_month=None,
    countries=None,
    interval=10,
    retries=2,
    output=PREPARED_PATH,
    runtime=None,
):
    """Check PostgreSQL, prepare online prices and FX, then load the result."""
    checkpoint()
    check_database_connection(runtime=runtime)
    prepared = runtime.prepared_path() if runtime is not None else None
    if prepared is not None:
        print("Restored prepared data; collection, processing and FX already completed.", flush=True)
        output = prepared
    else:
        prepare_data(
            start_month=start_month,
            end_month=end_month,
            countries=countries,
            interval=interval,
            retries=retries,
            output=output,
            runtime=runtime,
        )
    checkpoint()
    return load_prepared(output, runtime=runtime)


def main():
    """Reproduce all five countries from January 2021 using the configured database."""
    if len(sys.argv) != 1:
        raise SystemExit("Run this program without arguments: python reproduce.py")
    try:
        with ReproductionRuntime(PROJECT_ROOT) as runtime:
            run_project(
                start_month=runtime.state["start_month"],
                end_month=runtime.state["end_month"],
                runtime=runtime,
            )
            runtime.complete()
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except Exception as error:
        raise SystemExit(f"Reproduction failed: {error}") from error


if __name__ == "__main__":
    main()
