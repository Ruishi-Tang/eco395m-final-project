# Multi-Country Energy Price Dashboard

## Contents

- [1. Introduction](#1-introduction)
- [2. Data Sources and Coverage](#2-data-sources-and-coverage)
- [3. Data Processing and Standardization](#3-data-processing-and-standardization)
- [4. Database Architecture](#4-database-architecture)
- [5. Dashboard](#5-dashboard)
- [6. Online Deployment and Scheduled Updates](#6-online-deployment-and-scheduled-updates)
- [7. Results and Validation](#7-results-and-validation)
- [8. Limitations and Future Extensions](#8-limitations-and-future-extensions)
- [9. Reproducing the Project](#9-reproducing-the-project)
- [10. Team Members](#10-team-members)

## 1. Introduction

This project aims to build an automatically updated energy price dashboard. It currently covers the United States, France, Japan, Chile and New Zealand, with data from 2021 onward where available. We collect data through APIs and automated downloads, store it in PostgreSQL, and display it through the dashboard.

The data have two levels: primary energy prices, including crude oil and natural gas, followed by prices of derived products, including gasoline, propane and butanes.

## 2. Data Sources and Coverage

### 2.1 Crude Oil and Natural Gas

| Country | Data | Source |
|---|---|---|
| United States | WTI and Henry Hub spot prices; supplementary Brent benchmark | [EIA](https://www.eia.gov/opendata/) |
| France | Crude import prices and PEG gas spot prices | [SDES](https://www.statistiques.developpement-durable.gouv.fr/) |
| Japan | Crude oil and LNG import prices | [Japan Customs](https://www.customs.go.jp/toukei/info/index_e.htm), [World Bank](https://www.worldbank.org/en/research/commodity-markets) |
| Chile | Crude oil and LNG import prices | [CNE](https://www.cne.cl/estadisticas/hidrocarburo/) |
| New Zealand | Dubai crude reference | [World Bank](https://www.worldbank.org/en/research/commodity-markets) |

Dubai is an international reference relevant to New Zealand, not a domestic
price. No New Zealand-specific natural gas price is included.
[RBNZ reference](https://www.rbnz.govt.nz/monetary-policy/monetary-policy-statement/monetary-policy-statements/2026/may-270/monetary-policy-statement-may-2026/web-version)

### 2.2 Gasoline Grades and Natural Gas Derivatives

| Country | Gasoline source and grades | Derivatives source |
|---|---|---|
| United States | [EIA](https://www.eia.gov/dnav/pet/pet_pri_gnd_dcus_nus_m.htm): Regular, Midgrade, Premium | [UN Comtrade](https://comtrade.un.org/en/api-docs): C1–C4 imports |
| France | [DGEC](https://www.ecologie.gouv.fr/politiques-publiques/prix-produits-petroliers): SP95-E5, SP95-E10, SP98 | [Eurostat Comext](https://ec.europa.eu/eurostat/databrowser/view/DS-045409/default/table): C3/C4 imports |
| Japan | [Gasoline-kakaku weekly CSV](https://raw.githubusercontent.com/velonica999/japan-gasoline-prices/main/data/national_weekly.csv): Regular, Premium | [UN Comtrade](https://comtrade.un.org/en/api-docs): C3/C4 imports |
| Chile | [CNE](https://www.cne.cl/estadisticas/hidrocarburo/): 93, 95, 97 RON | [UN Comtrade](https://comtrade.un.org/en/api-docs): C3/C4 imports |
| New Zealand | MBIE via [Figure.NZ](https://figure.nz/table/iojOhrNyYOwt9Syp): Regular, Premium 95R | [UN Comtrade](https://comtrade.un.org/en/api-docs): C3/C4 imports |

### 2.3 Collection 

We primarily collect data from official sources through APIs and automated downloads. For gasoline in Japan and New Zealand, we use third-party platforms because frequent automated requests to the official websites were blocked during testing, although the data were available.

We manually downloaded the official data and compared them with the third-party versions. The differences in the checked observations were below 1%. 

For Japanese crude oil and LNG, the collectors automatically switch to verified backup sources if access to the official source fails.

### 2.4 Variables and Missing Data

Each record includes the country or market, product, grade, month, price, currency, unit, price type and source. We collect data from January 2021 onward, leaving gaps where source data are missing. Some official sources publish with a delay; our automated update program retrieves newly available data as they are released.

## 3. Data Processing and Standardization

### 3.1 Monthly Data Preparation

All price series use a monthly frequency. Data already published monthly are kept at that frequency.

| Country | Data | Processing notes |
|---|---|---|
| United States | Gasoline | Retain tax-inclusive prices; estimate tax from Regular's price and [EIA tax share](https://www.eia.gov/petroleum/gasdiesel/gaspump_hist.php), then deduct the same amount from each grade. Missing tax inputs leave gaps |
| United States | C1–C4 | CIF value / net weight; ethane uses summed values and weights across applicable partner records |
| France | Gasoline | Tax-exclusive SP95 averages E5/E10 equally, using one if the other is missing; SP98 stays separate |
| France | C3/C4 | Import value / net mass, converting source mass from 100-kg units to kg |
| Japan | Crude oil | Import value / volume |
| Japan | Gasoline | Divide weekly prices by 1.10, deduct the configured per-litre tax, then average monthly |
| Chile | Gasoline | Average 16 monitored locations equally, without tax adjustment; any missing or invalid location leaves that grade-month missing |
| New Zealand | Gasoline | Convert cents to NZD/litre and average available weekly tax-exclusive prices monthly |
| Japan, Chile, New Zealand | C3/C4 | Monthly CIF import value / net weight |

### 3.2 Currency and Units

[Frankfurter](https://frankfurter.dev/) supplies official central-bank daily rates;
their monthly averages convert prices to USD. Original prices remain available.

| Product | Standard unit |
|---|---|
| Gasoline | USD/litre |
| Crude oil | USD/barrel |
| Natural gas benchmarks and Japan/Chile LNG prices | USD/MMBtu |
| C1 import unit values and C2–C4 | USD/kg |

Chile LNG uses **52.54 MMBtu/tonne**, a reference conversion rather than measured
shipment heat content. [Santos conversion table, p. 19](https://announcements.asx.com.au/asxpdf/20261022/pdf/075mplb7bxbhld.pdf#page=19)

## 4. Database Architecture

PostgreSQL uses four tables in the `energy` schema:

| Table | Purpose | Primary key |
|---|---|---|
| `data_sources` | Source names, links and access methods | `source_id` |
| `price_series` | Product, grade, country, currency and unit definitions | `series_id` |
| `price_observations` | Original monthly prices | `series_id`, `month` |
| `exchange_rates` | Monthly mean rates to USD | `currency`, `rate_date` |

We connect Python to PostgreSQL using SQLAlchemy and psycopg2. `reproduce.py` collects and processes the data, then `setup_database.py` and `load_data.py` write the price records, source information and exchange rates into the four tables above.

`create_views.py` creates `energy.v_monthly_prices`, which combines these tables and converts prices into USD and standard units while retaining the original values.

The dashboard reads the stored data through query_data.py; its architecture and display features are described in Section 5.

## 5. Dashboard

[Open the online dashboard](https://eco395m-final-project.onrender.com/)

### 5.1 Architecture and Workflow

Energy Atlas uses an HTML/CSS/JavaScript frontend and a read-only FastAPI backend:

```text
Sources → Collection → Monthly processing → PostgreSQL → FastAPI → Dashboard
```

The backend calls `list_series()` and `query_prices()` in
`database/query_data.py`. It serves the webpage and API endpoints for the catalog,
countries, price histories and database status. Prices come from the database;
opening or refreshing a page does not run collection.

### 5.2 Price Exploration and Comparison

Select a country on the map to explore products, grades, sources and coverage.
The comparison view supports multiple series, date ranges, historical trends and
same-month comparisons.

| Mode | Display |
|---|---|
| Original | Original currency and unit |
| USD | USD and the product's standard unit |
| Index | Original price / price in the selected base month × 100 |

Charts separate incompatible currencies and units where needed. Index mode
compares relative movements from a fixed base month, including when that month
is outside the displayed range. Missing observations and missing base prices
remain gaps. The index uses a **base month**, not a full-year average.

### 5.3 Geographic Context

The map adds Global Energy Monitor oil and gas fields and natural gas pipelines.
Prepared GeoJSON files are included in
`dashboard/frontend/assets/infrastructure/`, with source versions, attribution
and processing notes in `sources.json`. These layers are fixed snapshots,
independent of the selected price month; only price data use the update workflow.

## 6. Online Deployment and Scheduled Updates

The online platform uses three components:

| Component | Role |
|---|---|
| Render | Hosts the FastAPI backend and webpage at a shareable URL |
| PostgreSQL | Stores the prices, source metadata and exchange rates |
| GitHub Actions | 	Automatically updates prices and exchange rates through the configured daily workflow |

Render and the updater connect to the **same database**. After an update,
refreshing the dashboard displays new data without redeploying the website.
The updater adds months after each series' latest stored observation and refreshes
required monthly exchange rates; earlier gaps and revisions are not revisited.


## 7. Results and Validation

### 7.1 Dashboard Validation

Documented local validation on **8 December 2026** used **38 series, 2,570 monthly
prices and 287 exchange-rate records**, covering all five countries and the Dubai
reference used for New Zealand.

Across Original, USD and Index modes, **7,707 numeric outputs** matched database
values and expected index calculations within the validation tolerance.
**387 positions** correctly remained missing. Checks included base months outside
the displayed range and missing base prices.

These checks verify database-to-chart calculations, not uniform product definitions
or complete source coverage. The limitations below still apply.

## 8. Limitations and Future Extensions

<a id="61-limitations"></a>

### 8.1 Limitations

- **Comparability:** Octane information cannot reliably align every country's grades. Retail prices, CIF import unit values and spot benchmarks describe different markets; import mix, freight and insurance affect unit values. C1 mass-based imports differ from Henry Hub energy prices.
- **Tax assumptions:** U.S. pre-tax estimates apply Regular-derived taxes to all grades. Japan's configured tax amounts and change date need official verification and create a series break. France's SP95 composite changes composition if a component is missing.
- **Weighting:** Chile's 16-location average is not sales-weighted nationally. Japanese and New Zealand weekly means are not sales-weighted and may cover incomplete months.
- **Precision:** USD prices reflect exchange-rate movements; monthly mean rates can differ from transaction rates. Some trade weights are estimates, and U.S. ethane is too sparse for a continuous series.
- **Availability:** Missing inputs, publication lags and third-party schedules affect coverage. API limits slow historical downloads and can interrupt updates.
- **Revisions:** Daily updates append later months; historical revisions and earlier gaps are not automatically revisited.

### 8.2 Future Extensions

Priorities include verifying Japan's tax parameters, obtaining grade-specific U.S.
taxes and sales weights, and using verified heating values for C1 energy-unit
comparisons. Further work could expand product/country coverage, revisit historical
revisions, and flag stale sources or incomplete periods more clearly.

<a id="7-reproducing-the-project"></a>

## 9. Reproducing the Project

### 9.1 Prerequisites

Before reproducing this project, you need:

1. **A running PostgreSQL database**

   We recommend using **a remote database** for online deployment and scheduled updates, with Render and GitHub Actions connected to the same database. Create the database before running the project. The database account must have permission to create tables and write data.

2. **A free [UN Comtrade account](https://comtrade.un.org/)** and an API key from [My API Portal](https://comtrade.un.org/en/api-portal). Follow the [official instructions](https://uncomtrade.org/docs/api-subscription-keys/) to obtain both. In our tests, the free daily quota covered approximately one full historical collection, excluding retries and other usage.

3. **A [Render account](https://dashboard.render.com/register)** for online deployment.

4. **A [GitHub account](https://github.com/signup)** to fork the repository and enable daily updates.

5. **Python 3.10 or later.** Use macOS, Linux or Windows through WSL.

**Optional — EIA API key:** If you need to reproduce the project multiple times in one day, we recommend obtaining a personal [EIA API key](https://www.eia.gov/opendata/register.php). Follow the official registration instructions. Otherwise, the program uses the shared public demonstration key, subject to its quota.

### 9.2 Prepare the Environment
Fork this repository, clone it to your computer, and open a terminal in the project root.

Run these commands from the repository root.

**Install dependencies:**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```


Copy `.env.example` to `.env` (or edit your existing file) and configure:

```dotenv
DB_HOST=your_database_host
DB_PORT=5432
DB_NAME=your_database_name
DB_USER=your_database_user
DB_PASSWORD=your_database_password
EIA_API_KEY=
COMTRADE_API_KEY=your_comtrade_key
```
Replace the example values with your own database settings. For online deployment, use a database address accessible from Render and GitHub Actions.

### 9.3 Run the Full Pipeline

```bash
python reproduce.py
```

This command collects data from January 2021 through the last completed month, processes the prices, gets monthly exchange rates, and saves the results to PostgreSQL. It also creates the price view used by the dashboard. Downloaded source files are saved in data/raw/. The first run may take some time because APIs limit how often data can be requested.


### 9.4 Run the Dashboard

With the database loaded and `.env` configured:

```bash
.venv/bin/python run_dashboard.py
```

If the browser does not open automatically, open http://127.0.0.1:8000. Keep the terminal open while using the dashboard; press Ctrl+C to stop it.

### 9.5 Deploy the Online Dashboard

Create a **Web Service** on [Render](https://render.com/) connected to your fork:

| Setting | Value |
|---|---|
| Branch | `main` |
| Runtime | Python 3 |
| Root Directory | (Leave blank) |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `python -m uvicorn dashboard.backend.app:app --host 0.0.0.0 --port $PORT` |

Enter the database settings from your .env file under **Environment Variables**,
using the loaded database accessible from Render. Click **Deploy web service**
and open the generated URL.

### 9.6 Enable Daily Updates
Complete the initial data load in Section 9.3 before enabling automatic updates. The updater uses the existing data to determine where to continue.

The workflow is included; no code generation is needed.

1. In your fork, open **Settings → Secrets and variables → Actions** and add the database and API settings from your .env file as repository secrets.
2. Enable **Actions** if prompted.
3. Select **Daily energy update → Run workflow** to run it once.

GitHub then updates the dashboard's database daily according to the included schedule.


## 10. Team Members

| Name | GitHub username | Notes |
|---|---|---|
|Ruishi Tang | [Ruishi-Tang](https://github.com/Ruishi-Tang) | |
|Xiaochun Yu | [yxcnina](https://github.com/yxcnina) | |
|Yuantao Wu | [Victor5W](https://github.com/Victor5W) | |
|Xiaoran Shen | [Xiaoran-4587](https://github.com/Xiaoran-4587) | |
|Kunjie Chen | [gaiajay](https://github.com/gaiajay) | Commits under Kunjie Chen<br>belong to this contributor;<br>see [Issue #57](https://github.com/Ruishi-Tang/eco395m-final-project/issues/57). |
