# U.S. gasoline prices

The U.S. gasoline pipeline preserves EIA's original Regular, Midgrade and
Premium grades in separate monthly series. The official tax-inclusive prices
cover January 2021 through November 2026. The estimated pre-tax prices cover
January 2021 through September 2026.

The estimated tax per U.S. gallon is the same-month EIA regular gasoline
pump price times the published tax share, rounded to 0.001 USD per gallon.
That amount is deducted from the official retail price in each grade.
Midgrade and Premium use the regular-grade tax amount as a proxy. Months
without a corresponding pump tax estimate remain blank. The optional
comparison CSV records the estimated tax and values in USD per gallon and
USD per litre.

Sources are the [EIA national grade histories](https://www.eia.gov/dnav/pet/pet_pri_gnd_dcus_nus_m.htm),
the [pump components history](https://www.eia.gov/petroleum/gasdiesel/gaspump_hist.php),
and the [EIA grade definitions](https://www.eia.gov/tools/glossary/index.php?id=Gas).

From the repository root, replay the included EIA snapshot:

    python3 -m collect.US.process_US_gasoline --run-id 20261203T220656566024Z

The processor returns source, series, and observation records. Original
grades and the tax definition are stored with the series metadata. Add
`--export-csv` to regenerate the tables beside the archived data.
