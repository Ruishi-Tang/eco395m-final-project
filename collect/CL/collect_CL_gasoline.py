"""Archive CNE's regional gasoline workbook and the catalogue page that links to it."""

import argparse
import hashlib
import json
import os
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "CL" / "oil"
SOURCE_URL = "https://www.cne.cl/estadisticas/hidrocarburo/"
WORKBOOK_NAME = "regional_prices.xlsx"
REGIONAL_HEADING = "precio mensual regional de combustibles liquidos"


class _RegionalWorkbookLink(HTMLParser):
    """Find the XLSX link below the regional monthly fuel-price heading."""

    def __init__(self):
        """Start a parser with no active heading or workbook URL."""
        super().__init__()
        self.heading = None
        self.is_regional = False
        self.url = None

    def handle_starttag(self, tag, attrs):
        """Start a heading or save an official XLSX link from its section."""
        if tag == "strong":
            self.heading = []
            self.is_regional = False
        elif tag == "a" and self.is_regional:
            url = urljoin(SOURCE_URL, dict(attrs).get("href") or "")
            parts = urlsplit(url)
            if (
                parts.scheme == "https"
                and parts.hostname in {"cne.cl", "www.cne.cl"}
                and parts.path.lower().endswith(".xlsx")
            ):
                if self.url is not None and self.url != url:
                    raise ValueError("The CNE catalogue lists multiple regional files.")
                self.url = url

    def handle_data(self, data):
        """Accumulate text from the current catalogue heading."""
        if self.heading is not None:
            self.heading.append(data)

    def handle_endtag(self, tag):
        """Match the completed heading after normalizing its accents and spaces."""
        if tag == "strong" and self.heading is not None:
            letters = unicodedata.normalize("NFKD", "".join(self.heading).casefold())
            words = "".join(c for c in letters if not unicodedata.combining(c))
            self.is_regional = " ".join(words.split()) == REGIONAL_HEADING
            self.heading = None


def _save_json(path, payload):
    """Write payload as JSON at path, replacing the file only after a full write."""
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temp_path = Path(temporary.name)
    try:
        temp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)


def _archive_url(url, path):
    """Save the published response bytes and return its URL and SHA-256 digest."""
    request = Request(url, headers={"User-Agent": "ECO395M-Chile-energy/1.0"})
    with urlopen(request, timeout=60) as response:
        content = response.read()
    path.write_bytes(content)
    return {"url": url, "sha256": hashlib.sha256(content).hexdigest()}


def _month(text):
    """Parse a YYYY-MM string and return the first day of that month."""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", text):
        raise ValueError(f"Expected YYYY-MM, received {text!r}")
    return date.fromisoformat(text + "-01")


def collect_cl_gasoline(start_month="2021-01", end_month=None):
    """Archive the catalogue and regional workbook, returning a completed run ID.

    The inclusive YYYY-MM bounds select months for later processing. An omitted
    end_month selects the previous calendar month. Each download preserves the
    complete workbook as published by CNE.
    """
    now = datetime.now(timezone.utc)
    last_complete = now.date().replace(day=1) - timedelta(days=1)
    end_month = end_month or last_complete.strftime("%Y-%m")
    if (
        not date(2021, 1, 1)
        <= _month(start_month)
        <= _month(end_month)
        <= last_complete
    ):
        raise ValueError("Choose months from January 2021 to the last complete month.")

    run_id = now.strftime("%Y%m%dT%H%M%S%fZ")
    directory = RAW_DIR / "runs" / run_id
    directory.mkdir(parents=True)
    manifest = {
        "run_id": run_id,
        "status": "collecting",
        "start_month": start_month,
        "end_month": end_month,
        "files": {},
        "fetched_at": None,
    }
    manifest_path = directory / "manifest.json"
    _save_json(manifest_path, manifest)
    try:
        page = directory / "catalogue.html"
        manifest["files"][page.name] = _archive_url(SOURCE_URL, page)
        parser = _RegionalWorkbookLink()
        parser.feed(page.read_text(encoding="utf-8-sig"))
        parser.close()
        if parser.url is None:
            raise ValueError("CNE catalogue has no regional fuel-price workbook link.")

        workbook = directory / WORKBOOK_NAME
        manifest["files"][workbook.name] = _archive_url(parser.url, workbook)
        # CNE can return a maintenance page with HTTP status 200.
        try:
            with ZipFile(workbook) as archive:
                if "xl/workbook.xml" not in archive.namelist():
                    raise ValueError("CNE regional file is not an XLSX workbook.")
        except BadZipFile as error:
            raise ValueError("CNE regional file is not an XLSX workbook.") from error
    except Exception as error:
        manifest.update(status="failed", error=str(error))
        _save_json(manifest_path, manifest)
        raise

    manifest.update(
        status="complete", fetched_at=datetime.now(timezone.utc).isoformat()
    )
    _save_json(manifest_path, manifest)
    _save_json(RAW_DIR / "latest_run.json", {"run_id": run_id})
    return run_id


def read_oil_run(run_id=None):
    """Verify the archived inputs and return (directory, manifest) without networking.

    Use the latest completed run when run_id is omitted. Older runs may also
    contain a separate tax workbook, which the regional mean does not use.
    """
    if run_id is None:
        latest = (RAW_DIR / "latest_run.json").read_text(encoding="utf-8")
        run_id = json.loads(latest)["run_id"]
    if not re.fullmatch(r"[0-9]{8}T[0-9]{12}Z", run_id):
        raise ValueError(f"Invalid CNE run ID: {run_id!r}")
    directory = RAW_DIR / "runs" / run_id
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest["run_id"] != run_id or manifest["status"] != "complete":
        raise ValueError(f"CNE run {run_id} is incomplete or the ID does not match")
    for name in ("catalogue.html", WORKBOOK_NAME):
        actual = hashlib.sha256((directory / name).read_bytes()).hexdigest()
        if actual != manifest["files"][name]["sha256"]:
            raise ValueError(f"Saved file differs from CNE snapshot {run_id}: {name}")
    return directory, manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2021-01", help="first month, YYYY-MM")
    parser.add_argument("--end", help="last month, default: previous calendar month")
    args = parser.parse_args()
    print(collect_cl_gasoline(args.start, args.end))
