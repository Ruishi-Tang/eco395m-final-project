import calendar
import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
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
    """Write JSON while preserving decimal values as strings."""
    path.write_text(
        json.dumps(content, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def read_fx_snapshot(run_id=None):
    """Read an original or cache-assembled snapshot without network access."""
    if run_id is None:
        run_id = json.loads(
            (RAW_DIR / "latest_run.json").read_text(encoding="utf-8")
        )["run_id"]
    return json.loads(
        (RAW_DIR / "runs" / run_id / "response.json").read_text(
            encoding="utf-8"
        )
    )


def calculate_monthly_rates(snapshot, months):
    """Average published daily USD-per-NZD rates, preserving collection dates."""
    requested = set(months)
    values = defaultdict(list)
    for row in json.loads(snapshot["response_text"], parse_float=Decimal):
        month = date.fromisoformat(row["date"]).replace(day=1)
        if month in requested:
            values[month].append(Decimal(str(row["rate"])))
    provenance = snapshot.get("month_fetched_at", {})
    return [
        {
            "currency": "NZD",
            "rate_date": month,
            "exchange_rate_to_usd": sum(rates, Decimal("0")) / len(rates),
            "source_id": SOURCE_ID,
            "fetched_at": datetime.fromisoformat(
                provenance.get(month.isoformat(), snapshot["fetched_at"])
            ),
        }
        for month, rates in sorted(values.items())
    ]


def month_ranges(months):
    """Group consecutive months so separated gaps do not refetch history."""
    groups = []
    for month in sorted(months):
        number = month.year * 12 + month.month - 1
        if groups:
            last = groups[-1][-1]
            last_number = last.year * 12 + last.month - 1
        if groups and number == last_number + 1:
            groups[-1].append(month)
        else:
            groups.append([month])
    return groups


def get_nzd_monthly_rates(
    months, run_id=None, refresh_recent_months=2,
    max_age_hours=24, force_refresh=False,
):
    """Reuse history; refresh missing or expired recent months only.

    Explicit run_id is strictly offline. Cache hits preserve fetched_at.
    force_refresh permits deliberate historical revision retrieval.
    """
    months = sorted(set(months))
    if not months:
        return [], []
    now = datetime.now(timezone.utc)
    current_month = now.date().replace(day=1)
    if any(m.day != 1 or m >= current_month for m in months):
        raise ValueError("FX months must be first-of-month completed months.")

    if run_id is not None:
        snapshot = read_fx_snapshot(run_id)
        print(f"FX: using saved snapshot {run_id}; no API request.")
    else:
        previous = (
            read_fx_snapshot() if (RAW_DIR / "latest_run.json").exists()
            else None
        )
        cached = defaultdict(list)
        fetched = {}
        if previous is not None:
            allowed = set(previous.get(
                "cached_months", previous["requested_months"]
            ))
            provenance = previous.get("month_fetched_at", {})
            for row in json.loads(previous["response_text"], parse_float=Decimal):
                month = date.fromisoformat(row["date"]).replace(day=1)
                if month.isoformat() in allowed:
                    cached[month].append(row)
                    fetched[month] = provenance.get(
                        month.isoformat(), previous["fetched_at"]
                    )

        cutoff = current_month.year * 12 + current_month.month - 1
        cutoff -= refresh_recent_months
        pending = []
        for month in months:
            recent = month.year * 12 + month.month - 1 >= cutoff
            expired = (
                month in fetched
                and now - datetime.fromisoformat(fetched[month])
                >= timedelta(hours=max_age_hours)
            )
            if force_refresh or not cached.get(month) or (recent and expired):
                pending.append(month)

        requests = []
        for group in month_ranges(pending):
            last = group[-1]
            end = last.replace(day=calendar.monthrange(last.year, last.month)[1])
            url = API_URL + "?" + urlencode({
                "base": "NZD", "quotes": "USD",
                "from": group[0].isoformat(), "to": end.isoformat(),
            })
            with urlopen(url, timeout=60) as response:
                response_text = response.read().decode("utf-8")
            collected_at = datetime.now(timezone.utc).isoformat()
            received = defaultdict(list)
            for row in json.loads(response_text, parse_float=Decimal):
                month = date.fromisoformat(row["date"]).replace(day=1)
                if month in group:
                    received[month].append(row)
            # Essential coverage handling: do not label missing FX as refreshed.
            missing = set(group) - set(received)
            if missing:
                raise ValueError(f"API returned no FX observations for {sorted(missing)}")
            for month in group:
                cached[month] = received[month]
                fetched[month] = collected_at
            requests.append({
                "request_url": url, "fetched_at": collected_at,
                "response_text": response_text,
            })

        reused = len(months) - len(pending)
        print(f"FX: {reused} cached months, {len(pending)} fetched months; "
              f"{len(requests)} API requests.")
        if previous is not None and not pending and set(previous["requested_months"]) == {m.isoformat() for m in months}:
            snapshot = previous
        else:
            saved_at = datetime.now(timezone.utc)
            new_id = saved_at.strftime("%Y%m%dT%H%M%S%fZ")
            daily_rows = [row for month in sorted(cached) for row in cached[month]]
            snapshot = {
                "run_id": new_id,
                "snapshot_kind": "assembled_daily_cache",
                "parent_run_id": previous["run_id"] if previous else None,
                "saved_at": saved_at.isoformat(),
                "fetched_at": max(fetched.values()),
                "requested_months": [m.isoformat() for m in months],
                "cached_months": [m.isoformat() for m in sorted(cached)],
                "month_fetched_at": {m.isoformat(): t for m, t in fetched.items()},
                "response_text": json.dumps(daily_rows, default=str),
                "requests": requests,
            }
            folder = RAW_DIR / "runs" / new_id
            folder.mkdir(parents=True, exist_ok=True)
            save_json(folder / "response.json", snapshot)
            save_json(RAW_DIR / "latest_run.json", {"run_id": new_id})
            print(f"FX snapshot saved: {new_id}")

    records = calculate_monthly_rates(snapshot, months)
    # Offline reuse must cover all requested months, not silently return a subset.
    if {r["rate_date"] for r in records} != set(months):
        raise ValueError("The selected FX snapshot does not cover every requested month.")
    sources = [{
        "source_id": SOURCE_ID,
        "source_name": "Frankfurter API - ECB reference rates",
        "source_url": SOURCE_URL,
        "access_method": "api",
    }]
    return sources, records
