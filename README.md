# CPI surprises, policy repricing, and duration-sensitive assets

Start with `data/event_panel.csv`. Each row is one U.S. CPI release. The sample runs from January 16, 2014 through November 10, 2026, the last release before the December 4 cutoff. The primary surprise is first-reported headline CPI month-over-month minus the Cleveland Fed’s final forecast dated before release. Core CPI is available for the robustness check.

To rebuild the panel from the included data, run this from the repo root with Python 3.10 or later. It uses the standard library and works offline.

```sh
python3 import_data.py
```

| File in `data/` | Contents |
| --- | --- |
| `cpi_releases.csv` | Reference month, 8:30 a.m. New York release timestamp, first headline and core prints in percent, Cleveland Fed forecasts and their dates. Actuals use the BLS headline table’s one-decimal precision. |
| `etf_prices.csv` | Daily QQQ, TLT, and SPY regular-session opens, closes, and cash distributions per share. Prices are split-adjusted and exclude dividends. December 2013 provides the initial prior close. |
| `treasury_2y.csv` | FRED DGS2, the daily 2-year Treasury yield in percent, on observation dates. |
| `event_panel.csv` | CPI surprises in percentage points, the 2-year yield change in basis points, each ETF’s prior close/open/close and returns, and QQQ minus SPY for each return window. |

Returns are decimal price returns. Overnight is prior close to release-day open. Open-to-close begins at that open. The spread is the QQQ return minus the SPY return. For an ex-dividend adjustment to the overnight return, add the cash distribution to the opening price before dividing by the prior close. A strategy using the observed opening gap needs an executable price after that observation.

There are 153 CPI releases and 151 same-day market observations. The April 14, 2017 and April 10, 2020 releases fell on Good Friday and retain blank market outcomes. October and November **2025 reference months** are excluded because an official one-month change was unavailable following the funding lapse. All timestamps and forecast dates refer to New York time.

**Data sources.** The Cleveland Fed’s monthly chart archive contains the historical forecasts and first-release BLS observations. The bundled snapshot uses versioned extracts of that archive, Yahoo Finance prices and FRED yields. `python3 import_data.py --archive` redownloads those fixed extracts. `python3 import_data.py --refresh` requests the same study period from the original providers. Both download commands require internet access. [BLS releases](https://www.bls.gov/bls/news-release/cpi.htm) · [Cleveland Fed](https://www.clevelandfed.org/indicators-and-data/inflation-nowcasting) · [FRED DGS2](https://fred.stlouisfed.org/series/DGS2) · [CPI extract](https://github.com/HunterParass/memecoin-bot-postmortem/blob/3d3b615e6b141debf146652758ed2061b92f2631/research/quant/round8/cpinow/releases.csv) · [Price and yield extracts](https://github.com/alm0421/alm0421/tree/0f32630a6ccea649a57ee7f9966209df673b65d4/data)
