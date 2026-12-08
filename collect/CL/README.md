# Chilean gasoline, propane and butanes

The project tracks three gasoline grades at the pump (CLP/litre) and two liquefied gases at the import border (USD/kg). Coverage begins in January 2021.

## Gasoline pump prices

Chile’s National Energy Commission (CNE) publishes regional pump prices in an Excel workbook. We download it from the CNE catalogue and keep `Gasolina 93 sp`, `Gasolina 95 sp` and `Gasolina 97 sp` as separate series. The grade labels give the research octane number (RON). [CNE hydrocarbons statistics](https://www.cne.cl/estadisticas/hidrocarburo/)

For each grade and calendar month, we sum the prices at the 16 monitored locations and divide by 16. The Metropolitan Region and each of the 15 named cities receive equal weight. If any location lacks a positive, finite price, we leave that grade-month missing.

The average describes public pump prices at the monitored locations. It uses no sales weights or tax adjustment. The separate CNE tax breakdown covers only 93 RON in the Metropolitan Region. We assign each workbook row to its calendar month. The last row is dated November 9, 2026, so that observation describes prices reported by that date.

## Propane and butanes import unit values

We query UN Comtrade for Chile’s monthly imports from all partners (reporter 152, partner 0). We use the world total for liquefied propane (HS 271112) and liquefied butanes (HS 271113) and archive each response with its query and retrieval time. [UN Comtrade API](https://comtrade.un.org/en/api-docs)

For each product and month, we divide CIF import value in USD (`cifvalue`, including cost, insurance and freight) by net weight in kilograms (`netWgt`). Both inputs must be positive and finite. This import unit value can change with the mix of shipments as well as with prices.

## Coverage of the December 3, 2026 snapshots

The archived runs cover January 2021 through November 2026, a window of 71 months.

\*已删除：相关历史快照已从 data/ 删除；这里保留的是原运行的说明或统计，不保证重新下载得到相同数量或数值。

| Series | Months with a price | Coverage notes |
|---|---:|---|
| Gasoline, 93 / 95 / 97 RON | 71 of 71 per grade | All 16 location prices are available for each grade and month. |
| Propane | 67 of 71 | Net weight was missing in February and June 2023. Comtrade returned no record for October or November 2026. |
| Butanes | 69 of 71 | Comtrade returned no record for October or November 2026. |

The 3,408 location prices yield 213 gasoline averages. Comtrade yields 136 import unit values. Its raw responses flag estimated net weights for 18 included propane observations and zero butanes observations. We leave gaps unfilled. An empty response can change in a later release.

## Reproduce the results

From the repository root, with the project dependencies installed (including `openpyxl`), run the two offline processors. On Windows, you can use `py` in place of `python`.

```text
python -m collect.CL.process_CL_gasoline --run-id 20261203T102900108576Z --export-csv
python -m collect.CL.process_CL_derivatives_C3_C4 --run-id 20261203T103916589636Z --export-csv
```

\*已删除：data/ 中这些旧 run-id 对应的快照已删除；上方仅保留历史命令。请先运行本页采集命令，再用不带 --run-id 的处理命令读取最新成功批次；需要指定批次时使用新生成的 run-id。

The `CL_gasoline` scripts handle gasoline. Each processor returns `data_sources`, `price_series` and `price_observations`. The optional `--export-csv` writes these tables under `data/processed/CL/oil/` or `data/processed/CL/gas/`. The shared database workflow handles conversion from CLP/L to USD/L.

\*已删除：上述 data/ 历史文件已删除；路径仍用于运行时生成的新数据，不再表示仓库附带这些文件。先采集，再处理或导出。

To regenerate the location-level inputs, use `--regional-csv` in place of `--export-csv` in the gasoline command. The tests below check each grade’s first and last prices against the workbook, equal weighting and the treatment of invalid or missing inputs. Location-level CSV (`data/processed/CL/oil_review/regional_pump_prices.csv`)

\*已删除：tests/ 及原有 data/ 文件已删除；本段测试或旧文件引用仅供历史说明。采集、处理代码及其运行时校验仍保留。

```text
python -m unittest discover -s tests -p test_cl_gasoline.py -v
```

\*已删除：tests/ 已删除；上方保留的是历史测试命令，现已不能运行。业务代码中的数据校验仍保留。

To refresh the sources, run the collectors below. Each saves a run ID under `data/raw/CL/oil/` or `data/raw/CL/gas/`. Omitting `--run-id` from a processor selects its latest completed run. The Comtrade collector reuses older snapshots unless you add `--refresh-all`.

\*已删除：上述 data/ 历史文件已删除；路径仍用于运行时生成的新数据，不再表示仓库附带这些文件。先采集，再处理或导出。

```bash
python -m collect.CL.collect_CL_gasoline --start 2021-01
python -m collect.CL.collect_CL_derivatives_C3_C4 --start 2021-01
```

For a fresh collection, processing and database load of all products for this
country, configure the environment and PostgreSQL using the
[root reproduction guide](../../README.md#7-reproducing-the-project), then run:

```bash
python -c "from reproduce import run_project; run_project(countries=('CL',))"
```
