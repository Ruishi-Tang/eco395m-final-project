"""Append new monthly energy prices and refresh monthly FX for a daily scheduler."""

import argparse
import importlib
import inspect
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import bindparam, text

from collect.collect_exchange_rates import get_update_monthly_rates
from collect.process_all import (
    COUNTRIES,
    collect_all,
    discover_pipelines,
    retry_request,
)
from database.initialize_database import create_database_engine
from database.load_data import load_data

UPDATE_LOCK = 395056


def pipeline_series_ids(processor):
    """Read project series IDs from a processor's existing product constants."""
    module = importlib.import_module(processor.__module__)
    for name in ("prepare_metadata", "gasoline_metadata"):
        function = getattr(module, name, None)
        if callable(function) and not inspect.signature(function).parameters:
            metadata = function()
            series = (
                metadata["price_series"] if isinstance(metadata, dict) else metadata[1]
            )
            return {row["series_id"] for row in series}
    if hasattr(module, "SERIES_ID"):
        return {module.SERIES_ID}
    for name in ("SERIES", "PRODUCTS", "SETTINGS"):
        settings = getattr(module, name, None)
        if settings:
            if "series_id" in settings:
                return {settings["series_id"]}
            return {
                item["series_id"] if isinstance(item, dict) else item[0]
                for item in settings.values()
            }
    raise ValueError(f"No series definitions found in {processor.__module__}.")


def next_month(month):
    """Return the first day of the month after the supplied date."""
    return (month.replace(day=28) + timedelta(days=4)).replace(day=1)


def latest_complete_month(end_month=None):
    """Return a completed target month, defaulting to the previous UTC month."""
    today = datetime.now(timezone.utc).date()
    last = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    target = datetime.strptime(end_month, "%Y-%m").date() if end_month else last
    if target > last:
        raise ValueError("Updates only include completed calendar months.")
    return target


def read_database_state(connection, series_ids):
    """Return per-series latest months and existing monthly FX from PostgreSQL."""
    exists = connection.execute(
        text("SELECT to_regclass('energy.price_series')")
    ).scalar_one()
    if exists is None:
        raise ValueError("Initialize the database with python reproduce.py run first.")
    query = text("""
        SELECT s.series_id, s.currency, MAX(p.month) AS latest_month
        FROM energy.price_series AS s
        LEFT JOIN energy.price_observations AS p ON p.series_id = s.series_id
        WHERE s.series_id IN :series_ids
        GROUP BY s.series_id, s.currency
    """).bindparams(bindparam("series_ids", expanding=True))
    series = {
        row["series_id"]: dict(row)
        for row in connection.execute(
            query, {"series_ids": sorted(series_ids)}
        ).mappings()
    }
    rates = {
        (row["currency"], row["rate_date"]): dict(row)
        for row in connection.execute(
            text("SELECT * FROM energy.exchange_rates")
        ).mappings()
    }
    return series, rates


def pending_months(series_ids, stored, target):
    """Return each initialized series' next month, omitting up-to-date series."""
    uninitialized = sorted(
        series_id
        for series_id in series_ids
        if series_id not in stored or stored[series_id]["latest_month"] is None
    )
    if uninitialized:
        raise ValueError(
            "Initialize these series with python reproduce.py run first: "
            + ", ".join(uninitialized)
        )
    return {
        series_id: next_month(stored[series_id]["latest_month"])
        for series_id in sorted(series_ids)
        if stored[series_id]["latest_month"] < target
    }


def request_groups(collector, pending):
    """Group API requests by per-series start dates; download files only once."""
    if "series_ids" not in inspect.signature(collector).parameters:
        return [(min(pending.values()), sorted(pending))]
    groups = defaultdict(list)
    for series_id, month in pending.items():
        groups[month].append(series_id)
    return sorted(groups.items())


