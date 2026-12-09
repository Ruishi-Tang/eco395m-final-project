"""Read catalog coverage and prices without changing the ingestion database."""

from sqlalchemy import text

from database.query_data import list_series, query_prices

COUNTRIES = {
    "US": ("USA", "United States", "United States"),
    "FR": ("FRA", "France", "France"),
    "JP": ("JPN", "Japan", "Japan"),
    "CL": ("CHL", "Chile", "Chile"),
    "NZ": ("NZL", "New Zealand", "New Zealand"),
}
PRODUCTS = {
    "crude_oil": "Crude oil",
    "natural_gas": "Natural gas / LNG",
    "gasoline": "Gasoline",
    "propane": "Propane C3",
    "butanes": "Butanes C4",
    "n_butane": "n-Butane",
    "isobutane": "Isobutane",
    "ethane": "Ethane",
    "lng": "LNG (mass basis)",
    "natural_gas_gaseous": "Gaseous natural gas (mass basis)",
}


def country_info(code):
    """Return map ID and display names for a country code, using it as fallback."""
    map_id, name, name_en = COUNTRIES.get(code, (code, code, code))
    return {"code": code, "map_id": map_id, "name": name, "name_en": name_en}


class Repository:
    """Query the project's existing database for dashboard metadata and prices."""

    def __init__(self, engine):
        """Store the supplied SQLAlchemy engine for subsequent read queries."""
        self.engine = engine

    def status(self):
        """Return database readiness, observation counts, and actual date coverage."""
        with self.engine.connect() as connection:
            initialized = connection.execute(
                text("""
                SELECT to_regclass('energy.v_monthly_prices') IS NOT NULL
                   AND to_regclass('energy.price_observations') IS NOT NULL
                    AS initialized
            """)
            ).scalar_one()
            if not initialized:
                return {
                    "ready": False,
                    "status": "not_initialized",
                    "message": "Database connected. Waiting for the first data load.",
                }
            row = dict(
                connection.execute(
                    text("""
                SELECT COUNT(*) AS observation_count,
                       COUNT(DISTINCT p.series_id) AS series_count,
                       COUNT(DISTINCT s.country_code) AS country_count,
                       MIN(p.month) AS first_month, MAX(p.month) AS last_month,
                       MAX(p.fetched_at) AS last_fetched_at
                FROM energy.price_observations p
                JOIN energy.price_series s USING (series_id)
            """)
                )
                .mappings()
                .one()
            )
        ready = row["observation_count"] > 0
        for key in ("first_month", "last_month"):
            row[key] = row[key].strftime("%Y-%m") if row[key] else None
        return {
            "ready": ready,
            "status": "ready" if ready else "empty",
            "message": (
                "Connected to local data."
                if ready
                else "Waiting for data to be loaded."
            ),
            **row,
        }

    def catalog(self):
        """Return observed series metadata, sources, units, countries, and products."""
        metadata = list_series(engine=self.engine)
        with self.engine.connect() as connection:
            coverage = {
                row["series_id"]: dict(row)
                for row in connection.execute(
                    text("""
                SELECT series_id, MIN(month) AS first_month, MAX(month) AS last_month,
                       COUNT(*) AS observation_count
                FROM energy.price_observations GROUP BY series_id
            """)
                ).mappings()
            }
            sources = {
                row["source_id"]: dict(row)
                for row in connection.execute(
                    text("""
                SELECT source_id, source_name, source_url, access_method
                FROM energy.data_sources
            """)
                ).mappings()
            }
            units = {
                row["series_id"]: row["standard_unit"]
                for row in connection.execute(
                    text("""
                         SELECT DISTINCT series_id, standard_unit FROM energy.v_monthly_prices
                     """)
                ).mappings()
            }
        series = []
        for row in metadata:
            stats = coverage.get(row["series_id"])
            if not stats:
                continue
            item = {
                **row,
                **sources[row["source_id"]],
                **stats,
                "id": row["series_id"],
                "name": row["series_name"],
                "map_id": (
                    country_info(row["country_code"])["map_id"]
                    if row["country_code"]
                    else None
                ),
                "reference_for": (
                    ["NZ"]
                    if row["series_id"] == "BENCHMARK_crude_oil_Dubai_spot"
                    else []
                ),
                "conversion_note": (
                    "LNG is converted using 52.54 MMBtu/tonne, "
                    "a project reference assumption."
                    if row["series_id"] == "CL_natural_gas_LNG_import_CIF"
                    else None
                ),
                "product_name": PRODUCTS.get(row["product"], row["product"]),
                "standard_unit": units.get(row["series_id"]),
            }
            for key in ("first_month", "last_month"):
                item[key] = item[key].strftime("%Y-%m")
            series.append(item)
        codes = list(
            dict.fromkeys(
                item["country_code"] for item in series if item["country_code"]
            )
        )
        products = list(dict.fromkeys(item["product"] for item in series))
        return {
            "countries": [country_info(code) for code in codes],
            "products": [{"id": p, "name": PRODUCTS.get(p, p)} for p in products],
            "series": series,
            "first_month": min((s["first_month"] for s in series), default=None),
            "last_month": max((s["last_month"] for s in series), default=None),
        }

    def prices(self, series_ids, start_month, end_month):
        """Return stored price rows for series IDs within inclusive YYYY-MM bounds."""
        return query_prices(series_ids, start_month, end_month, engine=self.engine)
