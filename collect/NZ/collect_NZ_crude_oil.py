import argparse
import io
import json
import time
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

from openpyxl import load_workbook

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "NZ" / "crude_oil"
SOURCE_URL = "https://www.worldbank.org/en/research/commodity-markets"
HEADER = "Crude oil, Dubai"


class MonthlyLinks(HTMLParser):
    """Find the current official monthly Pink Sheet workbook link."""

    def __init__(self):
        """Initialize the HTML parser and its collected download links."""
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        """Keep matching XLSX anchors hosted by the World Bank."""
        href = dict(attrs).get("href", "")
        url = urljoin(SOURCE_URL, href)
        parsed = urlparse(url)
        if (
            tag == "a"
            and parsed.scheme == "https"
            and parsed.hostname == "thedocs.worldbank.org"
            and parsed.path.endswith("/CMO-Historical-Data-Monthly.xlsx")
            and url not in self.links
        ):
            self.links.append(url)


def discover_workbook_url(content):
    """Return one current workbook URL without hardcoding a release year or month."""
    parser = MonthlyLinks()
    parser.feed(content.decode("utf-8-sig"))
    if len(parser.links) != 1:
        raise ValueError("Expected one current World Bank monthly workbook link.")
    return parser.links[0]


def fetch_bytes(url):
    """Download a public URL once and return its bytes; do not retry on failure."""
    request = Request(url, headers={"User-Agent": "EnergyPriceDashboard/1.0"})
    try:
        with urlopen(request, timeout=60) as response:
            return response.read()
    except HTTPError as error:
        raise RuntimeError(
            f"World Bank download returned HTTP {error.code}: {url}. "
            "No automatic retry or unverified source replacement."
        ) from None
    except (URLError, TimeoutError) as error:
        raise RuntimeError(f"World Bank download failed: {error}") from None


def save_json(path, content):
    """Write a raw-run manifest dictionary at path."""
    path.write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")


def begin_run(start_month, end_month):
    """Create a raw run capped at the last completed calendar month."""
    start = date.fromisoformat(start_month + "-01")
    now = datetime.now(timezone.utc)
    last = now.date().replace(day=1) - timedelta(days=1)
    end = date.fromisoformat(end_month + "-01") if end_month else last
    end = min(end, last).replace(day=1)
    if start > end:
        raise ValueError("Starting month exceeds the completed ending month.")
    run_id = now.strftime("%Y%m%dT%H%M%S%fZ")
    folder = RAW_DIR / "runs" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {
        "run_id": run_id,
        "status": "collecting",
        "start_month": start.strftime("%Y-%m"),
        "end_month": end.strftime("%Y-%m"),
        "started_at": now.isoformat(),
        "source_url": SOURCE_URL,
        "access_method": "xlsx_download",
        "snapshots": [],
    }
    save_json(folder / "manifest.json", manifest)
    return folder, manifest


def collect_workbook(folder, manifest, interval):
    """Save the official source page and the currently linked monthly workbook."""
    page = fetch_bytes(SOURCE_URL)
    (folder / "source_page.html").write_bytes(page)
    url = discover_workbook_url(page)
    manifest["snapshots"].append(
        {"file": "source_page.html", "request_url": SOURCE_URL}
    )
    time.sleep(interval)
    content = fetch_bytes(url)
    (folder / "pink_sheet_monthly.xlsx").write_bytes(content)
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        if "Monthly Prices" not in workbook.sheetnames:
            raise ValueError("World Bank workbook lacks the monthly prices sheet.")
    finally:
        workbook.close()
    manifest["snapshots"].append(
        {"file": "pink_sheet_monthly.xlsx", "request_url": url}
    )
    manifest.update(
        {
            "status": "complete",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "workbook_url": url,
            "source_series": HEADER,
            "notes": (
                "Dubai crude benchmark, not a New Zealand national observation. "
                "Stored under NZ as a workflow assignment only. "
                "No Dubai-to-New-Zealand price adjustment is inferred."
            ),
        }
    )


def collect_nz_crude_oil(start_month="2021-01", end_month=None, interval=10):
    """Collect Dubai monthly benchmark prices for the NZ workflow; return run ID."""
    if interval < 0:
        raise ValueError("Request interval cannot be negative.")
    folder, manifest = begin_run(start_month, end_month)
    try:
        collect_workbook(folder, manifest, interval)
    except Exception as error:
        manifest.update({"status": "failed", "error": str(error)})
        save_json(folder / "manifest.json", manifest)
        raise
    save_json(folder / "manifest.json", manifest)
    save_json(RAW_DIR / "latest_run.json", {"run_id": manifest["run_id"]})
    return manifest["run_id"]


def main():
    """Collect online and optionally process the same run, with optional CSV export."""
    parser = argparse.ArgumentParser(description="Collect the Dubai crude benchmark.")
    parser.add_argument("--start", default="2021-01")
    parser.add_argument("--end", default=None)
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--process", action="store_true")
    parser.add_argument("--export-csv", action="store_true")
    args = parser.parse_args()
    if args.export_csv and not args.process:
        parser.error("--export-csv requires --process")
    run_id = collect_nz_crude_oil(args.start, args.end, args.interval)
    print(f"Raw run: {run_id}")
    if args.process:
        from .process_NZ_crude_oil import print_coverage, process_nz_crude_oil

        result = process_nz_crude_oil(export_csv=args.export_csv, run_id=run_id)
        print_coverage(result)


if __name__ == "__main__":
    main()