def collect_new_records(pipeline, pending, target, interval, retries):
    """Collect exact runs and keep only months beyond each series' stored end."""
    collector, processor = pipeline
    combined = {"data_sources": {}, "price_series": {}, "price_observations": {}}
    for index, (start, series_ids) in enumerate(request_groups(collector, pending)):
        if index:
            time.sleep(interval)
        run_ids = collect_all(
            [pipeline],
            start,
            target,
            interval,
            retries,
            series_ids=series_ids,
            refresh_all=False,
        )
        result = processor(export_csv=False, run_id=run_ids[processor.__module__])
        for row in result["data_sources"]:
            combined["data_sources"][row["source_id"]] = row
        for row in result["price_series"]:
            if row["series_id"] in pending:
                combined["price_series"][row["series_id"]] = row
        for row in result["price_observations"]:
            series_id = row["series_id"]
            if series_id in series_ids and pending[series_id] <= row["month"] <= target:
                key = (series_id, row["month"])
                existing = combined["price_observations"].get(key)
                if existing is not None and existing["value"] != row["value"]:
                    raise ValueError(f"Conflicting new observations: {key}")
                combined["price_observations"][key] = row
    return {table: list(records.values()) for table, records in combined.items()}


def required_fx(data):
    """Return non-USD currency-month pairs needed by one source's new prices."""
    series = {row["series_id"]: row for row in data["price_series"]}
    return {
        (series[row["series_id"]]["currency"], row["month"])
        for row in data["price_observations"]
        if series[row["series_id"]]["currency"] != "USD"
    }


def plan_fx_updates(stored, rates, prepared, today):
    """Select missing FX, today's current-month mean, and partial-month closures."""
    current = today.replace(day=1)
    currencies = {row["currency"] for row in stored.values()} - {"USD"}
    missing = set().union(*(required_fx(data) for _, data in prepared)) - rates.keys()
    plan = defaultdict(set)
    for currency, month in missing:
        plan[currency].add(month)
    for currency in currencies:
        existing = rates.get((currency, current))
        if (
            existing is None
            or existing["fetched_at"].astimezone(timezone.utc).date() < today
        ):
            plan[currency].add(current)
    for (currency, month), row in rates.items():
        fetched = row["fetched_at"].astimezone(timezone.utc).date()
        if (
            currency in currencies
            and month < current
            and fetched.replace(day=1) <= month
        ):
            plan[currency].add(month)
    return plan


def record_failure(summary, source, error):
    """Report one source failure while allowing unrelated sources to continue."""
    summary["failures"].append({"source": source, "error": str(error)})
    print(f"Failed {source}: {error}", flush=True)


def collect_updates(pipelines, stored, target, interval, retries, summary):
    """Prepare incremental source results without requiring every source to succeed."""
    prepared = []
    requested = False
    for pipeline in pipelines:
        _, processor = pipeline
        name = processor.__module__
        try:
            pending = pending_months(pipeline_series_ids(processor), stored, target)
            if not pending:
                print(f"Up to date: {name}", flush=True)
                summary["up_to_date"].append(name)
                continue
            if requested:
                time.sleep(interval)
            requested = True
            print(
                f"Updating {name}: {min(pending.values()):%Y-%m} to {target:%Y-%m}",
                flush=True,
            )
            data = collect_new_records(pipeline, pending, target, interval, retries)
            if data["price_observations"]:
                prepared.append((name, data))
            else:
                print(f"No new published prices: {name}", flush=True)
                summary["no_new_data"].append(name)
        except Exception as error:
            record_failure(summary, name, error)
    return prepared


def refresh_fx(engine, plan, rates, today, interval, retries, summary):
    """Fetch and commit selected FX months once per currency, returning failures."""
    failed_pairs = set()
    for index, (currency, months) in enumerate(sorted(plan.items())):
        if index:
            time.sleep(interval)
        try:
            print(f"Updating {currency} FX: {len(months)} months", flush=True)
            sources, records = retry_request(
                get_update_monthly_rates,
                {"currency": currency, "months": sorted(months), "today": today},
                interval,
                retries,
            )
            load_data(engine, sources, [], [], exchange_rates=records)
            rates.update({(row["currency"], row["rate_date"]): row for row in records})
            summary["fx_count"] += len(records)
        except Exception as error:
            failed_pairs.update((currency, month) for month in months)
            record_failure(summary, f"FX {currency}", error)
    return failed_pairs


