"""Shared helpers for EIA HTML snapshots and monthly price history tables."""

import re
from datetime import date
from decimal import Decimal
from html.parser import HTMLParser

from ._common import (
    atomic_write,
    collection_months,
    fetch_bytes,
    finish_run,
    now_utc,
    start_run,
)

HISTORY_URL = "https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?f=M&n=PET&s="
MISSING = {"", "-", "--", "NA", "N/A", "W"}


def collect_html_run(raw_dir, sources, start_month, end_month):
    """Archive each source and select the run after all downloads finish."""
    manifest = start_run(raw_dir, collection_months(start_month, end_month))
    folder = raw_dir / "runs" / manifest["run_id"]
    for code, url in sources.items():
        response = fetch_bytes(url)
        fetched_at = now_utc()
        path = folder / f"{code}.html"
        atomic_write(path, response)
        manifest["snapshots"].append(
            {
                "code": code,
                "source_url": url,
                "path": path.relative_to(raw_dir).as_posix(),
                "fetched_at": fetched_at.isoformat(),
            }
        )
    return finish_run(raw_dir, manifest)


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
