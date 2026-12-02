import calendar
import json
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen


PROJECT_ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "exchange_rates"
)

SOURCE_ID = "frankfurter_ecb"
SOURCE_URL = "https://frankfurter.dev/"

API_URL = (
    "https://api.frankfurter.dev/v2/providers/ecb/rates"
)


def save_json(path, content):
    """Save an original API snapshot and its collection metadata."""
    path.write_text(
        json.dumps(
            content,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def read_fx_snapshot(run_id=None):
    """Read saved daily FX data without accessing the API."""
    if run_id is None:
        latest = json.loads(
            (RAW_DIR / "latest_run.json").read_text(
                encoding="utf-8"
            )
        )

        run_id = latest["run_id"]

    snapshot_path = (
        RAW_DIR
        / "runs"
        / run_id
        / "response.json"
    )

    return json.loads(
        snapshot_path.read_text(
            encoding="utf-8"
        )
    )


def calculate_monthly_rates(snapshot, months):
    """Calculate arithmetic monthly means from published daily rates."""
    requested_months = set(months)

    daily_rows = json.loads(
        snapshot["response_text"],
        parse_float=Decimal,
    )

    monthly_values = defaultdict(list)

    for row in daily_rows:
        observation_date = date.fromisoformat(
            row["date"]
        )

        month = observation_date.replace(day=1)

        # Select only the requested months.
        # API boundary responses may include an earlier reference date.
        if month not in requested_months:
            continue

        monthly_values[month].append(
            Decimal(str(row["rate"]))
        )

    fetched_at = datetime.fromisoformat(
        snapshot["fetched_at"]
    )

    monthly_records = []

    for month, daily_rates in sorted(monthly_values.items()):
        monthly_average = (
            sum(daily_rates, Decimal("0"))
            / Decimal(len(daily_rates))
        )

        monthly_records.append(
            {
                "currency": "NZD",
                "rate_date": month,
                "exchange_rate_to_usd": monthly_average,
                "source_id": SOURCE_ID,
                "fetched_at": fetched_at,
            }
        )

    return monthly_records


def get_nzd_monthly_rates(months, run_id=None):
    """
    Return source metadata and monthly average NZD-to-USD rates.

    Default: download daily data and save the original JSON.
    With run_id: calculate from a previously saved snapshot.
    """
    months = sorted(set(months))

    if not months:
        return [], []

    current_month = datetime.now(
        timezone.utc
    ).date().replace(day=1)

    # Prevent an incomplete month from being labelled a full monthly mean.
    if any(month >= current_month for month in months):
        raise ValueError(
            "Monthly FX calculation only supports completed months."
        )

    if run_id is None:
        start_date = months[0]
        last_month = months[-1]

        end_date = last_month.replace(
            day=calendar.monthrange(
                last_month.year,
                last_month.month,
            )[1]
        )

        parameters = {
            "base": "NZD",
            "quotes": "USD",
            "from": start_date.isoformat(),
            "to": end_date.isoformat(),
        }

        request_url = (
            API_URL
            + "?"
            + urlencode(parameters)
        )

        with urlopen(request_url, timeout=60) as response:
            response_text = response.read().decode(
                "utf-8"
            )

        fetched_at = datetime.now(timezone.utc)

        run_id = fetched_at.strftime(
            "%Y%m%dT%H%M%S%fZ"
        )

        run_dir = RAW_DIR / "runs" / run_id
        run_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        snapshot = {
            "run_id": run_id,
            "request_url": request_url,
            "requested_months": [
                month.isoformat()
                for month in months
            ],
            "fetched_at": fetched_at.isoformat(),
            "response_text": response_text,
        }

        save_json(
            run_dir / "response.json",
            snapshot,
        )

        save_json(
            RAW_DIR / "latest_run.json",
            {"run_id": run_id},
        )

        print(f"FX snapshot saved: {run_id}")

    else:
        snapshot = read_fx_snapshot(
            run_id=run_id
        )

    # Only these monthly averages are returned for database insertion.
    monthly_records = calculate_monthly_rates(
        snapshot=snapshot,
        months=months,
    )

    sources = [
        {
            "source_id": SOURCE_ID,
            "source_name": (
                "Frankfurter API - ECB reference rates"
            ),
            "source_url": SOURCE_URL,
            "access_method": "api",
        }
    ]

    return sources, monthly_records