def store_new_prices(engine, prepared, rates, failed_pairs, summary):
    """Append prices only when their FX is available; never revise stored prices."""
    for name, data in prepared:
        try:
            required = required_fx(data)
            unavailable = (required - rates.keys()) | (required & failed_pairs)
            if unavailable:
                raise ValueError(
                    f"Required monthly FX unavailable: {sorted(unavailable)}"
                )
            load_data(engine, **data, new_prices_only=True)
            count = len(data["price_observations"])
            summary["price_count"] += count
            print(f"Loaded {name}: {count} new prices", flush=True)
        except Exception as error:
            record_failure(summary, name, error)


def preview_updates(pipelines, stored, target, summary):
    """Print pending ranges and record initialization failures without API requests."""
    for _, processor in pipelines:
        name = processor.__module__
        try:
            pending = pending_months(pipeline_series_ids(processor), stored, target)
            if pending:
                print(
                    f"Would update {name}: "
                    f"{min(pending.values()):%Y-%m} to {target:%Y-%m}",
                    flush=True,
                )
            else:
                print(f"Up to date: {name}", flush=True)
        except ValueError as error:
            record_failure(summary, name, error)
    print("Dry run: no source requests or database writes.", flush=True)


def apply_updates(engine, pipelines, stored, rates, target, interval, retries, summary):
    """Collect pending prices, refresh required FX, and append successful sources."""
    prepared = collect_updates(pipelines, stored, target, interval, retries, summary)
    today = datetime.now(timezone.utc).date()
    plan = plan_fx_updates(stored, rates, prepared, today)
    if plan:
        time.sleep(interval)
    failed_pairs = refresh_fx(engine, plan, rates, today, interval, retries, summary)
    store_new_prices(engine, prepared, rates, failed_pairs, summary)


def update_project(
    countries=None, end_month=None, interval=10, retries=2, dry_run=False
):
    """Update initialized series and monthly FX once; return a per-source summary."""
    if interval < 0 or retries < 0:
        raise ValueError("Request interval and retry count must be nonnegative.")
    selected = tuple(countries) if countries is not None else COUNTRIES
    if not selected:
        raise ValueError("Select at least one country.")
    target = latest_complete_month(end_month)
    pipelines = discover_pipelines(selected)
    series_ids = set().union(
        *(pipeline_series_ids(processor) for _, processor in pipelines)
    )
    summary = {
        "price_count": 0,
        "fx_count": 0,
        "up_to_date": [],
        "no_new_data": [],
        "failures": [],
    }
    engine = create_database_engine()
    try:
        with engine.connect().execution_options(
            isolation_level="AUTOCOMMIT"
        ) as connection:
            acquired = connection.execute(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": UPDATE_LOCK}
            ).scalar_one()
            if not acquired:
                print("Another update is already running; skipped.", flush=True)
                summary["already_running"] = True
                return summary
            try:
                stored, rates = read_database_state(connection, series_ids)
                if dry_run:
                    preview_updates(pipelines, stored, target, summary)
                    return summary
                apply_updates(
                    engine, pipelines, stored, rates, target, interval, retries, summary
                )
            finally:
                connection.execute(
                    text("SELECT pg_advisory_unlock(:key)"), {"key": UPDATE_LOCK}
                )
    finally:
        engine.dispose()
    print(
        f"Update finished: {summary['price_count']} new prices; "
        f"{summary['fx_count']} FX means; {len(summary['failures'])} failures.",
        flush=True,
    )
    return summary


def add_update_arguments(parser):
    """Add daily update options shared by the standalone and unified entries."""
    parser.add_argument("--countries", nargs="+", choices=COUNTRIES, default=None)
    parser.add_argument("--end", default=None, help="Last complete month: YYYY-MM.")
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show pending ranges without collecting or writing data.",
    )


def main():
    """Run one incremental update; a daily scheduler can invoke this command."""
    parser = argparse.ArgumentParser(
        description="Append new energy prices and update FX."
    )
    add_update_arguments(parser)
    args = parser.parse_args()
    try:
        result = update_project(
            args.countries, args.end, args.interval, args.retries, dry_run=args.dry_run
        )
    except Exception as error:
        parser.exit(1, f"Update failed: {error}\n")
    if result["failures"]:
        parser.exit(1, "Update finished with source failures.\n")


if __name__ == "__main__":
    main()
