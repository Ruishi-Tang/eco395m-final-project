"""Run: python -m uvicorn dashboard.backend.app:app --host 127.0.0.1 --port 8000."""

from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from database.initialize_database import create_database_engine
from dashboard.backend.prices import chart_data, parse_month
from dashboard.backend.repository import Repository

Month = Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
engine_lock = Lock()


@asynccontextmanager
async def lifespan(application):
    """Yield control to the FastAPI app and dispose its engine at shutdown."""
    yield
    engine = getattr(application.state, "engine", None)
    if engine is not None:
        engine.dispose()


app = FastAPI(
    title="Energy Atlas API",
    version="1.0.0",
    lifespan=lifespan,
    description=(
        "Read-only access to project PostgreSQL data. "
        "Collection and loading are handled by reproduce.py / update_project.py."
    ),
)


def get_repository():
    """Return a repository using the app's shared, read-only database engine."""
    if getattr(app.state, "engine", None) is None:
        with engine_lock:
            if getattr(app.state, "engine", None) is None:
                try:
                    engine = create_database_engine()
                except (KeyError, ValueError):
                    raise HTTPException(
                        503,
                        "Database connection is not configured. "
                        "Complete the .env file in the project root.",
                    ) from None
                # Apply read-only mode to pooled and shared-query connections.
                app.state.engine = engine.execution_options(postgresql_readonly=True)
    return Repository(app.state.engine)


@app.exception_handler(SQLAlchemyError)
async def database_error(_request, _exception):
    """Convert a request's database exception into a generic 503 JSON response."""
    # Never put SQL, connection strings, credentials or a driver traceback in JSON.
    return JSONResponse(
        status_code=503,
        content={
            "detail": (
                "The database is unavailable or has not been initialized. "
                "Check the local connection and data loading results."
            )
        },
    )


@app.get("/api/status")
def status():
    """Return database readiness and coverage, or a configuration/error status."""
    try:
        return get_repository().status()
    except HTTPException:
        return {
            "ready": False,
            "status": "not_configured",
            "message": (
                "Waiting for data. Configure the .env file in the project root first."
            ),
        }
    except SQLAlchemyError:
        return {
            "ready": False,
            "status": "unavailable",
            "message": (
                "The database is unavailable. "
                "Check the connection and data loading results."
            ),
        }


@app.get("/api/catalog")
def catalog(repository=Depends(get_repository)):
    """Return the supplied repository's countries, products, and series metadata."""
    return repository.catalog()


@app.get("/api/countries/{country_code}")
def country(country_code: str, repository=Depends(get_repository)):
    """Return country metadata and series for an ISO2 or map ISO3 country code."""
    data = repository.catalog()
    code = country_code.upper()
    match = next(
        (c for c in data["countries"] if code in (c["code"], c["map_id"])), None
    )
    if not match:
        raise HTTPException(404, "No price data has been loaded for this country.")
    return {
        **match,
        "series": [s for s in data["series"] if s["country_code"] == match["code"]],
        "reference_series": [
            s for s in data["series"] if match["code"] in s["reference_for"]
        ],
    }


@app.get("/api/prices")
def prices(
    series_ids: Annotated[list[str], Query(min_length=1, max_length=50)],
    start_month: Month,
    end_month: Month,
    mode: Literal["native", "usd", "index"] = "native",
    base_month: Month = "2021-01",
    repository=Depends(get_repository),
):
    """Return monthly chart data for selected IDs, bounds, mode, and index base.

    Month inputs use YYYY-MM. The repository supplies stored observations;
    invalid parameters or unknown series produce HTTP errors.
    """
    try:
        for value in (start_month, end_month, base_month):
            parse_month(value)
        if start_month > end_month:
            raise ValueError("The start month cannot be later than the end month.")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    ids = list(dict.fromkeys(series_ids))
    available = {s["id"]: s for s in repository.catalog()["series"]}
    missing = [series_id for series_id in ids if series_id not in available]
    if missing:
        raise HTTPException(
            404,
            {
                "message": "Some price series have not been loaded.",
                "series_ids": missing,
            },
        )
    try:
        return chart_data(
            repository,
            [available[sid] for sid in ids],
            start_month,
            end_month,
            mode,
            base_month,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


# Same origin means the browser never needs database credentials or permissive CORS.
app.mount(
    "/",
    StaticFiles(
        directory=Path(__file__).resolve().parents[1] / "frontend", html=True
    ),
    name="frontend",
)
