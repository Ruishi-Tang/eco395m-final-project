"""Shared local snapshot and record helpers for the U.S. processors."""

import csv
import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_ROOT = PROJECT_ROOT / "data" / "raw" / "US"
OUTPUT_ROOT = PROJECT_ROOT / "data" / "processed" / "US"

TABLE_FIELDS = {
    "data_sources": ("source_id", "source_name", "source_url", "access_method"),
    "price_series": (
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
    ),
    "price_observations": (
        "series_id",
        "month",
        "value",
        "source_updated_at",
        "fetched_at",
    ),
}


def now_utc():
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def month_range(start, end):
    """Return inclusive first-of-month dates from YYYY-MM bounds."""
    if any(not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value) for value in (start, end)):
        raise ValueError("Use YYYY-MM for start and end.")
    start_date = date.fromisoformat(f"{start}-01")
    end_date = date.fromisoformat(f"{end}-01")
    if start_date > end_date:
        raise ValueError("The start month must be on or before the end month.")
    first = start_date.year * 12 + start_date.month - 1
    last = end_date.year * 12 + end_date.month - 1
    return [date(number // 12, number % 12 + 1, 1) for number in range(first, last + 1)]


def collection_months(start, end):
    """Return requested months, defaulting to the last completed Chicago month."""
    today = datetime.now(ZoneInfo("America/Chicago")).date()
    last_complete = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    months = month_range(
        start, end if end is not None else last_complete.strftime("%Y-%m")
    )
    if months[-1] > last_complete:
        raise ValueError("The end month must be a completed calendar month.")
    return months


def atomic_write(path, data):
    """Replace a file with supplied bytes after writing its temporary copy."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def save_json(path, value):
    """Write a UTF-8 JSON document atomically."""
    atomic_write(
        path, (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    )


def read_json(path):
    """Read a UTF-8 JSON document."""
    return json.loads(path.read_text(encoding="utf-8"))


def start_run(raw_dir, months):
    """Create and save a collection manifest for the requested months."""
    timestamp = now_utc()
    run_id = timestamp.strftime("%Y%m%dT%H%M%S%fZ")
    folder = raw_dir / "runs" / run_id
    folder.mkdir(parents=True)
    manifest = {
        "run_id": run_id,
        "status": "collecting",
        "started_at": timestamp.isoformat(),
        "start_month": months[0].strftime("%Y-%m"),
        "end_month": months[-1].strftime("%Y-%m"),
        "snapshots": [],
    }
    save_json(folder / "manifest.json", manifest)
    return manifest


def finish_run(raw_dir, manifest):
    """Mark a manifest complete and select it as the default run."""
    manifest["status"] = "complete"
    manifest["completed_at"] = now_utc().isoformat()
    run_id = manifest["run_id"]
    save_json(raw_dir / "runs" / run_id / "manifest.json", manifest)
    save_json(raw_dir / "latest_run.json", {"run_id": run_id})
    return run_id


def run_manifest(raw_dir, run_id=None, *, allow_explicit_partial=False):
    """Read a saved run, allowing a partial run only by explicit selection."""
    accept_partial = run_id is not None and allow_explicit_partial
    if run_id is None:
        run_id = read_json(raw_dir / "latest_run.json")["run_id"]
    if not re.fullmatch(r"[0-9]{8}T[0-9]{12}Z", run_id):
        raise ValueError(f"Invalid run_id: {run_id!r}")
    manifest = read_json(raw_dir / "runs" / run_id / "manifest.json")
    statuses = {"complete", "partial"} if accept_partial else {"complete"}
    if manifest["run_id"] != run_id or manifest["status"] not in statuses:
        raise ValueError(f"Run {run_id} is not complete.")
    return manifest


def fetch_bytes(url, before_attempt=None, headers=None):
    """Retry temporary HTTP/network errors with bounded backoff."""
    request = Request(
        url, headers={"User-Agent": "eco395m-final-project/1.0", **(headers or {})}
    )
    for attempt in range(6):
        if before_attempt is not None:
            before_attempt()
        try:
            with urlopen(request, timeout=50) as response:
                return response.read()
        except HTTPError as error:
            if error.code not in {429, 500, 502, 503, 504} or attempt == 5:
                raise
            retry_after = error.headers.get("Retry-After", "")
            delay = 3 * 2**attempt
            if retry_after.isdigit():
                delay = max(delay, int(retry_after) + 0.5)
        except (URLError, TimeoutError, ConnectionError):
            if attempt == 5:
                raise
            delay = 3 * 2**attempt
        time.sleep(min(delay, 60))
    raise AssertionError("Unreachable retry state")


def series_record(
    series_id,
    name,
    source_id,
    source_series_id,
    product_family,
    product,
    unit,
    price_type,
    *,
    carbon_group=None,
    market_name="United States",
    market_scope="national",
):
    """Build USD monthly series metadata in the shared field order."""
    return dict(
        zip(
            TABLE_FIELDS["price_series"],
            (
                series_id,
                name,
                source_id,
                source_series_id,
                "US",
                market_name,
                market_scope,
                product_family,
                product,
                carbon_group,
                None,
                None,
                None,
                None,
                "USD",
                unit,
                "monthly",
                price_type,
            ),
            strict=True,
        )
    )


def observation(series_id, month, value, fetched_at, source_updated_at=None):
    """Build one typed, first-of-month price observation."""
    return {
        "series_id": series_id,
        "month": month,
        "value": value,
        "source_updated_at": source_updated_at,
        "fetched_at": fetched_at,
    }


def write_csv(path, fields, rows):
    """Write records in the specified CSV field order."""
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def result_records(sources, series, observations, output_dir, export_csv):
    """Return the three shared record lists and optionally export them."""
    result = {
        "data_sources": sources,
        "price_series": series,
        "price_observations": sorted(
            observations, key=lambda row: (row["series_id"], row["month"])
        ),
    }
    if export_csv:
        output_dir.mkdir(parents=True, exist_ok=True)
        for table, rows in result.items():
            write_csv(output_dir / f"{table}.csv", TABLE_FIELDS[table], rows)
    return result
