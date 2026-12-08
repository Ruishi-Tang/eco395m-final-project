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

### 4.4 Dashboard Access

The `energy.v_monthly_prices` view combines the tables and provides original prices alongside standardized USD prices. `query_prices()` returns prices for selected series and months, while `list_series()` returns the available series and their descriptions.

**Dashboard features:** To be completed by the dashboard team.

## 5. Results and Validation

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

This delivery contains the collection, processing, database and update code.
The previous `tests/`, legacy `analysis/`, and archived `data/` directories have
been removed. Running the pipeline recreates `data/` locally; that generated
directory is ignored by Git. No existing snapshots are required for a fresh
online run. The old analysis scripts and their plots are not regenerated.

Historical counts and run IDs in the country READMEs describe earlier runs.
They are not guaranteed outputs of a new download: sources may revise their
history, add months, or temporarily restrict access. Country notes beginning
with `*已删除` identify removed files and commands that need fresh local data.

### 7.2 Prepare the environment

Use Python 3.10 or later, an accessible PostgreSQL server, and internet access.
Run all commands from the repository root. In Ubuntu/WSL, create and activate
an environment if you do not already have one:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Create a PostgreSQL login and an empty database owned by that login, or use an
existing database where your login can create the `energy` schema and tables.
For example, on Ubuntu with PostgreSQL already installed and running, use new
names that do not already exist:

```bash
sudo -u postgres createuser --pwprompt energy_user
sudo -u postgres createdb --owner=energy_user energy_prices
```

Create `.env` from `.env.example` if `.env` does not already exist, and edit it
with your connection details. Keep an existing `.env` rather than replacing it.
For the local database example, the entries are:

```dotenv
DB_HOST=localhost
DB_PORT=5432
DB_NAME=energy_prices
DB_USER=energy_user
DB_PASSWORD=the_password_you_set
EIA_API_KEY=
COMTRADE_API_KEY=
```

An EIA key is optional while the public demo key has quota. For the US, Chile,
Japan and New Zealand gas-import downloads, register for a free UN Comtrade
account and generate a key in [My API Portal](https://comtrade.un.org/en/api-portal).
Set `COMTRADE_API_KEY` in your local `.env` or environment. All four collectors
load the root `.env`, including when run separately; existing environment
variables take precedence. A nonblank key is required for Comtrade downloads;
missing keys stop collection with a configuration message before any Comtrade
request. Only authenticated endpoints are used; there is no anonymous fallback.
Keys are sent in request headers, not saved in snapshot URLs.
Keep real credentials in the Git-ignored `.env`; commit only the blank template.
The program creates tables and views, but does not
install PostgreSQL or create the database and login for you.

### 7.3 Run collection, processing and loading with one command

After the environment and database are configured, run:

```bash
python reproduce.py
```

Run this entry point without command-line arguments. It:

1. Checks the configured PostgreSQL connection.
2. Discovers and runs all 17 collection/processing pairs across US, FR, CL, JP
   and NZ, requesting January 2021 through the previous completed month.
3. Saves raw downloads and manifests under `data/raw/` and processes the new
   run IDs into source, series and monthly-price records.
4. Retrieves the monthly exchange rates needed by those records.
5. Writes `data/processed/prepared_data.json`, loads the records into PostgreSQL,
   and creates `energy.v_monthly_prices`. The handoff JSON is removed only after
   successful loading; raw snapshots remain available locally.

You do not need to create `data/` manually, export CSVs, or run each processor
before this command. Initial historical collection can take substantial time
because requests are paced. If a source is unavailable or quota is exhausted,
resolve the reported failure before rerunning; a failed run is not a completed
reproduction. A new full run downloads sources again.

For France only, the equivalent Python entry point is:

```bash
python -c "from reproduce import run_project; run_project(countries=('FR',))"
```

This includes France's crude oil/natural gas, gasoline and C3/C4 pipelines.

### 7.4 Optional separate preparation and loading

Use these two commands as an alternative to the one-command run above:

```bash
python -c "from reproduce import prepare_data; prepare_data()"
python -c "from reproduce import load_prepared; load_prepared()"
```

Preparation collects, processes and retrieves FX without loading PostgreSQL.
Loading reads the generated handoff file. If loading fails, the handoff is
retained, so the loading command can be retried after fixing the database
connection. Keep it until loading succeeds. Do not use the obsolete command
`python -m database.setup_database --countries FR`; that module no longer has
this command-line interface.

### 7.5 Check the result and update later

The successful run prints the loaded countries and counts of series, prices
and exchange rates. With the same environment active, inspect available series:

```bash
python -c "from database.query_data import list_series; print(list_series())"
```

Once all five countries have been initialized, run the incremental updater:

```bash
python update_project.py
```

This runs once; it does not install a scheduler. It requires initialized database
series, appends newly available monthly observations, and updates FX. It is not
a replacement for the initial `reproduce.py` run. The reproduction entry point
currently covers collection, processing and database loading, not a dashboard
launch or regeneration of the removed legacy analysis.
