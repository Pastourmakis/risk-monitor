"""Temporary: list which official yield series exist by maturity. Prints only; writes nothing."""
import csv, io, json, sys, urllib.parse
sys.path.insert(0, ".")
import update as u

def show(title, fn):
    print(f"=== {title}")
    try:
        fn()
    except Exception as e:
        print("FAILED", type(e).__name__, str(e)[:300])

def ecb_fm():
    for key in ["M.IT+GR+DE+ES+FR+U2.EUR..BB..", "D.IT+GR.EUR..BB.."]:
        text = u.http_get(u.ECB + "FM/" + key + "?lastNObservations=1&format=csvdata")
        rows = list(csv.DictReader(io.StringIO(text)))
        print(key, len(rows), "series")
        for r in rows:
            print(" ", r.get("KEY"), "|", r.get("TIME_PERIOD"), r.get("OBS_VALUE"), "|", (r.get("TITLE") or "")[:90])

def ecb_yc():
    text = u.http_get(u.ECB + "YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_2Y+SR_10Y+SR_30Y?lastNObservations=1&format=csvdata")
    for r in csv.DictReader(io.StringIO(text)):
        print(" ", r.get("KEY"), r.get("TIME_PERIOD"), r.get("OBS_VALUE"))

def bdi_cube():
    template = json.loads(open("sources/bdi_bmk0200_request.json", encoding="utf-8").read())
    table = dict(template, rowsPageIndex=0, rowsPerPage=30)
    paging = {"rowsForPage": 30, "columnsForPage": 50, "pagesForChapter": 10, "actualRowsPage": "1",
              "actualRowsChapter": 1, "actualColumnsPage": 1, "actualColumnsChapter": 1}
    body = urllib.parse.urlencode({"TABLEREQUEST": json.dumps(table), "PAGINATIONHANDLER": json.dumps(paging),
                                   "CUBEIDS": "BMK0200", "COMM": "BANKITALIA", "CTX": "DIFF", "keepTableRequest": "true"}).encode()
    ans = json.loads(u.http_get(u.BDI, headers={"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}, data=body))
    obs = ans["TABLEDATA"]["result"]["observations"]
    latest = {}
    for o in obs:
        v = o["values"]
        sid = v["SSID"].split("/")[0]
        if v.get("VALORE") not in (None, "", "null") and (sid not in latest or v["DATA_OSS"] > latest[sid][0]):
            latest[sid] = (v["DATA_OSS"][:10], v["VALORE"], {k: v.get(k) for k in ("COMP_TIT", "TDATO", "DURORI")})
    print(len(obs), "observations,", len(latest), "series")
    for sid, x in sorted(latest.items()):
        print(" ", sid, x)
    print("keys of one observation:", sorted(obs[0]["values"].keys()) if obs else None)

def bbk():
    for m in ["R02XX", "R05XX", "R10XX", "R30XX"]:
        key = f"BBSIS/M.I.ZAR.ZI.EUR.S1311.B.A604.{m}.R.A.A._Z._Z.A"
        text = u.http_get(f"{u.BBK}{key}?format=csv&lang=en&startPeriod=2026-09")
        last = [r for r in csv.reader(io.StringIO(text)) if r and r[0][:2] == "20"]
        print(" ", key, last[-1] if last else "no rows")

def bog():
    for url in ["https://www.bankofgreece.gr/en/statistics/financial-markets-and-interest-rates/greek-government-bonds-yields",
                "https://www.bankofgreece.gr/en/statistics/financial-markets-and-interest-rates/bond-yields"]:
        try:
            t = u.http_get(url, tries=1)
            links = sorted(set(l for l in __import__("re").findall(r'href="([^"]+\.(?:xlsx?|csv))"', t)))
            print(" ", url, "OK", len(t), "bytes, files:", links[:20])
        except Exception as e:
            print(" ", url, "FAILED", str(e)[:120])

show("ECB FM benchmark bonds", ecb_fm)
show("ECB YC euro area", ecb_yc)
show("Banca d'Italia BMK0200 cube", bdi_cube)
show("Bundesbank par yields monthly", bbk)
show("Bank of Greece pages", bog)
