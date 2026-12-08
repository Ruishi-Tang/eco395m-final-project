import csv
import json
import re
import warnings
from html.parser import HTMLParser
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIELDS = {
    "data_sources": ["source_id", "source_name", "source_url", "access_method"],
    "price_series": [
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
    ],
    "price_observations": [
        "series_id",
        "month",
        "value",
        "source_updated_at",
        "fetched_at",
    ],
}


def save_json(path, content):
    """Write JSON content at path."""
    path.write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")


def download(url):
    """Download a public URL once, raising a clear error without retrying."""
    request = Request(url, headers={"User-Agent": "EnergyPriceDashboard/1.0"})
    try:
        with urlopen(request, timeout=60) as response:
            return response.read()
    except HTTPError as error:
        raise RuntimeError(
            f"HTTP {error.code} downloading {url}. No automatic retry; "
            "the previous successful run is retained."
        ) from None
    except (URLError, TimeoutError) as error:
        raise RuntimeError(f"Download failed for {url}: {error}") from None


def begin_run(kind, start_month, end_month):
    """Create a run folder and manifest for a completed calendar-month range."""
    start = date.fromisoformat(start_month + "-01")
    last = datetime.now(timezone.utc).date().replace(day=1) - timedelta(days=1)
    end = date.fromisoformat(end_month + "-01") if end_month else last
    end = min(end, last).replace(day=1)
    if start > end:
        raise ValueError("Starting month exceeds the completed ending month.")
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%S%fZ")
    folder = PROJECT_ROOT / "data" / "raw" / "JP" / kind / "runs" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {
        "run_id": run_id,
        "status": "collecting",
        "start_month": start.strftime("%Y-%m"),
        "end_month": end.strftime("%Y-%m"),
        "started_at": now.isoformat(),
    }
    save_json(folder / "manifest.json", manifest)
    return folder, manifest


def finish_run(folder, manifest, content, filename, url, notes):
    """Save downloaded bytes and publish a successful run's latest pointer."""
    (folder / filename).write_bytes(content)
    manifest.update(
        {
            "status": "complete",
            "file": filename,
            "download_url": url,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "notes": notes,
        }
    )
    save_json(folder / "manifest.json", manifest)
    # Failed runs never replace this pointer; collectors still raise their error.
    save_json(folder.parent.parent / "latest_run.json", {"run_id": manifest["run_id"]})
    return manifest["run_id"]


def fail_run(folder, manifest, error):
    """Record a failed collection without updating the last successful pointer."""
    manifest.update({"status": "failed", "error": str(error)})
    save_json(folder / "manifest.json", manifest)


def read_run(kind, run_id=None):
    """Return the selected completed run's folder and manifest without networking."""
    base = PROJECT_ROOT / "data" / "raw" / "JP" / kind
    if run_id is None:
        run_id = json.loads((base / "latest_run.json").read_text())["run_id"]
    folder = base / "runs" / run_id
    manifest = json.loads((folder / "manifest.json").read_text())
    if manifest["status"] != "complete":
        raise RuntimeError("Only a completed collection run can be processed.")
    return folder, manifest


def metadata(settings, source):
    """Return source and Japan national import-series metadata from settings."""
    series = {
        "country_code": "JP",
        "market_name": "Japan national imports",
        "market_scope": "national",
        "octane_value": None,
        "octane_system": None,
        "ethanol_label": None,
        "frequency": "monthly",
        "price_type": "import_cif",
        **settings,
    }
    return {
        "data_sources": [source],
        "price_series": [series],
        "price_observations": [],
    }


def observation(series_id, month, value, manifest):
    """Return a typed observation, keeping source update time unknown."""
    return {
        "series_id": series_id,
        "month": month,
        "value": value,
        "source_updated_at": None,
        "fetched_at": datetime.fromisoformat(manifest["fetched_at"]),
    }


def in_range(month, manifest):
    """Return whether month belongs to the requested collection range."""
    return manifest["start_month"] <= month.strftime("%Y-%m") <= manifest["end_month"]


def export_tables(kind, result):
    """Optionally export the three database-ready lists as CSV files."""
    folder = PROJECT_ROOT / "data" / "processed" / "JP" / kind
    folder.mkdir(parents=True, exist_ok=True)
    for table, records in result.items():
        with (folder / f"{table}.csv").open(
            "w", encoding="utf-8-sig", newline=""
        ) as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS[table])
            writer.writeheader()
            writer.writerows(records)


def number(value):
    """Return a Decimal or None for a published missing-value marker."""
    text = str(value).strip().replace(",", "") if value is not None else ""
    if text in {"", "-", "--", "…", "..."}:
        return None
    result = Decimal(text)
    return result if result.is_finite() else None


def print_coverage(result):
    """Print the returned series' record count and observed month range."""
    rows = result["price_observations"]
    months = [row["month"] for row in rows]
    print(result["price_series"][0]["series_id"])
    print(
        f"Months: {len(rows)}; first: {min(months) if months else None}; "
        f"last: {max(months) if months else None}"
    )


