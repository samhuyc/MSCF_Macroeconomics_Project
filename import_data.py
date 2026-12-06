"""Build the CPI release-day panel from the three CSVs in data/. Python 3.10+."""

import argparse
import bisect
import csv
import json
import math
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

DATA = Path(__file__).resolve().parent / "data"
START = date(2014, 1, 1)
END = date(2026, 12, 4)
LAST_REFERENCE = date(2026, 10, 1)  # Last BLS release available at the cutoff.
PRICE_START = date(2013, 12, 20)     # Provides the prior close for January 2014.
EASTERN = ZoneInfo("America/New_York")
TICKERS = ("QQQ", "TLT", "SPY")
EXCLUDED_MONTHS = {"2025-10", "2025-11"}  # No official one-month changes after the funding lapse.
CLOSED_EQ_DATES = {"2017-04-14", "2020-04-10"}  # Good Friday CPI releases.
CLEVELAND = "https://www.clevelandfed.org/-/media/files/webcharts/inflationnowcasting/nowcast_month.json"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv"
INPUT_FILES = ("cpi_releases.csv", "etf_prices.csv", "treasury_2y.csv")


def get_bytes(url):
    request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"})
    with urlopen(request, timeout=60) as response:
        return response.read()


def utc_start(day):
    return int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp())


def source_urls():
    dates = {"cosd": PRICE_START.isoformat(), "coed": END.isoformat()}
    params = {"period1": utc_start(PRICE_START), "period2": utc_start(END + timedelta(days=1)),
              "interval": "1d", "events": "div,splits"}
    urls = {"nowcast_month.json": CLEVELAND, "DGS2.csv": FRED + "?" + urlencode({"id": "DGS2", **dates})}
    for ticker in TICKERS:
        urls[ticker + ".json"] = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?{urlencode(params)}"
    return urls


def expected_months():
    month = date(2013, 12, 1)
    expected = set()
    while month <= LAST_REFERENCE:
        expected.add(month.strftime("%Y-%m"))
        month = (month + timedelta(days=32)).replace(day=1)
    return expected - EXCLUDED_MONTHS


EXPECTED_MONTHS = expected_months()


def rounded_print(value):
    # The first BLS release reports the seasonally adjusted monthly change to one decimal.
    x = Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return str(abs(x) if x == 0 else x)


def cpi_rows(panels):
    rows = []
    for panel in panels:
        year, month = map(int, panel["chart"]["subcaption"].split("-"))
        reference = f"{year:04d}-{month:02d}"
        if reference not in EXPECTED_MONTHS:
            continue
        labels = [item["label"] for item in panel["categories"][0]["category"]
                  if item.get("vline") != "true"]
        days = []
        for label in labels:
            mm, dd = map(int, label.split("/"))
            days.append(date(year + (mm < month), mm, dd))
        values = {}
        for s in panel["dataset"]:
            if s["seriesname"] in ("CPI Inflation", "Core CPI Inflation", "Actual CPI Inflation", "Actual Core CPI Inflation"):
                values[s["seriesname"]] = {day: float(p["value"]) for day, p in zip(days, s["data"], strict=True)
                                           if p.get("value") not in ("", None)}
        actual = values["Actual CPI Inflation"]
        if len(actual) != 1 or set(actual) != set(values["Actual Core CPI Inflation"]):
            raise ValueError(f"Incomplete first-release CPI for {reference}")
        release = next(iter(actual))
        available = sorted(d for d in values["CPI Inflation"] if d < release)
        available_core = sorted(d for d in values["Core CPI Inflation"] if d < release)
        if not available or not available_core:
            raise ValueError(f"No pre-release Cleveland Fed forecast for {reference}")
        release_time = datetime(release.year, release.month, release.day, 8, 30, tzinfo=EASTERN)
        rows.append({
            "reference_month": reference, "release_time_et": release_time.isoformat(timespec="minutes"),
            "headline_forecast_date": available[-1].isoformat(), "core_forecast_date": available_core[-1].isoformat(),
            "headline_actual_pct": rounded_print(actual[release]), "headline_nowcast_pct": values["CPI Inflation"][available[-1]],
            "core_actual_pct": rounded_print(values["Actual Core CPI Inflation"][release]),
            "core_nowcast_pct": values["Core CPI Inflation"][available_core[-1]],
        })
    return sorted(rows, key=lambda row: row["release_time_et"])


