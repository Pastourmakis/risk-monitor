"""Temporary: column descriptions of the Banco de España daily files. Prints only."""
import csv, io, sys
sys.path.insert(0, ".")
import update as u
B = "https://www.bde.es/webbe/es/estadisticas/compartido/datos/csv/"
for f in ["si_1_2.csv", "ti_1_3.csv"]:
    rows = list(csv.reader(io.StringIO(u.http_get(B + f, encoding="latin-1"))))
    for i, (code, desc) in enumerate(zip(rows[0], rows[3])):
        if i:
            print(f, i, code, "|", desc[:230], "| last:", [r[i] for r in rows[-6:-2]])
    print(f, "dates", [r[0] for r in rows[-8:-2]], "first data", rows[6][0])
