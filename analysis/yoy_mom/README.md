# 1. Month-over-month and year-over-year price changes

## Sample and method

The analysis queries the local PostgreSQL database through the team's unchanged
`database.query_data.query_prices`. SQL selects the requested products and dates,
joins series metadata, and retrieves the previous calendar month and the same
month a year earlier. Python calculates `100 * (current / comparator - 1)`.
No analysis code reads `data/processed/monthly_prices.csv`.

The query returns 252 rows: seven series with 36 months each, January 2021 to
December 2023. Every series has 36 valid MoM and YoY rates, using the database's
2020 observations as comparators. Thus this is not a 35-month MoM sample that
omits January 2021. Missing comparators would remain missing, without filling.
See [coverage](results/coverage.csv), [monthly calculations](results/monthly_changes.csv)
and the calculation rules below.

Brent and five downstream products form the core sample. Basic organic chemicals
is an additional series already present in the database and is explicitly marked
as supplementary. The PPIs are not seasonally adjusted and measure producer
prices, not retail prices or firms' profits.

## Monthly and annual changes

In March 2022, Brent rose 20.71% from February and gasoline PPI rose 18.38%.
Household detergents PPI increased only 0.08% that month. This illustrates how
different the contemporaneous monthly movements can be across products; the
event timing alone does not establish why they changed.

The following figures are December compared with December a year earlier.
They are not annual averages or changes from January to December.

| Series | December 2022 YoY | December 2023 YoY |
|---|---:|---:|
| Brent crude oil | 9.10% | -4.07% |
| Gasoline PPI | -5.39% | -4.99% |
| Processed foods and feeds PPI | 9.34% | -0.06% |
| Tires PPI | 15.25% | 2.04% |
| Household detergents PPI | 16.20% | 1.05% |
| Other cosmetics and toiletries PPI | 4.82% | 4.77% |
| Basic organic chemicals PPI (supplementary) | -4.76% | -9.48% |

The full monthly paths show both the sharp fuel-price fluctuations and the more
persistent positive YoY changes in several nonfuel PPIs. Panels use independent
vertical scales, so line heights should not be compared across panels.

![Monthly percentage changes](results/mom_pct.png)

![Year-over-year percentage changes](results/yoy_pct.png)

YoY can be large even when the current month's change is small. In April 2021,
Brent was $64.81 per barrel versus $18.38 in April 2020, yielding **252.61% YoY**,
while its MoM change was **-0.92%**. The large YoY number therefore does not mean
a 252.61% increase occurred during April 2021. This observed base comparison is
especially relevant when interpreting the early-sample fuel-price peaks.

## Files and interpretation

`calculations.py` calculates rates and summaries; `plots.py` draws the two figures.
The `results/` folder contains the generated tables and figures alongside this
report. This folder covers YoY (year-over-year) and MoM (month-over-month)
changes, rather than other general growth-rate analyses.

The yearly summary gives arithmetic means of available monthly rates and
December's YoY. Mean MoM is not compound annual growth or total growth divided
by 12; mean YoY is not the change in the annual-average index. Missing values
and zero denominators remain unavailable, and missing calendar months are never
replaced by the preceding available row.

These non-seasonally adjusted series cover a short period with pandemic-era
base comparisons and common shocks. The event line marks February 24, 2022 for
context; monthly data cannot isolate an effect of that event. Longer histories
and seasonally adjusted alternatives would improve the descriptive comparison.

## Run this section

From the repository root in Ubuntu, with PostgreSQL running, `.env` configured
and `requirements.txt` installed:

```bash
.venv/bin/python -m analysis.yoy_mom.run
```

To select products/dates, use a separate output directory to preserve the
committed default report:

```bash
.venv/bin/python -m analysis.yoy_mom.run --start 2022-01 --end 2022-12 \
  --series MCOILBRENTEU PCU3241103241101 --output analysis/yoy_mom/example_2022
```

Each command uses the unchanged team query API with product/date filters and
calendar-matched comparison values in a read-only database transaction. It writes
only this section's outputs. The default sample is January 2021 to December 2023;
the original database snapshot includes 2020 comparison months. No processed
source CSV is read by the analysis. Keep `.env` and database credentials local.
