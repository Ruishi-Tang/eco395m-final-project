# U.S. monthly energy prices

This package matches the three-record-group interface on `main` at commit
`768d3ce937008051e8db6fdb7941023e19d2d369`. The processors return
`data_sources`, `price_series`, and `price_observations`. Processing reads
saved snapshots and writes CSV only when `--export-csv` is supplied.
The checker can be run independently.

\*已删除：相关历史快照已从 data/ 删除；这里保留的是原运行的说明或统计，不保证重新下载得到相同数量或数值。

## Series and coverage

The supplied runs cover January 2021 through November 2026, subject to data
availability.

\*已删除：相关历史快照已从 data/ 删除；这里保留的是原运行的说明或统计，不保证重新下载得到相同数量或数值。

| Series | Valid months | Units and price definition |
| --- | ---: | --- |
| WTI | 71 | USD/barrel, Cushing FOB spot price |
| Henry Hub | 71 | USD/MMBtu, natural gas spot price |
| Brent | 71 | USD/barrel, European FOB spot price, supplementary benchmark |
| Regular, Midgrade and Premium gasoline | 71 per grade | USD/US gallon, official tax-inclusive retail price |
| Regular, Midgrade and Premium gasoline tax estimates | 69 per grade | USD/US gallon, estimated pre-tax retail price |
| LNG (C1, HS 271111) | 67 | USD/kg, CIF import unit value |
| Gaseous natural gas (C1, HS 271121) | 68 | USD/kg, CIF import unit value |
| Ethane (C2, HTSUS 2711190010) | 3 | USD/kg, CIF import unit value |
| Propane (C3, HS 271112) | 68 | USD/kg, CIF import unit value |
| Butanes (C4, HS 271113) | 68 | USD/kg, CIF import unit value |

There are 14 series and 907 valid monthly observations. The original
`collect_US_crude_oil_WTI_and_natural_gas.py` and
`process_US_crude_oil_WTI_and_natural_gas.py` from `main` provide WTI and Henry Hub. Their API run, including WTI series
`PET.RWTC.M`, supplies the canonical WTI values.
`process_US_crude_oil_Brent.py` returns Brent only. The older oil manifest also includes
an archived WTI HTML table, which is retained for provenance.
The legacy WTI series ID `US_crude_oil_WTI` is absent from the new CSVs and
merged outputs. The merged WTI series ID is `US_crude_oil_WTI_spot`.

\*已删除：相关历史快照已从 data/ 删除；这里保留的是原运行的说明或统计，不保证重新下载得到相同数量或数值。

### Gasoline tax treatment

The six gasoline series preserve EIA's original grade, AKI classification
and price type. The estimates use the same month's regular gasoline pump
price multiplied by EIA's published tax share, then rounded to 0.001
USD/US gallon. The same per-gallon amount is deducted for all three grades.
This is an approximation for Midgrade and Premium. The tax components
snapshot ends in September 2026. Estimates for October and November 2026
are blank.

\*已删除：相关历史快照已从 data/ 删除；这里保留的是原运行的说明或统计，不保证重新下载得到相同数量或数值。

`data/processed/US/gasoline/monthly_gasoline.csv` provides the tax-inclusive
price, estimated tax, estimated pre-tax price, and both price series in
USD/litre using 3.785411784 litres per US gallon. The processor records and
three project CSVs retain the source prices in USD/US gallon. The shared
view applies the project's conversion to USD/litre.

\*已删除：上述 data/ 历史文件已删除；路径仍用于运行时生成的新数据，不再表示仓库附带这些文件。先采集，再处理或导出。

