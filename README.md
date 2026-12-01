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

## 3. Fixed-Base Price Index

Compare the monthly paths of Brent crude oil and the selected U.S. PPI
series on a common reference scale. For each series, divide the monthly
value by its January 2022 value and multiply by 100. The base remains fixed
when the display range changes. A missing or zero base produces an error
that names the affected series.

The snapshot covers seven series. All seven equal 100 in January 2022.
The January 2021 through December 2023 display has 252 indexed observations.
Basic organic chemicals are a supplementary series.

The Python function calculate_fixed_base takes records with series_id, month,
and value from the repository CSV or the shared database query. Include
January 2022 for every selected series, even when that month falls outside
the display range. Pass each series-month once.

Run the fixed-base tests from the repository root after installing the
dependencies.

    python -m unittest discover -s tests -p test_price_comparison.py -k FixedBaseTests
