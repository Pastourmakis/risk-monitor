#!/usr/bin/env python3
"""Country risk monitor: refreshes the data and rebuilds the dashboard page.

Official series (yields, fiscal accounts, GDP, inflation, jobs, sentiment, bond holders)
are downloaded on this PC from the Eurostat and ECB APIs, the daily 10-year yields from
Banca d'Italia and the Deutsche Bundesbank, and the daily FTSE MIB close from Borsa Italiana. The narrative, news, calendar,
poll averages, daily closes and CDS quotes are written by Claude each weekday morning and
downloaded from the content folder set in config.json. Whatever cannot be downloaded falls
back to the last good copy, then to the copy shipped with this folder.

Usage:  python update.py            refresh everything and rebuild the page
        python update.py --open     same, then open the page in the browser
        python update.py --offline  rebuild from saved copies without downloading

Needs only the Python standard library (3.9 or later).
"""
import argparse
import html.parser
import base64
import csv
import datetime as dt
import html
import io
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UA = "risk-monitor/1.0 (personal dashboard; python-urllib)"
EUROSTAT = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
ECB = "https://data-api.ecb.europa.eu/service/data/"
BDI = "https://infostat.bancaditalia.it/inquiry/home?calltype=asin&service=PROSPETTODATI"
BBK = "https://api.statistiken.bundesbank.de/rest/data/"
BOG_CURVE = "https://www.bankofgreece.gr/en/statistics/financial-markets-and-interest-rates/greek-government-securities"
CURVE_TENORS = [3, 5, 7, 10, 15, 20, 30]
BIT = "https://charts.borsaitaliana.it/charts/services/ChartWService.asmx/GetPrices"
IMF = "https://www.imf.org/external/datamapper/api/v1/NGDPD/"
WIKI_API = "https://en.wikipedia.org/w/api.php"
EUROSTAT_ICS = "https://ec.europa.eu/eurostat/o/calendars/eventsIcal?theme=0&category=2"  # euro-indicator releases
TLB = "https://borsaitaliana.teleborsa.it/Pages/Spread/2021/Item.aspx?code={code}&lang=en"
WIKI_UA = "risk-monitor/1.0 (personal dashboard; https://github.com/Pastourmakis/risk-monitor)"

# Files written by Claude and pulled from the content folder.
CONTENT_FILES = ["narrative.json", "news.json", "calendar.json", "markets_daily.json", "cds.json",
                 "reference.json", "forecasts.json",
                 "parties.json", "parliament.json", "electoral_rules.json", "government.json"]
# Official series built on this PC. A copy may also sit in the content folder as a fallback.
OFFICIAL_FILES = ["yields_monthly.csv", "yields_daily.csv", "ftsemib_daily.csv", "equity_daily.csv", "athex_daily.csv", "ibex_daily.csv", "curve_daily.csv", "curve_monthly.csv", "spreads_daily.csv", "households_quarterly.csv", "contrib_quarterly.csv", "gdp_usd.csv", "fiscal_quarterly.csv", "gdp_quarterly.csv",
                  "macro_monthly.csv", "holders_quarterly.csv", "polls_monthly.csv", "poll_latest.csv", "releases.csv"]
HEADERS = {
    "yields_monthly.csv": ["month", "{geo}", "{peers}"],
    "yields_daily.csv": ["date", "{bond}10y", "bund10y", "spread_bp", "{bond}_src"],
    "ftsemib_daily.csv": ["date", "ftsemib"],
    "equity_daily.csv": ["date", "close"],
    "athex_daily.csv": ["date", "close"],
    "ibex_daily.csv": ["date", "close"],
    "curve_daily.csv": ["date", "y3", "y5", "y7", "y10", "y15", "y20", "y30", "de3", "de5", "de7", "de10", "de15", "de20", "de30"],
    "curve_monthly.csv": ["month", "y3", "y5", "y7", "y10", "y15", "y20", "y30", "de3", "de5", "de7", "de10", "de15", "de20", "de30"],
    "releases.csv": ["chart", "date", "release"],
    "spreads_daily.csv": ["date", "btp_bund", "oat_bund", "bono_bund"],
    "gdp_usd.csv": ["year", "iso", "country", "gdp_usd_bn"],
    "fiscal_quarterly.csv": ["quarter", "balance_4q_pc_gdp", "interest_4q_pc_gdp", "primary_4q_pc_gdp", "debt_pc_gdp"],
    "gdp_quarterly.csv": ["quarter", "gdp_qq_{geo}", "gdp_yy_{geo}", "gdp_qq_EA", "gdp_yy_EA"],
    "households_quarterly.csv": ["quarter", "cons_qq_{geo}", "cons_qq_EA", "rhdi_qq_{geo}", "rhdi_qq_EA", "rhdi_yy_{geo}", "rhdi_yy_EA",
                                 "saving_{geo}", "saving_EA", "emp_qq_{geo}", "emp_qq_EA", "emp_yy_{geo}", "emp_yy_EA", "hpi_yy_{geo}", "hpi_yy_EA"],
    "contrib_quarterly.csv": ["quarter", "gdp", "households", "government", "investment", "inventories", "net_exports"],
    "macro_monthly.csv": ["month", "hicp_yy_{geo}", "hicp_yy_EA", "unemp_{geo}", "unemp_EA", "esi_{geo}", "esi_EA"],
    "holders_quarterly.csv": ["quarter", "bdi", "banks", "insurers_pensions", "funds_otherfin", "households", "nfc", "gov",
                              "domestic_total", "nonresidents", "total"],
    "polls_monthly.csv": ["month", "n_polls", "{polls}"],
    "poll_latest.csv": ["date", "party_id", "share", "n_polls", "source", "url"],
}
# Italy's settings stand in when a function is called without a country (tests, the parsers' defaults).
DEFAULT_COUNTRY = {"geo": "IT", "peers": ["DE", "FR", "ES", "EL"], "daily": {"bond": "btp"},
                   "polls": {"monthly": {"FdI": "fdi", "PD": "pd", "M5S": "m5s", "Lega": "lega", "FI": "fi", "AVS": "avs",
                                         "FN": "fn", "CSX": "CSX", "CDX": "CDX"}}}


def header(name, c=None):
    """Column names of a dataset file for a country: {geo} is the country's Eurostat code, {peers} its peer list,
    {polls} the poll columns it averages."""
    c = c or DEFAULT_COUNTRY
    out = []
    for col in HEADERS[name]:
        if col == "{peers}":
            out += c["peers"]
        elif col == "{polls}":
            out += list((c.get("polls") or DEFAULT_COUNTRY["polls"]).get("monthly", DEFAULT_COUNTRY["polls"]["monthly"]))
        else:
            out.append(col.replace("{geo}", c["geo"]).replace("{bond}", (c.get("daily") or {}).get("bond", "btp")))
    return out


META = {
    "releases": ("Next release dates", "Eurostat euro-indicators release calendar", "https://ec.europa.eu/eurostat/news/euro-indicators/release-calendar"),
    "yields_monthly": ("10-year yields, monthly", "Eurostat irt_lt_mcby_m", "https://ec.europa.eu/eurostat/databrowser/view/irt_lt_mcby_m/default/table"),
    "yields_daily": ("10-year yields and spread, daily", "Banca d'Italia BMK0200 benchmark BTP gross yield; Bundesbank 10-year par yield on Federal securities", "https://infostat.bancaditalia.it/inquiry/home?spyglass/taxo:CUBESET=/PUBBL_00/PUBBL_00_02_01_05&ITEMSELEZ=BMK0200:true&OPEN=false/&ep:LC=EN&COMM=BANKITALIA&ENV=LIVE&CTX=DIFF&IDX=2&/view:CUBEIDS=BMK0200/"),
    "gdp_usd": ("Nominal GDP in US dollars, Italy and peers", "IMF World Economic Outlook, NGDPD", "https://www.imf.org/external/datamapper/NGDPD@WEO/ITA"),
    "spreads_daily": ("10-year spreads over the Bund, daily", "Borsa Italiana (data by Teleborsa)", "https://www.borsaitaliana.it/obbligazioni/spread/italia/btp-bund.htm"),
    "athex_daily": ("Athex Composite, daily close", "EODHD end-of-day API", "https://eodhd.com"),
    "ibex_daily": ("IBEX 35, daily close", "EODHD end-of-day API", "https://eodhd.com"),
    "curve_daily": ("Government bond yield curve, daily", "Bank of Greece benchmark bond yields; Bundesbank par yields on Federal securities", "https://www.bankofgreece.gr/en/statistics/financial-markets-and-interest-rates/greek-government-securities"),
    "curve_monthly": ("Government bond yield curve, monthly average", "Bank of Greece benchmark bond yields; Bundesbank par yields on Federal securities", "https://www.bankofgreece.gr/en/statistics/financial-markets-and-interest-rates/greek-government-securities"),
    "equity_daily": ("Stock market, daily close", "Borsa Italiana", "https://www.borsaitaliana.it"),
    "ftsemib_daily": ("FTSE MIB, daily close", "Borsa Italiana index data", "https://www.borsaitaliana.it/borsa/indici/indici-in-continua/dettaglio.html?indexCode=FTSEMIB&lang=en"),
    "fiscal_quarterly": ("Fiscal balances and debt", "Eurostat gov_10q_ggnfa, gov_10q_ggdebt, namq_10_gdp", "https://ec.europa.eu/eurostat/databrowser/view/gov_10q_ggnfa/default/table"),
    "households_quarterly": ("Households, jobs and house prices", "Eurostat namq_10_gdp, nasq_10_ki, namq_10_pe and prc_hpi_q", "https://ec.europa.eu/eurostat/databrowser/view/nasq_10_ki/default/table"),
    "contrib_quarterly": ("Contributions to GDP growth", "Eurostat namq_10_gdp, contributions to the change on the previous quarter", "https://ec.europa.eu/eurostat/databrowser/view/namq_10_gdp/default/table"),
    "gdp_quarterly": ("Real GDP growth", "Eurostat namq_10_gdp", "https://ec.europa.eu/eurostat/databrowser/view/namq_10_gdp/default/table"),
    "macro_monthly": ("Inflation, jobs and sentiment", "Eurostat prc_hicp_minr, une_rt_m, ei_bssi_m_r2", "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table"),
    "holders_quarterly": ("Holders of government bonds", "ECB quarterly sector accounts (QSA)", "https://data.ecb.europa.eu/data/datasets/QSA"),
    "polls_monthly": ("Poll averages", "Monthly means of the national polls listed on Wikipedia, computed by update.py", "https://en.wikipedia.org/wiki/Opinion_polling_for_the_next_Italian_general_election"),
    "markets_daily": ("Daily market closes", "Il Sole 24 Ore Radiocor, ANSA, Teleborsa closing reports, compiled by Claude", None),
    "cds": ("5-year CDS quotes", "Free quote pages, compiled by Claude", None),
    "reference": ("Reference levels", "20-year average recomputed here from Eurostat; others compiled by Claude", None),
    "forecasts": ("Official forecasts", "European Commission, OECD, government, compiled by Claude", None),
    "narrative": ("Narrative", "Written by Claude each weekday morning", None),
    "news": ("News", "Summarised by Claude with links to each source", None),
    "calendar": ("Calendar", "Compiled by Claude with a source for each date", None),
    "parliament": ("Parliament by group", "camera.it and senato.it, reviewed by Claude monthly", "https://www.camera.it/leg19/46"),
    "parties": ("Party profiles", "Reviewed by Claude monthly, sources on each card", None),
    "government": ("Government", "Reviewed by Claude monthly", None),
    "poll_latest": ("Latest poll average", "Supermedia YouTrend/AGI, copied by Claude when a new one is out", None),
    "electoral_rules": ("Electoral law parameters", "Stabilicum, as reported by Sky TG24, L'Espresso and Il Post", "https://tg24.sky.it/politica/approfondimenti/legge-elettorale-stabilicum-come-funziona"),
}
log = logging.getLogger("risk-monitor")


