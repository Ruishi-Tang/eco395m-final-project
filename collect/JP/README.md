# Japan Energy Price Data

This directory contains separate collection and processing modules for Japanese gas and gasoline data.

| Module | Products | Price measure | Unit |
|---|---|---|---|
| `gas` | Propane (C3) and butanes (C4) | CIF import unit value | USD/kg |
| `gasoline` | Regular and premium gasoline | Approximate tax-adjusted retail price | JPY/litre |

These measures differ in market stage, tax treatment, currency, and unit. Direct comparisons require appropriate harmonization.

The gasoline module covers motor gasoline, not crude oil.

## Collection and Processing

Every collection run downloads data from its configured remote source, even when local snapshots already exist. The gas collector requests each selected month from UN Comtrade; the gasoline collector downloads the published third-party CSV from GitHub. Neither collector reuses local snapshots or falls back to them after a download failure.

Raw snapshots record the downloaded responses and support traceability and offline processing. Running `process` on a saved run reproduces the transformation of that run's raw files; reproducing collection requires running `collect` with network access.

Each run has a unique `run_id`. Collection manifests track `collecting`, `complete`, or `failed` status. Download or validation failures are raised as errors and recorded in the manifest. `latest_run.json` is updated only after successful collection; a failed run leaves the previous successful pointer unchanged. Processing rejects manifests whose status is not `complete`.

The scripts use the Python standard library. Default processing makes no network requests, opens no database connection, and writes no output files. CSV and JSON exports are explicitly optional.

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

## Gasoline: Regular and Premium

### Scope and Source