class PriceTables(HTMLParser):
    """Read non-nested HTML tables used by the tested crude-price backup page."""

    def __init__(self):
        """Initialize the HTML parser and its table, row, and cell state."""
        super().__init__()
        self.tables = []
        self.table = None
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        """Start table, row, or cell buffers from an HTML tag."""
        if tag == "table":
            self.table = []
        elif tag == "tr":
            self.row = []
        elif tag in {"td", "th"}:
            self.cell = ""

    def handle_data(self, text):
        """Append text inside the active cell."""
        if self.cell is not None:
            self.cell += text

    def handle_endtag(self, tag):
        """Store completed cells, rows, and tables."""
        if tag in {"td", "th"} and self.cell is not None:
            if self.row is not None:
                self.row.append(self.cell.strip())
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.table is not None:
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None


def backup_values(kind, content):
    """Parse the tested third-party response into month/price values."""
    if kind == "crude_gas":
        rows = csv.DictReader(content.decode("utf-8-sig").splitlines())
        if rows.fieldnames != ["date", "lng_price"]:
            raise ValueError("Unexpected LNG backup CSV fields.")
        pairs = [
            (date.fromisoformat(row["date"]), number(row["lng_price"])) for row in rows
        ]
    else:
        parser = PriceTables()
        parser.feed(content.decode("utf-8"))
        tables = [
            table
            for table in parser.tables
            if table and table[0][1:13] == [f"{month}月" for month in range(1, 13)]
        ]
        if len(tables) < 1:
            raise ValueError("The crude backup price table was not found.")
        pairs = []
        for row in tables[0][1:]:
            if not row or not re.fullmatch(r"\d{4}年", row[0]):
                continue
            for month, text in enumerate(row[1:13], 1):
                if text.strip() in {"–", "—", "－", ""}:
                    continue
                pairs.append((date(int(row[0][:-1]), month, 1), number(text)))
    values = {}
    for month, value in pairs:
        if value is None:
            continue
        if month in values:
            raise ValueError(f"Duplicate backup observation: {month}")
        values[month] = value
    return values


def backup_reference(kind):
    """Return a provider's validation profile and its official verification date."""
    reference = json.loads(
        Path(__file__).with_name("fallback_reference.json").read_text()
    )
    return {**reference[kind], "verified_at": reference["verified_at"]}


def verify_backup(kind, content, manifest):
    """Check a live backup against verified official history, without filling gaps."""
    reference = backup_reference(kind)
    values = backup_values(kind, content)
    official = {
        date.fromisoformat(month): Decimal(value)
        for month, value in reference["official_values"].items()
    }
    overlap = sorted(official.keys() & values.keys())
    if len(overlap) < reference["minimum_overlap"]:
        raise ValueError(
            "Backup has insufficient overlap with verified official history."
        )
    differences = [
        abs(values[month] - official[month]) / abs(official[month]) * 100
        for month in overlap
    ]
    maximum = max(differences)
    if maximum > Decimal(reference["max_relative_difference_percent"]):
        raise ValueError(
            f"Backup difference {maximum}% exceeds the verified tolerance."
        )
    if max(values) < max(official):
        raise ValueError("Backup is older than the already verified official data.")
    latest = max(values)
    requested = date.fromisoformat(manifest["end_month"] + "-01")
    lag = (requested.year - latest.year) * 12 + requested.month - latest.month
    if lag > 1:
        raise ValueError(
            "Backup is more than one month behind the requested end month."
        )
    if not any(in_range(month, manifest) for month in values):
        raise ValueError("Backup has no prices in the requested range.")
    return {
        "overlap_months": len(overlap),
        "max_relative_difference_percent": str(maximum),
        "latest_month": str(max(values)),
        "reference_date": reference["verified_at"],
    }


def collect_backup(kind, folder, manifest, error):
    """Download a tested backup once and expose the switch in metadata and warnings."""
    reference = backup_reference(kind)
    url = reference["fallback_url"]
    manifest["official_error"] = str(error)
    manifest["attempted_fallback_url"] = url
    content = download(url)
    validation = verify_backup(kind, content, manifest)
    manifest.update(
        {
            "provider": "third_party",
            "official_error": str(error),
            "backup_validation": validation,
        }
    )
    warnings.warn(
        f"Official download failed. Using third-party {url}; "
        f"latest price {validation['latest_month']}. See the run manifest.",
        RuntimeWarning,
    )
    filename = "backup.csv" if kind == "crude_gas" else "backup.html"
    notes = (
        "Verified third-party backup. Crude oil differs in commodity detail "
        "and is approximate; LNG republishes World Bank prices. "
        "Missing months are not filled."
    )
    return finish_run(folder, manifest, content, filename, url, notes)
