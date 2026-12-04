import argparse
import csv
import io
import time

from .crude_common import (
    begin_run,
    collect_backup,
    download,
    fail_run,
    finish_run,
    print_coverage,
)

SOURCE_URL = "https://www.customs.go.jp/toukei/suii/html/data/d61ma.csv"


def collect_jp_crude_oil(start_month="2021-01", end_month=None, interval=10):
    """Download Japan Customs monthly import totals and return the raw run ID."""
    if interval < 0:
        raise ValueError("Request interval cannot be negative.")
    folder, manifest = begin_run("crude_oil", start_month, end_month)
    try:
        try:
            content = download(SOURCE_URL)
        except RuntimeError as error:
            time.sleep(interval)
            return collect_backup("crude_oil", folder, manifest, error)
        manifest["provider"] = "official"
        rows = list(csv.reader(io.StringIO(content.decode("cp932"))))
        if not any(
            "30301" in [cell.strip().strip("'") for cell in row] for row in rows[:10]
        ):
            raise ValueError("Customs response does not contain crude-oil code 30301.")
        return finish_run(
            folder,
            manifest,
            content,
            "customs_imports.csv",
            SOURCE_URL,
            "National CIF imports; quantity kL, value thousand JPY. "
            "Future placeholder months are not observations.",
        )
    except Exception as error:
        fail_run(folder, manifest, error)
        raise


def main():
    """Collect an online range and optionally process that exact run."""
    parser = argparse.ArgumentParser(
        description="Collect Japan crude-oil import prices."
    )
    parser.add_argument("--start", default="2021-01")
    parser.add_argument("--end", default=None)
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--process", action="store_true")
    parser.add_argument("--export-csv", action="store_true")
    args = parser.parse_args()
    if args.export_csv and not args.process:
        parser.error("--export-csv requires --process")
    run_id = collect_jp_crude_oil(args.start, args.end, args.interval)
    print(f"Raw run: {run_id}")
    if args.process:
        from .process_JP_crude_oil import process_jp_crude_oil

        print_coverage(process_jp_crude_oil(run_id=run_id, export_csv=args.export_csv))


if __name__ == "__main__":
    main()
