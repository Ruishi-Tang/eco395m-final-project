"""Start the local dashboard; use --prepare-data for an explicit first data load."""

import argparse
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread
import time
import venv
import webbrowser

ROOT = Path(__file__).resolve().parent


def project_environment():
    """Use the project's Ubuntu virtual environment, creating it when needed."""
    if os.name == "nt":
        raise RuntimeError("Run this script with Ubuntu/WSL Python.")
    environment = ROOT / ".venv"
    if Path(sys.prefix).resolve() == environment.resolve():
        return
    executable = environment / "bin" / "python"
    if not executable.is_file():
        if environment.exists():
            raise RuntimeError(
                ".venv is not a complete Ubuntu environment. "
                "Prepare it with Ubuntu Python before starting the dashboard."
            )
        print("Creating the project's Ubuntu .venv...", flush=True)
        venv.EnvBuilder(with_pip=True).create(environment)
    result = subprocess.run(
        [str(executable), "-B", str(ROOT / "run_dashboard.py"), *sys.argv[1:]],
        cwd=ROOT,
    )
    raise SystemExit(result.returncode)


def install_missing_dependencies(prepare_data):
    """Install root requirements in the active project environment if needed."""
    modules = ["fastapi", "uvicorn", "sqlalchemy", "psycopg2", "dotenv"]
    if prepare_data:
        modules += ["pandas", "matplotlib", "requests", "openpyxl"]
    missing = [name for name in modules if importlib.util.find_spec(name) is None]
    if missing:
        print("Installing project dependencies for the first launch...", flush=True)
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")],
            cwd=ROOT,
            check=True,
        )
        importlib.invalidate_caches()


def open_when_ready(server, url):
    """Open the dashboard URL after this server has started listening."""
    for _ in range(150):
        if server.started:
            break
        if server.should_exit:
            return
        time.sleep(0.2)
    else:
        return
    try:
        if not webbrowser.open(url):
            print(f"Open this address in your browser: {url}", flush=True)
    except OSError:
        print(f"Open this address in your browser: {url}", flush=True)


def main():
    """Parse launch options, optionally load data, and serve the local dashboard."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--prepare-data",
        action="store_true",
        help="Download/process all five countries and load PostgreSQL before serving.",
    )
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser.")
    parser.add_argument("--port", type=int, default=8000, help="Local port (default: 8000).")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if sys.version_info < (3, 10):
        raise RuntimeError("Use Python 3.10 or later.")
    os.chdir(ROOT)
    project_environment()
    install_missing_dependencies(args.prepare_data)
    if args.prepare_data:
        from reproduce import run_project

        print("Preparing fresh price data; this can take substantial time.", flush=True)
        try:
            run_project()
        except Exception:
            raise RuntimeError(
                "Data preparation failed. Check PostgreSQL, .env/API keys, "
                "and the reported source availability before retrying."
            ) from None
    else:
        print("Using existing database prices; no collection or database load.", flush=True)
    import uvicorn

    url = f"http://127.0.0.1:{args.port}"
    print(f"Dashboard: {url}\nKeep this terminal open; press Ctrl+C to stop.", flush=True)
    if not (ROOT / ".env").is_file():
        print(
            "Configure .env from .env.example (or supply DB_* environment variables). "
            "Without a configured, loaded database, the page will show a waiting state.",
            flush=True,
        )
    server = uvicorn.Server(
        uvicorn.Config("dashboard.backend.app:app", host="127.0.0.1", port=args.port)
    )
    if not args.no_browser:
        Thread(target=open_when_ready, args=(server, url), daemon=True).start()
    server.run()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Dashboard could not start: {error}", file=sys.stderr)
        raise SystemExit(1) from None
