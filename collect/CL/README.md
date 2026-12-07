# Chile monthly propane and butanes import prices

These two series measure the average price per kilogram of Chile's monthly imports from all trading partners. The source is the [UN Comtrade API](https://comtrade.un.org/en/api-docs). The collector queries monthly merchandise imports (reporter 152, world partner 0) for liquefied propane (HS 271112) and liquefied butanes (HS 271113), using world totals across customs procedures and modes of transport.

## Reproduce the published prices

Run the following command from the project root with Python 3.10 or later. It reads the archived responses, builds the three shared tables in memory, and prints their row counts. The supplied run returns 1 data source, 2 price series and 136 observations.

```bash
python -m collect.CL.process_CL_gas_derivatives_C3_C4 --run-id 20261203T103916589636Z
```

For each product and month the processor divides the CIF import value in USD (`cifvalue`, including cost, insurance and freight) by the net weight in kilograms (`netWgt`). Each valid result is a monthly import unit value in USD/kg. Changes can reflect the mix of imports as well as changes in prices. Months with an absent, non-finite or nonpositive numerator or denominator produce no observation. There is no interpolation, zero-filling or currency conversion.

The collector keeps each API response with its query and retrieval time in `data/raw/CL/gas/snapshots/`. A completed run manifest lists the exact snapshots used. The latest successful manifest is selected when the run ID is omitted. To refresh from Comtrade, run `python -m collect.CL.collect_CL_gas_derivatives_C3_C4 --start 2021-01`. It requests through the last completed calendar month, revisits recent months for revisions and reuses older snapshots. Use `--refresh-all` to revisit the entire window.

## Coverage of the December 3, 2026 snapshot

| Product | Valid months out of 71 queried | Gaps in the archived responses |
|---|---:|---|
| Propane | 67 | February and June 2023 have no usable net weight. October and November 2026 returned no records. |
| Butanes | 69 | October and November 2026 returned no records. |

The requested window was January 2021 through November 2026. An empty response documents what was available on the retrieval date and may change after revision. Comtrade flagged the net weights as estimated for 18 included propane observations and zero included butanes observations. These flags remain in the raw responses.

## Outputs and project integration

`process_cl_gas_derivatives_c3_c4(export_csv=False, run_id=None)` returns lists of records for `data_sources`, `price_series` and `price_observations`. The observation month is a first-of-month Python date, the unit value is a Decimal, and the retrieval timestamp includes its timezone. Comtrade supplies no update timestamp in these records, so that field is None. Add `--export-csv` to the reproduction command to regenerate the three files under `data/processed/CL/gas/`.

The shared processor discovers `collect/CL/process_CL_gas_derivatives_C3_C4.py` by filename and calls `process_cl_gas_derivatives_c3_c4`. The team's database entry point is `python -m database.setup_database --countries CL`. It loads all available Chile processors and needs their raw snapshots plus the team's database configuration. Reproducing these two series uses only the archived Comtrade data and the Python standard library.
