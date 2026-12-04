import calendar
import json
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "exchange_rates"
SOURCE_ID = "frankfurter_ecb"
SOURCE_URL = "https://frankfurter.dev/"
API_URL = "https://api.frankfurter.dev/v2/providers/ecb/rates"


def save_json(path, content):
    """Write content to path, encoding Decimal values as strings."""
    path.write_text(
        json.dumps(content, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def read_fx_snapshot(run_id=None):
    """Return the saved run_id snapshot, or the latest, without API access."""
    if run_id is None:
        run_id = json.loads((RAW_DIR / "latest_run.json").read_text(encoding="utf-8"))[
            "run_id"
        ]
    return json.loads(
        (RAW_DIR / "runs" / run_id / "response.json").read_text(encoding="utf-8")
    )


def daily_cache(snapshot):
    """Return monthly date-keyed rates and fetch times from a saved snapshot."""
    cached = defaultdict(dict)
    fetched = {}
    if snapshot is None:
        return cached, fetched
    allowed = set(snapshot.get("cached_months", snapshot["requested_months"]))
    provenance = snapshot.get("month_fetched_at", {})
    for month in allowed:
        fetched[date.fromisoformat(month)] = provenance.get(
            month, snapshot["fetched_at"]
        )
    for row in json.loads(snapshot["response_text"], parse_float=Decimal):
        day = date.fromisoformat(row["date"])
        month = day.replace(day=1)
        if month.isoformat() in allowed:
            cached[month][day] = row
    return cached, fetched


def calculate_monthly_rates(snapshot, months):
    """Return one USD-per-NZD mean per requested month, counting each day once."""
    cached, fetched = daily_cache(snapshot)
    records = []
    for month in sorted(set(months)):
        rates = [Decimal(str(row["rate"])) for row in cached[month].values()]
        if rates:
            records.append(
                {
                    "currency": "NZD",
                    "rate_date": month,
                    "exchange_rate_to_usd": sum(rates, Decimal("0")) / len(rates),
                    "source_id": SOURCE_ID,
                    "fetched_at": datetime.fromisoformat(fetched[month]),
                }
            )
    return records


def month_ranges(months):
    """Return consecutive month groups from the supplied first-of-month dates."""
    groups = []
    for month in sorted(set(months)):
        if groups:
            last = groups[-1][-1]
            consecutive = (
                month.year * 12 + month.month == last.year * 12 + last.month + 1
            )
        else:
            consecutive = False
        if consecutive:
            groups[-1].append(month)
        else:
            groups.append([month])
    return groups


def months_to_refresh(months, cached, fetched, today):
    """Select missing months, today's current-month refresh, and finalizations."""
    current_month = today.replace(day=1)
    pending = []
    for month in months:
        timestamp = fetched.get(month)
        fetched_day = datetime.fromisoformat(timestamp).date() if timestamp else None
        if month == current_month:
            if fetched_day != today:
                pending.append(month)
        elif (
            not cached.get(month)
            or fetched_day is None
            or (fetched_day.year, fetched_day.month) <= (month.year, month.month)
        ):
            # A month cached while still in progress needs one complete-month fetch.
            pending.append(month)
    return pending


def refresh_months(cached, fetched, months, today):
    """Replace selected months with API observations through today; return requests."""
    requests = []
    current_month = today.replace(day=1)
    for group in month_ranges(months):
        last = group[-1]
        end = min(
            last.replace(day=calendar.monthrange(last.year, last.month)[1]), today
        )
        url = (
            API_URL
            + "?"
            + urlencode(
                {
                    "base": "NZD",
                    "quotes": "USD",
                    "from": group[0].isoformat(),
                    "to": end.isoformat(),
                }
            )
        )
        with urlopen(url, timeout=60) as response:
            response_text = response.read().decode("utf-8")
        collected_at = datetime.now(timezone.utc).isoformat()
        received = defaultdict(dict)
        for row in json.loads(response_text, parse_float=Decimal):
            day = date.fromisoformat(row["date"])
            month = day.replace(day=1)
            if month in group and day <= today:
                received[month][day] = row
        missing = {month for month in group if not received[month]}
        if missing - {current_month}:
            raise ValueError(f"API returned no FX observations for {sorted(missing)}")
        for month in group:
            # Early-month non-business days can legitimately have no published rate.
            if received[month]:
                cached[month] = received[month]
            fetched[month] = collected_at
        requests.append(
            {
                "request_url": url,
                "fetched_at": collected_at,
                "response_text": response_text,
            }
        )
    return requests


def save_cache(previous, cached, fetched, months, requests):
    """Save a replayable daily cache and return its snapshot dictionary."""
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%S%fZ")
    daily_rows = [
        row for month in sorted(cached) for day, row in sorted(cached[month].items())
    ]
    snapshot = {
        "run_id": run_id,
        "snapshot_kind": "assembled_daily_cache",
        "parent_run_id": previous["run_id"] if previous else None,
        "saved_at": now.isoformat(),
        "fetched_at": max(fetched.values()),
        "requested_months": [month.isoformat() for month in months],
        "cached_months": [month.isoformat() for month in sorted(fetched)],
        "month_fetched_at": {
            month.isoformat(): value for month, value in fetched.items()
        },
        "response_text": json.dumps(daily_rows, default=str),
        "requests": requests,
    }
    folder = RAW_DIR / "runs" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    save_json(folder / "response.json", snapshot)
    save_json(RAW_DIR / "latest_run.json", {"run_id": run_id})
    return snapshot


def get_nzd_monthly_rates(months, run_id=None):
    """Return FX sources and monthly means; run_id replays offline.

    Online runs refresh the current month at most once per UTC day, backfill
    missing history, and finalize partial months after month-end. Daily means
    use published observations only; running this function requires a caller
    or an external scheduler.
    """
    months = sorted(set(months))
    if not months:
        return [], []
    today = datetime.now(timezone.utc).date()
    current_month = today.replace(day=1)
    if any(month.day != 1 or month > current_month for month in months):
        raise ValueError("FX months must be first-of-month dates, not future months.")
    required = set(months)
    if run_id is not None:
        snapshot = read_fx_snapshot(run_id)
        print(f"FX: using saved snapshot {run_id}; no API request.")
    else:
        months = sorted(required | {current_month})
        previous = (
            read_fx_snapshot() if (RAW_DIR / "latest_run.json").exists() else None
        )
        cached, fetched = daily_cache(previous)
        # Finalize even a cached partial month no longer used by a price series.
        partial = {
            month
            for month, timestamp in fetched.items()
            if month < current_month
            and datetime.fromisoformat(timestamp).date().replace(day=1) <= month
        }
        pending = months_to_refresh(
            sorted(set(months) | partial), cached, fetched, today
        )
        requests = refresh_months(cached, fetched, pending, today)
        if (
            previous is not None
            and not pending
            and (
                set(previous["requested_months"])
                == {month.isoformat() for month in months}
            )
        ):
            snapshot = previous
        else:
            snapshot = save_cache(previous, cached, fetched, months, requests)
        print(f"FX: {len(pending)} refreshed months; {len(requests)} API requests.")
    records = calculate_monthly_rates(snapshot, months)
    if not required.issubset({record["rate_date"] for record in records}):
        raise ValueError("The FX snapshot does not cover every requested price month.")
    sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": "Frankfurter API - ECB reference rates",
            "source_url": SOURCE_URL,
            "access_method": "api",
        }
    ]
    return sources, records
