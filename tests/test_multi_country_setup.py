import json
import re
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from collect import collect_exchange_rates as fx
from collect import process_all as processors
from database import setup_database as setup
from database.create_views import VIEW_SQL
from database.load_data import TABLE_FIELDS


class FrozenClock(datetime):
    @classmethod
    def now(cls, tz=None):
        """Return a fixed UTC date for monthly cache tests."""
        current = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
        return current.astimezone(tz) if tz else current.replace(tzinfo=None)


class Response:
    def __init__(self, rows):
        self.content = json.dumps(rows).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        """Return daily API-shaped rows as JSON bytes."""
        return self.content


def daily(currency, values):
    """Return two business-day USD reference rates for one currency."""
    return [
        {"date": day, "base": currency, "quote": "USD", "rate": value}
        for day, value in zip(("2026-12-01", "2026-12-02"), values)
    ]


class MultiCurrencyTests(unittest.TestCase):
    def setUp(self):
        """Isolate currency caches and freeze the test clock."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(patch.stopall)
        patch.object(fx, "RAW_DIR", Path(directory.name)).start()
        patch.object(fx, "datetime", FrozenClock).start()
        patch.object(fx.time, "sleep").start()

    def test_currencies_use_separate_caches_and_means(self):
        """JPY and CLP means must use their own daily rates and provider metadata."""
        month = date(2026, 12, 1)
        with patch.object(
            fx, "urlopen", return_value=Response(daily("JPY", ["0.006", "0.008"]))
        ):
            _, jpy = fx.get_currency_monthly_rates("JPY", [month])
        with patch.object(
            fx, "urlopen", return_value=Response(daily("CLP", ["0.001", "0.003"]))
        ) as api:
            sources, clp = fx.get_currency_monthly_rates("CLP", [month])
            self.assertIn("/providers/bcch/rates", api.call_args.args[0])
        self.assertEqual(jpy[0]["exchange_rate_to_usd"], Decimal("0.007"))
        self.assertEqual(clp[0]["exchange_rate_to_usd"], Decimal("0.002"))
        self.assertEqual(sources[0]["source_id"], "frankfurter_bcch")
        with patch.object(fx, "urlopen", side_effect=AssertionError("same-day cache")):
            self.assertEqual(fx.get_currency_monthly_rates("JPY", [month])[1], jpy)
            self.assertEqual(fx.get_currency_monthly_rates("CLP", [month])[1], clp)

    def test_wrong_currency_pair_stops_before_publishing(self):
        """An API payload in the reverse direction cannot become an FX mean."""
        response = Response(
            [{"date": "2026-12-01", "base": "USD", "quote": "JPY", "rate": 150}]
        )
        with patch.object(fx, "urlopen", return_value=response):
            with self.assertRaisesRegex(ValueError, "currency pair"):
                fx.get_currency_monthly_rates("JPY", [date(2026, 12, 1)])
        self.assertFalse((fx.currency_raw_dir("JPY") / "latest_run.json").exists())

    def test_usd_needs_no_api_or_fx_row(self):
        """USD values are already denominated in dollars."""
        with patch.object(fx, "urlopen", side_effect=AssertionError("USD request")):
            self.assertEqual(
                fx.get_monthly_rates({"USD": [date(2021, 1, 1)]}), ([], [])
            )

    def test_unsupported_currency_fails_before_network(self):
        """Unknown currency coverage must not result in a partial FX fetch."""
        with patch.object(fx, "urlopen", side_effect=AssertionError("network")):
            with self.assertRaisesRegex(ValueError, "ABC"):
                fx.get_monthly_rates(
                    {"JPY": [date(2021, 1, 1)], "ABC": [date(2021, 1, 1)]}
                )


class FiveCountrySetupTests(unittest.TestCase):
    def test_processor_discovery_includes_new_country_without_registry_edit(self):
        """Adding a conforming process file is sufficient for country discovery."""
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder / "FR").mkdir()
            (folder / "FR/process_FR_gasoline.py").touch()
            function = MagicMock()
            module = SimpleNamespace(process_fr_gasoline=function)
            with patch.object(processors, "COLLECT_DIR", folder):
                with patch.object(
                    processors.importlib, "import_module", return_value=module
                ):
                    self.assertEqual(processors.discover_processors(["FR"]), [function])

    def test_missing_countries_stop_before_fx_and_database(self):
        """A five-country label requires observations from all five countries."""
        result = {
            "data_sources": [],
            "price_series": [
                {"series_id": "JP_oil", "country_code": "JP", "currency": "JPY"}
            ],
            "price_observations": [{"series_id": "JP_oil", "month": date(2021, 1, 1)}],
        }
        with (
            patch.object(setup, "process_all", return_value=result),
            patch.object(setup, "get_monthly_rates") as rates,
            patch.object(setup, "create_database_engine") as engine,
        ):
            with self.assertRaisesRegex(ValueError, "CL, FR, NZ, US"):
                setup.setup_database()
            rates.assert_not_called()
            engine.assert_not_called()

    def test_all_five_share_one_load_with_deduplicated_fx_months(self):
        """All countries pass through the same loader after FX needs are grouped."""
        currencies = {"US": "USD", "FR": "EUR", "CL": "CLP", "JP": "JPY", "NZ": "NZD"}
        series = [
            {"series_id": code + "_oil", "country_code": code, "currency": currency}
            for code, currency in currencies.items()
        ]
        observations = [
            {"series_id": row["series_id"], "month": date(2021, 1, 1)} for row in series
        ]
        result = {
            "data_sources": [],
            "price_series": series,
            "price_observations": observations,
        }
        engine = MagicMock()
        with (
            patch.object(setup, "process_all", return_value=result),
            patch.object(setup, "get_monthly_rates", return_value=([], [])) as rates,
            patch.object(setup, "create_database_engine", return_value=engine),
            patch.object(setup, "create_tables"),
            patch.object(setup, "create_views"),
            patch.object(setup, "load_data") as loader,
        ):
            summary = setup.setup_database()
        self.assertEqual(summary["price_count"], 5)
        self.assertEqual(set(rates.call_args.args[0]), {"EUR", "CLP", "JPY", "NZD"})
        self.assertEqual(loader.call_args.kwargs["price_observations"], observations)
        self.assertEqual(loader.call_count, 1)
        engine.dispose.assert_called_once()

    def test_conflicting_source_metadata_is_rejected(self):
        """The same source ID cannot silently mean two different providers."""
        with self.assertRaisesRegex(ValueError, "Conflicting source"):
            setup.merge_sources(
                [{"source_id": "same", "source_name": "A"}],
                [{"source_id": "same", "source_name": "B"}],
            )


class UnitConversionTests(unittest.TestCase):
    def test_view_conversion_direction_and_unknown_units(self):
        """Execute the view arithmetic for kL, MWh, MMBtu and unknown gas volume."""
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.execute("ATTACH DATABASE ':memory:' AS energy")
        for table, fields in TABLE_FIELDS.items():
            columns = [
                field
                + (" REAL" if field in {"value", "exchange_rate_to_usd"} else " TEXT")
                for field in fields
            ]
            connection.execute(f"CREATE TABLE energy.{table} ({', '.join(columns)})")
        connection.execute(
            "INSERT INTO energy.data_sources VALUES ('test', 'Test', 'url', 'api')"
        )
        cases = [
            ("JP_oil", "crude_oil", "JPY", "kL", 100000, 0.0065),
            ("FR_gas", "natural_gas", "EUR", "MWh", 36, 1.1),
            ("US_gas", "natural_gas", "USD", "MMBtu", 4, 1),
            ("volume", "natural_gas", "USD", "Nm3", 5, 1),
            ("CL_natural_gas_LNG_import_CIF", "natural_gas", "USD", "tonne", 525.4, 1),
            ("JP_lng_tonne", "natural_gas", "USD", "tonne", 525.4, 1),
        ]
        for series_id, product, currency, unit, value, rate in cases:
            connection.execute(
                "INSERT INTO energy.price_series "
                "(series_id, source_id, product, currency, unit, country_code) "
                "VALUES (?, 'test', ?, ?, ?, ?)",
                (series_id, product, currency, unit, series_id[:2]),
            )
            connection.execute(
                "INSERT INTO energy.price_observations (series_id, month, value) "
                "VALUES (?, '2021-01-01', ?)",
                (series_id, value),
            )
            if currency != "USD":
                connection.execute(
                    "INSERT INTO energy.exchange_rates "
                    "(currency, rate_date, exchange_rate_to_usd) VALUES (?, '2021-01-01', ?)",
                    (currency, rate),
                )
        # SQLite exercises the SELECT arithmetic; PostgreSQL DDL is not tested here.
        sql = re.sub(r"::NUMERIC", "", VIEW_SQL).replace(
            "CREATE OR REPLACE VIEW", "CREATE VIEW"
        )
        connection.executescript(sql)
        prices = dict(
            connection.execute(
                "SELECT series_id, value_usd_standard_unit FROM energy.v_monthly_prices"
            )
        )
        self.assertAlmostEqual(prices["JP_oil"], 100000 * 0.0065 * 0.158987294928)
        self.assertAlmostEqual(prices["FR_gas"], 36 * 1.1 * 1.05505585262 / 3.6)
        self.assertEqual(prices["US_gas"], 4)
        self.assertIsNone(prices["volume"])
        self.assertAlmostEqual(prices["CL_natural_gas_LNG_import_CIF"], 10)
        self.assertIsNone(prices["JP_lng_tonne"])


if __name__ == "__main__":
    unittest.main()
