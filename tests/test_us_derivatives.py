"""Regression checks for the saved U.S. derivative and benchmark series."""

import socket
from collections import Counter
from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch

from collect.process_all import process_all
from collect.US import process_US_gas_derivatives_C1_C2_C3_C4 as derivatives
from collect.US.check_US_data import check_us_data


class USDerivativeTests(TestCase):
    """Check trade unit values and the shared offline U.S. entry point."""

    def test_weighted_unit_value_and_missing_weight(self):
        """Sum values and weights and reject a month with unknown trade weight."""
        rows = [
            {"cifvalue": 20, "netWgt": 10},
            {"cifvalue": 90, "netWgt": 30},
            {"cifvalue": 0, "netWgt": 0},
        ]
        totals, reason = derivatives.import_value_and_weight(rows)
        self.assertEqual(totals, (Decimal("110"), Decimal("40")))
        self.assertIsNone(reason)
        totals, reason = derivatives.import_value_and_weight(
            rows + [{"cifvalue": 5, "netWgt": None}]
        )
        self.assertIsNone(totals)
        self.assertEqual(reason, "missing_or_nonpositive_cif_or_net_weight")

    def test_saved_import_coverage(self):
        """Keep C1 product forms separate and preserve gaps in the saved months."""
        data = derivatives.process_us_gas_derivatives_c1_c2_c3_c4(
            run_id="20261207T145951144863Z"
        )
        self.assertEqual(
            Counter(row["series_id"] for row in data["price_observations"]),
            {
                "US_lng": 67,
                "US_natural_gas_gaseous": 68,
                "US_ethane": 3,
                "US_propane": 68,
                "US_butanes": 68,
            },
        )

    def test_shared_entry_point_and_canonical_benchmarks(self):
        """Replay the saved runs and discover WTI, Henry Hub, and Brent once."""
        with patch.object(
            socket, "create_connection", side_effect=AssertionError("offline replay")
        ):
            result = process_all(("US",))
            report = check_us_data(
                gas_run_id="20261207T145951144863Z",
                oil_run_id="20261203T084042286541Z",
                gasoline_run_id="20261203T220656566024Z",
                energy_run_id="20261207T150937513709Z",
            )
        keys = {
            (row["series_id"], row["month"]) for row in result["price_observations"]
        }
        self.assertEqual(len(keys), 907)
        self.assertEqual(len(result["price_observations"]), 907)
        self.assertEqual(len(result["price_series"]), 14)
        self.assertEqual(
            {row["series_id"] for row in report["energy"]["series"]},
            {"US_crude_oil_WTI_spot", "US_natural_gas_Henry_Hub_spot"},
        )
        self.assertEqual(
            [row["series_id"] for row in report["oil"]["series"]],
            ["US_crude_oil_Brent"],
        )