def price_rows(ticker, payload):
    chart = payload["chart"]
    if chart["error"] or not chart["result"]:
        raise ValueError(f"Invalid Yahoo response for {ticker}: {chart['error']}")
    record = chart["result"][0]
    if record["meta"]["symbol"] != ticker:
        raise ValueError(f"Wrong instrument in {ticker} response")
    bars = record["indicators"]["quote"][0]
    dividends = {}
    for dividend in record.get("events", {}).get("dividends", {}).values():
        ex_date = datetime.fromtimestamp(dividend["date"], EASTERN).date().isoformat()
        dividends[ex_date] = dividends.get(ex_date, 0) + dividend["amount"]
    rows = []
    for stamp, op, cl in zip(record["timestamp"], bars["open"], bars["close"], strict=True):
        day = datetime.fromtimestamp(stamp, EASTERN).date()
        if PRICE_START <= day <= END:
            if op is None or cl is None:
                raise ValueError(f"Incomplete Yahoo bar for {ticker} on {day}")
            rows.append({"ticker": ticker, "date": day.isoformat(), "open": op, "close": cl,
                         "dividend": dividends.get(day.isoformat(), 0)})
    return rows


def yield_rows(raw):
    reader = csv.DictReader(raw.decode("utf-8-sig").splitlines())
    dates = next((k for k in reader.fieldnames or () if k.lower() in ("date", "observation_date")), None)
    if not dates or "DGS2" not in reader.fieldnames:
        raise ValueError("Unrecognized FRED DGS2 CSV")
    return [{"date": r[dates], "yield_pct": r["DGS2"]} for r in reader
            if r["DGS2"] not in ("", ".") and PRICE_START.isoformat() <= r[dates] <= END.isoformat()]


def archive_urls():
    # Immutable snapshots of the same Cleveland Fed, Yahoo, and FRED series.
    gh = "https://raw.githubusercontent.com"
    cpi = gh + "/HunterParass/memecoin-bot-postmortem/3d3b615e6b141debf146652758ed2061b92f2631/research/quant/round8/cpinow"
    market = gh + "/alm0421/alm0421/0f32630a6ccea649a57ee7f9966209df673b65d4/data"
    return {"releases.csv": cpi + "/releases.csv", "rates.csv": market + "/macro/DGS2.csv",
            **{t + ".csv": f"{market}/prices/{t}.csv" for t in TICKERS}}


