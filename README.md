# eco395m-final-project
This project explores how Brent crude oil prices and producer prices in selected U.S. industries changed around the start of the Russia–Ukraine war. Using monthly data from 2020 to 2023, we compare oil with gasoline, basic organic chemicals, household detergents, and cosmetics and toiletries.

We use PostgreSQL and Python to store, query, and analyze the data, and a Streamlit dashboard to visualize price trends and changes across products.

## 1. Data Selection
The data snapshot covers January 2020 through December 2023 and contains seven
series with 336 monthly observations. The 2020 observations can be used to
calculate year-over-year changes for 2021.

| Series | Series ID | Original source |
|---|---|---|
| Brent crude oil spot price | MCOILBRENTEU | EIA |
| Gasoline PPI | PCU3241103241101 | BLS |
| Basic organic chemicals PPI | WPU0614 | BLS |
| Household detergents PPI | PCU3256113256114 | BLS |
| Other cosmetics and toiletries PPI | WPU06751501 | BLS |
| Processed foods and feeds PPI | WPU02 | BLS |
| Tires PPI | WPU071201 | BLS |

Crude oil data come from the U.S. Energy Information Administration (EIA), and
Producer Price Index (PPI) data come from the U.S. Bureau of Labor Statistics
(BLS). The basic organic chemicals series was retrieved through FRED. The
processed foods series includes animal feeds, and the cosmetics series covers a
specific subset of cosmetics and toiletries.

The fixed data snapshot is located at:

`data/processed/monthly_prices.csv`

Brent prices are measured in U.S. dollars per barrel. The other series are
non-seasonally adjusted PPIs with different original base periods. Comparisons
across series require growth rates or a common base period.

## 2. Database Structure

The project uses PostgreSQL with two tables:

- `price_series` stores each series ID, name, source, original source ID, and unit.
- `monthly_prices` stores the series ID, month, and original value.

The tables are linked by `series_id`. The `monthly_prices` table uses
`(series_id, month)` as a composite primary key to prevent duplicate observations
for the same series and month.

### 2.1 Reproducing the Database

#### 2.1.1. Prepare PostgreSQL

Create an empty database in a local or cloud PostgreSQL instance. You will need
the database host, port, database name, username, and password. 

#### 2.1.2. Set Up the Python Environment

From the project root, run:

    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt


#### 2.1.3. Configure the Database Connection

Copy the configuration template:

    cp .env.example .env

Edit `.env` with your own database connection details:

    DB_HOST=your_database_host
    DB_PORT=5432
    DB_NAME=your_database_name
    DB_USER=your_database_user
    DB_PASSWORD=your_database_password

#### 2.1.4. Create Tables and Load Data

From the project root, run:

    python database/setup_database.py

The program connects to the existing database, creates the tables, and loads the
series information and monthly prices. A successful import into an empty database
should contain seven series and 336 monthly price observations.

## 3. Fixed-Base Index and Window Changes

This analysis asks how Brent crude oil and the selected U.S. producer price
series moved during the 2022 rise and reversal in crude oil prices, and where
they stood by the end of 2023.

### 3.1 Method

The analysis uses the seven monthly series in the repository's
`data/processed/monthly_prices.csv` snapshot. The default display covers January
2021 through December 2023. Basic organic chemicals are a supplementary series
and are labeled separately in the output.

- **Fixed-base index.** Divide each monthly value by the January 2022 value of
  the same series and multiply by 100. January 2022 remains the base when the
  display range changes. Its value is required for every selected series.
  A missing or zero base produces an error that names the affected series.
- **Window change.** Divide the ending month's value by the starting month's
  value, subtract 1, and multiply by 100. Compare January to June 2022 and June
  to December 2022 using common endpoints for all series. A missing endpoint
  or zero starting value leaves the change blank and records the reason. The
  display range and comparison window can be set independently.

Both calculations take records with `series_id`, `month`, and `value`. For
database-backed use, the shared query can supply display observations, January
2022 base values, and both window endpoints for the selected series. Pass each
series-month once, including required observations outside the display range.

### 3.2 Findings

| Series | Jan–Jun 2022 change | Jun–Dec 2022 change | Dec 2023 index |
| --- | ---: | ---: | ---: |
| Brent crude oil | +41.84% | −34.06% | 89.74 |
| Gasoline PPI | +68.77% | −47.14% | 84.75 |
| Processed foods and feeds PPI | +8.19% | −0.59% | 107.48 |
| Tires PPI | +5.73% | +5.22% | 113.52 |
| Household detergents PPI | +2.50% | +13.29% | 117.34 |
| Other cosmetics and toiletries PPI | +4.14% | +0.35% | 109.50 |
| Basic organic chemicals PPI (supplementary) | +12.72% | −15.24% | 86.48 |

1. **Gasoline recorded the largest rise in the first window.** Gasoline PPI rose
   68.77% from January to June 2022 and Brent rose 41.84%. All six PPI series
   increased, with the other five gaining between 2.50% and 12.72%.
2. **The second window showed divergent moves.** From June to December 2022,
   Brent fell 34.06% and gasoline PPI fell 47.14%. Household detergents and tires
   rose 13.29% and 5.22%, respectively.
3. **Several differences were still visible at the end of 2023.** Brent and
   gasoline stood below their January 2022 levels at 89.74 and 84.75. All four
   core nonfuel PPI series stood above their own January 2022 levels, ranging
   from 107.48 for processed foods and feeds to 117.34 for household detergents.

### 3.3 Limitations and extensions

Brent is a crude oil spot price. The U.S. PPIs measure domestic producer
prices for selected categories. The fixed-base index aligns their starting
levels for comparison. The PPI series are not seasonally adjusted, so seasonal
patterns can affect both windows. Endpoint changes depend on the chosen months
and can obscure moves within each window. These descriptive comparisons cannot
establish how much of any change was caused by the war, oil prices, or other
factors. A follow-up could test alternative windows, add a longer pre-2022
period, and use sector-specific input-cost and demand measures to study
possible price transmission.

### 3.4 Reproduce the tables

From the repository root, use the following commands after installing the
dependencies described above. This demonstration reads the CSV snapshot
directly and requires no running database.

    python -m analysis.price_comparison.run --output ../price-comparison-rise
    python -m analysis.price_comparison.run \
      --window-start 2022-06 --window-end 2022-12 \
      --output ../price-comparison-reversal

Each run writes `fixed_base_index.csv` and `window_change.csv`. Use
`--start`, `--end`, and `--series` to change the display and selected
series, for example to show only 2023 for Brent and gasoline.

    python -m analysis.price_comparison.run \
      --start 2023-01 --end 2023-12 \
      --series MCOILBRENTEU PCU3241103241101

Run the tests with `python -m unittest discover -s tests`.
