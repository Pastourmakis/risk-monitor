import json, re, urllib.request, urllib.parse
from html.parser import HTMLParser
UA = "risk-monitor/1.0 (personal dashboard; https://github.com/Pastourmakis/risk-monitor)"
page = "Opinion_polling_for_the_next_Italian_general_election"
url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({"action": "parse", "page": page, "prop": "text|sections|revid", "format": "json", "formatversion": "2", "redirects": "1"})
j = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60).read())["parse"]
print("title", j.get("title"), "revid", j.get("revid")); print(j["text"][:1500] if len(j["text"]) < 20000 else "")
print("sections", [(s["index"], s["line"]) for s in j["sections"]][:20])
html = j["text"]
print("html length", len(html))
tables = re.findall(r'<table class="wikitable[^"]*".*?</table>', html, re.S)
print("wikitables", len(tables))
class T(HTMLParser):
    def __init__(s):
        super().__init__(); s.rows=[]; s.cell=None; s.row=None
    def handle_starttag(s, t, a):
        a = dict(a)
        if t == "tr": s.row = []
        elif t in ("td", "th"): s.cell = {"tag": t, "text": "", "links": [], "span": (a.get("colspan"), a.get("rowspan")), "style": (a.get("style") or "")[:60]}
        elif t == "a" and s.cell is not None: s.cell["links"].append(a.get("title") or a.get("href"))
    def handle_endtag(s, t):
        if t in ("td", "th") and s.cell is not None and s.row is not None: s.row.append(s.cell); s.cell = None
        elif t == "tr" and s.row is not None: s.rows.append(s.row); s.row = None
    def handle_data(s, d):
        if s.cell is not None: s.cell["text"] += d
sel = [(k, tb) for k, tb in enumerate(tables) if 'Fieldwork' in tb[:3000] or 'Polling firm' in tb[:3000]]
print('poll tables', [k for k, _ in sel][:12])
for k, tb in sel[:2]:
    p = T(); p.feed(tb)
    print(f"\n=== table {k}: {len(p.rows)} rows")
    for r in p.rows[:3]:
        print(json.dumps([[c["tag"], c["text"].strip()[:40], c["links"][:2], c["span"], c["style"]] for c in r], ensure_ascii=False))
    for r in p.rows[3:12] + p.rows[-3:]:
        print(json.dumps([[c["text"].strip()[:30], c["span"]] for c in r], ensure_ascii=False))
