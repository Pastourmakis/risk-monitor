import json, sys
sys.path.insert(0, ".")
import update
c = json.loads(open("countries/italy/country.json").read())
polls, rev = update.wiki_polls(c)
print("revid", rev, "polls", len(polls), "range", min(p[0] for p in polls), max(p[0] for p in polls))
from collections import Counter
print("by year", sorted(Counter(p[0].year for p in polls).items()))
for p in sorted(polls, reverse=True)[:6]:
    print(p[0], p[1], p[2])
print("\npolls_monthly")
for r in update.build_polls_monthly(c): print(",".join(r))
print("\npoll_latest")
for r in update.build_poll_latest(c): print(",".join(r[:5]))
