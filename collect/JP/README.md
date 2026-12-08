# Japan Energy Price Data

Monthly Japanese propane, butanes, and motor gasoline data from January 2021 onward.

## Data Sources

| Module | Series ID | Product | Source | Output |
|---|---|---|---|---|
| Gas | `JP_propane` | Propane, C3 (HS 271112) | UN Comtrade API | CIF import unit value, USD/kg |
| Gas | `JP_butanes` | Butanes, C4 (HS 271113) | UN Comtrade API | CIF import unit value, USD/kg |
| Gasoline | `JP_regular` | Regular (`レギュラー`) | Third-party weekly CSV | Approximate tax-adjusted retail price, JPY/litre |
| Gasoline | `JP_premium` | Premium (`ハイオク`) | Third-party weekly CSV | Approximate tax-adjusted retail price, JPY/litre |

**Gas:** [UN Comtrade](https://comtrade.un.org/en/api-docs), endpoint `https://comtradeapi.un.org/public/v1/preview/C/M/HS`. Requests select monthly Japanese imports (reporter `392`, flow `M`) from all partners combined (`0`), with total secondary-partner, customs, and transport categories.

**Gasoline:** [Published CSV](https://raw.githubusercontent.com/velonica999/japan-gasoline-prices/main/data/national_weekly.csv), identified in the source metadata with [Gasoline-kakaku.com](https://gasoline-kakaku.com/data/) and the ANRE survey. Collection downloads the third-party GitHub CSV, not directly from the [official ANRE results page](https://www.enecho.meti.go.jp/statistics/petroleum_and_lpgas/pl007/results.html).

## Methodology

**Gas:** Calculate each monthly import unit value using `Decimal` arithmetic:

$$
p_m = \frac{\text{CIF import value (USD)}}{\text{Net weight (kg)}}
$$

Exclude records with missing, non-finite, zero, or negative values or weights. Months without valid records have no price observation.

**Gasoline:** Select weekly surveys from January 2021 through the month before collection. Duplicate survey dates within this period raise an error. Skip blank prices, `NA`, `N/A`, `..`, and non-finite or non-positive numeric prices. Adjust each valid weekly price, then take the unweighted monthly arithmetic mean using `Decimal`:

$$
p_t^{adjusted} = \frac{p_t^{retail}}{1.10} - T_t
$$

| Survey date | Configured deduction, JPY/litre |
|---|---|
| Before 2025-12-31 | 53.80 |
| On or after 2025-12-31 | 28.70 |

These tax parameters and their effective date require official-source verification. The deduction change creates a break in the adjusted series. Prices remain in JPY/litre; this module does not convert currencies.

Both processors use the first day of each month, retain `fetched_at`, leave `source_updated_at` empty, and do not replace missing prices with zero. Gasoline coverage exports report survey counts, the last survey date, and a coverage label; `historical` does not guarantee complete weekly coverage.

## Reproducibility

Run commands from the repository root using the project's Python environment. All four scripts use the Python standard library.

### Collect

```bash
python -m collect.JP.collect_JP_derivatives_C3_C4
python -m collect.JP.collect_JP_gasoline
```

Every collection run downloads fresh data from its configured remote source. Existing snapshots are never reused or substituted after a download failure. Each run saves new raw snapshots and a manifest with a unique `run_id`; `latest_run.json` is updated only after successful completion. Failed downloads or validation errors stop collection and mark the run as failed.

Gas defaults to January 2021 through the previous complete UTC month, with a 10-second pause after each successful monthly request. To select a fixed range:

```bash
python -m collect.JP.collect_JP_derivatives_C3_C4 --start 2021-01 --end 2026-11
```

The pause is configurable with `--delay`.

### Process and Export

```bash
python -m collect.JP.process_JP_derivatives_C3_C4
python -m collect.JP.process_JP_gasoline
```

\*已删除：原有 data/ 快照和导出结果已删除；上述处理命令仍有效，但必须先成功运行对应 collect 命令。新的 data/ 会在本地重建。

Default processing reads the latest completed run and returns database-ready records in memory. It makes no network requests, opens no database connection, and writes no output files.

Use `--run-id <run_id>` with either processor to select a saved run. Its manifest and referenced raw files must be present locally. This reproduces processing; collecting again requires network access.

\*已删除：原有 data/ 批次已删除；该参数仍可使用，但必须指定重新采集后本地实际存在的 run-id。

Optional exports for the latest completed runs:

```bash
python -m collect.JP.process_JP_derivatives_C3_C4 --export-csv --export-json
python -m collect.JP.process_JP_gasoline --export-csv --export-json
```

\*已删除：原有 data/ 快照和导出结果已删除；上述处理命令仍有效，但必须先成功运行对应 collect 命令。新的 data/ 会在本地重建。

| Location | Contents |
|---|---|
| `data/raw/JP/gas/` | Monthly response snapshots, run manifests, and `latest_run.json` |
| `data/raw/JP/gasoline/` | Weekly CSV snapshots, source metadata, run manifests, and `latest_run.json` |
| `data/processed/JP/<gas_or_gasoline>/runs/<run_id>/` | Optional CSV files and `processed.json` |

\*已删除：上述 data/ 历史文件已删除；路径仍用于运行时生成的新数据，不再表示仓库附带这些文件。先采集，再处理或导出。

Both processors return three record groups: `data_sources`, `price_series`, and `price_observations`. CSV exports contain these three tables. Gasoline additionally exports `monthly_coverage` and retains the original Japanese grade labels in `price_series.original_grade`. JSON exports include the run ID and serialize decimals and dates as strings.

## Saved Data Coverage

| Module | Saved run ID | Observations | Available months |
|---|---|---|---|
| Gas | `20261205T004109681531Z` | 140; 70 per product | January 2021–October 2026 |
| Gasoline | `20261205T003613075466Z` | 142; 71 per grade | January 2021–November 2026 |

\*已删除：相关历史快照已从 data/ 删除；这里保留的是原运行的说明或统计，不保证重新下载得到相同数量或数值。

Gas saved 71 monthly responses; November 2026 has no valid price observations. Gasoline downloaded 1,848 weekly rows. November 2026 contains five surveys per grade, with the latest survey on November 30; complete weekly coverage remains unverified.

\*已删除：相关历史快照已从 data/ 删除；这里保留的是原运行的说明或统计，不保证重新下载得到相同数量或数值。

Both saved runs have no duplicate series-month records, no missing months within their available intervals, and only finite positive processed prices. Month dates use the first calendar day. CSV/JSON exports completed successfully. These results describe the specified saved runs; later downloads may differ.

\*已删除：相关历史快照已从 data/ 删除；这里保留的是原运行的说明或统计，不保证重新下载得到相同数量或数值。

## Missing Data and Coverage Reasons

For the saved gas run, November 2026 was requested and its response was saved, but processing produced no valid propane or butanes price observations. The processor requires finite, positive CIF import values and net weights; records that fail these requirements are excluded because a valid USD/kg unit value cannot be calculated. The underlying reason for the absence of valid November prices has not been established; publication timing, missing trade records, or missing required fields should not be treated as confirmed explanations. Missing prices are not filled, extrapolated, or replaced with zero.

\*已删除：相关历史快照已从 data/ 删除；这里保留的是原运行的说明或统计，不保证重新下载得到相同数量或数值。

Both gas series have no missing months within January 2021–October 2026. Both gasoline grades have no missing months within January 2021–November 2026. A monthly gasoline observation can be calculated from the available valid weekly surveys, so its presence does not establish complete weekly coverage. November 2026 contains five surveys per grade, but full weekly coverage remains conservatively unverified. A month with no valid surveys would have no monthly price observation.

## Limitations

- Gas covers C3 and C4 only. CIF import unit values include freight and insurance and vary with trade composition; they are not domestic retail prices.
- Gasoline depends on a third-party distributor whose availability, format, history, and update schedule may change.
- Gasoline tax adjustment is approximate, does not isolate all upstream taxes or subsidies, and contains a break at the configured tax-change date.
- Available weekly surveys need not cover an entire month; their arithmetic mean is neither daily-weighted nor sales-weighted.
- Cross-country comparisons require consistent currency, unit, tax treatment, and market stage. Database loading and dashboard integration are handled separately by the shared pipeline.

For a fresh collection, processing and database load of all products for this
country, configure the environment and PostgreSQL using the
[root reproduction guide](../../README.md#7-reproducing-the-project), then run:

```bash
python -c "from reproduce import run_project; run_project(countries=('JP',))"
```
