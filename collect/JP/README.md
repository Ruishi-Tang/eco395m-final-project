# Japan Propane and Butanes Import Data

Monthly Japanese propane (C3) and butanes (C4) CIF import unit values in USD/kg,
collected from UN Comtrade from January 2021 onward.

## Collection and Processing

Every collection run downloads each requested month directly from the API.
Existing local snapshots are never reused or substituted after a download
failure. Each run saves new raw snapshots and a manifest with a unique `run_id`.
Download or response-validation errors stop collection and mark the run as
failed; `latest_run.json` is updated only after all requested months succeed.

Snapshots preserve source responses for traceability and offline processing.
Default processing reads a completed local run and returns three record groups:
`data_sources`, `price_series`, and `price_observations`. It makes no network
requests, opens no database connection, and writes no output files. CSV and JSON
exports are optional. All scripts use the Python standard library.

## Gas: Propane and Butanes

### Scope and Source

The gas module collects monthly Japanese imports of propane and butanes from the [UN Comtrade API](https://comtrade.un.org/en/api-docs).

| Series ID | Product | HS code | Carbon group |
|---|---|---|---|
| `JP_propane` | Propane | 271112 | C3 |
| `JP_butanes` | Butanes | 271113 | C4 |

Requests use monthly merchandise trade data, Japan as reporter (`392`), imports (`M`), and all trading partners combined (`0`). Secondary partner, customs procedure, and transport mode use their total categories.

API endpoint:

`https://comtradeapi.un.org/public/v1/preview/C/M/HS`

Scripts:

- `collect/JP/collect_JP_gas.py`
- `collect/JP/process_JP_gas.py`

### Methodology

Monthly import unit value is calculated as:

$$
\text{Import unit value (USD/kg)}
=
\frac{\text{CIF import value (USD)}}{\text{Net weight (kg)}}
$$

Relevant API fields:

| Field | Meaning |
|---|---|
| `period` | Reference month in YYYYMM format |
| `reporterCode` | Reporting country |
| `cmdCode` | HS product code |
| `flowCode` | Trade flow |
| `partnerCode` | Trading partner |
| `cifvalue` | CIF import value in USD |
| `netWgt` | Net weight in kg |

Records with missing, non-finite, zero, or negative CIF values or net weights are excluded. Months without records produce no price observations; missing prices are not replaced with zero.

Processing uses `Decimal` arithmetic. Each month is represented by its first calendar day. The collection timestamp is retained as `fetched_at`; `source_updated_at` is left empty because the module does not extract a source revision timestamp.

### Saved Run Results

Run `20261205T004109681531Z` requested January 2021 through November 2026.

| Check | Result |
|---|---|
| Monthly raw snapshots | 71 |
| Valid monthly observations | 140; 70 per product |
| Available months for both products | January 2021 through October 2026 |
| Missing months within the available interval | 0 |
| Requested months without valid prices | November 2026 |
| Duplicate series-month records | 0 |
| Non-finite, zero, or negative prices | 0 |
| Month dates | First calendar day |
| Currency and unit | USD/kg |

CSV and JSON exports completed successfully. The JSON records the run ID and
contains the three result groups. No grade-mapping output is generated.

These results describe this saved run. Later API responses may differ.

### Reproducibility

Run all commands from the repository root using the project's Python environment. The gas scripts require only the Python standard library.

#### Collect from the API

Collect from January 2021 through the previous complete month:

```bash
python collect/JP/collect_JP_gas.py
```

Every selected month is downloaded from the API on every run, including months with existing local snapshots. The default end month is the previous complete UTC month. Each successful monthly request is followed by a 10-second delay, configurable with `--delay`.

To collect a fixed inclusive month range:

```bash
python collect/JP/collect_JP_gas.py --start 2021-01 --end 2026-11
```

`--refresh-all` is no longer supported because every run already fetches all selected months. The Python interface is `collect_jp_gas(start_month="2021-01", end_month=None, delay=10)`; the former `refresh_all` and `refresh_months` arguments have been removed.

Each collection saves new timestamped monthly snapshots and a run manifest referencing them. Each new snapshot includes the period, retrieval timestamp, request parameters, request URL, and original response text. JSON responses must contain a `data` list and must not report an error. A valid empty list is retained as a response with no observations; a download or response-validation failure stops collection without substituting an older snapshot.

Raw files are stored as:

- `data/raw/JP/gas/latest_run.json`
- `data/raw/JP/gas/runs/<run_id>/manifest.json`
- `data/raw/JP/gas/snapshots/<YYYYMM>/<snapshot_id>.json`

The manifest is marked `complete`, and `latest_run.json` is updated, only after all selected months have been collected successfully.

#### Process the Latest Completed Run

```bash
python -m collect.JP.process_JP_gas
```

Default processing reads local snapshots and returns records in memory for the shared database interface. It makes no network requests, opens no database connection, and writes no output files.

#### Reproduce the Saved Run Offline

```bash
python -m collect.JP.process_JP_gas --run-id 20261205T004109681531Z
```

This requires the manifest and all snapshots referenced by that run to be available locally. It reproduces processing of the saved data, rather than performing a new API collection.

#### Optional Exports

```bash
python -m collect.JP.process_JP_gas --run-id 20261205T004109681531Z --export-csv --export-json
```

Exports are written to:

`data/processed/JP/gas/runs/<run_id>/`

Files include:

- `data_sources.csv`
- `price_series.csv`
- `price_observations.csv`
- `processed.json`

The in-memory result contains `data_sources`, `price_series`, and `price_observations`. The JSON includes these three record groups and the run ID. Decimal values and dates are serialized as strings.

Raw snapshots and manifests are stored under:

`data/raw/JP/gas/`

### Limitations

- Import unit values are aggregate trade measures, not retail prices or quotations for a standardized grade.
- CIF values include freight and insurance. These observations should not be interpreted as domestic tax-excluded retail prices.
- Changes in suppliers or product composition can affect unit values.
- Recent months may be unavailable, and historical data may be revised. Saved snapshots support reproduction of the reported results.
- This module currently covers C3 and C4 products, not C1 or C2.
- Database loading and dashboard integration are separate steps handled by the shared project pipeline.
