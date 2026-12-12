"""Average Chilean gasoline pump prices across the 16 locations monitored by CNE."""

from contextlib import closing
from datetime import date, datetime
from decimal import Decimal

from openpyxl import load_workbook

from .collect_CL_gasoline import SOURCE_URL, WORKBOOK_NAME, read_oil_run

GRADES = {"Gasolina 93 sp": 93, "Gasolina 95 sp": 95, "Gasolina 97 sp": 97}
LOCATIONS = (
    "METROPOLITANA",
    "ARICA",
    "IQUIQUE",
    "ANTOFAGASTA",
    "COPIAPÓ",
    "LA SERENA",
    "VALPARAÍSO",
    "RANCAGUA",
    "TALCA",
    "CHILLÁN",
    "CONCEPCIÓN",
    "TEMUCO",
    "VALDIVIA",
    "PUERTO MONTT",
    "COYHAIQUE",
    "PUNTA ARENAS",
)


def prepare_metadata():
    """Return CNE's shared source record and one pump-price series per grade."""
    sources = [
        {
            "source_id": "cl_cne",
            "source_name": "Chile Comisión Nacional de Energía (CNE)",
            "source_url": SOURCE_URL,
            "access_method": "xlsx_download",
        }
    ]
    series = []
    for grade, ron in GRADES.items():
        series.append(
            {
                "series_id": f"CL_gasoline_{ron}_equal_weight",
                "series_name": (
                    f"Chile {grade} - equal-weight public pump price, "
                    "16 monitored locations"
                ),
                "source_id": "cl_cne",
                "source_series_id": grade,
                "country_code": "CL",
                "market_name": "Chile - 16 CNE monitored locations",
                "market_scope": "monitored_locations",
                "product_family": "OIL",
                "product": "gasoline",
                "carbon_group": None,
                "original_grade": grade,
                "octane_value": ron,
                "octane_system": "RON",
                "ethanol_label": None,
                "currency": "CLP",
                "unit": "litre",
                "frequency": "monthly",
                "price_type": "public_pump_price_equal_weight",
            }
        )
    return sources, series


def _price(value):
    """Return a positive finite Excel price as a Decimal, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    number = Decimal(str(value))
    return number if number.is_finite() and number > 0 else None


def equal_weight_price(prices):
    """Return the mean in CLP/litre if all 16 prices are valid, otherwise None."""
    values = [_price(price) for price in prices]
    if len(values) != len(LOCATIONS) or None in values:
        return None
    return sum(values, Decimal(0)) / len(LOCATIONS)


def _panel_rows(directory, manifest):
    """Yield the local grade, source date, and one price cell per monitored location."""
    start = date.fromisoformat(manifest["start_month"] + "-01")
    end = date.fromisoformat(manifest["end_month"] + "-01")
    with closing(
        load_workbook(directory / WORKBOOK_NAME, read_only=True, data_only=True)
    ) as workbook:
        for grade in GRADES:
            rows = iter(workbook[grade].values)
            for row in rows:
                if len(row) > 1 and str(row[1]).strip().casefold() == "fecha":
                    break
            else:
                raise ValueError(f"Missing Fecha header in {grade}.")

            columns = [
                (i, name.strip())
                for i, name in enumerate(row[2:], start=2)
                if isinstance(name, str) and name.strip()
            ]
            names = [name for _, name in columns]
            if len(names) != len(LOCATIONS) or set(names) != set(LOCATIONS):
                raise ValueError(f"The published locations have changed in {grade}.")

            seen = set()
            for row in rows:
                if len(row) < 2 or not isinstance(row[1], date):
                    continue
                source_date = row[1].date() if isinstance(row[1], datetime) else row[1]
                month = source_date.replace(day=1)
                if not start <= month <= end:
                    continue
                if month in seen:
                    raise ValueError(f"Duplicate source month in {grade}: {month}")
                seen.add(month)
                yield grade, source_date, {name: row[i] for i, name in columns}


def process_cl_gasoline(run_id=None):
    """Return source, series and monthly price records from a saved run."""
    directory, manifest = read_oil_run(run_id)
    sources, series = prepare_metadata()
    ids = {s["original_grade"]: s["series_id"] for s in series}
    fetched = datetime.fromisoformat(manifest["fetched_at"])
    if fetched.utcoffset() is None:
        raise ValueError("The snapshot retrieval time must include its timezone.")
    observations = []
    for grade, source_date, prices in _panel_rows(directory, manifest):
        average = equal_weight_price(prices.values())
        if average is not None:
            observations.append(
                {
                    "series_id": ids[grade],
                    "month": source_date.replace(day=1),
                    "value": average,
                    "source_updated_at": None,
                    "fetched_at": fetched,
                }
            )
    observations.sort(key=lambda row: (row["series_id"], row["month"]))
    result = {
        "data_sources": sources,
        "price_series": series,
        "price_observations": observations,
    }
    return result