[EIA national retail prices](https://www.eia.gov/dnav/pet/pet_pri_gnd_dcus_nus_m.htm),
[EIA pump components history](https://www.eia.gov/petroleum/gasdiesel/gaspump_hist.php),
[EIA tax methodology](https://www.eia.gov/petroleum/gasdiesel/pump_methodology.php),
and [EIA grade definitions](https://www.eia.gov/tools/glossary/index.php?id=Gas).

### Comtrade import unit values

The requested window has 142 saved responses, one World-total request for
C1, C3 and C4 and one U.S. ethane tariff-line request per month. Prices are
CIF USD divided by net weight in kg. Ethane uses the sum of CIF and the sum
of net weight across applicable partner detail, excluding rows with zero
amount and weight. Months with insufficient inputs remain missing.
Comtrade's net-weight estimation flags are retained in the raw responses.

\*已删除：相关历史快照已从 data/ 删除；这里保留的是原运行的说明或统计，不保证重新下载得到相同数量或数值。

The latest valid month for LNG, gaseous natural gas, propane and butanes is
August 2026. LNG is also missing October 2025. Ethane has observations for
March 2021, September 2021 and January 2024. The detailed reasons are in the
coverage report (`data/processed/US/coverage.json`).

\*已删除：上述 data/ 历史文件已删除；路径仍用于运行时生成的新数据，不再表示仓库附带这些文件。先采集，再处理或导出。

Henry Hub is a separate market benchmark in USD/MMBtu. The C1 imports are
available as USD/kg in their original observation value and unit. The
current shared view has no standard-unit rule for the specific `lng` and
`natural_gas_gaseous` product values. The C2–C4 products already match the
view's kg rules. [UN Comtrade API](https://comtrade.un.org/en/api-docs).

## Fields used in analysis

\*已删除：旧 analysis/ 代码及图表已删除；以下字段说明仍适用于数据库记录，不表示保留了旧分析功能。

| Fields | Meaning |
| --- | --- |
| `series_id`, `month` | Together identify one observation. `month` is the first day of the observation month. |
| `value`, `currency`, `unit` | Numeric observation and its source or calculation units. Currency and unit are specified in the series metadata. |
| `product`, `carbon_group` | Product and applicable carbon-number category. LNG and gaseous natural gas have separate series IDs. |
| `original_grade`, `octane_system`, `octane_value`, `price_type` | Original grade and octane basis, plus the price definition. Separate price types distinguish tax-inclusive and estimated pre-tax gasoline. |
| `source_id`, `fetched_at`, `source_updated_at` | Source and UTC retrieval time. The source update timestamp is blank when the snapshot supplies none for the observation. |

## Data limitations and extensions

Import unit values reflect shipping, insurance, and the composition of
imports. A change in trade mix can move the series even if underlying market
prices are stable. Spot benchmarks, CIF unit values, and retail prices
describe different market stages. Cross-country gasoline comparisons also
depend on tax treatment and matching grade definitions.

Future work could use grade-specific U.S. tax data to check the
regular-grade deduction applied to other grades. An energy-unit comparison
of C1 imports would benefit from verified heating values for the specific
import streams. Newly released trade months can be added by collecting them
and rerunning the coverage check.

## Reproduce the supplied results offline

Run from the repository root with Python 3.10 or later after installing the
packages in `requirements.txt`. The benchmark collector and processor use
`python-dotenv` from those requirements.

```text
python3 -m collect.US.process_US_crude_oil_WTI_and_natural_gas --run-id 20261207T150937513709Z
python3 -m collect.US.process_US_crude_oil_Brent --run-id 20261203T084042286541Z
python3 -m collect.US.process_US_derivatives_C1_C2_C3_C4 --run-id 20261207T145951144863Z
python3 -m collect.US.process_US_gasoline --run-id 20261203T220656566024Z
python3 -m collect.US.check_US_data \
  --energy-run-id 20261207T150937513709Z \
  --oil-run-id 20261203T084042286541Z \
  --gas-run-id 20261207T145951144863Z \
  --gasoline-run-id 20261203T220656566024Z
```

\*已删除：data/ 中这些旧 run-id 对应的快照已删除；上方仅保留历史命令。请先运行本页采集命令，再用不带 --run-id 的处理命令读取最新成功批次；需要指定批次时使用新生成的 run-id。

Use `--export-csv` with the individual processor commands to regenerate the
optional CSVs. Snapshots and manifests are under `data/raw/US/`, and
processed CSVs are under `data/processed/US/`. The saved runs in this
package are also the default runs.

\*已删除：上述 data/ 历史文件已删除；路径仍用于运行时生成的新数据，不再表示仓库附带这些文件。先采集，再处理或导出。

## Integration into main

The repository includes the U.S. modules in `collect/US/` and the archived
inputs in `data/raw/US/`. WTI and Henry Hub use the existing benchmark
modules. The shared workflow discovers the U.S. processors by their
`process_US_*.py` filenames. The gasoline pair uses `collect_US_gasoline.py` and
`process_US_gasoline.py`. The derivatives pair uses the suffix
`derivatives_C1_C2_C3_C4`, representing all four categories in the data.
Its processor function, `process_us_derivatives_c1_c2_c3_c4`, uses
the lower-case filename convention expected by `collect/process_all.py`.

\*已删除：上述 data/ 历史文件已删除；路径仍用于运行时生成的新数据，不再表示仓库附带这些文件。先采集，再处理或导出。

From the repository root, with the project dependencies installed, this
command checks the U.S. merge and prints the counts. It uses the saved
snapshots.

```bash
python3 -c 'from collect.process_all import process_all; print({k: len(v) for k, v in process_all(("US",)).items()})'
```

\*已删除：原有 data/ 快照和导出结果已删除；上述处理命令仍有效，但必须先成功运行对应 collect 命令。新的 data/ 会在本地重建。

Expected counts for the supplied runs are five sources, 14 series, and 907
observations in three record groups.

\*已删除：相关历史快照已从 data/ 删除；这里保留的是原运行的说明或统计，不保证重新下载得到相同数量或数值。

## Collect a fresh snapshot

Use the applicable collector from the repository root. The most recent
completed calendar month is the default end. For the benchmark API, `EIA_API_KEY`
is optional when its demo key has quota. For Comtrade, the collector reuses
older snapshots by default and refreshes recent months. An optional
`COMTRADE_API_KEY` can be supplied through the environment.

```bash
python3 -m collect.US.collect_US_crude_oil_WTI_and_natural_gas --start 2021-01
python3 -m collect.US.collect_US_crude_oil_Brent --start 2021-01
python3 -m collect.US.collect_US_derivatives_C1_C2_C3_C4 --start 2021-01
python3 -m collect.US.collect_US_gasoline --start 2021-01
```

Set API keys locally through the environment or the repository's ignored
`.env` file as indicated by the relevant collector. The saved request URLs
and manifests contain public query parameters. The Comtrade collector sends
its optional key as a request header. The benchmark collector redacts API
credentials from saved responses.

\*已删除：旧 data/ 中的请求记录和响应快照已删除；上述凭据处理仍由采集代码执行，新记录会随采集重新生成。

For a fresh collection, processing and database load of all products for this
country, configure the environment and PostgreSQL using the
[root reproduction guide](../../README.md#7-reproducing-the-project), then run:

```bash
python -c "from reproduce import run_project; run_project(countries=('US',))"
```
