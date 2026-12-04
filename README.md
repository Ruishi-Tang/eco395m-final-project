# Multi-Country Energy Price Dashboard

## Project Goal

Build an updateable energy price dashboard using Python, PostgreSQL, and
Streamlit. Collect prices from multiple sources, standardize their metadata,
and make source coverage and update dates visible to users.

Current integration includes US, France, Japan, Chile and New Zealand price
pipelines, plus a separately labeled Dubai crude benchmark. Product coverage
and source-specific limitations are documented below; not every country has
every planned product.

## Table of Contents

1. [Project Scope and Platform Modules](#1-project-scope-and-platform-modules)
2. [Data Sources](#2-data-sources)
3. [Methodology](#3-methodology)
4. [Platform Results and Dashboard](#4-platform-results-and-dashboard)
5. [Limitations](#5-limitations)
6. [Extensions](#6-extensions)
7. [Reproducing the Project](#7-reproducing-the-project)

## 1. Project Scope and Platform Modules

- Countries and products: final coverage table to be added.
- Modules: collection, processing, database loading, querying, and dashboard.
- Scope: a data platform; no causal or regression analysis is currently included.

## 2. Data Sources

### 2.1 Crude Oil

To add: providers, benchmark definitions, coverage, units, and access methods.

### 2.2 Gasoline

- New Zealand: [MBIE weekly fuel monitoring](https://www.mbie.govt.nz/building-and-energy/energy-and-natural-resources/energy-statistics-and-modelling/energy-statistics/weekly-fuel-price-monitoring), obtained through [Figure.NZ](https://figure.nz/table/iojOhrNyYOwt9Syp).
- To add: other countries, original grades, classification references, and coverage.

### 2.3 Gas Products

- New Zealand: [UN Comtrade](https://comtrade.un.org/en/api-docs), propane and butanes CIF import unit values.
- To add: other countries, product definitions, missing months, and estimation flags.

### 2.4 Exchange Rates

- [Frankfurter](https://frankfurter.dev/): NZD, EUR and JPY use ECB rates; CLP
  support uses Banco Central de Chile rates when required by price data.
- Monthly means use unique published daily USD-per-currency rates. Missing
  history is fetched once; the current month refreshes at most once per UTC day.

For each dataset, document the original collection method, relevant fields,
price basis, licence, latest observation, and what the data do not cover.

## 3. Methodology

### 3.1 Data Collection and Updates

Document API/file access, request intervals, raw snapshots, and source delays.

### 3.2 Processing and Standardization

Document monthly aggregation, preservation of source-native gasoline grades,
missing-value handling, CIF value/net-weight calculations, units, and monthly
mean exchange rates. Do not map gasoline grades into common cross-country
Regular/Premium categories.

### 3.3 PostgreSQL Structure

Tables in the `energy` schema:

- `data_sources`
- `price_series`
- `price_observations`
- `exchange_rates`

Integrated query view: `energy.v_monthly_prices`.

To add: relationship diagram, keys, update logic, and conversion formulas.

### 3.4 Python Query Interface

To add: examples using `query_prices()` and `list_series()` for Streamlit.

## 4. Platform Results and Dashboard

### 4.1 Implemented Pipeline

To add: verified coverage, record counts, missing data, and update results.

### 4.2 Streamlit Interface

Planned: country/product/grade/date filters, original and USD price displays,
price history, source information, latest observation dates, and data downloads.

To add: screenshots, launch command, and deployment link when available.

## 5. Limitations

- Figure.NZ may lag behind MBIE publication.
- Gas import unit values differ from gasoline retail prices.
- **L01 — Gasoline grade comparability:** Preserve each country's original
  gasoline grades rather than assigning common Regular/Premium or RON groups.
  Octane rating systems (AKI/RON), octane specifications, and ethanol content
  differ across countries. Prices can be displayed together, but cross-country
  differences must not be interpreted as prices for identical fuel specifications.
  Currency and unit conversion do not remove these specification differences.
- Missing observations, estimated weights, and source revisions affect coverage.
- Automated downloads depend on source availability and access restrictions.

## 6. Extensions

To add: additional countries/currencies, improved source freshness, scheduled
updates, failure reporting, and a unified reproduction entry point.

## 7. Reproducing the Project

### 7.1 Environment and Database Configuration

To add: tested Python version, dependency installation, an existing local/cloud
PostgreSQL database, and `.env.example` instructions. Never commit `.env`.

### 7.2 Required Online Reproduction

The required reproduction path is fresh online collection, processing and loading
into the reviewer's own PostgreSQL database. It must not depend on the author's
Cloud SQL instance. A unified online runner remains to be implemented. Saved raw
runs support provenance and optional replay, but do not replace online reproduction.

### 7.3 Refreshing from Online Sources

Document collector commands, then run from the repository root:

```bash
python -m database.setup_database
```

Setup processes saved price snapshots; it does not run the price collectors.
Document FX snapshot reuse with `--fx-run-id` and source-dependent update delays.

### 7.4 Verification and Dashboard Launch

To add: standalone verification instructions, expected outputs, and the Streamlit
launch command. Verify reproduction on a fresh PostgreSQL database before submission.


### Japan crude oil and natural gas: source fallback

Japan crude oil uses [Japan Customs monthly imports](https://www.customs.go.jp/toukei/suii/html/data/d61ma.csv)
(quantity in kL, value in thousand JPY, processed to JPY/kL). Japan LNG uses the
[World Bank Pink Sheet](https://www.worldbank.org/en/research/commodity-markets)
in USD/MMBtu; the collector discovers the current monthly workbook link.
These are automatic HTTP file downloads, rather than JSON APIs.

If an official download fails, the collector waits 10 seconds and tries one
verified third-party source: [Sankyo Chemical](https://www.sankyo-chem.com/news/post-9275/)
for crude oil, or [Eco3min CSV](https://eco3min.fr/dataset/lng-japan-price.csv) for LNG.
On December 3, 2026, all 71 overlapping LNG months matched exactly; the maximum
relative crude-oil difference across 70 months was 0.1105%. The crude backup
uses a more detailed commodity code and is an approximation, not the identical
Customs series. Historical comparison limits are 0.2% for crude and 0.01% for LNG.
A backup must also overlap at least 12 reference months, reach the latest
verified official month, and lag the requested ending month by no more than
one month. These checks do not independently verify future observations.

Source switches issue a warning and are recorded in raw-run manifests and
returned source metadata. Failed runs do not replace the last successful
pointer, and no old snapshot is silently presented as a successful new download.
If both sources fail or the backup fails validation, collection raises an error.
Reproduction therefore still depends on source availability. The latest two
LNG months may be World Bank estimates and can subsequently be revised.
`collect/JP/fallback_reference.json` contains official values for comparison only;
it is never used to produce price observations. CSV export remains optional.

The shared setup discovers `collect/XX/process_XX_product.py` modules automatically;
each must expose `process_xx_product(export_csv=False)` returning the three record
lists. All five country codes now have processed observations. Run
`python -m database.setup_database` to process saved raw data, obtain the required
monthly FX means, and load it. To select a subset explicitly, use
`python -m database.setup_database --countries US FR JP NZ`.

Setup obtains monthly USD exchange-rate means for NZD, EUR and JPY from ECB rates
and CLP from Banco Central de Chile rates, through Frankfurter. Currency caches
are isolated; daily/current-month refresh behavior is retained. USD needs no FX
request. The view supports crude kL to barrel and natural-gas MMBtu, GJ and MWh
energy-unit conversion; volume-to-energy conversion is not inferred. Current
code and available sources have been tested. Five-country processing has passed;
this does not mean every planned product module is present or that a fresh
PostgreSQL database has been rebuilt and verified.


### France crude oil and natural gas

The [SDES DiDo API](https://data.statistiques.developpement-durable.gouv.fr/dido/api/v1/datafiles/8d77c639-f1a7-4a72-b8fc-49d0a834c77e)
provides both monthly series. `collect_FR_crude_oil_and_gas.py` discovers the latest
release metadata, waits 10 seconds, and downloads a JSON export pinned to that
release. No API key is required. Processing returns the agreed three lists;
CSV export is optional, and source timestamps refer to datafile updates.

As checked on December 3, 2026, `PMI_BRUT_DB` covers January 2021–August 2026
(68 observations, USD/barrel); `PRIXG_GAZ_PEG` covers January 2021–September 2026
(69 observations, EUR/MWh). These are French crude import averages and a French
wholesale gas hub benchmark, respectively. They are not Brent or UK NBP, and
are not the same market basis as Japan's LNG import price. Different publication
lags and missing months remain visible; no values are filled or extrapolated.
The API's latest release is discovered on each collection, with no hardcoded
release month. Download failures raise an error and preserve the successful
run pointer; no unverified third-party replacement is configured for France.


### Chile crude oil and LNG imports

The [CNE hydrocarbons statistics page](https://www.cne.cl/estadisticas/hidrocarburo/)
links to the current national import workbook. The collector discovers this link
on every online run instead of fixing the upload year/month. It saves the page,
original XLSX and a manifest, with a 10-second interval between requests. This is
an automatic official file download, not a JSON API. A failed download raises
an error and leaves the last successful raw-run pointer unchanged.

As checked on December 3, 2026, both the `CRUDO` and `GAS NATURAL LICUADO` sheets
provide 68 valid monthly prices from January 2021 through August 2026. Crude oil
is USD/barrel; LNG is USD/tonne. National totals are used, not a simple average
of regional prices. Annual totals and zero-volume placeholder months are
excluded. LNG refers to liquefied imports and excludes pipeline gas. File-level
HTTP update timestamps, when available, do not identify each price's revision date.

Processing returns the three agreed record lists, with no CSV export by default.
Original mass-based LNG prices are retained. The project adopts a fixed heating
value of **52.54 MMBtu/tonne** for `CL_natural_gas_LNG_import_CIF` only. The database
view calculates the estimated energy-based price as:

```text
USD/MMBtu = USD/tonne / 52.54
```

`value` and `value_usd` retain USD/tonne; `unit` remains `tonne`.
`standard_unit` is `MMBtu`, `unit_conversion_factor` is `52.54`, and
`value_usd_standard_unit` contains the estimated USD/MMBtu price. For example,
525.40 USD/tonne corresponds to 10.00 USD/MMBtu under this assumption.

This is a documented project assumption, not a measured monthly heating value
provided by CNE. Actual LNG composition can differ, so these converted prices
must be identified as estimates in the dashboard and cross-country comparisons.
The factor is not applied to pipeline gas, other countries' LNG, propane or
butanes. No price observations are overwritten or added by this view conversion.
Data collection does not guarantee the latest calendar month's price is published.


### Dubai crude benchmark in the NZ workflow

Per the project decision, the NZ workflow collects the World Bank Pink Sheet's
`Crude oil, Dubai` monthly series in USD/barrel. It does not collect the proposed
US/Europe/Japan natural-gas average. Existing NZ propane/butanes data are unchanged.

Dubai is an international crude benchmark, not a New Zealand import or production
price. Its series ID is `BENCHMARK_crude_oil_Dubai_spot`; `market_scope` is
`benchmark` and `country_code` is NULL. The `collect/NZ/` directory denotes the
workflow assignment, not source geography. Dashboards must identify this as a
reference series rather than label it a New Zealand national price.
The collector discovers the current official workbook link, waits 10 seconds
between requests, and raises an error if a download fails. No unverified backup
is substituted. CSV export is optional, and processing does not call a check file.


### US EIA API key

The US collector uses `EIA_API_KEY` from the local `.env` when configured;
otherwise it uses EIA's public `DEMO_KEY`. A personal key is optional, and there
is no separate `--demo` option. The shared public key can be rate-limited;
a reviewer may supply a personal key when needed. Never commit `.env` or a real key.
