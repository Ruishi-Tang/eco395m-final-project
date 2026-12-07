import calendar
import json
import time
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "exchange_rates"
SOURCE_URL = "https://frankfurter.dev/"
API_URL = "https://api.frankfurter.dev/v2/providers/ecb/rates"
FX_PROVIDERS = {
    "NZD": "ecb",
    "EUR": "ecb",
    "JPY": "ecb",
    "CLP": "bcch",
}


def save_json(path, content):
    """Write content to path, encoding Decimal values as strings."""
    path.write_text(
        json.dumps(content, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def currency_raw_dir(currency):
    """Return the isolated currency cache, preserving the existing NZD directory."""
    return RAW_DIR if currency == "NZD" else RAW_DIR / currency


def read_fx_snapshot(run_id=None, currency="NZD"):
    """Return the saved run_id snapshot, or the latest, without API access."""
    folder = currency_raw_dir(currency)
    if run_id is None:
        run_id = json.loads((folder / "latest_run.json").read_text(encoding="utf-8"))[
            "run_id"
        ]
    return json.loads(
        (folder / "runs" / run_id / "response.json").read_text(encoding="utf-8")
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


def calculate_monthly_rates(snapshot, months, currency="NZD"):
    """Return USD per currency unit, averaged over unique published dates."""
    cached, fetched = daily_cache(snapshot)
    return monthly_rate_records(cached, fetched, months, currency)


def monthly_rate_records(cached, fetched, months, currency):
    """Return monthly means from unique published daily observations."""
    records = []
    for month in sorted(set(months)):
        rates = [Decimal(str(row["rate"])) for row in cached[month].values()]
        if rates:
            records.append(
                {
                    "currency": currency,
                    "rate_date": month,
                    "exchange_rate_to_usd": sum(rates, Decimal("0")) / len(rates),
                    "source_id": "frankfurter_" + FX_PROVIDERS[currency],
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


def refresh_months(cached, fetched, months, today, currency="NZD"):
    """Replace selected months with API observations through today; return requests."""
    requests = []
    current_month = today.replace(day=1)
    provider = FX_PROVIDERS[currency]
    endpoint = (
        API_URL
        if provider == "ecb"
        else (f"https://api.frankfurter.dev/v2/providers/{provider}/rates")
    )
    for group in month_ranges(months):
        if requests:
            time.sleep(10)
        last = group[-1]
        end = min(
            last.replace(day=calendar.monthrange(last.year, last.month)[1]), today
        )
        url = (
            endpoint
            + "?"
            + urlencode(
                {
                    "base": currency,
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
            if row["base"] != currency or row["quote"] != "USD":
                raise ValueError(f"Unexpected FX currency pair for {currency}.")
            rate = Decimal(str(row["rate"]))
            if not rate.is_finite() or rate <= 0:
                raise ValueError(f"Invalid daily exchange rate for {currency}.")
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


def save_cache(previous, cached, fetched, months, requests, currency="NZD"):
    """Save a replayable daily cache and return its snapshot dictionary."""
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%S%fZ")
    daily_rows = [
        row for month in sorted(cached) for day, row in sorted(cached[month].items())
    ]
    snapshot = {
        "run_id": run_id,
        "snapshot_kind": "assembled_daily_cache",
        "currency": currency,
        "provider": FX_PROVIDERS[currency],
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
    base = currency_raw_dir(currency)
    folder = base / "runs" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    save_json(folder / "response.json", snapshot)
    save_json(base / "latest_run.json", {"run_id": run_id})
    return snapshot


def refresh_currency_cache(currency, requested, today, fresh=False):
    """Return refreshed FX data; fresh=True bypasses all saved observations."""
    required = set(requested)
    current_month = today.replace(day=1)
    months = sorted(required | {current_month})
    previous = (
        read_fx_snapshot(currency=currency)
        if not fresh and (currency_raw_dir(currency) / "latest_run.json").exists()
        else None
    )
    cached, fetched = daily_cache(previous)
    # Finalize even a cached partial month no longer used by a price series.
    partial = {
        month
        for month, timestamp in fetched.items()
        if month < current_month
        and datetime.fromisoformat(timestamp).date().replace(day=1) <= month
    }
    pending = months_to_refresh(sorted(set(months) | partial), cached, fetched, today)
    requests = refresh_months(cached, fetched, pending, today, currency)
    if (
        previous is not None
        and not pending
        and (
            set(previous["requested_months"]) == {month.isoformat() for month in months}
        )
    ):
        snapshot = previous
    else:
        snapshot = save_cache(previous, cached, fetched, months, requests, currency)
    print(
        f"FX {currency}: {len(pending)} refreshed months; "
        f"{len(requests)} API requests."
    )
    return snapshot, months


def get_currency_monthly_rates(currency, months, run_id=None, fresh=False):
    """Return FX sources and monthly means; run_id replays offline.

    fresh=True retrieves all requested history online. Otherwise, refresh the
    current month at most once per UTC day, backfill missing history, and
    finalize partial months after month-end. Means use published dates only.
    """
    if currency not in FX_PROVIDERS:
        raise ValueError(f"No configured FX provider for {currency}.")
    months = sorted(set(months))
    if not months:
        return [], []
    today = datetime.now(timezone.utc).date()
    current_month = today.replace(day=1)
    if any(month.day != 1 or month > current_month for month in months):
        raise ValueError("FX months must be first-of-month dates, not future months.")
    required = set(months)
    if fresh and run_id is not None:
        raise ValueError("A fresh online request cannot reuse an FX run ID.")
    if run_id is not None:
        snapshot = read_fx_snapshot(run_id, currency)
        print(f"FX {currency}: using saved snapshot {run_id}; no API request.")
    else:
        snapshot, months = refresh_currency_cache(currency, months, today, fresh=fresh)
    records = calculate_monthly_rates(snapshot, months, currency)
    if not required.issubset({record["rate_date"] for record in records}):
        raise ValueError("The FX snapshot does not cover every requested price month.")
    return fx_sources(currency), records


def fx_sources(currency):
    """Return metadata for the configured official exchange-rate provider."""
    sources = [
        {
            "source_id": "frankfurter_" + FX_PROVIDERS[currency],
            "source_name": (
                "Frankfurter API - ECB reference rates"
                if FX_PROVIDERS[currency] == "ecb"
                else "Frankfurter API - Banco Central de Chile reference rates"
            ),
            "source_url": SOURCE_URL,
            "access_method": "api",
        }
    ]
    return sources


def get_nzd_monthly_rates(months, run_id=None):
    """Return NZD/USD monthly means using the existing cache and calling interface."""
    return get_currency_monthly_rates("NZD", months, run_id)


def get_monthly_rates(months_by_currency, run_ids=None, fresh=False):
    """Return monthly FX records, optionally retrieving all required dates online."""
    run_ids = run_ids or {}
    currencies = sorted(
        currency
        for currency, months in months_by_currency.items()
        if currency != "USD" and months
    )
    unsupported = set(currencies) - FX_PROVIDERS.keys()
    if unsupported:
        raise ValueError(
            "No configured FX provider for: " + ", ".join(sorted(unsupported))
        )
    sources = {}
    rates = []
    for index, currency in enumerate(currencies):
        if index:
            time.sleep(10)
        currency_sources, currency_rates = get_currency_monthly_rates(
            currency, months_by_currency[currency], run_ids.get(currency), fresh=fresh
        )
        for source in currency_sources:
            sources[source["source_id"]] = source
        rates.extend(currency_rates)
    return list(sources.values()), rates


def get_update_monthly_rates(currency, months, today=None):
    """Fetch only selected FX months online without reading or writing snapshots."""
    if currency not in FX_PROVIDERS:
        raise ValueError(f"No configured FX provider for {currency}.")
    today = today or datetime.now(timezone.utc).date()
    months = sorted(set(months))
    if not months:
        return [], []
    if any(month.day != 1 or month > today.replace(day=1) for month in months):
        raise ValueError("FX months must be first-of-month dates, not future months.")
    cached = defaultdict(dict)
    fetched = {}
    refresh_months(cached, fetched, months, today, currency)
    records = monthly_rate_records(cached, fetched, months, currency)
    return fx_sources(currency), records
