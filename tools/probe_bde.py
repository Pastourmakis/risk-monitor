"""Temporary: what the Banco de España daily interest-rate files hold. Prints only."""
import csv, io, sys
sys.path.insert(0, ".")
import update as u
B = "https://www.bde.es/webbe/es/estadisticas/compartido/datos/csv/"
try:
    print("robots:", u.http_get("https://www.bde.es/robots.txt")[:600].replace("\n", " | "))
except Exception as e:
    print("robots failed", e)
for f in ["ti_1_3.csv", "si_1_2.csv", "ti_1_4.csv"]:
    try:
        t = u.http_get(B + f, encoding="latin-1")
        rows = list(csv.reader(io.StringIO(t)))
        print("===", f, len(rows), "rows")
        for r in rows[:7]:
            print("  H", [x[:60] for x in r][:16])
        for r in rows[-4:]:
            print("  L", r[:16])
    except Exception as e:
        print("===", f, "FAILED", str(e)[:200])
