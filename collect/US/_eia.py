"""Shared helpers for monthly EIA API data and legacy HTML snapshots."""

import json
import os
import re
from datetime import date
from decimal import Decimal
from html.parser import HTMLParser
from http.client import HTTPException
from io import BytesIO
from pathlib import Path
from zipfile import is_zipfile

from reproduction_runtime import open_url

from ._common import (
    atomic_write,
    collection_months,
    finish_run,
    now_utc,
    start_run,
)

from .collect_US_crude_oil_WTI_and_natural_gas import (
    API_URL, get_api_key, request_page, request_parameters,
)
from .process_US_crude_oil_WTI_and_natural_gas import parse_value

MISSING = {"", "-", "--", "NA", "N/A", "W"}


def tax_cache():
    """Only scheduled runs set a tax period. Full reproductions fetch fresh data."""
    period = os.getenv("EIA_TAX_PERIOD")
    if period:
        return Path("data/eia-taxes") / f"{date.fromisoformat(period)}.xlsx"


def collect_prices(raw_dir, start, end, endpoint, codes, workbook_url=None, *, allow_partial=False):
    """Fetch one bounded monthly page for all requested grades, without saving keys."""
    key = get_api_key()
    manifest = start_run(raw_dir, collection_months(start, end))
    folder = raw_dir / "runs" / manifest["run_id"]
    params = request_parameters(list(codes), manifest["start_month"], manifest["end_month"], 0)
    payload = json.loads(request_page(endpoint, params, key))["response"]
    if int(payload["total"]) != len(payload["data"]):
        raise ValueError("Incomplete EIA monthly price response.")
    path = folder / "prices.json"
    atomic_write(path, json.dumps(payload["data"]).encode())
    manifest["snapshots"].append({
        "code": "prices", "source_url": endpoint, "path": path.relative_to(raw_dir).as_posix(),
        "fetched_at": now_utc().isoformat(),
    })
    if workbook_url:
        path = folder / "fueltaxes.xlsx"
        try:
            cache = tax_cache()
            if cache and cache.is_file():
                content = cache.read_bytes()
            else:
                with open_url(workbook_url, timeout=60) as response:
                    content = response.read()
            if not is_zipfile(BytesIO(content)):
                raise ValueError("EIA tax download is not an Excel workbook.")
        except (HTTPException, OSError, ValueError) as error:
            if not allow_partial:
                raise
            manifest["tax_error"] = f"EIA tax workbook unavailable ({type(error).__name__})"
            return finish_run(raw_dir, manifest)
        atomic_write(path, content)
        manifest["snapshots"].append({
            "code": "fueltaxes", "source_url": workbook_url,
            "path": path.relative_to(raw_dir).as_posix(), "fetched_at": now_utc().isoformat(),
        })
    return finish_run(raw_dir, manifest)


def read_prices(path, codes, unit):
    """Validate units and keep only published monthly prices."""
    prices = {code: {} for code in codes}
    for row in json.loads(path.read_text()):
        code = row["series"]
        month = date.fromisoformat(row["period"] + "-01")
        if code not in prices or row["units"].upper() != unit or month in prices[code]:
            raise ValueError(f"Unexpected or duplicate EIA observation: {code} {month}")
        value = parse_value(row["value"])
        if value is not None:
            prices[code][month] = value
    return prices


class HistoryTableParser(HTMLParser):
    """Collect cells from EIA table rows, retaining empty month cells."""

    def __init__(self):
        """Initialize an empty collection of parsed table rows."""
        super().__init__()
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        """Start tracking an HTML row or a cell within it."""
        if tag == "tr":
            self.row = []
        elif tag in {"td", "th"} and self.row is not None:
            self.cell = []

    def handle_endtag(self, tag):
        """Append a completed HTML cell or row to the parsed result."""
        if tag in {"td", "th"} and self.cell is not None and self.row is not None:
            self.row.append("".join(self.cell).strip())
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None

    def handle_data(self, data):
        """Store text that occurs inside a tracked cell."""
        if self.cell is not None:
            self.cell.append(data)


def read_history(html, expected_title, unit_caption="Dollars per Barrel"):
    """Read published monthly prices and the EIA release date from HTML."""
    if expected_title not in html or unit_caption not in html:
        raise ValueError(
            f"EIA snapshot does not identify {expected_title} "
            f"in {unit_caption.lower()}."
        )
    parser = HistoryTableParser()
    parser.feed(html)

    values = {}
    seen_years = set()
    for row in parser.rows:
        if not row or not re.fullmatch(r"[0-9]{4}", row[0]):
            continue
        year = int(row[0])
        if len(row) != 13 or year in seen_years:
            raise ValueError(
                f"EIA snapshot has an invalid or duplicate year row: {year}."
            )
        seen_years.add(year)
        for month, cell in enumerate(row[1:], start=1):
            if cell not in MISSING:
                value = Decimal(cell)
                if not value.is_finite():
                    raise ValueError(f"Invalid EIA observation for {year}-{month:02d}.")
                values[date(year, month, 1)] = value
    if not seen_years or not values:
        raise ValueError("No monthly data table found in EIA snapshot.")
    release_date = re.search(r"(?<!Next )Release Date:\s*(\d{1,2}/\d{1,2}/\d{4})", html)
    return values, release_date[1] if release_date else None