# ---------------------------------------------------------------- downloads
def http_get(url, headers=None, timeout=60, tries=3, data=None, encoding="utf-8-sig"):
    """GET, or POST when data (bytes) is given. Returns the body as text in the given encoding."""
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept": "*/*", **(headers or {})})
    last = None
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode(encoding)
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 401, 403, 404):
                break
        except Exception as e:  # network errors, timeouts
            last = e
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{url} -> {last}")


def eurostat(dataset, params):
    """Return Eurostat JSON-stat cells as dicts {dimension: code, ..., 'value': float}."""
    query = urllib.parse.urlencode([("format", "JSON"), ("lang", "EN")] + list(params))
    j = json.loads(http_get(EUROSTAT + dataset + "?" + query))
    ids, size = j["id"], j["size"]
    codes = []
    for d in ids:
        index = j["dimension"][d]["category"]["index"]
        arr = [None] * len(index)
        for code, pos in index.items():
            arr[pos] = code
        codes.append(arr)
    values = j.get("value", {})
    items = values.items() if isinstance(values, dict) else ((i, v) for i, v in enumerate(values) if v is not None)
    cells = []
    for key, val in items:
        n, cell = int(key), {}
        for d in range(len(ids) - 1, -1, -1):
            cell[ids[d]] = codes[d][n % size[d]]
            n //= size[d]
        cell["value"] = float(val)
        cells.append(cell)
    return cells


def ecb(flow, key, start):
    text = http_get(f"{ECB}{flow}/{key}?format=csvdata&startPeriod={start}")
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        if r.get("OBS_VALUE") not in (None, ""):
            out.append({"key": r["KEY"], "time": r["TIME_PERIOD"], "value": float(r["OBS_VALUE"])})
    return out


def bdi_daily(cube, series, start, max_pages):
    """Daily values of one Banca d'Italia series, {date: value}.

    The statistical database answers in pages of 30 calendar days, newest first. Pages are read
    until one reaches the start date (start=None reads max_pages pages)."""
    template = json.loads((ROOT / "sources" / f"bdi_{cube.lower()}_request.json").read_text(encoding="utf-8"))
    out = {}
    for page in range(1, max_pages + 1):
        table = dict(template, rowsPageIndex=(page - 1) * 30, rowsPerPage=30)
        paging = {"rowsForPage": 30, "columnsForPage": 50, "pagesForChapter": 10, "actualRowsPage": str(page),
                  "actualRowsChapter": (page - 1) // 10 + 1, "actualColumnsPage": 1, "actualColumnsChapter": 1}
        body = urllib.parse.urlencode({"TABLEREQUEST": json.dumps(table), "PAGINATIONHANDLER": json.dumps(paging),
                                       "CUBEIDS": cube, "COMM": "BANKITALIA", "CTX": "DIFF", "keepTableRequest": "true"}).encode()
        answer = json.loads(http_get(BDI, headers={"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}, data=body))
        obs = answer["TABLEDATA"]["result"]["observations"]
        if not obs:
            break
        dates = []
        for o in obs:
            v = o["values"]
            day = v["DATA_OSS"][:10]
            dates.append(day)
            if v["SSID"].split("/")[0] == series and v.get("VALORE") not in (None, "", "null"):
                out[day] = float(v["VALORE"])
        if start and min(dates) <= start:
            return out
    if start:
        raise RuntimeError(f"Banca d'Italia history did not reach {start} in {max_pages} pages")
    return out


def bbk_series(key, start):
    """Values of one Bundesbank series, {date or month: value}. Periods without a value ('.') are skipped."""
    text = http_get(f"{BBK}{key}?format=csv&lang=en&startPeriod={start}")
    out = {}
    for row in csv.reader(io.StringIO(text)):
        if len(row) >= 2 and re.fullmatch(r"\d{4}-\d\d(-\d\d)?", row[0]) and row[1] not in ("", "."):
            out[row[0]] = float(row[1])
    if not out:
        raise RuntimeError("Bundesbank answer held no values")
    return out


def fmt(v, dp):
    return "" if v is None else f"{v:.{dp}f}"


def pivot(cells, row_dim, col_fn):
    table = {}
    for c in cells:
        table.setdefault(c[row_dim], {})[col_fn(c)] = c["value"]
    return table


# ---------------------------------------------------------------- official series
def mot_closes(isin, suffixes=(".MOT",)):
    """Daily closing prices of a bond on Borsa Italiana's MOT, from the same chart service as the FTSE MIB. Foreign
    government bonds sit in the EuroMOT segment, so more than one key form can be tried; the first that answers wins."""
    for suf in suffixes:
        body = json.dumps({"request": {"SampleTime": "1d", "TimeFrame": "5y", "RequestedDataSetType": "ohlc",
                                       "ChartPriceType": "price", "Key": isin + suf, "OffSet": 0, "FromDate": None,
                                       "ToDate": None, "UseDelay": True, "KeyType": "Topic", "KeyType2": "Topic",
                                       "Language": "en-US"}}).encode()
        try:
            rows = json.loads(http_get(BIT, headers={"Content-Type": "application/json; charset=utf-8"}, data=body))["d"] or []
        except Exception as e:
            log.info("Borsa Italiana key %s%s: %s", isin, suf, str(e)[:80])
            continue
        out = {dt.datetime.fromtimestamp(r[0] / 1000, dt.timezone.utc).date(): float(r[1]) for r in rows if r[1]}
        if len(suffixes) > 1:
            log.info("Borsa Italiana key %s%s: %d closes%s", isin, suf, len(out), f", last {max(out)}" if out else "")
        if out:
            return out
    return {}


def add_business_days(day, n):
    while n:
        day += dt.timedelta(days=1)
        if day.weekday() < 5:
            n -= 1
    return day


def btp_yield(price, coupon, maturity, trade_date, freq=2, accrual=None):
    """Gross yield to maturity of a bond from its clean price, compounded annually as market reports quote it.
    Coupons are paid freq times a year (2 for a BTP, 1 for a GGB) counted back from the maturity date; settlement is
    two business days after the trade. accrual is the date interest starts on a new bond, for its short first coupon."""
    settle = add_business_days(trade_date, 2)
    step = 12 // freq
    dates, d = [], maturity
    while d > settle:
        dates.append(d)
        m = d.month - step
        d = dt.date(d.year - (m <= 0), m + 12 if m <= 0 else m, d.day)
    prev_coupon, dates = d, sorted(dates)
    period = (dates[0] - prev_coupon).days
    start = max(prev_coupon, accrual) if accrual else prev_coupon
    first = coupon / freq * (dates[0] - start).days / period  # the next coupon, short if the bond is new
    dirty = price + coupon / freq * (settle - start).days / period
    f0 = (dates[0] - settle).days / period

    def pv(y):
        r = (1 + y) ** (1 / freq) - 1
        return sum(((first if i == 0 else coupon / freq) + (100 if i == len(dates) - 1 else 0)) / (1 + r) ** (f0 + i)
                   for i in range(len(dates)))

    lo, hi = -0.05, 0.3
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if pv(mid) > dirty else (lo, mid)
    return (lo + hi) / 2 * 100


def benchmarks(c):
    d = c["daily"]
    return d.get("benchmarks") or d.get("btp_benchmarks") or []


def mot_benchmark_yields(c, after):
    """Daily 10-year yield after the given date, from the closing price on Borsa Italiana of the benchmark bond in
    force on each day (c['daily']['benchmarks'], each with the date from which it is the benchmark)."""
    marks = sorted(benchmarks(c), key=lambda b: b["from"])
    suffixes = tuple(c["daily"].get("mot_suffixes", [".MOT"]))
    out = {}
    for i, b in enumerate(marks):
        first = max(dt.date.fromisoformat(b["from"]), dt.date.fromisoformat(after) + dt.timedelta(days=1))
        last = dt.date.fromisoformat(marks[i + 1]["from"]) - dt.timedelta(days=1) if i + 1 < len(marks) else dt.date.max
        if first > last:
            continue
        acc = dt.date.fromisoformat(b["accrual"]) if b.get("accrual") else None
        for day, px in mot_closes(b["isin"], suffixes).items():
            if first <= day <= last:
                out[day.isoformat()] = btp_yield(px, b["coupon"], dt.date.fromisoformat(b["maturity"]), day, b.get("freq", 2), acc)
    return out


def curve_yields(c, after):
    """Daily constant-maturity 10-year yield from several bonds at once (c['daily']['curve']), for a market where
    no single bond trades often enough. Each day the yields of the bonds with 6 to 12 years left are fitted with a
    straight line against years to maturity, and the line is read at 10 years. Days with fewer than two such bonds
    are left out. Pooling the bonds' order books makes one stale or wide quote matter less."""
    d = c["daily"]
    suffixes = tuple(d.get("mot_suffixes", [".MOT"]))
    first = dt.date.fromisoformat(after) + dt.timedelta(days=1)
    by_day = {}
    for b in d["curve"]:
        mat = dt.date.fromisoformat(b["maturity"])
        acc = dt.date.fromisoformat(b["accrual"]) if b.get("accrual") else None
        start = max(first, dt.date.fromisoformat(b.get("from", "1900-01-01")))
        closes = mot_closes(b["isin"], suffixes)
        log.info("curve bond %s (%s%% %s): %d closes", b["isin"], b["coupon"], b["maturity"], len(closes))
        for day, px in closes.items():
            t = (mat - day).days / 365.25
            if day >= start and 6 <= t <= 12:
                by_day.setdefault(day, []).append((t, btp_yield(px, b["coupon"], mat, day, b.get("freq", 2), acc)))
    out, used = {}, {}
    for day, pts in by_day.items():
        if len(pts) < 2:
            continue
        n = len(pts)
        mt, my = sum(t for t, _ in pts) / n, sum(y for _, y in pts) / n
        sxx = sum((t - mt) ** 2 for t, _ in pts)
        slope = sum((t - mt) * (y - my) for t, y in pts) / sxx if sxx else 0.0
        out[day.isoformat()] = my + slope * (10 - mt)
        used[day.isoformat()] = n
    if out:
        last = max(out)
        log.info("curve 10y on %s: %.3f%% from %d bonds", last, out[last], used[last])
    return out


def log_digest(c, cache):
    """Log the last rows of every official dataset, so the narrative can be checked against the page's own numbers."""
    for name in official_files(c):
        text = read(cache / "official" / name)
        if not text:
            continue
        lines = text.strip().splitlines()
        log.info("digest %s: %s | %s", name, lines[0], " | ".join(lines[-3:]))


def check_athex_vs_etf(cache):
    """Log how closely the MSCI Greece ETF follows the Athex Composite over the days both have."""
    a, e = read(cache / "official" / "athex_daily.csv"), read(cache / "official" / "equity_daily.csv")
    if not a or not e:
        return
    g = {r["date"]: float(r["close"]) for r in csv.DictReader(io.StringIO(a)) if r.get("close")}
    f = {r["date"]: float(r["close"]) for r in csv.DictReader(io.StringIO(e)) if r.get("close")}
    days = sorted(set(g) & set(f))
    if len(days) < 30:
        return
    rg = [g[b] / g[a] - 1 for a, b in zip(days, days[1:])]
    rf = [f[b] / f[a] - 1 for a, b in zip(days, days[1:])]
    n = len(rg)
    mg, mf = sum(rg) / n, sum(rf) / n
    cov = sum((x - mg) * (y - mf) for x, y in zip(rg, rf))
    corr = cov / (sum((x - mg) ** 2 for x in rg) * sum((y - mf) ** 2 for y in rf)) ** 0.5
    te = (sum((y - x) ** 2 for x, y in zip(rg, rf)) / n) ** 0.5 * 252 ** 0.5 * 100
    log.info("Athex vs ETF, %s to %s (%d days): daily correlation %.3f, annualised gap %.1f pts, index %+.1f%%, ETF %+.1f%%",
             days[0], days[-1], n + 1, corr, te, (g[days[-1]] / g[days[0]] - 1) * 100, (f[days[-1]] / f[days[0]] - 1) * 100)


def check_daily_vs_monthly(c, cache):
    """Log the monthly average of the daily 10-year yield next to the official monthly figure, as a quality check."""
    daily, monthly = read(cache / "official" / "yields_daily.csv"), read(cache / "official" / "yields_monthly.csv")
    if not daily or not monthly:
        return
    col = c["daily"].get("bond", "btp") + "10y"
    sums = {}
    for r in csv.DictReader(io.StringIO(daily)):
        if r.get(col):
            m = sums.setdefault(r["date"][:7], [0.0, 0])
            m[0] += float(r[col])
            m[1] += 1
    official = {r["month"]: r.get(c["geo"]) for r in csv.DictReader(io.StringIO(monthly))}

    def show(label, sums):
        pairs = [(m, sums[m][0] / sums[m][1], float(official[m])) for m in sorted(sums) if official.get(m)][-6:]
        if pairs:
            log.info("%s, monthly average vs official monthly: %s", label,
                     "; ".join(f"{m} {a:.2f} vs {o:.2f} ({(a - o) * 100:+.0f} bp)" for m, a, o in pairs))
    show("daily " + col, sums)
    if c.get("_bench"):
        bs = {}
        for day, y in c["_bench"].items():
            m = bs.setdefault(day[:7], [0.0, 0])
            m[0] += y
            m[1] += 1
        show("single benchmark bond", bs)


BDE_CSV = "https://www.bde.es/webbe/es/estadisticas/compartido/datos/csv/"
BDE_MONTHS = {m: i for i, m in enumerate(["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"], 1)}


def parse_bde_csv(text):
    """Series of a Banco de España statistics CSV, {series code: {YYYY-MM-DD: value}}.

    The file is Latin-1. Its first row holds the series codes, five more rows hold metadata, then one row per day
    dated "09 DIC 2026" with "_" where there is no value, and the last rows are FUENTE and NOTAS."""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or not rows[0] or not rows[0][0].startswith("C"):
        raise RuntimeError("not a Banco de España series file")
    codes = rows[0][1:]
    out = {code: {} for code in codes}
    for r in rows[1:]:
        m = re.fullmatch(r"(\d\d) ([A-Z]{3}) (\d{4})", r[0].strip()) if r else None
        if not m or m[2] not in BDE_MONTHS:
            continue
        day = f"{m[3]}-{BDE_MONTHS[m[2]]:02d}-{m[1]}"
        for code, v in zip(codes, r[1:]):
            v = v.strip()
            if v and v != "_":
                out[code][day] = float(v)
    return out


def bde_table(c, name):
    """A Banco de España table, read once per run and shared by the builders that use it."""
    store = c.setdefault("_bde", {})
    if name not in store:
        store[name] = parse_bde_csv(http_get(BDE_CSV + name + ".csv", encoding="latin-1"))
    return store[name]


def bde_curve(c):
    """Daily Spanish government bond yields at the curve's maturities from the Banco de España, {date: [y3..y30]},
    None where the Banco de España publishes no maturity. d['bde_curve'] maps years to series codes."""
    d = c["daily"]
    table = bde_table(c, d["bde_table"])
    codes = {int(k): v for k, v in d["bde_curve"].items()}
    days = set().union(*(table.get(code, {}) for code in codes.values()))
    out = {}
    for day in days:
        ys = [table[codes[t]].get(day) if t in codes else None for t in CURVE_TENORS]
        if any(y is not None and not -2 < y < 40 for y in ys):
            raise RuntimeError(f"implausible Banco de España yields for {day}: {ys}")
        if ys[CURVE_TENORS.index(10)] is not None:
            out[day] = ys
    if not out:
        raise RuntimeError("no 10-year yields in the Banco de España table")
    return out


def build_yields_daily_bde(c, prev=None):
    """Daily 10-year yields and spread from the Banco de España: the 10-year bond yield in the secondary market (table
    si_1_2, all market trades, outright spot), and the Bundesbank 10-year par yield as on the other pages. The Banco de
    España's own spread, which uses Reuters prices for the Bund, is logged next to it as a check."""
    d = c["daily"]
    start, col = d["start"], d.get("bond", "bono") + "10y"
    table = bde_table(c, d["bde_table"])
    bono = {k: v for k, v in table[d["bde_10y"]].items() if k >= start}
    if not bono or not all(-2 < v < 40 for v in bono.values()):
        raise RuntimeError("no plausible 10-year yields in the Banco de España table")
    src = {k: "bde" for k in bono}
    # The secondary-market yield comes out a day or two after the Banco de España's Reuters-based Bund yield and spread.
    # Until it does, the Bono yield is that Bund yield plus that spread, and the next run replaces it with the official one.
    own, ref_bund = table.get(d.get("bde_spread", ""), {}), table.get(d.get("bde_bund", ""), {})
    for day in sorted(k for k in set(own) & set(ref_bund) if k > max(bono)):
        y = ref_bund[day] + own[day]
        if -2 < y < 40:
            bono[day], src[day] = round(y, 3), "bde_ref"
    bund = bbk_series(d["bund_key"], start)
    rows = []
    for day in sorted(x for x in set(bono) | set(bund) if x >= start):
        b, g = bono.get(day), bund.get(day)
        s = (b - g) * 100 if b is not None and g is not None else None
        rows.append([day, fmt(b, 3), fmt(g, 2), fmt(s, 1), src.get(day, "")])
    both = sorted(k for k in set(bono) & set(own) & set(ref_bund) if src[k] == "bde")[-5:]
    if both:
        log.info("Bono 10y, secondary market vs Reuters-based: %s", "; ".join(
            f"{k} {bono[k]:.3f} vs {ref_bund[k] + own[k]:.3f}" for k in both))
    last = [r for r in rows if r[1] and r[2]][-3:]
    log.info("latest %s: %s", col, "; ".join(f"{r[0]} {r[1]}% (Bund {r[2]}%, spread {r[3]} bp, Banco de España spread "
                                             f"{fmt(own[r[0]] * 100, 1) if r[0] in own else 'n/a'} bp)" for r in last))
    if own:
        k = max(own)
        log.info("Banco de España 10-year spread over the Bund, latest: %s %.1f bp", k, own[k] * 100)
    return rows


def build_yields_daily(c, prev=None):
    """Daily 10-year BTP and Bund yields and their spread since c['daily']['start'].

    BTP: Banca d'Italia's gross yield on the benchmark 10-year BTP (table BMK0200), published once a
    month. Bund: the Bundesbank's 10-year par yield on listed Federal securities, published daily.
    With a saved copy (prev) only the last three Banca d'Italia pages are read again. If Banca d'Italia
    cannot be reached, the BTP yields already known are kept and the Bund is still brought up to date."""
    d = c["daily"]
    if d.get("bde_table"):
        return build_yields_daily_bde(c, prev)
    start, col = d["start"], d.get("bond", "btp") + "10y"
    if not prev and c.get("_dir"):
        shipped = Path(c["_dir"]) / "data" / "yields_daily.csv"
        prev = shipped.read_text(encoding="utf-8") if shipped.exists() else None
    known = {}
    for r in csv.DictReader(io.StringIO(prev or "")):
        if r.get("date", "") >= start and r.get(col):
            known[r["date"]] = float(r[col])
    week_after = (dt.date.fromisoformat(start) + dt.timedelta(days=7)).isoformat()
    full = not known or min(known) > week_after
    btp = {} if full else dict(known)
    if d.get("bdi_cube"):
        try:
            btp.update(bdi_daily(d["bdi_cube"], d["bdi_series"], start if full else None, 80 if full else 3))
        except Exception as e:
            if not known:
                raise
            log.warning("Banca d'Italia not reached (%s), BTP yields kept up to %s", str(e)[:80], max(known))
            btp = known
    src = {day: "bdi" for day in btp}
    if benchmarks(c) and (btp or not d.get("bdi_cube")):
        try:
            after = max(btp) if btp and d.get("bdi_cube") else (dt.date.fromisoformat(start) - dt.timedelta(days=1)).isoformat()
            mot = mot_benchmark_yields(c, after)
            if d.get("curve"):
                c["_bench"] = dict(mot)
                mot.update(curve_yields(c, after))
            btp.update(mot)
            src.update({day: ("curve" if d.get("curve") else "mot") for day in mot})
        except Exception as e:
            if not d.get("bdi_cube") and not known:
                raise
            log.warning("Borsa Italiana bond prices not reached (%s)", str(e)[:80])
    bund = bbk_series(d["bund_key"], start)
    rows = []
    for day in sorted(x for x in set(btp) | set(bund) if x >= start):
        b = round(btp[day], 3) if day in btp else None
        g = bund.get(day)
        s = (b - g) * 100 if b is not None and g is not None else None
        rows.append([day, fmt(b, 3), fmt(g, 2), fmt(s, 1), src.get(day, "")])
    last = [r for r in rows if r[1] and r[2]][-3:]
    log.info("latest %s: %s", col, "; ".join(f"{r[0]} {r[1]}% (Bund {r[2]}%, spread {r[3]} bp)" for r in last))
    return rows


def build_index_daily(c, prev=None, dp=2, col=5):
    """Daily closing level of the stock index named in c['daily']['index_key'] since the start date.

    Borsa Italiana's chart service answers rows [time in ms at 00:00 UTC, close, open, high, low, close].
    On exchange holidays it repeats the previous close, so a row equal to the one before is dropped."""
    d = c["daily"]
    body = {"request": {"SampleTime": "1d", "TimeFrame": "5y", "RequestedDataSetType": "ohlc", "ChartPriceType": "price",
                        "Key": d["index_key"], "OffSet": 0, "FromDate": None, "ToDate": None, "UseDelay": True,
                        "KeyType": "Topic", "KeyType2": "Topic", "Language": "en-US"}}
    answer = json.loads(http_get(BIT, headers={"Content-Type": "application/json; charset=utf-8"}, data=json.dumps(body).encode()))
    rows, prev_close = [], None
    for r in sorted(answer["d"], key=lambda r: r[0]):
        day = dt.datetime.fromtimestamp(r[0] / 1000, dt.timezone.utc).date().isoformat()
        close = fmt(float(r[col]), dp)
        if day >= d["start"] and close != prev_close:
            rows.append([day, close])
        prev_close = close
    return rows


def build_equity_daily(c, prev=None):
    """Daily reference price of the equity series named in c['daily']['equity_key'] on Borsa Italiana, to four decimals, for a
    country whose own exchange cannot be read automatically (Greece: an ETF that tracks the MSCI Greece index)."""
    d = c["daily"]
    return build_index_daily({"daily": {"index_key": d["equity_key"], "start": d.get("equity_start", d["start"])}}, prev, dp=4, col=1)


EODHD = "https://eodhd.com/api/"


def eodhd(path, **params):
    """One call to the EODHD API (eodhd.com), a paid-or-free data service built for programmatic use. The key comes
    from the EODHD_API_KEY environment variable (a GitHub secret) and never appears in the log: errors are re-raised
    without the address."""
    key = os.environ.get("EODHD_API_KEY")
    if not key:
        raise RuntimeError("no EODHD_API_KEY set")
    url = EODHD + path + "?" + urllib.parse.urlencode({**params, "api_token": key, "fmt": "json"})
    try:
        return json.loads(http_get(url, tries=2))
    except Exception as e:
        raise RuntimeError(f"EODHD {path}: {str(e).replace(url, '').replace(key, '***')[-80:]}") from None


def eodhd_due(rows):
    """True when EODHD may hold a close newer than the saved ones: the last weekday whose close is out (today after
    18:00 UTC, else the weekday before) is later than the last saved day. Saves calls on the free plan's 20 a day."""
    now = dt.datetime.now(dt.timezone.utc)
    day = now.date() if now.hour >= 18 else now.date() - dt.timedelta(days=1)
    while day.weekday() >= 5:
        day -= dt.timedelta(days=1)
    return not rows or max(rows) < day.isoformat()


def eodhd_index(c, prev, what, ticker_key, start_key, search=None, guesses=()):
    """Daily closes of a stock index from EODHD. The free plan holds one year of history, so earlier days already saved
    are kept and the new ones added on top. Without a ticker in c['daily'][ticker_key], EODHD's search is asked for
    `search` and the guesses tried, and the one that works is logged."""
    d = c["daily"]
    rows = {r["date"]: r["close"] for r in csv.DictReader(io.StringIO(prev or "")) if r.get("close")}
    if rows and not eodhd_due(rows):
        log.info("%s up to date to %s, EODHD not called", what, max(rows))
        return [[day, rows[day]] for day in sorted(rows)]
    tickers = [d[ticker_key]] if d.get(ticker_key) else []
    if not tickers:
        if search:
            try:
                found = eodhd("search/" + search, type="index", limit=20)
                log.info("EODHD search %s: %s", search, "; ".join(f"{x.get('Code')}.{x.get('Exchange')} {x.get('Name')}" for x in found))
                tickers += [f"{x['Code']}.{x['Exchange']}" for x in found if x.get("Exchange") == "INDX"][:2]
            except Exception as e:
                log.info("EODHD search failed: %s", e)
        tickers += [g for g in guesses if g not in tickers]
    since = max(rows) if rows else d.get(start_key, "2025-01-01")
    for tk in tickers[:4]:
        try:
            data = eodhd("eod/" + tk, **{"from": since})
        except Exception as e:
            log.info("EODHD ticker %s: %s", tk, e)
            continue
        if data:
            if not d.get(ticker_key):
                log.info("EODHD ticker %s works: %d days, last %s %s. Put it in country.json as daily.%s",
                         tk, len(data), data[-1]["date"], data[-1]["close"], ticker_key)
            for r in data:
                if r.get("close") is not None:
                    rows[r["date"]] = fmt(float(r["close"]), 2)
            break
    else:
        raise RuntimeError(f"no working EODHD ticker for the {what}")
    out = [[day, rows[day]] for day in sorted(rows)]
    log.info("%s, last closes: %s", what, "; ".join(f"{x} {v}" for x, v in out[-8:]))
    return out


def build_athex_daily(c, prev=None):
    """Daily close of the Athex Composite Share Price Index (the General Index) from EODHD."""
    return eodhd_index(c, prev, "Athex Composite", "athex_ticker", "athex_start", "Athex", ("ATG.INDX", "GD.INDX", "ATHEX.INDX"))


def build_ibex_daily(c, prev=None):
    """Daily close of the IBEX 35 from EODHD."""
    return eodhd_index(c, prev, "IBEX 35", "ibex_ticker", "ibex_start", "IBEX", ("IBEX.INDX",))


MONTH_NAMES = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August",
                                            "September", "October", "November", "December"], 1)}


def parse_bog_curve(page):
    """Yields of the Greek benchmark bonds from the Bank of Greece page, ({date: [y3..y30]}, {month: [y3..y30]}).

    The table lists, for maturities 3, 5, 7, 10, 15, 20 and 30 years, a clean price and a yield per bond: daily rows
    dated dd/mm/yyyy for the last 30 trading days, then monthly averages labelled "November 2026". Decimals are commas."""
    tenors = [int(x) for x in re.findall(r'<th colspan="2">\s*(\d+)\s*</th>', page)]
    if tenors[:len(CURVE_TENORS)] != CURVE_TENORS:
        raise RuntimeError(f"unexpected maturities on the Bank of Greece page: {tenors[:10]}")
    daily, monthly = {}, {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(cells) != 1 + 2 * len(CURVE_TENORS):
            continue
        try:
            nums = [float(x.replace(",", ".")) for x in cells[1:]]
        except ValueError:
            continue  # the page's own template row
        yields = nums[1::2]
        if not all(-2 < y < 40 for y in yields):
            raise RuntimeError(f"implausible yields for {cells[0]}: {yields}")
        m = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", cells[0])
        if m:
            daily[f"{m[3]}-{m[2]}-{m[1]}"] = yields
            continue
        m = re.fullmatch(r"([A-Z][a-z]+) (\d{4})", cells[0])
        if m and m[1] in MONTH_NAMES:
            monthly[f"{m[2]}-{MONTH_NAMES[m[1]]:02d}"] = yields
    if not daily and not monthly:
        raise RuntimeError("no yields found on the Bank of Greece page")
    return daily, monthly


def bund_curve(freq, start):
    """Bundesbank par yields on Federal securities at the curve's maturities, {period: {years: yield}}."""
    out = {}
    for years in CURVE_TENORS:
        key = f"BBSIS/{freq}.I.ZAR.ZI.EUR.S1311.B.A604.R{years:02d}XX.R.A.A._Z._Z.A"
        try:
            for period, v in bbk_series(key, start).items():
                out.setdefault(period, {})[years] = v
        except Exception as e:
            log.info("Bundesbank %s-year par yield (%s): %s", years, freq, str(e)[:100])
    return out


def curve_rows(old, key, new, bund):
    """Merge new yields and Bund yields into saved rows {period: row}; returns sorted rows for the CSV."""
    for period, ys in new.items():
        old[period] = {key: period, **{f"y{t}": fmt(y, 2) for t, y in zip(CURVE_TENORS, ys)}}
    for period, row in old.items():
        de = bund.get(period, {})
        for t in CURVE_TENORS:
            if t in de or not row.get(f"de{t}"):
                row[f"de{t}"] = fmt(de.get(t), 2)
    return [[old[p].get(col, "") for col in HEADERS["curve_daily.csv" if key == "date" else "curve_monthly.csv"]] for p in sorted(old)]


def build_curve_daily(c, prev=None):
    """Daily yields of the Greek benchmark bonds (Bank of Greece, last 30 trading days on each visit, kept and added
    to), with the Bundesbank par yields of Federal securities at the same maturities."""
    old = {r["date"]: r for r in csv.DictReader(io.StringIO(prev or "")) if r.get("date")}
    if (c.get("daily") or {}).get("bde_curve"):
        start = c["daily"]["start"]
        daily = {k: v for k, v in bde_curve(c).items() if k >= start}
        out = curve_rows(old, "date", daily, bund_curve("D", start))
        last = out[-1]
        log.info("Bono curve %s: %s; Bund %s", last[0], " ".join(f"{t}y {v}" for t, v in zip(CURVE_TENORS, last[1:8]) if v), " ".join(last[8:]))
        return out
    daily, _ = parse_bog_curve(http_get(BOG_CURVE))
    if not daily:
        raise RuntimeError("no daily rows on the Bank of Greece page")
    start = (dt.date.fromisoformat(min(daily)) - dt.timedelta(days=7)).isoformat()
    out = curve_rows(old, "date", daily, bund_curve("D", start))
    last = out[-1]
    log.info("GGB curve %s: %s; Bund %s", last[0], " ".join(f"{t}y {v}" for t, v in zip(CURVE_TENORS, last[1:8])), " ".join(last[8:]))
    return out


def monthly_means(daily, start):
    """Average of daily curves by month for months from start on, maturity by maturity; None where a month has no value."""
    acc = {}
    for day, ys in daily.items():
        if day[:7] >= start:
            m = acc.setdefault(day[:7], [[] for _ in CURVE_TENORS])
            for i, y in enumerate(ys):
                if y is not None:
                    m[i].append(y)
    return {m: [sum(v) / len(v) if v else None for v in lists] for m, lists in acc.items()}


def build_curve_monthly(c, prev=None):
    """Monthly average yields of the Greek benchmark bonds from the Bank of Greece, back to daily.curve_start, with the
    Bundesbank monthly par yields. Earlier years are read once and kept; the current year is read on every run."""
    old = {r["month"]: r for r in csv.DictReader(io.StringIO(prev or "")) if r.get("month")}
    first = int((c.get("daily") or {}).get("curve_start", "2015"))
    if (c.get("daily") or {}).get("bde_curve"):
        return curve_rows(old, "month", monthly_means(bde_curve(c), f"{first}-01"), bund_curve("M", f"{first}-01"))
    this = dt.date.today().year
    _, monthly = parse_bog_curve(http_get(BOG_CURVE))
    for year in range(first, this):
        if any(m.startswith(f"{year}-") for m in old) and (year < this - 1 or f"{year}-12" in old):
            continue
        try:
            monthly.update(parse_bog_curve(http_get(f"{BOG_CURVE}?year={year}"))[1])
            time.sleep(1)
        except Exception as e:
            log.info("Bank of Greece curve %s: %s", year, str(e)[:100])
    return curve_rows(old, "month", monthly, bund_curve("M", f"{first}-01"))


def teleborsa_spread(code):
    """Daily closing 10-year spread over the Bund, in bp, from the Teleborsa page that Borsa Italiana embeds at
    borsaitaliana.it/obbligazioni/spread/italia/btp-bund.htm. The page carries its chart data inline as
    historical:[[time in ms at 00:00 UTC, close, open, high, low, close, volume], ...], about five years of days."""
    page = http_get(TLB.format(code=code))
    m = re.search(r"historical:\[\[(.*?)\]\]", page, re.S)
    if not m:
        raise RuntimeError(f"no daily history on the {code} page")
    out = {}
    for row in m.group(1).split("],["):
        f = row.split(",")
        day = dt.datetime.fromtimestamp(float(f[0]) / 1000, dt.timezone.utc).date().isoformat()
        out[day] = float(f[1])
    return out


def build_spreads_daily(c, prev=None):
    """BTP, OAT and Bono 10-year spreads over the Bund, daily closes from Borsa Italiana (Teleborsa)."""
    series = {k: teleborsa_spread(code) for k, code in c["spreads"].items()}
    days = sorted(set().union(*series.values()))
    rows = [[d] + [fmt(series[k][d], 2) if d in series[k] else "" for k in ("btp_bund", "oat_bund", "bono_bund")] for d in days]
    if len(rows) < 200 or not all(0 < float(r[1]) < 1000 for r in rows[-20:] if r[1]):
        raise RuntimeError("implausible spread history, kept the previous copy")
    return rows


def build_gdp_usd(c, prev=None):
    """Nominal GDP in US$ bn from the IMF World Economic Outlook (DataMapper API, indicator NGDPD)
    for the countries in c['gdp_usd']['countries'], for the two years before the current one and the current year.
    The API answers {"values": {"NGDPD": {"ITA": {"2025": 2550.111, ...}, ...}}}."""
    names = c["gdp_usd"]["countries"]
    values = json.loads(http_get(IMF + "/".join(names)))["values"]["NGDPD"]
    year = dt.date.today().year
    rows = []
    for y in range(year - 2, year + 1):
        for iso, name in names.items():
            v = (values.get(iso) or {}).get(str(y))
            if v is not None:
                rows.append([str(y), iso, name, fmt(float(v), 3)])
    if not any(r[1] == c["iso3"] for r in rows):
        raise RuntimeError("no IMF value for " + c["iso3"])
    return rows


def build_yields(c, prev=None):
    geos = [c["geo"]] + c["peers"]
    cells = eurostat("irt_lt_mcby_m", [("geo", g) for g in geos] + [("sinceTimePeriod", c["yields_start"])])
    t = pivot(cells, "time", lambda x: x["geo"])
    rows = [[m] + [fmt(t[m].get(g), 3) for g in geos] for m in sorted(t) if t[m].get(c["geo"]) is not None and t[m].get(c["benchmark"]) is not None]
    return rows


def spread_20y_average(c):
    """Average 10-year spread over the benchmark for the latest 240 months, in bp."""
    cells = eurostat("irt_lt_mcby_m", [("geo", c["geo"]), ("geo", c["benchmark"]), ("lastTimePeriod", "240")])
    t = pivot(cells, "time", lambda x: x["geo"])
    months = [m for m in sorted(t) if c["geo"] in t[m] and c["benchmark"] in t[m]][-240:]
    # Eurostat has a few gaps (Greece misses a month), so accept up to a year missing from the 240-month window.
    if len(months) < 228:
        raise ValueError(f"only {len(months)} months for the 20-year average")
    avg = sum((t[m][c["geo"]] - t[m][c["benchmark"]]) * 100 for m in months) / len(months)
    label = lambda m: dt.date(int(m[:4]), int(m[5:7]), 1).strftime("%b %Y")
    gap = f", {len(months)} months with data" if len(months) < 240 else ""
    return round(avg, 1), f"{label(months[0])} to {label(months[-1])}{gap}"


def build_fiscal(c, prev=None):
    g, start = c["geo"], c["fiscal_start"]
    nfa = eurostat("gov_10q_ggnfa", [("geo", g), ("sector", "S13"), ("unit", "MIO_EUR"), ("s_adj", "NSA"),
                                     ("na_item", "B9"), ("na_item", "D41PAY"), ("sinceTimePeriod", start)])
    gdp = eurostat("namq_10_gdp", [("geo", g), ("unit", "CP_MEUR"), ("s_adj", "NSA"), ("na_item", "B1GQ"), ("sinceTimePeriod", start)])
    debt = eurostat("gov_10q_ggdebt", [("geo", g), ("sector", "S13"), ("unit", "PC_GDP"), ("na_item", "GD"), ("sinceTimePeriod", start)])
    b9 = {x["time"]: x["value"] for x in nfa if x["na_item"] == "B9"}
    it = {x["time"]: x["value"] for x in nfa if x["na_item"] == "D41PAY"}
    y = {x["time"]: x["value"] for x in gdp}
    d = {x["time"]: x["value"] for x in debt}
    qs = sorted(y)
    rows = []
    for i in range(3, len(qs)):
        w = qs[i - 3:i + 1]
        if any(q not in b9 or q not in it for q in w):
            continue
        s = sum(y[q] for q in w)
        bal = sum(b9[q] for q in w) / s * 100
        intr = sum(it[q] for q in w) / s * 100
        rows.append([qs[i], fmt(bal, 2), fmt(intr, 2), fmt(bal + intr, 2), fmt(d.get(qs[i]), 1)])
    return rows


def build_gdp(c, prev=None):
    geos = [c["geo"], c["ea_geo_gdp"]]
    cells = eurostat("namq_10_gdp", [("geo", g) for g in geos] + [("unit", "CLV_PCH_PRE"), ("unit", "CLV_PCH_SM"), ("s_adj", "SCA"),
                                                                    ("na_item", "B1GQ"), ("sinceTimePeriod", c["gdp_start"])])
    t = pivot(cells, "time", lambda x: (x["geo"], x["unit"]))
    rows = []
    for q in sorted(t):
        r = t[q]
        if r.get((c["geo"], "CLV_PCH_PRE")) is None:
            continue
        rows.append([q, fmt(r.get((c["geo"], "CLV_PCH_PRE")), 1), fmt(r.get((c["geo"], "CLV_PCH_SM")), 1),
                     fmt(r.get((geos[1], "CLV_PCH_PRE")), 1), fmt(r.get((geos[1], "CLV_PCH_SM")), 1)])
    return rows


def build_households(c, prev=None):
    """Quarterly household and labour-market readings for the country and the euro area, seasonally and calendar
    adjusted. Household final consumption in volume, % on the previous quarter (namq_10_gdp P31_S14). Real gross
    disposable income of households per head, % on the previous quarter, and its change on a year earlier worked out
    from the 2010=100 index, and the gross household saving rate (nasq_10_ki, households and non-profit institutions).
    Employment in persons, domestic concept, % on the previous quarter and year (namq_10_pe). House prices, all
    dwellings, % on a year earlier (prc_hpi_q, not seasonally adjusted)."""
    g, ea, start = c["geo"], c.get("ea_geo_households", "EA21"), c["gdp_start"]
    geos = [("geo", g), ("geo", ea)]
    t = {}

    def put(cells, col, keep=lambda x: True):
        for x in cells:
            if keep(x):
                t.setdefault(x["time"], {})[(col, "home" if x["geo"] == g else "EA")] = x["value"]
    put(eurostat("namq_10_gdp", geos + [("unit", "CLV_PCH_PRE"), ("s_adj", "SCA"), ("na_item", "P31_S14"), ("sinceTimePeriod", start)]), "cons")
    ki = eurostat("nasq_10_ki", geos + [("unit", "PC"), ("s_adj", "SCA"), ("sector", "S14_S15"), ("na_item", "B6G_R_HAB_GR"),
                                        ("na_item", "B6G_R_HAB_2010"), ("na_item", "SRG_S14_S15"), ("sinceTimePeriod", start)])
    put(ki, "rhdi", lambda x: x["na_item"] == "B6G_R_HAB_GR")
    put(ki, "saving", lambda x: x["na_item"] == "SRG_S14_S15")
    put(ki, "rhdi_ix", lambda x: x["na_item"] == "B6G_R_HAB_2010")
    # some countries (Greece) publish employment only seasonally adjusted, without calendar adjustment
    pe = eurostat("namq_10_pe", geos + [("unit", "PCH_PRE_PER"), ("unit", "PCH_SM_PER"), ("s_adj", "SCA"), ("s_adj", "SA"), ("na_item", "EMP_DC"), ("sinceTimePeriod", start)])
    sca = {(x["geo"], x["unit"]) for x in pe if x["s_adj"] == "SCA"}
    pe = [x for x in pe if x["s_adj"] == "SCA" or (x["geo"], x["unit"]) not in sca]
    put(pe, "emp_qq", lambda x: x["unit"] == "PCH_PRE_PER")
    put(pe, "emp_yy", lambda x: x["unit"] == "PCH_SM_PER")
    put(eurostat("prc_hpi_q", geos + [("unit", "RCH_A"), ("purchase", "TOTAL"), ("sinceTimePeriod", start)]), "hpi")
    if c.get("hpi_ecb"):  # a country missing from Eurostat's house price index: its own index from the ECB, change on a year earlier
        flow, key = c["hpi_ecb"].split("/", 1)
        ix = {x["time"]: x["value"] for x in ecb(flow, key, f"{int(start[:4]) - 1}-Q1")}
        for q, v in ix.items():
            b = ix.get(f"{int(q[:4]) - 1}-{q[5:]}")
            if b:
                t.setdefault(q, {})[("hpi", "home")] = (v / b - 1) * 100
    for q, r in t.items():  # real income per head on a year earlier, from the index
        y, n = int(q[:4]), q[5:]
        before = t.get(f"{y - 1}-{n}", {})
        for side in ("home", "EA"):
            a, b = r.get(("rhdi_ix", side)), before.get(("rhdi_ix", side))
            if a is not None and b:
                r[("rhdi_yy", side)] = (a / b - 1) * 100
    cols = [("cons", 1), ("rhdi", 2), ("rhdi_yy", 1), ("saving", 1), ("emp_qq", 1), ("emp_yy", 1), ("hpi", 1)]
    rows = []
    for q in sorted(t):
        vals = [fmt(t[q].get((k, side)), dp) for k, dp in cols for side in ("home", "EA")]
        if any(vals):
            rows.append([q] + vals)
    return rows


def build_contrib(c, prev=None):
    """Contributions to the country's real GDP growth on the previous quarter, in percentage points, by spending
    component (namq_10_gdp, unit CON_PPCH_PRE, seasonally and calendar adjusted): households and non-profit
    institutions, government, gross fixed capital formation, inventories and valuables, and net exports (exports plus
    imports, whose contribution Eurostat publishes as negative). The parts can differ from GDP growth by rounding."""
    items = {"B1GQ": "gdp", "P31_S14_S15": "households", "P3_S13": "government", "P51G": "investment", "P52_P53": "inventories", "P6": "exp", "P7": "imp"}
    cells = eurostat("namq_10_gdp", [("geo", c["geo"]), ("unit", "CON_PPCH_PRE"), ("s_adj", "SCA"), ("sinceTimePeriod", c["gdp_start"])]
                     + [("na_item", k) for k in items])
    t = {}
    for x in cells:
        t.setdefault(x["time"], {})[items[x["na_item"]]] = x["value"]
    rows = []
    for q in sorted(t):
        r = t[q]
        if r.get("gdp") is None:
            continue
        net = r["exp"] + r["imp"] if r.get("exp") is not None and r.get("imp") is not None else None
        rows.append([q, fmt(r.get("gdp"), 2), fmt(r.get("households"), 2), fmt(r.get("government"), 2), fmt(r.get("investment"), 2),
                     fmt(r.get("inventories"), 2), fmt(net, 2)])
    return rows


def build_macro(c, prev=None):
    g, ea, start = c["geo"], c["ea_geo_macro"], c["macro_start"]
    hicp = eurostat("prc_hicp_minr", [("geo", g), ("geo", ea), ("coicop18", "TOTAL"), ("unit", "RCH_A"), ("sinceTimePeriod", start)])
    une = eurostat("une_rt_m", [("geo", g), ("geo", ea), ("s_adj", "SA"), ("age", "TOTAL"), ("sex", "T"), ("unit", "PC_ACT"), ("sinceTimePeriod", start)])
    esi = eurostat("ei_bssi_m_r2", [("geo", g), ("geo", ea), ("indic", "BS-ESI-I"), ("s_adj", "SA"), ("sinceTimePeriod", start)])
    t = {}
    for name, cells in (("hicp", hicp), ("une", une), ("esi", esi)):
        for x in cells:
            t.setdefault(x["time"], {})[(name, "home" if x["geo"] == g else "EA")] = x["value"]
    cols = [("hicp", "home"), ("hicp", "EA"), ("une", "home"), ("une", "EA"), ("esi", "home"), ("esi", "EA")]
    return [[m] + [fmt(t[m].get(k), 1) for k in cols] for m in sorted(t)]


def build_holders(c, prev=None):
    area, start = c.get("ecb_geo", c["geo"]), c["holders_start"]
    a = ecb("QSA", f"Q.N.{area}.W2.S121+S12T+S12Q+S12P+S1M+S11+S13+S1.S13.N.A.LE.F3.T._Z.XDC._T.S.V.N._T", start)
    b = ecb("QSA", f"Q.N.{area}.W0+W1.S13.S1.N.L.LE.F3.T._Z.XDC._T.S.V.N._T", start)
    names = {("W2", "S121"): "bdi", ("W2", "S12T"): "banks", ("W2", "S12Q"): "insurers_pensions", ("W2", "S12P"): "funds_otherfin",
             ("W2", "S1M"): "households", ("W2", "S11"): "nfc", ("W2", "S13"): "gov", ("W2", "S1"): "domestic_total",
             ("W1", "S13"): "nonresidents", ("W0", "S13"): "total"}
    t = {}
    for x in a + b:
        parts = x["key"].split(".")
        col = names.get((parts[4], parts[5]))
        if col:
            t.setdefault(x["time"], {})[col] = x["value"] / 1000
    cols = HEADERS["holders_quarterly.csv"][1:]
    return [[q] + [fmt(t[q].get(k), 1) for k in cols] for q in sorted(t) if "total" in t[q]]


# ---------- polls from Wikipedia ----------
MONTHS = {m: i + 1 for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}


class _Tables(html.parser.HTMLParser):
    """Collects every wikitable as a grid of cells ({text, links, colspan, rowspan}) together with the most recent
    four-digit year heading (h2 to h5) seen before the table."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.year, self.heading, self.stack = [], None, None, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("h2", "h3", "h4", "h5"):
            self.heading = ""
        if tag == "table" and "wikitable" in (a.get("class") or ""):
            self.stack.append({"year": self.year, "rows": [], "row": None, "cell": None, "skip": 0})
            return
        if not self.stack:
            return
        t = self.stack[-1]
        if tag == "table":
            t["skip"] += 1  # a table nested in a cell, such as a collapsed list of others
        elif t["skip"]:
            return
        elif tag == "tr":
            t["row"] = []
        elif tag in ("td", "th") and t["row"] is not None:
            t["cell"] = {"tag": tag, "text": "", "links": [], "colspan": int(re.sub(r"\D", "", a.get("colspan") or "") or 1),
                         "rowspan": int(re.sub(r"\D", "", a.get("rowspan") or "") or 1)}
        elif tag == "a" and t["cell"] is not None:
            t["cell"]["links"].append(a.get("title") or "")
        elif tag in ("style", "sup") and t["cell"] is not None:
            t["cell"]["hide"] = t["cell"].get("hide", 0) + 1
        elif tag == "br" and t["cell"] is not None:
            t["cell"]["text"] += "\n"

    def handle_endtag(self, tag):
        if tag in ("h2", "h3", "h4", "h5") and self.heading is not None:
            m = re.fullmatch(r"\s*((?:19|20)\d\d)\s*(\([^)]*\))?\s*(\[edit\])?\s*", self.heading)
            if m:
                self.year = int(m.group(1))
            self.heading = None
        if not self.stack:
            return
        t = self.stack[-1]
        if tag == "table":
            if t["skip"]:
                t["skip"] -= 1
            else:
                self.tables.append(self.stack.pop())
        elif t["skip"]:
            return
        elif tag in ("style", "sup") and t["cell"] is not None and t["cell"].get("hide"):
            t["cell"]["hide"] -= 1
        elif tag in ("td", "th") and t["cell"] is not None and t["row"] is not None:
            t["row"].append(t["cell"])
            t["cell"] = None
        elif tag == "tr" and t["row"] is not None:
            t["rows"].append(t["row"])
            t["row"] = None

    def handle_data(self, data):
        if self.heading is not None:
            self.heading += data
        if self.stack and not self.stack[-1]["skip"]:
            cell = self.stack[-1]["cell"]
            if cell is not None and not cell.get("hide"):
                cell["text"] += data


def _grid(rows):
    """Expand rowspan and colspan so every row has one entry per column. A cell spanning several party columns
    (a joint list) is kept only once, in its first column, and marked as spanned in the others."""
    out, carry = [], {}
    for row in rows:
        line, col, cells = [], 0, list(row)
        while cells or carry.get(col):
            if carry.get(col):
                cell, left = carry[col]
                line.append(dict(cell, spanned=True))
                carry[col] = (cell, left - 1) if left > 1 else None
                col += 1
                continue
            cell = cells.pop(0)
            for k in range(cell["colspan"]):
                line.append(cell if k == 0 else dict(cell, spanned=True))
                if cell["rowspan"] > 1:
                    carry[col] = (cell, cell["rowspan"] - 1)
                col += 1
        out.append(line)
    return out


def _num(text):
    t = re.sub(r"\[[^\]]*\]", "", text.split("\n")[0]).strip().replace(",", ".")
    return float(t) if re.fullmatch(r"\d{1,2}(\.\d+)?", t) else None


def _end_date(text, year):
    """'2–7 Dec' -> 7 Dec, '30 Nov – 1 Dec' -> 1 Dec, in the table's year."""
    t = re.sub(r"\[[^\]]*\]", "", text).replace("\u2013", "-").replace("\u2014", "-")
    m = re.search(r"(\d{1,2})\s+([A-Z][a-z]{2})[a-z]*\.?(?:\s+((?:19|20)\d\d))?\s*$", t.strip())
    year = int(m.group(3)) if m and m.group(3) else year
    if not m or m.group(2) not in MONTHS:
        return None
    guess = not year
    if guess:
        year = dt.date.today().year
    try:
        d = dt.date(year, MONTHS[m.group(2)], int(m.group(1)))
    except ValueError:
        return None
    if guess and d > dt.date.today() + dt.timedelta(days=7):
        d = d.replace(year=year - 1)  # an article with no year headings yet: the most recent such date
    return d


def wiki_polls(c):
    """Individual national polls from the Wikipedia article in c['polls']['page'], as
    (end date, firm, {party id or 'CSX'/'CDX': share}) and the article's revision id."""
    pages = c["polls"].get("pages") or [{"page": c["polls"]["page"], "max_tables": c["polls"].get("max_tables", 99)}]
    polls, revid = [], None
    for pg in pages:
        got, revid = _wiki_poll_page(c, pg["page"], pg.get("max_tables", 99))
        polls += got
    return polls, revid


def _wiki_poll_page(c, page, max_tables):
    """The polls in one Wikipedia article, from its first max_tables tables that hold the required parties."""
    q = urllib.parse.urlencode({"action": "parse", "page": page, "prop": "text|revid", "format": "json",
                                "formatversion": "2", "redirects": "1"})
    j = json.loads(http_get(WIKI_API + "?" + q, headers={"User-Agent": WIKI_UA}))["parse"]
    p = _Tables()
    p.feed(j["text"])
    by_title = c["polls"]["columns"]
    polls, used = [], 0
    for t in p.tables:
        if used >= max_tables:
            break  # later tables hold hypothetical scenarios
        grid = _grid(t["rows"])
        head = next((r for r in grid if any("Fieldwork" in x["text"] for x in r)), None)
        if head is None:
            continue
        cols = {}
        for i, h in enumerate(head):
            pid = next((by_title[l] for l in h["links"] if l in by_title), None)
            label = re.sub(r"\[[^\]]*\]", "", h["text"]).strip()
            if pid is None and label in ("CSX", "CDX"):
                pid = label
            if pid and pid not in cols.values():
                cols[i] = pid
        if not set(c["polls"].get("require", ["fdi", "pd"])) <= set(cols.values()):
            continue
        if len(grid) - grid.index(head) - 1 < c["polls"].get("min_rows", 0):
            continue  # a small table of hypothetical scenarios
        used += 1
        firm_i = next(i for i, h in enumerate(head) if "Polling firm" in h["text"])
        date_i = next(i for i, h in enumerate(head) if "Fieldwork" in h["text"])
        for r in grid[grid.index(head) + 1:]:
            if len(r) < len(head) or r[date_i]["tag"] != "td" or r[firm_i].get("spanned") or r[firm_i]["colspan"] > 3:
                continue
            firm = r[firm_i]["text"].strip()
            if not firm or "election" in firm.lower():
                continue
            end = _end_date(r[date_i]["text"], t["year"])
            if end is None:
                continue
            vals = {pid: _num(r[i]["text"]) for i, pid in cols.items() if not r[i].get("spanned") and r[i]["colspan"] == 1}
            vals = {k: v for k, v in vals.items() if v is not None}
            if all(k in vals for k in c["polls"].get("require", ["fdi", "pd"])):
                polls.append((end, firm, vals))
    return polls, j.get("revid")


def build_polls_monthly(c, prev=None):
    """Simple monthly means of the national polls on Wikipedia, by the month fieldwork ended, from c['polls']['start']."""
    polls, _ = wiki_polls(c)
    start = c["polls"]["start"]
    names = c["polls"].get("monthly", DEFAULT_COUNTRY["polls"]["monthly"])
    months = {}
    for end, _, vals in polls:
        m = end.strftime("%Y-%m")
        if m >= start:
            months.setdefault(m, []).append(vals)
    rows = []
    for m in sorted(months):
        ps = months[m]
        row = [m, str(len(ps))]
        for col, pid in names.items():
            xs = [v[pid] for v in ps if pid in v]
            row.append(fmt(sum(xs) / len(xs), 1) if xs else "")
        rows.append(row)
    if len(rows) < 6 or any(not (10 <= float(r[2]) <= 50) for r in rows if r[2]):
        raise RuntimeError("implausible poll averages, kept the previous copy")
    return rows


def build_poll_latest(c, prev=None):
    """Average share of every list over the polls whose fieldwork ended in the last c['polls']['window_days'] days
    before the newest poll, in the order the lists appear on Wikipedia. Feeds the seat projection."""
    polls, revid = wiki_polls(c)
    if not polls:
        raise RuntimeError("no polls found")
    newest = max(p[0] for p in polls)
    first = newest - dt.timedelta(days=c["polls"]["window_days"])
    recent = [p for p in polls if p[0] > first]
    order = [pid for pid in c["polls"]["columns"].values() if pid not in ("CSX", "CDX")]
    url = "https://en.wikipedia.org/w/index.php?oldid=" + str(revid) if revid else "https://en.wikipedia.org/wiki/" + (c["polls"].get("page") or c["polls"]["pages"][-1]["page"])
    span = f"{(first + dt.timedelta(days=1)).day} {first + dt.timedelta(days=1):%b}–{newest.day} {newest:%b %Y}"
    rows = []
    for pid in dict.fromkeys(order):
        xs = [v[pid] for _, _, v in recent if pid in v]
        if xs:
            rows.append([newest.isoformat(), pid, fmt(sum(xs) / len(xs), 1), str(len(xs)),
                         f"average of {len(recent)} polls listed on Wikipedia, {span}", url])
    total = sum(float(r[2]) for r in rows)
    if len(recent) < 5 or not (80 <= total <= 105) or not any(r[1] == c["polls"].get("require", ["fdi"])[0] for r in rows):
        raise RuntimeError(f"implausible latest average ({len(recent)} polls, total {total:.1f}), kept the previous copy")
    return rows


# Which Eurostat euro-indicator releases update which chart: patterns matched against the event titles of
# Eurostat's release calendar (an iCalendar file), with patterns that rule an event out.
RELEASES = {
    "gdp": {"match": [r"\bGDP\b"], "exclude": []},
    "hicp": {"match": [r"inflation|HICP"], "exclude": [r"flash"]},
    "unemp": {"match": [r"unemployment"], "exclude": []},
    "esi": {"match": [r"sentiment"], "exclude": []},
    "deficit": {"match": [r"deficit"], "exclude": [r"annual"]},
    "debt": {"match": [r"government debt"], "exclude": [r"annual"]},
}


def ics_events(text):
    """(start as a datetime in Luxembourg time, title) of every event in an iCalendar file."""
    lines = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]  # folded line
        else:
            lines.append(raw)
    out, ev = [], None
    for line in lines:
        if line == "BEGIN:VEVENT":
            ev = {}
        elif line == "END:VEVENT" and ev is not None:
            m = re.match(r"(\d{8})(?:T(\d{4}))?", ev.get("DTSTART", ""))
            if m and ev.get("SUMMARY"):
                when = dt.datetime.strptime(m.group(1) + (m.group(2) or "2359"), "%Y%m%d%H%M")
                if ev.get("DTSTART_UTC"):
                    when += dt.timedelta(hours=1 if when.month in (1, 2, 3, 11, 12) else 2)  # rough CET/CEST
                title = ev["SUMMARY"].replace("\\,", ",").replace("\\;", ";").replace("\\n", " ").strip()
                out.append((when, title))
            ev = None
        elif ev is not None and ":" in line:
            key, val = line.split(":", 1)
            name = key.split(";")[0].upper()
            if name in ("DTSTART", "SUMMARY") and name not in ev:
                ev[name] = val.strip()
                if name == "DTSTART" and val.strip().endswith("Z"):
                    ev["DTSTART_UTC"] = True
    return out


def build_releases(c, prev=None):
    """Next scheduled Eurostat release for each chart, from Eurostat's euro-indicators release calendar."""
    events = ics_events(http_get(EUROSTAT_ICS))
    now = dt.datetime.utcnow() + dt.timedelta(hours=1)
    log.info("Eurostat calendar: %d events up to %s, all titles: %s", len(events), max(w for w, _ in events).date(),
             " | ".join(sorted({t for _, t in events}))[:3000])
    rows = []
    for chart, rule in (c.get("releases") or RELEASES).items():
        hits = sorted((w, t) for w, t in events if w >= now and any(re.search(x, t, re.I) for x in rule["match"])
                      and not any(re.search(x, t, re.I) for x in rule.get("exclude", [])))
        if hits:
            rows.append([chart, hits[0][0].strftime("%Y-%m-%d"), hits[0][1]])
    log.info("next releases: %s", "; ".join(f"{r[0]} {r[1]} ({r[2]})" for r in rows))
    if not rows:
        raise RuntimeError("no matching releases in the Eurostat calendar")
    return rows


BUILDERS = {"yields_monthly.csv": build_yields, "yields_daily.csv": build_yields_daily, "ftsemib_daily.csv": build_index_daily, "equity_daily.csv": build_equity_daily, "athex_daily.csv": build_athex_daily, "ibex_daily.csv": build_ibex_daily, "curve_daily.csv": build_curve_daily, "curve_monthly.csv": build_curve_monthly, "spreads_daily.csv": build_spreads_daily, "gdp_usd.csv": build_gdp_usd, "polls_monthly.csv": build_polls_monthly, "poll_latest.csv": build_poll_latest, "fiscal_quarterly.csv": build_fiscal, "gdp_quarterly.csv": build_gdp,
            "macro_monthly.csv": build_macro, "households_quarterly.csv": build_households, "contrib_quarterly.csv": build_contrib, "holders_quarterly.csv": build_holders, "releases.csv": build_releases}


# ---------------------------------------------------------------- files and checks
def csv_text(header, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def parse(name, text, c=None):
    """Parse and check a dataset file; return rows (dicts for CSV, objects for JSON) or raise."""
    if name.endswith(".json"):
        data = json.loads(text)
        if not isinstance(data, list) or not data or not all(isinstance(r, dict) for r in data):
            raise ValueError("expected a non-empty JSON array of objects")
        return data
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames != header(name, c):
        raise ValueError(f"unexpected columns {reader.fieldnames}")
    rows = list(reader)
    if len(rows) < 3:
        raise ValueError("too few rows")
    for r in rows:
        for k, v in r.items():
            if k not in ("month", "quarter", "date", "iso", "country", "party_id", "source", "url", "chart", "release") and not k.endswith("_src") and v not in ("", None):
                float(v)
    return rows


def last_period(name, rows):
    if name.endswith(".csv"):
        col = "date" if name == "releases.csv" else header(name)[0]
        return max(r[col] for r in rows)
    keys = [r.get("date") or r.get("updated") or r.get("reviewed") or r.get("as_of") or "" for r in rows]
    return max(keys) if any(keys) else ""


def read(path):
    return path.read_text(encoding="utf-8") if path.exists() else None


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# ---------------------------------------------------------------- main steps
def pull_content(cfg, country, cache, offline, c=None):
    """Download Claude's content files into cache/<country>/content. Returns {name: status}."""
    base = (cfg.get("content_url") or "").strip()
    status = {}
    if not base or offline:
        return {n: "not downloaded" for n in content_files(c) + official_files(c)}
    base = base.replace("{country}", country)
    if not base.endswith("/"):
        base += "/"
    headers = {"Authorization": f"Bearer {cfg['github_token']}"} if cfg.get("github_token") else {}
    if "api.github.com" in base:  # GitHub contents API returns the raw file with this header
        headers.update({"Accept": "application/vnd.github.raw+json", "X-GitHub-Api-Version": "2022-11-28"})
    for name in content_files(c) + official_files(c):
        try:
            text = http_get(base + name, headers=headers, tries=2)
            parse(name, text, c)
            write(cache / "content" / name, text)
            status[name] = "downloaded"
        except Exception as e:
            status[name] = f"failed ({str(e)[:120]})"
            level = logging.WARNING if name in content_files(c) else logging.INFO
            log.log(level, "content %s: %s", name, status[name])
    return status


def official_files(c=None):
    return (c or {}).get("official", [f for f in OFFICIAL_FILES if f not in ("equity_daily.csv", "athex_daily.csv", "ibex_daily.csv", "curve_daily.csv", "curve_monthly.csv", "households_quarterly.csv", "contrib_quarterly.csv")])


def content_files(c=None):
    return (c or {}).get("content", CONTENT_FILES)


def fetch_official(c, cache, offline):
    status = {}
    for name, fn in BUILDERS.items():
        if name not in official_files(c):
            continue
        if offline:
            status[name] = "not downloaded"
            continue
        try:
            text = csv_text(header(name, c), fn(c, read(cache / "official" / name)))
            parse(name, text, c)
            write(cache / "official" / name, text)
            status[name] = "downloaded"
            log.info("official %s: ok", name)
        except Exception as e:
            status[name] = f"failed ({str(e)[:120]})"
            log.warning("official %s: %s", name, status[name])
    if not offline:
        try:
            log_digest(c, cache)
        except Exception as e:
            log.info("digest skipped: %s", str(e)[:80])
    if not offline and "yields_daily.csv" in official_files(c):
        try:
            check_athex_vs_etf(cache)
            check_daily_vs_monthly(c, cache)
        except Exception as e:
            log.info("daily vs monthly check skipped: %s", str(e)[:80])
    return status


def choose(name, cdir, cache, c=None):
    """Pick the freshest valid copy of a dataset. Returns (rows, origin, latest period)."""
    if name in OFFICIAL_FILES:
        candidates = [("Downloaded on this PC", cache / "official" / name), ("Claude content folder", cache / "content" / name),
                      ("Copy shipped with the app", cdir / "data" / name)]
    else:
        candidates = [("Claude content folder", cache / "content" / name), ("Copy shipped with the app", cdir / "content" / name)]
    best = None
    for origin, path in candidates:
        text = read(path)
        if text is None:
            continue
        try:
            rows = parse(name, text, c)
        except Exception as e:
            log.warning("ignoring %s (%s): %s", path, origin, e)
            continue
        lp = last_period(name, rows)
        if best is None or (name in OFFICIAL_FILES and lp > best[2]):
            best = (rows, origin, lp)
        if name not in OFFICIAL_FILES:
            break  # content: the newest download wins, then the shipped copy
    return best


def image_uri(path):
    """A picture from the country folder as a data: URL, so the page stays a single file."""
    if not path.exists():
        log.warning("background picture missing: %s", path)
        return "data:,"
    mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
            ".woff2": "font/woff2"}.get(path.suffix.lower(), "image/jpeg")
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def asset(cdir, name):
    """A picture or font: the country's own img folder first, then the shared web folder (fonts)."""
    own = cdir / "img" / name
    return own if own.exists() else ROOT / "web" / name


def attach_pictures(cdir, parties):
    """Put the user's own leader photos and party logos, if any, into the party rows as data: URLs.

    countries/<country>/img/people/<id>.jpg|png|webp and img/logos/<id>.jpg|png|webp, where id is the party id."""
    for r in parties or []:
        pid = str(r.get("id", ""))
        if not re.fullmatch(r"[a-z0-9_-]+", pid):
            continue
        for field, folder in (("photo", "people"), ("logo", "logos")):
            for ext in (".jpg", ".jpeg", ".png", ".webp"):
                f = cdir / "img" / folder / (pid + ext)
                if f.exists():
                    r[field] = image_uri(f)
                    break


def build_page(cdir, c, datasets, origins, out_path):
    page = (cdir / "page.html").read_text(encoding="utf-8")
    app = (cdir / "app.js").read_text(encoding="utf-8")
    web = ROOT / "web"
    now = dt.datetime.now()
    today = now.date()
    trs = []
    meta = dict(META)
    meta.update({k: tuple(v) for k, v in (c.get("meta") or {}).items()})
    for key, (title, src, link) in meta.items():
        if key not in origins:
            continue
        origin, lp = origins.get(key, ("missing", ""))
        stale = ""
        if key == "narrative":
            upd = max((r.get("updated", "") for r in datasets.get(key) or []), default="")
            try:
                if (today - dt.date.fromisoformat(upd)).days > 4:
                    stale = " stale"
            except ValueError:
                pass
        src_html = f'<a href="{html.escape(link)}" target="_blank" rel="noopener">{html.escape(src)}</a>' if link else html.escape(src)
        trs.append(f"<tr><td>{html.escape(title)}</td><td>{src_html}</td><td class='{stale.strip()}'>{html.escape(lp)}</td><td>{html.escape(origin)}</td></tr>")
    table = ("<table><thead><tr><th>Data</th><th>Source</th><th>Latest</th><th>Copy used</th></tr></thead><tbody>"
             + "".join(trs) + "</tbody></table>")
    page = page.replace("%%BUILT%%", html.escape(now.strftime("%d %b %Y %H:%M"))).replace("%%SOURCES%%", table)
    page = re.sub(r"%%IMG:((?:[\w-]+/)?[\w.-]+)%%", lambda m: image_uri(asset(cdir, m.group(1))), page)
    blob = json.dumps(datasets, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(c['title'])}</title>
<style>{(web / 'theme.css').read_text(encoding='utf-8')}</style></head>
<body><div id="dash-root">
{page}
</div>
<script id="dash-data" type="application/json">{blob}</script>
<script>{(web / 'd3.v7.min.js').read_text(encoding='utf-8')}</script>
<script>{(web / 'shim.js').read_text(encoding='utf-8')}</script>
<script>{app}</script>
<script>dash._start();</script>
</body></html>
"""
    write(out_path, doc)


def run_country(cfg, country, offline, open_page):
    cdir = ROOT / "countries" / country
    c = json.loads((cdir / "country.json").read_text(encoding="utf-8"))
    c["_dir"] = str(cdir)
    cache = ROOT / "cache" / country
    log.info("=== %s", c["name"])
    pull_content(cfg, country, cache, offline, c)
    fetch_official(c, cache, offline)
    datasets, origins = {}, {}
    for name in official_files(c) + content_files(c):
        key = name.rsplit(".", 1)[0]
        best = choose(name, cdir, cache, c)
        if best is None:
            datasets[key] = None
            origins[key] = ("missing", "")
            log.error("%s: no usable copy", name)
            continue
        datasets[key], origin, lp = best
        origins[key] = (origin, lp)
    # Recompute the long-run average spread from Eurostat when possible.
    if not offline and datasets.get("reference"):
        try:
            avg, period = spread_20y_average(c)
            for r in datasets["reference"]:
                if r.get("key") == c["spread_avg_key"]:
                    r.update(value=avg, period=period, source="Eurostat irt_lt_mcby_m, computed on this PC")
            log.info("20-year average spread: %s bp (%s)", avg, period)
        except Exception as e:
            log.warning("20-year average not recomputed: %s", e)
    attach_pictures(cdir, datasets.get("parties"))
    out = ROOT / "output" / c["output"]
    build_page(cdir, c, datasets, origins, out)
    log.info("page written: %s", out)
    if open_page:
        webbrowser.open(out.as_uri())
    return out


def build_front(cfg):
    """The front page that lists the countries, written to output/index.html with each country's page under
    output/site/<country>/index.html, ready to publish as a static site."""
    web = ROOT / "web"
    cards = []
    for country in cfg.get("countries", ["italy"]):
        cdir = ROOT / "countries" / country
        c = json.loads((cdir / "country.json").read_text(encoding="utf-8"))
        status = c.get("status", "")
        cards.append(f'<a class="card" href="{html.escape(country)}/"><span class="n">{html.escape(c["name"])}</span>'
                     f'<span class="d">{html.escape(c.get("blurb", ""))}</span>'
                     + (f'<span class="s">{html.escape(status)}</span>' if status else "") + "</a>")
    fonts = "".join(
        f'@font-face{{font-family:"{fam}";font-weight:{w};font-display:swap;src:url({image_uri(web / "fonts" / f)}) format("woff2")}}'
        for fam, w, f in [("Source Serif 4", 600, "source-serif-4-latin-600-normal.woff2"),
                          ("IBM Plex Sans", 400, "ibm-plex-sans-latin-400-normal.woff2"),
                          ("IBM Plex Sans", 600, "ibm-plex-sans-latin-600-normal.woff2")])
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Country risk monitor</title>
<style>{(web / 'theme.css').read_text(encoding='utf-8')}
{fonts}
body{{font-family:"IBM Plex Sans",system-ui,sans-serif;color:var(--color-fg);background:var(--color-bg)}}
main{{max-width:880px;margin:0 auto;padding:56px 20px}}
h1{{font-family:"Source Serif 4",Georgia,serif;font-weight:600;font-size:clamp(30px,4vw,44px);margin:0 0 8px}}
p.lede{{color:var(--color-fg-muted);margin:0 0 32px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:16px}}
.card{{display:flex;flex-direction:column;gap:6px;padding:20px;border:1px solid var(--color-border-line);border-radius:10px;background:var(--color-panel);color:inherit;text-decoration:none}}
.card:hover{{border-color:var(--color-fg-muted)}}
.card .n{{font-family:"Source Serif 4",Georgia,serif;font-weight:600;font-size:24px}}
.card .d{{color:var(--color-fg-muted);font-size:14px;line-height:1.45}}
.card .s{{font-size:12px;color:var(--color-fg-muted);border-top:1px solid var(--color-border-line);padding-top:8px;margin-top:4px}}
</style></head>
<body><main><h1>Country risk monitor</h1><p class="lede">Sovereign and country risk dashboards. Choose a country.</p>
<div class="grid">{"".join(cards)}</div></main></body></html>
"""
    write(ROOT / "output" / "index.html", doc)
    return ROOT / "output" / "index.html"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--open", action="store_true", help="open the page when done")
    ap.add_argument("--offline", action="store_true", help="skip downloads and rebuild from saved copies")
    ap.add_argument("--country", help="only this country folder, e.g. italy")
    args = ap.parse_args()
    (ROOT / "output").mkdir(exist_ok=True)
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(ROOT / "output" / "update.log", encoding="utf-8"), logging.StreamHandler(sys.stdout)])
    cfg_path = ROOT / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    countries = [args.country] if args.country else cfg.get("countries", ["italy"])
    ok = True
    for country in countries:
        try:
            run_country(cfg, country, args.offline, args.open)
        except Exception:
            ok = False
            log.exception("%s failed", country)
    if not args.country:
        try:
            log.info("front page written: %s", build_front(cfg))
        except Exception:
            ok = False
            log.exception("front page failed")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