The gasoline module uses national weekly regular and premium gasoline prices identified in its metadata with [Gasoline-kakaku.com](https://gasoline-kakaku.com/data/), based on the ANRE survey.

On every collection run, the script downloads the CSV from this third-party GitHub URL:

[Download national_weekly.csv](https://raw.githubusercontent.com/velonica999/japan-gasoline-prices/main/data/national_weekly.csv)

This is a fresh remote download, not reuse of a local snapshot. It is not a direct download from a Japanese government API or website. The metadata records the dataset page, the actual download URL, and the [official ANRE results page](https://www.enecho.meti.go.jp/statistics/petroleum_and_lpgas/pl007/results.html) separately.

| Series ID | Series name | Original source column | Output unit |
|---|---|---|---|
| `JP_regular` | `JP_gasoline_regular` | `レギュラー` | JPY/litre |
| `JP_premium` | `JP_gasoline_premium` | `ハイオク` | JPY/litre |

The downloaded CSV is preserved as `national_weekly.csv`. It includes other petroleum-product columns, but this module processes only regular and premium gasoline.

Scripts:

- `collect/JP/collect_JP_gasoline.py`
- `collect/JP/process_JP_gasoline.py`

### Methodology

#### Date Selection and Validation

Survey dates are assigned to their calendar months. Processing includes observations from January 2021 onward and excludes observations in or after the collection month.

Duplicate survey dates within the selected period raise an error.

The following source price entries are skipped:

- Blank entries.
- `NA`, `N/A`, or `..`.
- Non-finite numeric values.
- Zero or negative numeric values.

Missing observations are not replaced with zero.

#### Approximate Tax Adjustment

Each valid weekly retail price is adjusted before monthly aggregation:

$$
p_t^{adjusted}
=
\frac{p_t^{retail}}{1.10}
-
T_t
$$

The code currently implements the following gasoline tax deductions:

| Survey date | Deduction, JPY/litre |
|---|---|
| Before 2025-12-31 | 53.80 |
| On or after 2025-12-31 | 28.70 |

These are the implemented parameters. Their amounts and effective date have not yet been independently verified against official sources.

The result is an approximate price after removing the configured consumption and gasoline taxes. It should not be described as a certified fully tax-free price.

#### Monthly Aggregation

For each gasoline grade, the monthly observation is the unweighted arithmetic mean of available valid, tax-adjusted weekly survey prices:

$$
\bar{p}_{g,m}
=
\frac{1}{n_{g,m}}
\sum_{t \in S_{g,m}} p_t^{adjusted}
$$

Here, \(S_{g,m}\) is the set of valid survey observations for grade \(g\) in month \(m\), and \(n_{g,m}\) is its observation count.

This is not a daily-weighted or sales-volume-weighted monthly average.

Calculations use `Decimal` arithmetic. Each month is represented by its first calendar day. The collection timestamp is retained as `fetched_at`; `source_updated_at` is left empty because no source revision timestamp is extracted.

Prices remain in JPY/litre. Currency conversion is not performed by this module.

#### Returned Records and Coverage

The in-memory result contains:

- `data_sources`
- `price_series`
- `price_observations`

Regular and premium remain separate price series. Their original Japanese grade labels are retained in `price_series.original_grade`.

Monthly coverage records are also prepared and included in optional exports. They contain:

- `series_id`
- `month`
- `weekly_observation_count`
- `last_survey_date`
- `coverage_status`

The latest source month is marked `latest_source_month_unverified`; other months are marked `historical`.

The `historical` label alone does not establish complete weekly coverage.

### Saved Run Results and Data Checks

Run `20261205T003613075466Z` downloaded 1,848 raw weekly rows. Its latest survey
date is November 30, 2026. The run manifest identifies the saved CSV snapshot.

| Check | Result |
|---|---|
| Monthly observations | 142; 71 per grade |
| Available months for both grades | January 2021 through November 2026 |
| Missing months within that interval | 0 |
| Duplicate series-month records | 0 |
| Non-finite, zero, or negative prices | 0 |
| Month dates | First calendar day |
| November 2026 surveys | 5 per grade |
| Latest November survey | November 30, 2026 |

CSV and JSON exports completed successfully. No grade-mapping CSV was generated.

The latest source month retains the conservative
`latest_source_month_unverified` label. Five available surveys do not alone
establish completeness against the publisher's survey schedule.

These results describe this saved run. Later downloads may differ.

### Reproducibility

Run all commands from the repository root using the project's Python environment.

#### Collect Gasoline Data

```bash
python -m collect.JP.collect_JP_gasoline
```

Every run downloads the full CSV from the configured GitHub URL and saves a new timestamped raw snapshot. The collector checks the required date and grade columns, verifies that at least one row exists, and parses the survey dates before saving the snapshot and its metadata. Download or validation failures stop collection; existing snapshots are not used as a fallback.

The Python interface is `collect_jp_gasoline()` with no arguments. The former `refresh` argument and `--refresh` option have been removed because fresh downloading is now mandatory.

Raw files are stored under:

`data/raw/JP/gasoline/`

The saved structure includes:

- `latest_run.json`
- `runs/<run_id>/manifest.json`
- `snapshots/<snapshot_id>/metadata.json`
- `snapshots/<snapshot_id>/national_weekly.csv`

#### Process the Latest Completed Run

```bash
python -m collect.JP.process_JP_gasoline
```

Default processing reads local snapshots and returns records in memory. It makes no network requests, opens no database connection, and writes no output files.

#### Reproduce the Saved Run Offline

```bash
python -m collect.JP.process_JP_gasoline --run-id 20261205T003613075466Z
```

This requires the manifest and referenced raw CSV to be available locally. It reproduces processing of that saved run, rather than downloading the source again.

The scripts and data directories were renamed from `oil` to `gasoline` to distinguish motor gasoline from possible future crude-oil data. This naming change preserved the original run ID, snapshot ID, and raw CSV contents.

#### Optional Exports

```bash
python -m collect.JP.process_JP_gasoline --run-id 20261205T003613075466Z --export-csv --export-json
```

Outputs are written to:

`data/processed/JP/gasoline/runs/<run_id>/`

CSV outputs include:

- `data_sources.csv`
- `price_series.csv`
- `price_observations.csv`
- `monthly_coverage.csv`

`processed.json` includes:

- The collection run ID.
- The latest survey date.
- The three result groups: `data_sources`, `price_series`, and `price_observations`.
- Monthly coverage records.

Decimal values and dates are serialized as strings.

### Limitations

- The source CSV is downloaded from a third-party GitHub repository, rather than directly from the government. Availability, format, and historical contents may change; a successful fresh download alone does not establish that the distributor has updated the dataset.
- Tax-adjusted prices are approximations. The method does not separately remove every upstream tax or cost, or isolate the effects of subsidies.
- The configured tax amounts and effective date require official-source verification before being treated as validated policy inputs.
- The configured tax change creates a break in the adjusted series. Changes around that date should be interpreted alongside the original retail prices and the adjustment method.
- An arithmetic mean of available weekly surveys need not equal an official monthly average.
- A month can have a valid monthly price while still lacking some weekly survey observations.
- November 2026 remains flagged for unverified within-month coverage.
- Prices remain in JPY/litre. Cross-country comparisons require consistent currency, unit, market-stage, and tax treatment.
- Database loading and dashboard integration are separate steps handled by the shared project pipeline.
