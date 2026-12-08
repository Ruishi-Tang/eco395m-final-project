import argparse
import io
import json
import time
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlparse
from urllib.request import Request, urlopen

from openpyxl import load_workbook

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "CL" / "crude_oil_and_gas"
SOURCE_ID = "cl_cne"
SOURCE_URL = "https://www.cne.cl/estadisticas/hidrocarburo/"
SERIES = {
    "CRUDO": {
        "series_id": "CL_crude_oil_import_CIF",
        "series_name": "Chile crude oil national CIF import unit value",
        "product_family": "OIL",
        "product": "crude_oil",
        "carbon_group": None,
        "original_grade": "Crude oil (national import mix)",
        "unit": "barrel",
        "quantity_header": "BARRIL",
        "amount_header": "US$",
        "price_header": "DE CRUDO, US$/BARRIL",
    },
    "GAS NATURAL LICUADO": {
        "series_id": "CL_natural_gas_LNG_import_CIF",
        "series_name": "Chile LNG national CIF import unit value",
        "product_family": "GAS",
        "product": "natural_gas",
        "carbon_group": "c1",
        "original_grade": "LNG",
        "unit": "tonne",
        "quantity_header": "PAIS, TONELADAS",
        "amount_header": "PAIS, US$",
        "price_header": "LICUADO US$/TONELADAS",
    },
}


class ImportLinks(HTMLParser):
    """Extract the current import workbook link from the official CNE page."""

    def __init__(self):
        """Initialize the HTML parser and its collected download links."""
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        """Retain official XLSX anchors matching the import workbook filename."""
        href = dict(attrs).get("href", "")
        url = urljoin(SOURCE_URL, href)
        parsed = urlparse(url)
        filename = unquote(parsed.path.rsplit("/", 1)[-1]).lower()
        filename = filename.replace("_", "-")
        if (
            tag == "a"
            and parsed.scheme == "https"
            and parsed.hostname in {"www.cne.cl", "cne.cl"}
            and filename.startswith("importaciones-web")
            and filename.endswith(".xlsx")
            and url not in self.links
        ):
            self.links.append(url)


def discover_workbook_url(content):
    """Return the unambiguous live workbook URL, without hardcoding an upload month."""
    parser = ImportLinks()
    parser.feed(content.decode("utf-8-sig"))
    if len(parser.links) != 1:
        raise ValueError("Expected one current CNE import workbook link.")
    return parser.links[0]


def fetch_bytes(url):
    """Fetch one public URL and return its bytes plus the file-update header."""
    request = Request(url, headers={"User-Agent": "EnergyPriceDashboard/1.0"})
    try:
        with urlopen(request, timeout=90) as response:
            return response.read(), response.headers.get("Last-Modified")
    except HTTPError as error:
        raise RuntimeError(
            f"CNE download returned HTTP {error.code}: {url}. "
            "No automatic retry or unverified third-party replacement."
        ) from None
    except (URLError, TimeoutError) as error:
        raise RuntimeError(f"CNE download failed: {error}") from None


def save_json(path, content):
    """Write a raw-run manifest dictionary at path."""
    path.write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")


def month_bounds(start_month, end_month=None):
    """Return YYYY-MM bounds capped at the last completed UTC calendar month."""
    start = date.fromisoformat(start_month + "-01")
    today = datetime.now(timezone.utc).date()
    last = today.replace(day=1) - timedelta(days=1)
    end = date.fromisoformat(end_month + "-01") if end_month else last
    end = min(end, last).replace(day=1)
    if start > end:
        raise ValueError("Starting month exceeds the completed ending month.")
    return start.strftime("%Y-%m"), end.strftime("%Y-%m")


def begin_run(start, end):
    """Create the raw folder and initial manifest for the requested range."""
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%S%fZ")
    folder = RAW_DIR / "runs" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {
        "run_id": run_id,
        "status": "collecting",
        "start_month": start,
        "end_month": end,
        "started_at": now.isoformat(),
        "source_url": SOURCE_URL,
        "access_method": "xlsx_download",
        "snapshots": [],
    }
    save_json(folder / "manifest.json", manifest)
    return folder, manifest


def collect_workbook(folder, manifest, interval):
    """Discover and download the current workbook once, preserving provenance."""
    page, _ = fetch_bytes(SOURCE_URL)
    (folder / "source_page.html").write_bytes(page)
    manifest["snapshots"].append(
        {"file": "source_page.html", "request_url": SOURCE_URL}
    )
    url = discover_workbook_url(page)
    time.sleep(interval)
    content, last_modified = fetch_bytes(url)
    (folder / "imports.xlsx").write_bytes(content)
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        if not set(SERIES).issubset(workbook.sheetnames):
            raise ValueError("CNE workbook lacks the crude-oil or LNG sheet.")
    finally:
        workbook.close()
    manifest["snapshots"].append({"file": "imports.xlsx", "request_url": url})
    manifest.update(
        {
            "status": "complete",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "workbook_url": url,
            "http_last_modified": last_modified,
            "source_updated_at_scope": "HTTP file Last-Modified, when supplied",
            "notes": (
                "National CIF import unit values. LNG excludes pipeline gas. "
                "Zero-volume placeholder months are not zero-price observations. "
                "LNG stays USD/tonne here; the database view uses the documented "
                "52.54 MMBtu/tonne project assumption for Chile LNG."
            ),
        }
    )


def collect_cl_crude_oil_and_natural_gas(
    start_month="2021-01", end_month=None, interval=10
):
    """Fetch the official current import workbook and return the raw run ID."""
    if interval < 0:
        raise ValueError("Request interval cannot be negative.")
    start, end = month_bounds(start_month, end_month)
    folder, manifest = begin_run(start, end)
    try:
        collect_workbook(folder, manifest, interval)
    except Exception as error:
        manifest.update({"status": "failed", "error": str(error)})
        save_json(folder / "manifest.json", manifest)
        raise
    save_json(folder / "manifest.json", manifest)
    # Only a successfully downloaded workbook can become the latest raw run.
    save_json(RAW_DIR / "latest_run.json", {"run_id": manifest["run_id"]})
    return manifest["run_id"]


def main():
    """Collect online and optionally process this run; CSV export is optional."""
    parser = argparse.ArgumentParser(description="Collect Chile crude oil and LNG.")
    parser.add_argument("--start", default="2021-01")
    parser.add_argument("--end", default=None)
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--process", action="store_true")
    parser.add_argument("--export-csv", action="store_true")
    args = parser.parse_args()
    if args.export_csv and not args.process:
        parser.error("--export-csv requires --process")
    run_id = collect_cl_crude_oil_and_natural_gas(args.start, args.end, args.interval)
    print(f"Raw run: {run_id}")
    if args.process:
        from .process_CL_crude_oil_and_natural_gas import (
            print_coverage,
            process_cl_crude_oil_and_natural_gas,
        )

        result = process_cl_crude_oil_and_natural_gas(
            export_csv=args.export_csv, run_id=run_id
        )
        print_coverage(result)


if __name__ == "__main__":
    main()
