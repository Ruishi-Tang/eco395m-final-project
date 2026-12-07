"""Reproduce online energy data in one run or through separate stages."""

import argparse
import inspect
import json
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError, URLError

from sqlalchemy import text

from collect.collect_exchange_rates import get_monthly_rates
from collect.process_all import (
    COUNTRIES,
    discover_pipelines,
    merge_sources,
    prepare_fx_months,
    process_all,
)
from database.initialize_database import create_database_engine
from database.setup_database import setup_database

PROJECT_ROOT = Path(__file__).resolve().parent
PREPARED_PATH = PROJECT_ROOT / "data" / "processed" / "prepared_data.json"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
FIELD_TYPES = {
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
        time.sleep(delay)


def collect_all(pipelines, start, end, interval, retries):
    """Collect each pipeline online and return its exact processor run ID."""
    run_ids = {}
    options = {
        "start_month": start.strftime("%Y-%m"),
        "end_month": end.strftime("%Y-%m"),
        "interval": interval,
        "delay": interval,
        "refresh_all": True,
        "jobs": 1,
    }
    for index, (collector, processor) in enumerate(pipelines):
        if index:
            time.sleep(interval)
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
    return run_ids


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
        for record in data[table]:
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
    run_ids = collect_all(pipelines, start, end, interval, retries)
    result = process_all(selected, run_ids=run_ids, start_month=start, end_month=end)
    fx_months = prepare_fx_months(
        result["price_series"], result["price_observations"], selected
    )
    print("Retrieving monthly average exchange rates online.", flush=True)
    if fx_months:
        time.sleep(interval)
    sources, rates = retry_request(
        get_monthly_rates,
        {"months_by_currency": fx_months, "fresh": True},
        interval,
        retries,
    )
    data = {
        "countries": list(selected),
        **result,
        "data_sources": merge_sources(result["data_sources"], sources),
        "exchange_rates": rates,
    }
    write_prepared(data, output)
    print(
        f"Prepared {len(data['price_series'])} series, "
        f"{len(data['price_observations'])} prices, and {len(rates)} FX means.",
        flush=True,
    )
    print(f"Ready for database loading: {output}", flush=True)
    return data


def load_prepared(path=PREPARED_PATH):
    """Load prepared records and delete the handoff only after database success."""
    path = Path(path)
    data = read_prepared(path)
    summary = setup_database(data)
    path.unlink()
    return summary


def check_database_connection():
    """Confirm the configured database accepts a connection and a query."""
    engine = create_database_engine()
    try:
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
):
    """Check PostgreSQL, prepare online prices and FX, then load the result."""
    check_database_connection()
    prepare_data(
        start_month=start_month,
        end_month=end_month,
        countries=countries,
        interval=interval,
        retries=retries,
        output=output,
    )
    return load_prepared(output)


def add_collection_arguments(parser):
    """Add the shared date, country, and request options to a command parser."""
    parser.add_argument("--start", default="2021-01", help="First month: YYYY-MM.")
    parser.add_argument("--end", default=None, help="Last month: YYYY-MM.")
    parser.add_argument("--countries", nargs="+", choices=COUNTRIES, default=None)
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--output", type=Path, default=PREPARED_PATH)


def main():
    """Run the full reproduction or an individual prepare/database stage."""
    parser = argparse.ArgumentParser(
        description="Run all discovered collectors and processors, including monthly FX."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser(
        "run", help="Check PostgreSQL, collect and process online data, then load it."
    )
    add_collection_arguments(run)
    prepare = commands.add_parser("prepare", help="Collect and process online data.")
    add_collection_arguments(prepare)
    database = commands.add_parser("database", help="Load the prepared data.")
    database.add_argument("--input", type=Path, default=PREPARED_PATH)
    args = parser.parse_args()
    try:
        if args.command in {"prepare", "run"}:
            action = run_project if args.command == "run" else prepare_data
            action(
                start_month=args.start,
                end_month=args.end,
                countries=args.countries,
                interval=args.interval,
                retries=args.retries,
                output=args.output,
            )
        else:
            load_prepared(args.input)
    except Exception as error:
        parser.exit(1, f"{args.command} failed: {error}\n")


if __name__ == "__main__":
    main()