def archived_inputs(raw):
    def rows(filename):
        return csv.DictReader(raw[filename].decode("utf-8-sig").splitlines())

    cpi = []
    for r in rows("releases.csv"):
        if r["month"] not in EXPECTED_MONTHS:
            continue
        moment = datetime.combine(date.fromisoformat(r["release"]), time(8, 30), EASTERN)
        cpi.append({"reference_month": r["month"], "release_time_et": moment.isoformat(timespec="minutes"),
                    "headline_forecast_date": r["nowcast_day"], "core_forecast_date": r["nowcast_day"],
                    "headline_actual_pct": rounded_print(r["actual_cpi"]), "headline_nowcast_pct": float(r["nowcast_cpi"]),
                    "core_actual_pct": rounded_print(r["actual_core"]), "core_nowcast_pct": float(r["nowcast_core"])})
    prices = [{"ticker": t, "date": r["date"], "open": float(r["open"]), "close": float(r["close"]),
               "dividend": float(r["dividend"])} for t in TICKERS for r in rows(t + ".csv")
              if PRICE_START.isoformat() <= r["date"] <= END.isoformat()]
    rates = [{"date": r["date"], "yield_pct": r["value"]} for r in rows("rates.csv")
             if PRICE_START.isoformat() <= r["date"] <= END.isoformat() and r["value"] not in ("", ".")]
    return cpi, prices, rates


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def write_csv(path, rows):
    if not rows:
        raise ValueError(f"No rows for {path.name}")
    with path.open("w", newline="", encoding="utf-8") as stream:
        out = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def load_panel(directory=DATA):
    """Return one record per CPI release, including both QQQ-minus-SPY return windows."""
    releases, prices, rate_rows = [read_csv(directory / name) for name in INPUT_FILES]
    if {r["reference_month"] for r in releases} != EXPECTED_MONTHS or len(releases) != len(EXPECTED_MONTHS):
        raise ValueError("CPI release coverage differs from the fixed sample")
    rates = {r["date"]: float(r["yield_pct"]) for r in rate_rows}
    if len(rates) != len(rate_rows) or not all(map(math.isfinite, rates.values())):
        raise ValueError("Duplicate or invalid Treasury observations")
    if not rates or min(rates) > START.isoformat() or max(rates) < LAST_REFERENCE.isoformat():
        raise ValueError("Incomplete Treasury coverage")
    rate_days = sorted(rates)
    bars = {t: {} for t in TICKERS}
    for row in prices:
        day, ticker = row["date"], row["ticker"]
        op, cl, div = (float(row[k]) for k in ("open", "close", "dividend"))
        if ticker not in bars or day in bars[ticker] or not all(map(math.isfinite, (op, cl, div))) or min(op, cl) <= 0 or div < 0:
            raise ValueError(f"Invalid ETF price row: {ticker} {day}")
        bars[ticker][day] = (op, cl, div)
    trading_days = sorted(bars["SPY"])
    if (not trading_days or trading_days[0] > START.isoformat() or trading_days[-1] != END.isoformat()
            or any(bars[t].keys() != bars["SPY"].keys() for t in TICKERS)):
        raise ValueError("The ETFs lack a common, complete sample")
    result = []
    seen = set()
    for row in sorted(releases, key=lambda r: r["release_time_et"]):
        when = datetime.fromisoformat(row["release_time_et"])
        day = when.date().isoformat()
        if (day in seen or when.utcoffset() != when.astimezone(EASTERN).utcoffset() or (when.hour, when.minute) != (8, 30)
                or not START <= when.date() <= END or max(row[k] for k in ("headline_forecast_date", "core_forecast_date")) >= day):
            raise ValueError(f"Invalid CPI release or forecast timing on {day}")
        seen.add(day)
        h, c = (float(row[f"{series}_actual_pct"]) - float(row[f"{series}_nowcast_pct"]) for series in ("headline", "core"))
        if not all(map(math.isfinite, (h, c))):
            raise ValueError(f"Invalid CPI values on {day}")
        pos = bisect.bisect_left(trading_days, day)
        has_bars = day in bars["SPY"]
        if day not in CLOSED_EQ_DATES and (not has_bars or day not in rates):
            raise ValueError(f"Missing event-day ETF prices or DGS2 on {day}")
        rate_pos = bisect.bisect_left(rate_days, day)
        if not pos or not rate_pos:
            raise ValueError(f"Missing pre-release data on {day}")
        prev = trading_days[pos - 1]
        prev_rate_date = rate_days[rate_pos - 1]
        event = {
            **row, "headline_surprise_pp": round(h, 8), "core_surprise_pp": round(c, 8),
            "prior_trading_date": prev, "prior_yield_date": prev_rate_date, "prior_2y_pct": rates[prev_rate_date],
            "release_2y_pct": rates.get(day),
            "change_2y_bp": round(100 * (rates[day] - rates[prev_rate_date]), 6) if day in rates else None,
        }
        for ticker in TICKERS:
            prefix = ticker.lower()
            prev_close = bars[ticker][prev][1]
            op, cl, div = bars[ticker].get(day, (None, None, None))
            event.update({
                f"{prefix}_prior_close": prev_close, f"{prefix}_open": op, f"{prefix}_close": cl,
                f"{prefix}_dividend": div,
                f"{prefix}_overnight_return": op / prev_close - 1 if has_bars else None,
                f"{prefix}_open_to_close_return": cl / op - 1 if has_bars else None,
                f"{prefix}_close_to_close_return": cl / prev_close - 1 if has_bars else None,
            })
        for window in ("overnight", "open_to_close", "close_to_close"):
            event[f"qqq_minus_spy_{window}_return"] = (
                event[f"qqq_{window}_return"] - event[f"spy_{window}_return"] if has_bars else None
            )
        result.append(event)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--refresh", action="store_true", help="redownload the fixed sample from the public sources")
    source.add_argument("--source-dir", type=Path, help="rebuild from the five downloaded source files")
    source.add_argument("--archive", action="store_true", help="download the pinned public extracts used for the bundled snapshot")
    args = parser.parse_args()
    DATA.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=DATA) as tmp:
        staging = Path(tmp)
        if args.refresh or args.source_dir or args.archive:
            archived = args.archive or (args.source_dir and (args.source_dir / "releases.csv").is_file()
                                        and not (args.source_dir / "nowcast_month.json").is_file())
            urls = archive_urls() if archived else source_urls()
            raw = {name: (args.source_dir / name).read_bytes() if args.source_dir else get_bytes(url)
                   for name, url in urls.items()}
            if archived:
                tables = archived_inputs(raw)
            else:
                tables = (cpi_rows(json.loads(raw["nowcast_month.json"])),
                          [r for t in TICKERS for r in price_rows(t, json.loads(raw[t + ".json"]))],
                          yield_rows(raw["DGS2.csv"]))
            for filename, table in zip(INPUT_FILES, tables, strict=True):
                write_csv(staging / filename, table)
            panel = load_panel(staging)
        else:
            panel = load_panel()
        write_csv(staging / "event_panel.csv", panel)
        outputs = (*INPUT_FILES, "event_panel.csv") if args.refresh or args.source_dir or args.archive else ("event_panel.csv",)
        for filename in outputs:
            (staging / filename).replace(DATA / filename)
    priced = sum(r["spy_open"] is not None for r in panel)
    print(f"{len(panel)} CPI releases, {priced} with same-day ETF prices -> data/event_panel.csv")


if __name__ == "__main__":
    main()
