# 2. Correlations with Brent


Each row pairs the product's rate with Brent's rate in the same calendar month.
Every coefficient below uses 36 complete monthly pairs. Pearson describes linear
association; Spearman describes rank association.

| Product PPI | MoM Pearson | MoM Spearman | YoY Pearson |
|---|---:|---:|---:|
| Gasoline | 0.801 | 0.808 | 0.974 |
| Processed foods and feeds | 0.282 | 0.289 | 0.520 |
| Tires | 0.056 | 0.056 | -0.212 |
| Household detergents | -0.009 | 0.167 | -0.535 |
| Other cosmetics and toiletries | 0.116 | 0.003 | -0.392 |
| Basic organic chemicals (supplementary) | 0.530 | 0.543 | 0.806 |

The other core products have weaker contemporaneous MoM associations. The
negative YoY correlations for detergents, tires and cosmetics coexist with
near-zero or small MoM coefficients. They should not be interpreted as evidence
that higher oil prices cause those products' prices to fall. YoY uses overlapping
windows and different base comparisons, and does not identify a response lag.

![Same-month MoM correlations, colored by year](results/mom_correlations.png)

Gasoline has the strongest contemporaneous MoM association among the selected
downstream series (Pearson r = 0.801). The supplementary basic organic chemicals
series has r = 0.530. These estimates describe this sample and should not be
presented as stable relationships across other periods or as causal effects.

## Method and files

`calculations.py` pairs each product with Brent by calendar month and computes
Pearson and Spearman correlations separately for MoM and YoY. Spearman is the
Pearson correlation of average ranks, including tied ranks. These are two
descriptive measures: linear association and rank association.

The [complete correlation table](results/correlations.csv) reports both measures,
the actual sample size, first/last paired month and calculation status for every
product. Constant series and samples with fewer than three complete pairs have
unavailable coefficients. Three is a computational minimum, not a reliability
threshold. `plots.py` produces the MoM scatterplots.

This section queries PostgreSQL itself and reuses the `yoy_mom` calculation
functions in memory. It does not require a prior YoY/MoM run or read output CSVs.

## Limits and extensions

The current scope is full-sample descriptive correlation. Monthly observations
can be serially dependent and seasonal, and YoY rates have overlapping windows.
No p-values, significance claims or claims about coefficient stability are made.
All downstream series are reported, including weak associations. A longer
history, seasonal adjustment and cost/demand measures would improve subsequent
analysis; causal interpretation requires a separate identification strategy.

## Run this section

From the repository root in Ubuntu, with PostgreSQL running, `.env` configured
and `requirements.txt` installed:

```bash
.venv/bin/python -m analysis.correlation.run
```

To select products/dates, use a separate output directory to preserve the
committed default report:

```bash
.venv/bin/python -m analysis.correlation.run --start 2022-01 --end 2022-12 \
  --series MCOILBRENTEU PCU3241103241101 --output analysis/correlation/example_2022
```

Each command uses the unchanged team query API with product/date filters and
calendar-matched comparison values in a read-only database transaction. It writes
only this section's outputs. The default sample is January 2021 to December 2023;
the original database snapshot includes 2020 comparison months. No processed
source CSV is read by the analysis. Keep `.env` and database credentials local.
