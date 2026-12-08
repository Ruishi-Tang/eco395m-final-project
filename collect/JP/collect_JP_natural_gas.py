import argparse
import io
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

from openpyxl import load_workbook

from .crude_common import (
    begin_run,
    collect_backup,
    download,
    fail_run,
    finish_run,
    print_coverage,
)

SOURCE_URL = "https://www.worldbank.org/en/research/commodity-markets"


class MonthlyLinks(HTMLParser):
    """Extract official monthly historical XLSX links from the World Bank page."""

    def __init__(self):
        """Initialize the HTML parser and its collected download links."""
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        """Save matching href attributes from anchor tags."""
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


def discover_monthly_url(content):
    """Return the current unambiguous official monthly workbook download URL."""
    parser = MonthlyLinks()
    parser.feed(content.decode("utf-8"))
    if len(parser.links) != 1:
        raise ValueError("Expected one current World Bank monthly workbook link.")
    return parser.links[0]


def collect_jp_natural_gas(start_month="2021-01", end_month=None, interval=10):
    """Fetch the current Pink Sheet Japan LNG workbook and return the raw run ID."""
    if interval < 0:
        raise ValueError("Request interval cannot be negative.")
    folder, manifest = begin_run("crude_gas", start_month, end_month)
    try:
        try:
            page = download(SOURCE_URL)
            (folder / "source_page.html").write_bytes(page)
            url = discover_monthly_url(page)
            time.sleep(interval)
            content = download(url)
        except RuntimeError as error:
            time.sleep(interval)
            return collect_backup("crude_gas", folder, manifest, error)
        manifest["provider"] = "official"
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            if "Monthly Prices" not in workbook.sheetnames:
                raise ValueError("World Bank download lacks the monthly prices sheet.")
        finally:
            workbook.close()
        return finish_run(
            folder,
            manifest,
            content,
            "pink_sheet_monthly.xlsx",
            url,
            "Japan LNG import price CIF, USD/MMBtu. "
            "World Bank identifies the latest two months as estimates. "
            "LNG is a natural-gas mixture, not a pure-methane quote.",
        )
    except Exception as error:
        fail_run(folder, manifest, error)
        raise


def main():
    """Collect the latest online workbook and optionally process this exact run."""
    parser = argparse.ArgumentParser(description="Collect Japan LNG import prices.")
    parser.add_argument("--start", default="2021-01")
    parser.add_argument("--end", default=None)
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--process", action="store_true")
    parser.add_argument("--export-csv", action="store_true")
    args = parser.parse_args()
    if args.export_csv and not args.process:
        parser.error("--export-csv requires --process")
    run_id = collect_jp_natural_gas(args.start, args.end, args.interval)
    print(f"Raw run: {run_id}")
    if args.process:
        from .process_JP_natural_gas import process_jp_natural_gas

        print_coverage(
            process_jp_natural_gas(run_id=run_id, export_csv=args.export_csv)
        )


if __name__ == "__main__":
    main()
