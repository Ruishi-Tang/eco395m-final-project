"""Append new monthly energy prices and refresh monthly FX for a daily scheduler."""

import importlib
import inspect
import sys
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
from database.collection_progress import (
    CREATE_PROGRESS_TABLE_SQL,
    HISTORY_RECHECK_DAYS,
    read_collection_progress,
)
from database.initialize_database import create_database_engine
from database.load_data import load_data

UPDATE_LOCK = 395056
RECENT_MONTHS = 3


def pipeline_series_ids(processor):
    """Read project series IDs from a processor's existing product constants."""
    module = importlib.import_module(processor.__module__)
    for name in ("prepare_metadata", "gasoline_metadata"):
        function = getattr(module, name, None)
        if callable(function) and all(
            parameter.default is not inspect.Parameter.empty
            for parameter in inspect.signature(function).parameters.values()
        ):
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
    """Return observed months per series and existing monthly FX from PostgreSQL."""
    exists = connection.execute(
        text("SELECT to_regclass('energy.price_series')")
    ).scalar_one()
    if exists is None:
        raise ValueError("Initialize the database with python reproduce.py first.")
    query = text("""
        SELECT s.series_id, s.currency,
               ARRAY_AGG(p.month) FILTER (WHERE p.month IS NOT NULL) AS months
        FROM energy.price_series AS s
        LEFT JOIN energy.price_observations AS p ON p.series_id = s.series_id
        WHERE s.series_id IN :series_ids
        GROUP BY s.series_id, s.currency
    """).bindparams(bindparam("series_ids", expanding=True))
    series = {
        row["series_id"]: {**dict(row), "months": set(row["months"] or [])}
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


def shift_month(month, offset):
    """Move a first-of-month date by a signed number of calendar months."""
    number = month.year * 12 + month.month - 1 + offset
    return month.replace(year=number // 12, month=number % 12 + 1, day=1)


def merge_ranges(ranges):
    """Merge overlapping or adjacent request ranges without filling other gaps."""
    merged = []
    for start, end in sorted(ranges):
        if merged and start <= next_month(merged[-1][1]):
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def collection_plan(series_ids, stored, progress, target, now):
    """Check recent months daily and older missing months every thirty days.

    Existing databases without checkpoints start with the recent window; their
    first historical review is scheduled thirty days after a successful update.
    A stale checkpoint also catches months missed while the scheduler was off.
    """
    missing = sorted(series_ids - stored.keys())
    if missing:
        raise ValueError(
            "Initialize these series with python reproduce.py first: "
            + ", ".join(missing)
        )
    today = now.date()
    recent_start = shift_month(target, 1 - RECENT_MONTHS)
    recent_due = (
        progress is None
        or progress["checked_at"].astimezone(timezone.utc).date() < today
        or progress["checked_through"] < target
    )
    history_due = progress is not None and progress["next_history_check"] <= today
    if not recent_due and not history_due:
        return [], None
    ranges = []
    if recent_due:
        start = recent_start
        if progress is not None:
            start = min(start, next_month(progress["checked_through"]))
        ranges.append((start, target))
    if history_due:
        month = target.replace(year=2021, month=1, day=1)
        while month < recent_start:
            if any(month not in stored[series_id]["months"] for series_id in series_ids):
                ranges.append((month, month))
            month = next_month(month)
    checkpoint = {
        "checked_through": max(target, progress["checked_through"]) if progress else target,
        "checked_at": now,
        "next_history_check": (
            today + timedelta(days=HISTORY_RECHECK_DAYS)
            if progress is None or history_due else progress["next_history_check"]
        ),
    }
    return merge_ranges(ranges), checkpoint


def collect_new_records(pipeline, series_ids, ranges, stored, interval, retries):
    """Collect fresh request ranges and retain only previously missing prices."""
    collector, processor = pipeline
    combined = {"data_sources": {}, "price_series": {}, "price_observations": {}}
    tax_error = None
    for index, (start, end) in enumerate(ranges):
        if index:
            time.sleep(interval)
        run_ids = collect_all(
            [pipeline],
            start,
            end,
            interval,
            retries,
            series_ids=series_ids,
            refresh_all=True,
            allow_partial=True,
        )
        result = processor(run_id=run_ids[processor.__module__])
        if "tax_error" in result:
            tax_error = result["tax_error"]
        for row in result["data_sources"]:
            combined["data_sources"][row["source_id"]] = row
        for row in result["price_series"]:
            if row["series_id"] in series_ids:
                combined["price_series"][row["series_id"]] = row
        for row in result["price_observations"]:
            series_id = row["series_id"]
            if (
                series_id in series_ids
                and start <= row["month"] <= end
                and row["month"] not in stored[series_id]["months"]
            ):
                key = (series_id, row["month"])
                existing = combined["price_observations"].get(key)
                if existing is not None and existing["value"] != row["value"]:
                    raise ValueError(f"Conflicting new observations: {key}")
                combined["price_observations"][key] = row
    data = {table: list(records.values()) for table, records in combined.items()}
    if tax_error:
        data["tax_error"] = tax_error
    return data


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


def collect_updates(pipelines, stored, progress, target, interval, retries, summary):
    """Prepare incremental source results without requiring every source to succeed."""
    prepared = []
    requested = False
    for pipeline in pipelines:
        _, processor = pipeline
        name = processor.__module__
        try:
            series_ids = pipeline_series_ids(processor)
            ranges, checkpoint = collection_plan(
                series_ids, stored, progress.get(name), target,
                datetime.now(timezone.utc),
            )
            if checkpoint is None:
                print(f"Up to date: {name}", flush=True)
                summary["up_to_date"].append(name)
                continue
            if requested and ranges:
                time.sleep(interval)
            requested = requested or bool(ranges)
            for start, end in ranges:
                print(f"Checking {name}: {start:%Y-%m} to {end:%Y-%m}", flush=True)
            data = collect_new_records(
                pipeline, series_ids, ranges, stored, interval, retries
            )
            # Save retail prices but leave the checkpoint due for the next retry.
            if "tax_error" in data:
                record_failure(summary, name, data.pop("tax_error"))
            else:
                data["collection_progress"] = [{"pipeline": name, **checkpoint}]
            prepared.append((name, data))
            if not data["price_observations"]:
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


def apply_updates(
    engine, pipelines, stored, rates, progress, target, interval, retries, summary
):
    """Collect pending prices, refresh required FX, and append successful sources."""
    prepared = collect_updates(pipelines, stored, progress, target, interval, retries, summary)
    today = datetime.now(timezone.utc).date()
    plan = plan_fx_updates(stored, rates, prepared, today)
    if plan:
        time.sleep(interval)
    failed_pairs = refresh_fx(engine, plan, rates, today, interval, retries, summary)
    store_new_prices(engine, prepared, rates, failed_pairs, summary)


def update_project(countries=None, end_month=None, interval=10, retries=2):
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
                connection.execute(text(CREATE_PROGRESS_TABLE_SQL))
                progress = read_collection_progress(connection)
                apply_updates(
                    engine, pipelines, stored, rates, progress, target,
                    interval, retries, summary,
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


def main():
    """Update all configured countries once using the deployment database."""
    if len(sys.argv) != 1:
        raise SystemExit("Run this program without arguments: python update_project.py")
    try:
        result = update_project()
    except Exception as error:
        raise SystemExit(f"Update failed: {error}") from error
    if result["failures"]:
        raise SystemExit("Update finished with source failures.")


if __name__ == "__main__":
    main()
