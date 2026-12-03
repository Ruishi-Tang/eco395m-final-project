# Japan Energy Price Data

## Scope and Source

This module currently collects monthly Japanese imports of propane and
butanes from the [UN Comtrade API](https://comtrade.un.org/en/api-docs).

| Series ID | Product | HS code | Carbon group |
|---|---|---|---|
| JP_propane | Propane | 271112 | C3 |
| JP_butanes | Butanes | 271113 | C4 |

Requests use monthly merchandise trade data, Japan as reporter
(`392`), imports (`M`), and all trading partners combined (`0`).
Secondary partner, customs procedure, and transport mode use their
total categories.

API endpoint:
`https://comtradeapi.un.org/public/v1/preview/C/M/HS`

## Methodology

Monthly import unit value is calculated as:

**Import unit value (USD/kg) = CIF import value (USD) / net weight (kg)**

Relevant API fields:

| Field | Meaning |
|---|---|
| period | Reference month in YYYYMM format |
| reporterCode | Reporting country |
| cmdCode | HS product code |
| flowCode | Trade flow |
| partnerCode | Trading partner |
| cifvalue | CIF import value in USD |
| netWgt | Net weight in kg |

Records with missing, non-finite, zero, or negative values for CIF
value or net weight are excluded. Months without records produce no
price observations; missing prices are not replaced with zero.

Processing uses Decimal arithmetic. Each month is represented by its
first calendar day. The collection timestamp is retained as
`fetched_at`; `source_updated_at` is left empty because this module
does not extract a source revision timestamp.

## Verified Snapshot

The collection run `20261203T191825846035Z`, created on December 3,
2026, requested January 2021 through November 2026.

- 71 monthly response snapshots.
- 138 valid observations: 69 per product.
- Available observations cover January 2021 through September 2026.
- October and November 2026 returned no records for either product.
- No duplicate series-month observations were found.

These results describe this saved run. Later API responses may differ.

## Reproducibility

Run all commands from the repository root, using the project's Python
environment. These two scripts require only the Python standard library.

### Collect from the API

Collect from January 2021 through the previous complete month:

```bash
python collect/JP/collect_JP_gas.py
```

By default, older snapshots are reused when available, while the most
recent 12 complete months are requested again. Requests are separated
by a 10-second delay.

To request every month again within a fixed range:

```bash
python collect/JP/collect_JP_gas.py --start 2021-01 --end 2026-11 --refresh-all
```

Each collection creates a run manifest referencing its monthly
snapshots. `latest_run.json` is updated after collection completes.

### Process the Latest Completed Run

```bash
python -m collect.JP.process_JP_gas
```

Default processing reads local snapshots and returns database-ready
records. It makes no network requests, opens no database connection,
and writes no files.

### Reproduce the Saved Run Offline

```bash
python -m collect.JP.process_JP_gas --run-id 20261203T191825846035Z
```

This uses the committed snapshots referenced by that run's manifest.

### Optional Exports

```bash
python -m collect.JP.process_JP_gas --run-id 20261203T191825846035Z --export-csv --export-json
```

Exports are written to:

`data/processed/JP/gas/runs/<run_id>/`

Files include:

- `data_sources.csv`
- `price_series.csv`
- `price_observations.csv`
- `processed.json`

The JSON includes the run ID. Decimal values and dates are serialized
as strings. The in-memory result also includes an empty
`gasoline_grade_mapping` list for compatibility with the shared interface.

Raw snapshots and manifests are stored under:

`data/raw/JP/gas/`

## Limitations

- Import unit values are aggregate trade measures, not retail prices
  or quotations for a standardized grade.
- CIF values include freight and insurance. These observations should
  not be interpreted as domestic tax-excluded retail prices.
- Changes in suppliers or product composition can affect unit values.
- Recent months may be unavailable, and historical data may be revised.
  Saved snapshots support reproduction of the reported results.
- This module currently covers C3 and C4 products, not C1 or C2.
- Database loading and Dashboard integration are handled by the shared
  project pipeline and are outside these two scripts.
  