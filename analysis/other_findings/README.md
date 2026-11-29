# 3. Other findings: downstream prices during oil-up and oil-down months


Brent rose in 20 months and fell in 16; no months were unchanged. Among the
16 oil-down months, the downstream results were:

| Product PPI | Months with a product increase | Mean product MoM |
|---|---:|---:|
| Gasoline | 4 / 16 | -6.92% |
| Processed foods and feeds | 10 / 16 | 0.42% |
| Tires | 10 / 16 | 0.52% |
| Household detergents | 13 / 16 | 0.44% |
| Other cosmetics and toiletries | 12 / 16 | 0.22% |
| Basic organic chemicals (supplementary) | 5 / 16 | -0.82% |

Falling oil prices did not consistently coincide with falling nonfuel PPIs in
this sample. However, these selected months differ in timing, other costs,
demand and oil-movement size. This comparison does not establish price rigidity
or asymmetric causal pass-through. Means, medians, counts and both direction
groups are available in [the complete exploratory table](results/oil_direction.csv).

## Method and files

`calculations.py` groups complete monthly pairs by whether Brent MoM is positive,
negative or zero. For every downstream product it reports counts, mean/median
product MoM and the fraction of months when the product price rose. Empty groups
keep their means and shares unavailable. All products and direction groups are
retained, including the supplementary basic organic chemicals series.

The group summary is saved to `results/oil_direction.csv`. No additional figure
is needed for this comparison. This section queries PostgreSQL itself and
reuses the `yoy_mom` calculation functions in memory. It does not need a prior
YoY/MoM or correlation run and does not read output CSVs.

This is an exploratory description of selected months, not evidence of price
rigidity or asymmetric causal pass-through. The groups differ in other shocks,
timing and oil-movement sizes. A longer sample and additional cost and demand
variables would be needed to investigate these patterns further.

## Run this section

From the repository root in Ubuntu, with PostgreSQL running, `.env` configured
and `requirements.txt` installed:

```bash
.venv/bin/python -m analysis.other_findings.run
```

To select products/dates, use a separate output directory to preserve the
committed default report:

```bash
.venv/bin/python -m analysis.other_findings.run --start 2022-01 --end 2022-12 \
  --series MCOILBRENTEU PCU3241103241101 --output analysis/other_findings/example_2022
```

Each command uses the unchanged team query API with product/date filters and
calendar-matched comparison values in a read-only database transaction. It writes
only this section's outputs. The default sample is January 2021 to December 2023;
the original database snapshot includes 2020 comparison months. No processed
source CSV is read by the analysis. Keep `.env` and database credentials local.
