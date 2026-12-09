# Multi-Country Energy Price Dashboard

## Contents

- [1. Introduction](#1-introduction)
- [2. Data Sources and Coverage](#2-data-sources-and-coverage)
- [3. Data Processing and Standardization](#3-data-processing-and-standardization)
- [4. Database and Dashboard Architecture](#4-database-and-dashboard-architecture)
- [5. Results and Validation](#5-results-and-validation)
- [6. Limitations and Future Extensions](#6-limitations-and-future-extensions)
- [7. Reproducing the Project](#7-reproducing-the-project)

## 1. Introduction

### 1.1 Project Motivation and Objective

Energy price data are published across different websites, currencies, units, and
reporting schedules, making them difficult to access and compare. This project
develops a multi-country energy price dashboard supported by a reproducible Python
and PostgreSQL pipeline that brings these sources together and supports regular
data updates.

### 1.2 Countries and Energy Products

The project covers the United States, France, Japan, Chile, and New Zealand, using
monthly observations from January 2021 onward where available. Data are organized
into two levels:

- **Crude oil and natural gas:** national import prices and relevant market benchmarks.
- **Gasoline and natural gas derivatives:** countries' original gasoline grades,
  including regular and premium categories, and propane (C3) and butanes (C4).

Product availability varies by country. Original classifications and price
definitions are retained because currency and unit conversion alone cannot make
all products directly comparable.

### 1.3 Project Workflow

Python retrieves and processes the source data, then loads monthly prices into
PostgreSQL. The database applies currency and unit conversions, and the dashboard
displays price histories, sources, and coverage. A unified scheduled update workflow
remains under development.

## 2. Data Sources and Coverage

### 2.1 Crude Oil and Natural Gas

We collect national import prices and market benchmarks from the following sources:

| Country | Data | Source | Access |
|---|---|---|---|
| United States | WTI crude oil and Henry Hub natural gas spot prices | [EIA](https://www.eia.gov/opendata/) | API |
| France | Crude oil import prices and PEG natural gas spot prices | [SDES](https://www.statistiques.developpement-durable.gouv.fr/) | API |
| Japan | Crude oil and LNG import prices | [Japan Customs](https://www.customs.go.jp/toukei/info/index_e.htm) and [World Bank](https://www.worldbank.org/en/research/commodity-markets) | CSV and Excel |
| Chile | Crude oil and LNG import prices | [CNE](https://www.cne.cl/estadisticas/hidrocarburo/) | Excel |
| New Zealand | Dubai crude oil benchmark | [World Bank](https://www.worldbank.org/en/research/commodity-markets) | Excel |

For New Zealand, we use Dubai crude as an international reference rather than a
domestic price. The Reserve Bank of New Zealand identifies Dubai crude as a
relevant benchmark for the country. No New Zealand-specific natural gas price
is included. [RBNZ](https://www.rbnz.govt.nz/monetary-policy/monetary-policy-statement/monetary-policy-statements/2026/may-270/monetary-policy-statement-may-2026/web-version)

### 2.2 Gasoline Grades and Natural Gas Derivatives

Gasoline data retain each source's original grade names, including regular and
premium categories. Natural gas derivatives mainly cover propane (C3) and butanes
(C4). Blank entries below are reserved for teammates.

| Country | Gasoline source | C3/C4 source |
|---|---|---|
| United States | | |
| France | | |
| Japan | | |
| Chile | [CNE regional pump prices](https://www.cne.cl/estadisticas/hidrocarburo/), 93, 95 and 97 RON | [UN Comtrade](https://comtrade.un.org/en/api-docs), monthly imports of propane and butanes |
| New Zealand | MBIE, downloaded through [Figure.NZ](https://figure.nz/table/iojOhrNyYOwt9Syp) | [UN Comtrade](https://comtrade.un.org/en/api-docs) |

### 2.3 Collection Methods and Source Verification

Most data come from official APIs or automated file downloads. Where direct
access is restricted or unreliable, third-party websites provide an alternative.

Comparisons with official data found no differences or differences below **1%**
for the third-party datasets checked. Each series is linked to its source
information in the database.

### 2.4 Key Variables, Coverage, and Missing Data

Each observation is linked to its country or market, product, original grade,
month, price, currency, unit, and source.

Most requested data are available from January 2021 onward, with occasional
missing months. Some sources have only been updated through certain months of
2026. We will continue monitoring these sources and updating the database as
new observations become available. Missing prices remain gaps rather than
being filled with zeros.

## 3. Data Processing and Standardization

### 3.1 Monthly Data Preparation

All price series use a monthly frequency. Data already published monthly are kept at that frequency.

| Country | Data | Processing notes |
|---|---|---|
| United States | Crude oil and natural gas | |
| France | Crude oil and natural gas | |
| Japan | Crude oil and LNG | Crude prices are calculated from import value and volume; verified third-party backups are available |
| Chile | Crude oil and LNG | |
| Chile | Gasoline, 93, 95 and 97 RON | For each grade and month, average the public pump prices at all 16 monitored locations with equal weights. Prices are in CLP/litre with no tax adjustment. |
| Chile | Propane and butanes | Divide monthly CIF import value in USD by net weight in kg for each product. Missing or invalid inputs produce a gap. [Chile methods and coverage](collect/CL/README.md) |
| New Zealand | Gasoline | Weekly observations are averaged within each month; downloaded through Figure.NZ |
| New Zealand | Propane and butanes | Monthly CIF import value divided by net weight |
| New Zealand | Dubai crude reference | |

### 3.2 Exchange Rates

Exchange rates are obtained through [Frankfurter](https://frankfurter.dev/) using official central-bank sources. Monthly averages of published daily rates are used to convert prices into USD.

### 3.3 Standardized Units

| Product | Standard unit |
|---|---|
| Gasoline | USD/litre |
| Crude oil | USD/barrel |
| Natural gas and LNG | USD/MMBtu |
| Propane and butanes | USD/kg |

Chile’s LNG prices require a mass-to-energy conversion. We use **52.54 MMBtu per tonne**, a reference factor published in Santos’ LNG conversion table. It is a reference value rather than a measured heating value for each Chilean shipment. [Santos, conversion factors, p. 19](https://announcements.asx.com.au/asxpdf/20261022/pdf/075mplb7bxbhld.pdf#page=19)

## 4. Database and Dashboard Architecture

### 4.1 Database Configuration

Users need access to a PostgreSQL database to reproduce the project. Follow the [Reproducing the Project](#7-reproducing-the-project) instructions to configure the connection and load the data.

### 4.2 Database Structure

The database uses four tables in the `energy` schema:

| Table | Purpose | Primary key |
|---|---|---|
| `data_sources` | Stores source names, links, and access methods | `source_id` |
| `price_series` | Defines each series, including country, product, original grade, currency, and unit | `series_id` |
| `price_observations` | Stores monthly prices in their original currencies and units | `series_id`, `month` |
| `exchange_rates` | Stores monthly average exchange rates to USD | `currency`, `rate_date` |

Each price observation belongs to a series, and each series links to its data source.

### 4.3 Unified Processing and Loading

Each country’s processing functions return the same three datasets: sources, series, and observations. `reproduce.py` collects fresh snapshots, calls `process_all()`, retrieves monthly exchange rates, and passes the prepared records to `setup_database(data)` for loading into PostgreSQL. `setup_database.py` is a loading module, not a standalone collection or processing command.

Existing records are updated rather than duplicated when the same series and month are loaded again.

### 4.4 Dashboard Architecture and Workflow

Energy Atlas connects an interactive web interface to PostgreSQL through a
read-only FastAPI service. The frontend uses HTML, CSS and JavaScript.

```text
Source data → Collection → Monthly processing → PostgreSQL → FastAPI → Dashboard
```

The backend uses `list_series()` and `query_prices()` from
`database/query_data.py` to retrieve series information and monthly prices. The
`energy.v_monthly_prices` view provides both original and standardized USD prices.
FastAPI serves the webpage and exposes endpoints for the series catalog, country
details, price histories and database status.

### 4.5 Price Exploration and Comparison

Users can select a country on the map to explore its energy prices, historical
coverage and sources. The comparison view allows users to choose products and
country-specific series, adjust the date range, and compare trends or prices in
a selected month.

Three display modes are available:

| Mode | Description |
|---|---|
| Original | Prices in their original currencies and units. |
| USD | Prices converted to USD and standard units using the database conversions. |
| Index | Each original price divided by its value in a selected base month, multiplied by 100. |

Charts group prices by currency and unit where needed. Index mode shows relative
price movements from a common base month. Missing observations remain gaps,
including in same-month comparisons.

### 4.6 Geographic Context and Updates

The map includes global oil and gas fields and natural gas pipelines from Global
Energy Monitor. These layers provide geographic context alongside the
five-country price data.

The frontend reads the prepared GeoJSON files from
`dashboard/frontend/assets/infrastructure/`. Source versions, attribution and
processing details are recorded in `sources.json`. The map uses a fixed snapshot,
independent of the selected price month.

Initial price collection and loading use `reproduce.py`; subsequent price and
exchange-rate updates use `update_project.py`. Refreshing the dashboard after an
update displays the latest database contents. Updates currently run on demand,
while the geographic layers remain the bundled snapshot.

See [Section 7](#7-reproducing-the-project) for database setup and startup
instructions.

## 5. Results and Validation

### 5.1 Dashboard Validation

Local validation on 8 December 2026 used 38 price series, 2,570 monthly price
observations and 287 exchange-rate records, covering the five project countries
and the Dubai crude benchmark used as a reference for New Zealand.

Across the three display modes, 7,707 numeric outputs matched the database values
and expected index calculations within the validation tolerance. Another 387
positions correctly returned missing values. Checks also covered base months
outside the displayed date range and missing base prices.

## 6. Limitations and Future Extensions

### 6.1 Limitations

- **Gasoline grades are not fully comparable.** Available octane information does not allow us to reliably convert all countries’ grades into a common standard. We therefore retain the original classifications, which limits cross-country comparisons.
- **Price definitions vary.** Countries publish prices on different bases, so a consistent price definition is not available across all five countries. The dashboard combines retail prices, import unit prices, and market benchmarks. Import unit prices can reflect changes in shipment composition as well as prices.
- **Exchange rates affect converted prices.** USD price movements reflect both energy prices and exchange-rate changes. Monthly average exchange rates may differ from the rates applied to individual transactions, limiting the precision of converted values.
- **Coverage and updates depend on the sources.** Some months are missing, and publication delays vary. Access restrictions and third-party update schedules can delay new observations.
- **Long historical downloads take time.** API quotas and request-rate limits require requests to be spaced out, making the initial collection of several years of data slower.

- **Historical revisions are not tracked automatically.** The planned daily update workflow will add newly published months without rechecking historical observations. Later revisions to previously stored prices will therefore not be reflected automatically.

### 6.2 Future Extensions

Future work could add more countries and products, introduce scheduled updates, and display warnings when data become outdated. More consistent product and price definitions would improve cross-country comparisons.

## 7. Reproducing the Project

### 7.1 What is included

This delivery contains the collection, processing, database, update and dashboard code.
The pipeline downloads source data and automatically creates `data/` locally.
This generated directory is ignored by Git; no pre-downloaded data are required.
The prepared map layers are included under `dashboard/frontend/` and do not need
to be downloaded or rebuilt. Source versions, checksums and processing notes are
preserved in `dashboard/frontend/assets/infrastructure/sources.json`.

### 7.2 Prepare the environment

Use Python 3.10 or later, a running PostgreSQL server, and internet access.
The commands below are for Ubuntu/WSL and should be run from the repository root.

**1. Install dependencies**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

**2. Create a database user and database**

Set a password when prompted by the first command. Skip this step if you already
have a suitable database; your user needs permission to create schemas and tables.

```bash
sudo -u postgres createuser --pwprompt energy_user
sudo -u postgres createdb --owner=energy_user energy_prices
```

**3. Configure the connection and API keys**

Copy `.env.example` to `.env` and fill in the following settings. Edit your
existing `.env` directly if you already have one.

```dotenv
DB_HOST=localhost
DB_PORT=5432
DB_NAME=energy_prices
DB_USER=energy_user
DB_PASSWORD=your_database_password
EIA_API_KEY=
COMTRADE_API_KEY=your_comtrade_key
```

- **Comtrade key required:** Register for a free account and obtain a key from
  [My API Portal](https://comtrade.un.org/en/api-portal).
- **Comtrade daily quota:** A free Comtrade key allows up to 500 API calls per
  day. A full `reproduce.py` run makes about 355 Comtrade calls: one per month
  from January 2021 for Chile, Japan and New Zealand, and two per month for the
  United States. One key therefore covers one full run per day. If a run stops
  with `HTTP Error 403: Quota Exceeded`, wait until the quota resets the next
  day, or use another key, and run `python reproduce.py` again.
- **EIA key optional:** Leaving it blank uses the public demo key, subject to its
  quota limits.

The program creates the required tables and views automatically. Keep `.env`
local and do not commit it to GitHub.

### 7.3 Run the full pipeline

After configuring the environment, database and API keys, run:

```bash
python reproduce.py
```

This single command runs all 17 collection/processing pairs across the United
States, France, Chile, Japan and New Zealand, from January 2021 through the
previous completed month. It:

1. Checks the PostgreSQL connection and downloads source data into `data/raw/`.
2. Processes monthly prices and retrieves the required exchange rates.
3. Loads the records into PostgreSQL and creates `energy.v_monthly_prices`.

The data directories are created automatically, and raw downloads remain
available locally. Initial historical collection can take time because of API
request limits. This command covers data preparation and loading; the dashboard
is launched separately.

### 7.4 Update the data

After the initial run, download newly available monthly observations and update
exchange rates with:

```bash
python update_project.py
```

This runs the update once. Scheduled updates require an external scheduler.

### 7.5 Run the dashboard

Keep using the project's Ubuntu/WSL environment. With PostgreSQL running and
the existing `.env` configured, run from the repository root:

```bash
.venv/bin/python run_dashboard.py
```

This starts the local server and opens the browser at <http://127.0.0.1:8000>.
It reads the existing database and does not collect, reload or update prices.
Keep the terminal open; press Ctrl+C to stop the server. If a browser does not
open automatically, open the local address above manually.

If dashboard packages are missing, the launcher installs the root requirements
into the project virtual environment on the first run; this requires internet
access. The PostgreSQL server, database account and `.env` must already be set up
as described above.

For a first full collection followed by the dashboard, use this explicit option:

```bash
.venv/bin/python run_dashboard.py --prepare-data
```

It runs the existing `reproduce.py` workflow before starting the server. Initial
downloads can take time and require the API keys and internet access described
above. A failed collection stops the launch rather than reporting success.
Do not use this option for routine viewing of an already loaded database.

Use `--no-browser` to keep the browser closed or `--port 8001` to select another
local port. After changing `.env`, restart the server so it reads the new settings.
