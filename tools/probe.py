import json, sys, urllib.request, urllib.parse
sys.path.insert(0, ".")
import update
UA = update.WIKI_UA
q = urllib.parse.urlencode({"action": "parse", "page": "Opinion_polling_for_the_next_Greek_legislative_election", "prop": "text|revid", "format": "json", "formatversion": "2", "redirects": "1"})
j = json.loads(update.http_get(update.WIKI_API + "?" + q, headers={"User-Agent": UA}))["parse"]
print("TITLE", j.get("title"), j.get("revid"))
p = update._Tables(); p.feed(j["text"])
for t in p.tables[:6]:
    grid = update._grid(t["rows"])
    head = next((r for r in grid if any("Fieldwork" in x["text"] or "date" in x["text"].lower() for x in r)), None)
    print("\nTABLE year", t["year"], "rows", len(grid))
    if head:
        print("HEAD", json.dumps([(h["text"].strip()[:25], h["links"][:1]) for h in head], ensure_ascii=False))
    for r in grid[2:6]:
        print("ROW", json.dumps([x["text"].strip()[:14] for x in r], ensure_ascii=False))
# IMF peers for Greece
v = json.loads(update.http_get(update.IMF + "GRC", headers={"User-Agent": UA}))["values"]["NGDPD"] if False else None
