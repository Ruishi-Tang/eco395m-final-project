# France gasoline, propane and butanes

## 1. Data sources

| Data | Source | Access method | Unit |
|---|---|---|---|
| Gasoline | [France DGEC](https://www.ecologie.gouv.fr/politiques-publiques/prix-produits-petroliers) | Download monthly tax-exclusive prices (HTT) in Excel format | EUR/litre |
| C3: propane | [Eurostat Comext](https://ec.europa.eu/eurostat/databrowser/view/DS-045409/default/table), HS 271112 | API: French import value and net mass | EUR/kg |
| C4: butanes | [Eurostat Comext](https://ec.europa.eu/eurostat/databrowser/view/DS-045409/default/table), HS 271113 | API: French import value and net mass | EUR/kg |

C3/C4 import values include freight and insurance costs up to the French border
([CIF](https://ec.europa.eu/eurostat/cache/metadata/en/ext_go_detail_sims.htm)).

## 2. Calculation methods

**Gasoline**

- **Regular:** Average the SP95-E5 and SP95-E10 prices for the same month, with
  50% weight on each. If only one is available, use that price. If both are
  missing, leave the monthly price missing.
- **Premium:** Use the SP98 price for the same month.

**C3/C4**

```text
Price (EUR/kg) = Import value (EUR) / Net mass (kg)
```

The source reports net mass in units of 100 kg. Multiply it by 100 before
calculating the price.

**Conversion to USD**

```text
Price in USD = Price in EUR × Monthly average exchange rate (USD per EUR)
```

The shared exchange-rate module calculates monthly averages from daily rates.
The database workflow converts prices to USD.

## 3. Collection and processing

Run these commands from the project root in a Python environment with the
dependencies in `requirements.txt` installed:

```bash
python -m collect.FR.collect_FR_gasoline --start 2021-01
python -m collect.FR.process_FR_gasoline --export-csv

python -m collect.FR.collect_FR_derivatives_C3_C4 --start 2021-01
python -m collect.FR.process_FR_derivatives_C3_C4 --export-csv
```

\*已删除：原有 data/ 快照和导出结果已删除；上述处理命令仍有效，但必须先成功运行对应 collect 命令。新的 data/ 会在本地重建。

The default end date is the previous completed calendar month. Use
`--end YYYY-MM` to specify another end month when collecting data.

- **collect:** Download source files to `data/raw/FR/`.
- **process:** Read the saved files and produce source metadata, series
  definitions and monthly price records.
- **`--export-csv`:** Export results to `data/processed/FR/` and create
  `audit.json`, which records missing months and SP95 substitution details.

\*已删除：上述 data/ 历史文件已删除；路径仍用于运行时生成的新数据，不再表示仓库附带这些文件。先采集，再处理或导出。

Rerun these commands to update the data. The scripts do not schedule automatic
runs.

To run the database workflow for France only:

```bash
python -c "from reproduce import run_project; run_project(countries=('FR',))"
```

This command checks the configured PostgreSQL connection, collects all French
series (including crude oil and PEG natural gas), processes the fresh snapshots,
retrieves FX and loads the database. Configure `.env` and PostgreSQL first; see
[the root reproduction guide](../../README.md#7-reproducing-the-project).

## 4. limitation

Data coverage verified on December 6, 2026:

\*已删除：相关历史快照已从 data/ 删除；这里保留的是原运行的说明或统计，不保证重新下载得到相同数量或数值。

| Series | Coverage | Missing months |
|---|---|---|
| Regular, Premium | 2021-01 to 2026-11; 71 months each | None |
| C3, C4 | 2021-01 to 2026-08; 68 months each | 2026-09, 2026-10, 2026-11 |

There are some missing data because trade statistics are published with a lag.
