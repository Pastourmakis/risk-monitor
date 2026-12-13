"""Offline tests for update.py. Network calls are replaced by fixtures built from real
API response shapes, so the parsing and arithmetic are checked end to end.
Run:  python -m unittest discover -s tests
"""
import csv
import datetime as dt
import io
import itertools
import json
import shutil
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path.insert(0, str(APP))
import update  # noqa: E402

SEED_DATA = APP / "countries" / "italy" / "data"
FIX = HERE / "fixtures"


def read_csv(path):
    return list(csv.DictReader(io.StringIO(path.read_text())))


def jsonstat(dims, cells):
    """Build a Eurostat JSON-stat response. dims: ordered {name: [codes]}; cells: {tuple(codes): value}."""
    ids = list(dims)
    size = [len(dims[d]) for d in ids]
    value = {}
    for combo, v in cells.items():
        n = 0
        for d, code in zip(ids, combo):
            n = n * len(dims[d]) + dims[d].index(code)
        value[str(n)] = v
    return json.dumps({"version": "2.0", "class": "dataset", "id": ids, "size": size, "value": value,
                       "dimension": {d: {"category": {"index": {c: i for i, c in enumerate(dims[d])}}} for d in ids}})


def months_back(last, n):
    y, m = int(last[:4]), int(last[5:7])
    out = []
    for _ in range(n):
        out.append(f"{y}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


class FakeNet:
    """Answers update.http_get from the seed CSVs, reshaped into the real API formats."""

    def __init__(self, content=None):
        self.content = content or {}
        self.calls = []
        self.yields = read_csv(SEED_DATA / "yields_monthly.csv")
        self.gdp = read_csv(SEED_DATA / "gdp_quarterly.csv")
        self.macro = read_csv(SEED_DATA / "macro_monthly.csv")
        self.holders = read_csv(SEED_DATA / "holders_quarterly.csv")
        daily = read_csv(SEED_DATA / "yields_daily.csv")
        self.btp = {r["date"]: r["btp10y"] for r in daily if r["btp10y"]}
        self.bund = {r["date"]: r["bund10y"] for r in daily if r["bund10y"]}
        # Banca d'Italia's table runs to the end of the last published month, one row per calendar day
        end = dt.date(2026, 10, 31)
        self.bdi_days = [(end - dt.timedelta(days=i)).isoformat() for i in range(2500)]
        # synthetic raw fiscal series: GDP 500 a quarter, B9 and D41PAY chosen per quarter
        self.fq = [f"{y}-Q{q}" for y in range(2014, 2027) for q in range(1, 5)][:-2]
        self.b9 = {q: -10.0 - (i % 5) for i, q in enumerate(self.fq)}
        self.d41 = {q: 20.0 + (i % 3) for i, q in enumerate(self.fq)}
        self.debt = {q: 130.0 + i * 0.2 for i, q in enumerate(self.fq)}

    def __call__(self, url, headers=None, timeout=60, tries=3, data=None):
        self.calls.append(url)
        if url.startswith("https://content.test/"):
            name = url.rsplit("/", 1)[1]
            if name in self.content:
                return self.content[name]
            raise RuntimeError("404")
        parsed = urllib.parse.urlparse(url)
        q = urllib.parse.parse_qs(parsed.query)
        if parsed.netloc == "data-api.ecb.europa.eu":
            return self.ecb(parsed.path)
        if parsed.netloc == "infostat.bancaditalia.it":
            return self.bdi(urllib.parse.parse_qs(data.decode()))
        if parsed.netloc == "api.statistiken.bundesbank.de":
            return self.bbk(q["startPeriod"][0])
        if parsed.netloc == "charts.borsaitaliana.it":
            return self.borsa(json.loads(data.decode()))
        if parsed.netloc == "borsaitaliana.teleborsa.it":
            return (FIX / "teleborsa_spread_sample.html").read_text()
        if parsed.netloc == "en.wikipedia.org":
            return json.dumps({"parse": {"title": "Opinion polling", "revid": 1, "text": (FIX / "wiki_polls_sample.html").read_text()}})
        if parsed.netloc == "www.imf.org":
            return (FIX / "imf_ngdpd_sample.json").read_text()
        ds = parsed.path.rsplit("/", 1)[1]
        return getattr(self, ds)(q)

    # --- Eurostat datasets
    def irt_lt_mcby_m(self, q):
        geos = q["geo"]
        if "lastTimePeriod" in q:  # 20-year window: synthetic constant spread of 150 bp
            ms = months_back("2026-10", int(q["lastTimePeriod"][0]))
            cells = {("M", "MCBY", g, m): (3.5 if g == "IT" else 2.0) for g in geos for m in ms}
            return jsonstat({"freq": ["M"], "int_rt": ["MCBY"], "geo": sorted(geos), "time": ms}, cells)
        ms = [r["month"] for r in self.yields]
        cells = {("M", "MCBY", g, r["month"]): float(r[g]) for r in self.yields for g in geos if r[g] != ""}
        return jsonstat({"freq": ["M"], "int_rt": ["MCBY"], "geo": sorted(geos), "time": ms}, cells)

    def namq_10_gdp(self, q):
        if q["unit"] == ["CP_MEUR"]:
            cells = {("Q", "CP_MEUR", "NSA", "B1GQ", "IT", t): 500.0 for t in self.fq}
            return jsonstat({"freq": ["Q"], "unit": ["CP_MEUR"], "s_adj": ["NSA"], "na_item": ["B1GQ"], "geo": ["IT"], "time": self.fq}, cells)
        qs = [r["quarter"] for r in self.gdp]
        cells = {}
        for r in self.gdp:
            for geo, col in (("IT", "IT"), ("EA20", "EA")):
                cells[("Q", "CLV_PCH_PRE", "SCA", "B1GQ", geo, r["quarter"])] = float(r[f"gdp_qq_{col}"])
                cells[("Q", "CLV_PCH_SM", "SCA", "B1GQ", geo, r["quarter"])] = float(r[f"gdp_yy_{col}"])
        return jsonstat({"freq": ["Q"], "unit": ["CLV_PCH_PRE", "CLV_PCH_SM"], "s_adj": ["SCA"], "na_item": ["B1GQ"], "geo": ["EA20", "IT"], "time": qs}, cells)

    def gov_10q_ggnfa(self, q):
        cells = {}
        for t in self.fq:
            cells[("Q", "MIO_EUR", "NSA", "S13", "B9", "IT", t)] = self.b9[t]
            cells[("Q", "MIO_EUR", "NSA", "S13", "D41PAY", "IT", t)] = self.d41[t]
        return jsonstat({"freq": ["Q"], "unit": ["MIO_EUR"], "s_adj": ["NSA"], "sector": ["S13"], "na_item": ["B9", "D41PAY"], "geo": ["IT"], "time": self.fq}, cells)

    def gov_10q_ggdebt(self, q):
        cells = {("Q", "PC_GDP", "S13", "GD", "IT", t): self.debt[t] for t in self.fq}
        return jsonstat({"freq": ["Q"], "unit": ["PC_GDP"], "sector": ["S13"], "na_item": ["GD"], "geo": ["IT"], "time": self.fq}, cells)

    def _macro(self, dims_prefix, col):
        ms = [r["month"] for r in self.macro]
        cells = {}
        for r in self.macro:
            for geo, suf in (("IT", "IT"), ("EA21", "EA")):
                if r[f"{col}_{suf}"] != "":
                    cells[tuple(v[0] for v in dims_prefix.values()) + (geo, r["month"])] = float(r[f"{col}_{suf}"])
        return jsonstat({**dims_prefix, "geo": ["EA21", "IT"], "time": ms}, cells)

    def prc_hicp_minr(self, q):
        return self._macro({"freq": ["M"], "unit": ["RCH_A"], "coicop18": ["TOTAL"]}, "hicp_yy")

    def une_rt_m(self, q):
        return self._macro({"freq": ["M"], "s_adj": ["SA"], "age": ["TOTAL"], "unit": ["PC_ACT"], "sex": ["T"]}, "unemp")

    def ei_bssi_m_r2(self, q):
        return self._macro({"freq": ["M"], "indic": ["BS-ESI-I"], "s_adj": ["SA"]}, "esi")

    # --- Banca d'Italia: pages of 30 calendar days, newest first, as the real service answers
    def bdi(self, form):
        table = json.loads(form["TABLEREQUEST"][0])
        start = table["rowsPageIndex"] if form.get("keepTableRequest") == ["true"] else 0  # the real service ignores paging without it
        obs = []
        for day in self.bdi_days[start:start + table["rowsPerPage"]]:
            for code in ("020.922.0.EUR.203", "020.922.0.EUR.205", "020.922.0.EUR.210", "020.922.0.EUR.230", "035A.922.0.EUR.9", "001A.922.0.EUR.9"):
                ssid = f"MFN_BMK.D.{code}/BMK0200"
                v = {"CUBEID": ssid, "DATA_OSS": day + " 00:00:00", "SSID": ssid}
                if code != "001A.922.0.EUR.9":
                    v["VALORE"] = self.btp.get(day, "null") if code.endswith("210") else "null"
                obs.append({"values": v})
        return json.dumps({"TABLEDATA": {"result": {"observations": obs, "columnCount": 6, "rowCount": 30}}})

    # --- Bundesbank: the real header lines, then one row per calendar day
    def bbk(self, start):
        lines = (FIX / "bbk_zar_sample.csv").read_text().splitlines()[:8]
        day, end = dt.date.fromisoformat(start), dt.date(2026, 12, 4)
        while day <= end:
            d = day.isoformat()
            lines.append(f"{d},{self.bund[d]}," if d in self.bund else f"{d},.,No value available")
            day += dt.timedelta(days=1)
        return "\n".join(lines) + "\n"

    # --- Borsa Italiana: [ms, close, open, high, low, close], with the previous close repeated on a holiday
    def borsa(self, body):
        if body["request"]["Key"].endswith(".MOT"):  # benchmark BTP closes, as the real service answers
            days = [("2026-12-03", 97.94), ("2026-12-04", 98.51), ("2026-12-07", 98.58)]
            return json.dumps({"d": [[int(dt.datetime.fromisoformat(d + "T00:00:00+00:00").timestamp() * 1000), p, p, p, p, p] for d, p in days]})
        assert body["request"]["Key"] == "FTSEMIB.IDX"
        rows = read_csv(SEED_DATA / "ftsemib_daily.csv")
        out = [[1636934400000, 27000.0, 27000.0, 27100.0, 26900.0, 27000.0]]  # before the start date
        for r in rows:
            ms = int(dt.datetime.fromisoformat(r["date"] + "T00:00:00+00:00").timestamp() * 1000)
            v = float(r["ftsemib"])
            out.append([ms, v, v, v + 10, v - 10, v])
            if r["date"] == "2023-12-22":  # Christmas holidays, as the real service answers
                out += [[ms + k * 86400000, v, v, v, v, v] for k in (3, 4)]
        return json.dumps({"d": out})

    # --- ECB
    def ecb(self, path):
        real = (FIX / "ecb_qsa_sample.csv").read_text()
        header, template = real.splitlines()[0], real.splitlines()[1]
        cols = {"bdi": ("W2", "S121", "A", "S13"), "banks": ("W2", "S12T", "A", "S13"), "insurers_pensions": ("W2", "S12Q", "A", "S13"),
                "funds_otherfin": ("W2", "S12P", "A", "S13"), "households": ("W2", "S1M", "A", "S13"), "nfc": ("W2", "S11", "A", "S13"),
                "gov": ("W2", "S13", "A", "S13"), "domestic_total": ("W2", "S1", "A", "S13"), "nonresidents": ("W1", "S13", "L", "S1"),
                "total": ("W0", "S13", "L", "S1")}
        liab = ".L." in path
        lines = [header]
        for r in self.holders:
            for col, (area, sec, entry, cps) in cols.items():
                if (entry == "L") != liab:
                    continue
                key = f"QSA.Q.N.IT.{area}.{sec}.{cps}.N.{entry}.LE.F3.T._Z.XDC._T.S.V.N._T"
                fields = next(csv.reader([template]))
                fields[0], fields[4], fields[5], fields[6], fields[8] = key, area, sec, cps, entry
                fields[19], fields[20] = r["quarter"], str(round(float(r[col]) * 1000))
                buf = io.StringIO()
                csv.writer(buf, lineterminator="").writerow(fields)
                lines.append(buf.getvalue())
        return "\r\n".join(lines) + "\r\n"


class EurostatParser(unittest.TestCase):
    def test_real_response(self):
        text = (FIX / "eurostat_irt_sample.json").read_text()
        orig = update.http_get
        update.http_get = lambda *a, **k: text
        try:
            cells = update.eurostat("irt_lt_mcby_m", [("geo", "IT"), ("geo", "DE")])
        finally:
            update.http_get = orig
        got = {(c["geo"], c["time"]): c["value"] for c in cells}
        self.assertEqual(got, {("DE", "2026-09"): 3.473, ("DE", "2026-10"): 3.416, ("IT", "2026-09"): 4.362, ("IT", "2026-10"): 4.68})


class Pictures(unittest.TestCase):
    def test_attach(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "img" / "people").mkdir(parents=True)
        (tmp / "img" / "people" / "fdi.png").write_bytes(b"\x89PNG fake")
        rows = [{"id": "fdi", "photo": None, "logo": None}, {"id": "pd", "photo": None, "logo": None}, {"id": "../x"}]
        update.attach_pictures(tmp, rows)
        self.assertTrue(rows[0]["photo"].startswith("data:image/png;base64,"))
        self.assertIsNone(rows[0]["logo"])
        self.assertIsNone(rows[1]["photo"])


class BundWithoutBdI(unittest.TestCase):
    def test_bund_updates_when_bdi_fails(self):
        orig = update.http_get
        net = FakeNet()
        def no_bdi(url, *a, **k):
            if "bancaditalia" in url:
                raise RuntimeError("HTTP Error 500")
            return net(url, *a, **k)
        update.http_get = no_bdi
        try:
            c = json.loads((APP / "countries/italy/country.json").read_text())
            prev = "date,btp10y,bund10y,spread_bp\n" + "".join(f"2023-11-{d:02d},4.5,2.7,180.0\n" for d in range(1, 6))
            rows = update.build_yields_daily(c, prev)
        finally:
            update.http_get = orig
        self.assertEqual(rows[0][1], "4.500")  # BTP kept
        self.assertTrue(any(r[2] for r in rows))  # Bund filled from the Bundesbank


class BtpFromMot(unittest.TestCase):
    def test_yield_matches_press_closes(self):
        # Radiocor closing yields of the benchmark BTP 4% 1 Oct 2036 on these days: 4.30, 4.23, 4.21
        for day, px, press in [("2026-12-03", 97.94, 4.30), ("2026-12-04", 98.51, 4.23), ("2026-12-07", 98.58, 4.21)]:
            self.assertAlmostEqual(update.btp_yield(px, 4.0, dt.date(2036, 10, 1), dt.date.fromisoformat(day)), press, delta=0.015)

    def test_benchmark_yields_after_official_data(self):
        orig = update.http_get
        update.http_get = FakeNet()
        try:
            c = json.loads((APP / "countries/italy/country.json").read_text())
            got = update.mot_benchmark_yields(c, "2026-12-03")
        finally:
            update.http_get = orig
        self.assertEqual(sorted(got), ["2026-12-04", "2026-12-07"])


class Spreads(unittest.TestCase):
    def test_teleborsa(self):
        orig = update.http_get
        update.http_get = FakeNet()
        try:
            c = json.loads((APP / "countries/italy/country.json").read_text())
            rows = update.build_spreads_daily(c)
        finally:
            update.http_get = orig
        self.assertEqual(len(rows), 250)
        self.assertEqual(rows[0], ["2021-12-08", "100.50", "100.50", "100.50"])
        update.parse("spreads_daily.csv", update.csv_text(update.HEADERS["spreads_daily.csv"], rows))


class WikiPolls(unittest.TestCase):
    def setUp(self):
        self.orig = update.http_get
        update.http_get = FakeNet()
        self.c = json.loads((APP / "countries/italy/country.json").read_text())

    def tearDown(self):
        update.http_get = self.orig

    def test_reader(self):
        polls, rev = update.wiki_polls(self.c)
        got = {(p[0].isoformat(), p[1]): p[2] for p in polls}
        self.assertEqual(rev, 1)
        self.assertEqual(got[("2026-12-07", "SWG")], {"fdi": 28.4, "pd": 20.1, "lega": 5.8, "scn": 1.0, "CSX": 45.0, "CDX": 43.4})
        self.assertEqual(got[("2026-12-01", "EMG")]["lega"], 6.8)  # footnote dropped
        self.assertNotIn("scn", got[("2026-12-01", "EMG")])  # empty cell
        self.assertNotIn("lega", got[("2026-11-12", "Noto")])  # joint list spanning two columns
        self.assertIn(("2025-01-07", "EMG"), got)  # end date in the table's year
        self.assertFalse(any("election" in k[1] for k in got))
        self.assertEqual(len(polls), 4)  # the note row is skipped

    def test_too_few_polls_is_refused(self):
        with self.assertRaises(RuntimeError):
            update.build_poll_latest(self.c)
        with self.assertRaises(RuntimeError):
            update.build_polls_monthly(self.c)


class DailyParsers(unittest.TestCase):
    """Real answers saved from both services, trimmed to a few rows."""

    def setUp(self):
        self.orig = update.http_get

    def tearDown(self):
        update.http_get = self.orig

    def test_bdi(self):
        text = (FIX / "bdi_bmk0200_sample.json").read_text()
        update.http_get = lambda *a, **k: text
        got = update.bdi_daily("BMK0200", "MFN_BMK.D.020.922.0.EUR.210", None, 1)
        self.assertEqual(got, {"2026-10-30": 4.64316, "2026-10-29": 4.63078})

    def test_bdi_stops_at_start(self):
        text = (FIX / "bdi_bmk0200_sample.json").read_text()
        update.http_get = lambda *a, **k: text
        self.assertEqual(len(update.bdi_daily("BMK0200", "MFN_BMK.D.020.922.0.EUR.230", "2026-10-29", 5)), 2)
        with self.assertRaises(RuntimeError):
            update.bdi_daily("BMK0200", "MFN_BMK.D.020.922.0.EUR.230", "2026-01-01", 2)

    def test_borsa(self):
        text = (FIX / "borsa_ftsemib_sample.json").read_text()
        update.http_get = lambda *a, **k: text
        got = update.build_index_daily({"daily": {"start": "2021-12-08", "index_key": "FTSEMIB.IDX"}})
        self.assertEqual(got, [["2021-12-08", "26751.93"], ["2021-12-09", "26817.38"], ["2026-12-01", "49936.41"],
                               ["2026-12-02", "50428.15"], ["2026-12-03", "50093.85"], ["2026-12-04", "49893.28"]])

    def test_bbk(self):
        text = (FIX / "bbk_zar_sample.csv").read_text()
        update.http_get = lambda *a, **k: text
        got = update.bbk_series("BBSIS/D.I.ZAR.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A", "2023-07-01")
        self.assertEqual(got, {"2023-07-03": 2.39, "2023-07-04": 2.46, "2023-07-05": 2.41})


class Builders(unittest.TestCase):
    def setUp(self):
        self.net = FakeNet()
        self.orig = update.http_get
        update.http_get = self.net
        self.c = json.loads((APP / "countries/italy/country.json").read_text())

    def tearDown(self):
        update.http_get = self.orig

    def same_as_seed(self, name):
        rows = update.BUILDERS[name](self.c)
        got = update.csv_text(update.header(name, self.c), rows)
        self.assertEqual(got.strip(), (SEED_DATA / name).read_text().strip())

    def test_yields(self):
        self.same_as_seed("yields_monthly.csv")

    def test_yields_daily_full(self):
        self.c["daily"].pop("btp_benchmarks")  # Banca d'Italia part only; the MOT part is tested in BtpFromMot
        self.same_as_seed("yields_daily.csv")
        pages = [u for u in self.net.calls if "bancaditalia" in u]
        self.assertEqual(len(pages), 37)  # 1,096 calendar days back to 1 Nov 2023, 30 a page

    def test_ftsemib_daily(self):
        self.same_as_seed("ftsemib_daily.csv")

    def test_gdp_usd(self):
        rows = update.build_gdp_usd(self.c)
        year = dt.date.today().year
        self.assertTrue(rows)
        self.assertTrue(all(year - 2 <= int(r[0]) <= year for r in rows))
        self.assertNotIn("SAU", {r[1] for r in rows})
        got = {(r[0], r[1]): r[3] for r in rows}
        if ("2025", "ITA") in got:
            self.assertEqual(got[("2025", "ITA")], "2550.111")
        update.parse("gdp_usd.csv", update.csv_text(update.HEADERS["gdp_usd.csv"], rows))

    def test_yields_daily_incremental(self):
        self.c["daily"].pop("btp_benchmarks")
        seed = (SEED_DATA / "yields_daily.csv").read_text()
        rows = list(csv.reader(io.StringIO(seed)))
        for r in rows[1:]:
            if "2026-09-01" <= r[0] <= "2026-10-30":  # pretend the last two months were not saved yet
                r[1] = r[3] = ""
        prev = update.csv_text(rows[0], rows[1:])
        got = update.csv_text(update.header("yields_daily.csv", self.c), update.build_yields_daily(self.c, prev))
        self.assertEqual(got.strip(), seed.strip())
        self.assertEqual(len([u for u in self.net.calls if "bancaditalia" in u]), 3)

    def test_gdp(self):
        self.same_as_seed("gdp_quarterly.csv")

    def test_macro(self):
        self.same_as_seed("macro_monthly.csv")

    def test_holders(self):
        self.same_as_seed("holders_quarterly.csv")

    def test_fiscal_arithmetic(self):
        rows = update.build_fiscal(self.c)
        fq = self.net.fq
        q = fq[7]
        w = fq[4:8]
        bal = sum(self.net.b9[x] for x in w) / 2000 * 100
        intr = sum(self.net.d41[x] for x in w) / 2000 * 100
        row = next(r for r in rows if r[0] == q)
        self.assertEqual(row, [q, f"{bal:.2f}", f"{intr:.2f}", f"{bal + intr:.2f}", f"{self.net.debt[q]:.1f}"])
        self.assertEqual(rows[0][0], fq[3])

    def test_20y_average(self):
        avg, period = update.spread_20y_average(self.c)
        self.assertEqual(avg, 150.0)
        self.assertEqual(period, "Nov 2006 to Oct 2026")


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        for part in ("web", "countries", "sources"):
            shutil.copytree(APP / part, self.tmp / part)
        self.orig_root, self.orig_get = update.ROOT, update.http_get
        update.ROOT = self.tmp

    def tearDown(self):
        update.ROOT, update.http_get = self.orig_root, self.orig_get
        shutil.rmtree(self.tmp)

    def test_online_with_content(self):
        narrative = json.loads((APP / "countries/italy/content/narrative.json").read_text())
        narrative[0]["text"] = "TEST VERDICT FROM CONTENT FOLDER"
        update.http_get = FakeNet(content={"narrative.json": json.dumps(narrative), "news.json": "not json"})
        cfg = {"content_url": "https://content.test/{country}/"}
        out = update.run_country(cfg, "italy", offline=False, open_page=False)
        doc = out.read_text()
        self.assertIn("TEST VERDICT FROM CONTENT FOLDER", doc)
        self.assertIn("Downloaded on this PC", doc)
        self.assertIn("150", doc)  # recomputed 20-year average in the reference data
        self.assertTrue((self.tmp / "cache/italy/official/holders_quarterly.csv").exists())
        self.assertTrue((self.tmp / "cache/italy/official/yields_daily.csv").exists())
        self.assertTrue((self.tmp / "cache/italy/official/gdp_usd.csv").exists())
        self.assertFalse((self.tmp / "cache/italy/content/news.json").exists())  # invalid download rejected

    def test_offline(self):
        def boom(*a, **k):
            raise AssertionError("network used offline")
        update.http_get = boom
        out = update.run_country({}, "italy", offline=True, open_page=False)
        doc = out.read_text()
        self.assertIn("Copy shipped with the app", doc)
        self.assertIn('id="dash-data"', doc)

    def test_network_down(self):
        def down(*a, **k):
            raise RuntimeError("no network")
        update.http_get = down
        out = update.run_country({"content_url": "https://content.test/"}, "italy", offline=False, open_page=False)
        self.assertIn("Copy shipped with the app", out.read_text())


if __name__ == "__main__":
    unittest.main()


class MultiCountry(unittest.TestCase):
    def test_end_date_reads_year_in_text(self):
        self.assertEqual(update._end_date("2–5 Dec 2026", None), update.dt.date(2026, 12, 5))
        self.assertEqual(update._end_date("2–7 Dec", 2025), update.dt.date(2025, 12, 7))

    def test_headers_follow_country(self):
        gr = {"geo": "EL", "peers": ["DE", "IT"], "polls": {"monthly": {"ND": "nd", "PASOK": "pasok"}}}
        self.assertEqual(update.header("yields_monthly.csv", gr), ["month", "EL", "DE", "IT"])
        self.assertEqual(update.header("macro_monthly.csv", gr)[1], "hicp_yy_EL")
        self.assertEqual(update.header("polls_monthly.csv", gr), ["month", "n_polls", "ND", "PASOK"])
        self.assertEqual(update.header("yields_monthly.csv"), ["month", "IT", "DE", "FR", "ES", "EL"])


ICS_SAMPLE = """BEGIN:VCALENDAR\r
BEGIN:VEVENT\r
DTSTART;TZID=Europe/Luxembourg:20990117T110000\r
SUMMARY:Inflation (HICP) - December 2098\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART;TZID=Europe/Luxembourg:20990105T110000\r
SUMMARY:Flash estimate euro area inflation\r
  - December 2098\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART;VALUE=DATE:20990130\r
SUMMARY:Economic Sentiment Indicator\\, January 2099\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART:20990102T100000Z\r
SUMMARY:Unemployment - November 2098\r
END:VEVENT\r
END:VCALENDAR\r
"""


class Releases(unittest.TestCase):
    def test_next_release_per_chart(self):
        orig = update.http_get
        update.http_get = lambda *a, **k: ICS_SAMPLE
        try:
            rows = update.build_releases({})
        finally:
            update.http_get = orig
        got = {r[0]: (r[1], r[2]) for r in rows}
        self.assertEqual(got["hicp"], ("2099-01-17", "Inflation (HICP) - December 2098"))
        self.assertEqual(got["esi"], ("2099-01-30", "Economic Sentiment Indicator, January 2099"))
        self.assertNotIn("gdp", got)
        update.parse("releases.csv", update.csv_text(update.header("releases.csv"), rows))


class GgbYield(unittest.TestCase):
    """Annual-coupon GGB yields against the Greek debt office's syndication re-offer yields and Borsa Italiana."""
    def test_reoffer_yields(self):
        D = update.dt.date
        self.assertAlmostEqual(update.btp_yield(96.527, 3.375, D(2036, 6, 16), D(2026, 6, 10), 1), 3.799, places=2)
        self.assertAlmostEqual(update.btp_yield(99.196, 3.375, D(2036, 6, 16), D(2026, 1, 13), 1, D(2026, 1, 20)), 3.470, places=2)
        self.assertAlmostEqual(update.btp_yield(99.23, 3.625, D(2035, 6, 15), D(2026, 4, 28), 1), 3.72, places=1)


class CurveYield(unittest.TestCase):
    def test_line_read_at_ten_years(self):
        c = {"daily": {"curve": [{"isin": "A", "coupon": 3.0, "maturity": "2034-06-15", "freq": 1},
                                 {"isin": "B", "coupon": 3.0, "maturity": "2036-06-15", "freq": 1}]}}
        day = update.dt.date(2026, 6, 15)
        old = update.mot_closes
        update.mot_closes = lambda isin, suffixes=(".MOT",): {day: 100.0}
        try:
            out = update.curve_yields(c, "2026-06-01")
        finally:
            update.mot_closes = old
        ya = update.btp_yield(100.0, 3.0, update.dt.date(2034, 6, 15), day, 1)
        yb = update.btp_yield(100.0, 3.0, update.dt.date(2036, 6, 15), day, 1)
        self.assertEqual(list(out), ["2026-06-15"])
        self.assertTrue(min(ya, yb) - 0.05 <= out["2026-06-15"] <= max(ya, yb) + 0.05)

    def test_one_bond_is_not_enough(self):
        c = {"daily": {"curve": [{"isin": "A", "coupon": 3.0, "maturity": "2034-06-15", "freq": 1}]}}
        old = update.mot_closes
        update.mot_closes = lambda isin, suffixes=(".MOT",): {update.dt.date(2026, 6, 15): 100.0}
        try:
            self.assertEqual(update.curve_yields(c, "2026-06-01"), {})
        finally:
            update.mot_closes = old



class BankOfGreeceCurve(unittest.TestCase):
    def test_parses_daily_and_monthly_yields(self):
        page = (Path(__file__).parent / "fixtures" / "bog_curve.html").read_text(encoding="utf-8")
        daily, monthly = update.parse_bog_curve(page)
        self.assertEqual(sorted(daily), ["2026-12-09", "2026-12-10"])
        self.assertEqual(daily["2026-12-10"], [3.16, 3.45, 3.63, 4.01, 4.13, 4.27, 4.55])
        self.assertEqual(sorted(monthly), ["2026-10", "2026-11"])
        self.assertEqual(monthly["2026-11"][3], 4.19)

    def test_rejects_other_maturities(self):
        page = (Path(__file__).parent / "fixtures" / "bog_curve.html").read_text(encoding="utf-8").replace('colspan="2">7<', 'colspan="2">8<')
        with self.assertRaises(RuntimeError):
            update.parse_bog_curve(page)

    def test_merge_keeps_saved_rows_and_adds_bund(self):
        old = {"2026-12-09": {"date": "2026-12-09", "y3": "3.12", "de3": "2.40"}}
        rows = update.curve_rows(old, "date", {"2026-12-10": [3.16, 3.45, 3.63, 4.01, 4.13, 4.27, 4.55]},
                                 {"2026-12-10": {3: 2.41, 10: 3.21}})
        self.assertEqual([r[0] for r in rows], ["2026-12-09", "2026-12-10"])
        self.assertEqual(rows[0][8], "2.40")
        self.assertEqual(rows[1][1], "3.16")
        self.assertEqual(rows[1][8], "2.41")
        self.assertEqual(rows[1][11], "3.21")
        self.assertEqual(rows[1][9], "")


class EodhdDue(unittest.TestCase):
    def test_no_saved_rows_is_due(self):
        self.assertTrue(update.eodhd_due({}))

    def test_saved_today_is_not_due(self):
        self.assertFalse(update.eodhd_due({dt.date.today().isoformat(): "1"}))

    def test_old_rows_are_due(self):
        self.assertTrue(update.eodhd_due({"2020-01-02": "1"}))


class PollDates(unittest.TestCase):
    def test_heading_with_months_sets_year(self):
        p = update._Tables()
        p.feed('<h3>2026 (Oct–Nov)</h3><table class="wikitable"><tr><td>x</td></tr></table>')
        self.assertEqual(p.tables[0]["year"], 2026)

    def test_date_without_year_is_the_latest_past_one(self):
        d = update._end_date("1–3 Jan", None)
        self.assertLessEqual(d, dt.date.today() + dt.timedelta(days=7))
        self.assertEqual((d.month, d.day), (1, 3))


class PollHeadingLevels(unittest.TestCase):
    def test_h5_year_heading(self):
        p = update._Tables()
        p.feed('<h4>Voting intention</h4><h5>2025</h5><table class="wikitable"><tr><td>x</td></tr></table>')
        self.assertEqual(p.tables[0]["year"], 2025)


class BancoDeEspanaCsv(unittest.TestCase):
    TEXT = ("CÓDIGO DE LA SERIE,DPUG0B1F0ZN,DPUG0B1F0ZP\n"
            "NÚMERO SECUENCIAL,1,2\nALIAS DE LA SERIE,SI_1_2.2,SI_1_2.4\nDESCRIPCIÓN DE LA SERIE,a,b\n"
            "DESCRIPCIÓN DE LAS UNIDADES,Porcentaje,Porcentaje\nFRECUENCIA,LABORABLE,LABORABLE\n"
            "09 DIC 2026,3.184,3.721\n10 DIC 2026,_,3.700\n02 ENE 2027,3.1,\nFUENTE,,\nNOTAS,,\n")

    def test_parse(self):
        s = update.parse_bde_csv(self.TEXT)
        self.assertEqual(s["DPUG0B1F0ZN"], {"2026-12-09": 3.184, "2027-01-02": 3.1})
        self.assertEqual(s["DPUG0B1F0ZP"], {"2026-12-09": 3.721, "2026-12-10": 3.7})

    def test_curve_and_months(self):
        c = {"daily": {"bde_table": "si_1_2", "bde_curve": {"3": "DPUG0B1F0ZN", "10": "DPUG0B1F0ZP"}},
             "_bde": {"si_1_2": update.parse_bde_csv(self.TEXT)}}
        cur = update.bde_curve(c)
        self.assertEqual(sorted(cur), ["2026-12-09", "2026-12-10"])  # no 10-year value on 2 Jan
        self.assertEqual(cur["2026-12-09"][:4], [3.184, None, None, 3.721])
        m = update.monthly_means(cur, "2026-01")
        self.assertAlmostEqual(m["2026-12"][3], 3.7105)
        self.assertEqual(m["2026-12"][0], 3.184)
        self.assertIsNone(m["2026-12"][1])


class BancoDeEspanaFill(unittest.TestCase):
    def test_reuters_fill_after_last_official_day(self):
        table = {"Y10": {"2026-12-09": 3.721}, "SP": {"2026-12-09": 0.542, "2026-12-10": 0.546}, "DE": {"2026-12-09": 3.177, "2026-12-10": 3.163}}
        c = {"daily": {"start": "2026-12-01", "bond": "bono", "bund_key": "x", "bde_table": "t", "bde_10y": "Y10", "bde_spread": "SP", "bde_bund": "DE"}, "_bde": {"t": table}}
        orig = update.bbk_series
        update.bbk_series = lambda key, start: {"2026-12-09": 3.22, "2026-12-10": 3.21, "2026-12-11": 3.18}
        try:
            rows = update.build_yields_daily_bde(c)
        finally:
            update.bbk_series = orig
        self.assertEqual(rows[0], ["2026-12-09", "3.721", "3.22", "50.1", "bde"])
        self.assertEqual(rows[1], ["2026-12-10", "3.709", "3.21", "49.9", "bde_ref"])
        self.assertEqual(rows[2], ["2026-12-11", "", "3.18", "", ""])
