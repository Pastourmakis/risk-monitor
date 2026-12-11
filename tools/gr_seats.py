"""Greek seat projection, the same method the Greece page draws (Law 4654/2020).

Paste the polls_monthly digest line from the build log on standard input, or a CSV with a header
month,n_polls,<party ids...>. The script takes the latest month with at least MIN_POLLS polls and prints
the seats per party, every two-party majority that includes the first party, and the share the first
party would need for 151 seats on its own, with the other parties scaled down in proportion.

    gh run view <id> -R Pastourmakis/risk-monitor --log | grep "digest polls_monthly" | python3 tools/gr_seats.py
"""
import json
import math
import sys
from pathlib import Path

MIN_POLLS = 6
RULES = Path(__file__).resolve().parent.parent / "countries" / "greece" / "content" / "electoral_rules.json"


def parse(text):
    """Rows as dicts from a digest line ("... digest polls_monthly.csv: header | row | row") or plain CSV."""
    text = text.strip()
    if "polls_monthly.csv:" in text:
        text = text.split("polls_monthly.csv:", 1)[1]
    parts = [p.strip() for p in (text.split("|") if "|" in text else text.splitlines()) if p.strip()]
    head = parts[0].split(",")
    rows = []
    for p in parts[1:]:
        vals = p.split(",")
        rows.append({k: (v.strip() if i == 0 else (float(v) if v.strip() not in ("", "nan") else None))
                     for i, (k, v) in enumerate(zip(head, vals))})
    return rows


def seats(shares, rules):
    """shares: {party: % of the valid vote}. Returns ({party: seats}, lead, bonus)."""
    order = sorted(((k, v) for k, v in shares.items() if v is not None), key=lambda kv: -kv[1])
    lead, top = order[0]
    bonus = 0
    if top >= rules["bonus_from"]:
        bonus = min(rules["bonus_max"], rules["bonus_base"] + math.floor((top - rules["bonus_from"]) / rules["bonus_step"] + 1e-9))
    inn = [(k, v) for k, v in order if v >= rules["threshold"]]
    rest, tot = rules["seats_total"] - bonus, sum(v for _, v in inn)
    out, rem = {}, {}
    for k, v in inn:
        q = v / tot * rest
        out[k], rem[k] = math.floor(q), q - math.floor(q)
    left = rest - sum(out.values())
    for k in sorted(rem, key=lambda k: -rem[k]):
        if left <= 0:
            break
        out[k] += 1
        left -= 1
    out[lead] = out.get(lead, 0) + bonus
    return {k: out.get(k, 0) for k, _ in order}, lead, bonus


def needed(shares, rules):
    """Smallest share (0.1 steps) giving the first party a majority alone, the others scaled in proportion."""
    s = {k: v for k, v in shares.items() if v is not None}
    lead = max(s, key=s.get)
    total, others = sum(s.values()), sum(v for k, v in s.items() if k != lead)
    x = s[lead]
    while x <= 60:
        f = (total - x) / others
        trial = {k: (x if k == lead else v * f) for k, v in s.items()}
        if seats(trial, rules)[0][lead] >= rules["majority"]:
            return round(x, 1)
        x += 0.1
    return None


def main():
    rules = json.loads(RULES.read_text(encoding="utf-8"))[0]
    rows = [r for r in parse(sys.stdin.read()) if (r.get("n_polls") or 0) >= MIN_POLLS]
    if not rows:
        sys.exit(f"no month with at least {MIN_POLLS} polls in the input")
    r = rows[-1]
    shares = {k: v for k, v in r.items() if k not in ("month", "n_polls")}
    out, lead, bonus = seats(shares, rules)
    print(f"month {r['month']}, {int(r['n_polls'])} polls, {lead} {shares[lead]}% gets a bonus of {bonus}")
    print("seats: " + ", ".join(f"{k} {v}" for k, v in out.items() if v))
    pairs = [f"{lead}+{k} {out[lead] + v}" for k, v in out.items() if k != lead and v and out[lead] + v >= rules["majority"]]
    print("two-party majorities with " + lead + ": " + (", ".join(pairs) if pairs else "none"))
    print(f"{lead} needs about {needed(shares, rules)}% for {rules['majority']} seats alone")


if __name__ == "__main__":
    main()
