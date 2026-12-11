import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("gr_seats", ROOT / "tools" / "gr_seats.py")
gr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gr)
RULES = json.loads((ROOT / "countries" / "greece" / "content" / "electoral_rules.json").read_text(encoding="utf-8"))[0]
LINE = ("INFO digest polls_monthly.csv: month,n_polls,ND,PASOK,ELAS,EL,KKE,PE,FL,NA,ELPIDA,SYRIZA,SE,M25,NIKI,DPK,SP | "
        "2026-11,11,29.6,13.1,15.7,6.8,6.6,5.0,3.9,0.5,4.4,1.9,4.0,3.1,1.4,1.2,0.9 | "
        "2026-12,4,27.7,13.0,16.0,7.0,6.5,5.0,4.0,0.5,4.5,2.0,4.0,3.0,1.5,1.0,1.0")


class GreekSeats(unittest.TestCase):
    def test_november_projection_matches_page(self):
        rows = [r for r in gr.parse(LINE) if r["n_polls"] >= gr.MIN_POLLS]
        self.assertEqual(rows[-1]["month"], "2026-11")
        shares = {k: v for k, v in rows[-1].items() if k not in ("month", "n_polls")}
        out, lead, bonus = gr.seats(shares, RULES)
        self.assertEqual((lead, bonus, out["ND"], out["ELAS"], out["PASOK"]), ("ND", 29, 116, 46, 39))
        self.assertEqual(sum(out.values()), 300)
        self.assertEqual(out["NA"], 0)
        self.assertTrue(37 <= gr.needed(shares, RULES) <= 38)


if __name__ == "__main__":
    unittest.main()
