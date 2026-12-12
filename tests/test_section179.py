#!/usr/bin/env python3
"""Tests for the free Section 179 / bonus / MACRS calculator.

    python3 tests/test_section179.py       # or: python3 -m unittest discover tests

Four groups:

  1. Reference years — three real purchases whose §179, bonus, MACRS, federal
     tax, state deduction and after-tax cost are printed by CapExDocket's own
     engine (https://capexdocket.pages.dev). The figures were produced by that
     engine and are reproduced here to the cent.

  2. The rules — the heavy-SUV sublimit, the 40% mid-quarter test, the §179
     phase-out, the business-income ceiling, the §280F car cap, the 2025-01-19
     acquisition cut-off, the 39-year straight line, and the state mechanisms
     (California, Connecticut, North Carolina, Georgia, Texas).

  3. The page — every id the script reads exists, the page offers the online
     calculators and the paid app, and the page's JavaScript returns the same
     numbers as the Python (run through QuickJS when it is installed).

  4. The CLI a reader copies out of the README.

Nothing here needs a network connection or a key.
"""

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import section179 as S  # noqa: E402

try:  # the page's JavaScript is checked when QuickJS is available
    import quickjs  # type: ignore
except Exception:  # pragma: no cover
    quickjs = None


# Printed by the CapExDocket engine for the same purchases (2026-12-12).
REFERENCE = {
    "ca-default": {
        "totals": {"cost": 153400, "basis": 153400, "s179": 123400, "bonus": 30000,
                   "macrs_year1": 0, "year1": 153400, "fed_tax": 36816,
                   "state_deduction": 45340, "state_tax": 4216.62, "tax_saved": 41032.62,
                   "after_tax_cost": 112367.38},
        "rows": [("CNC router", 85000, 85000, 0), ("Pickup (GVWR 9,200 lb)", 62000, 32000, 30000),
                 ("Laptops and dock", 6400, 6400, 0)],
        "convention": "mq",
    },
    "tx-pickup": {
        "totals": {"cost": 68400, "s179": 38400, "bonus": 30000, "year1": 68400,
                   "fed_tax": 16416, "state_tax": 0, "tax_saved": 16416, "after_tax_cost": 51984},
        "rows": [("Pickup (GVWR 9,200 lb)", 62000, 32000, 30000), ("Laptops and dock", 6400, 6400, 0)],
        "convention": "mq",
    },
    "ny-roof": {
        "totals": {"cost": 78000, "s179": 30000, "bonus": 0, "macrs_year1": 153.85,
                   "year1": 30153.85, "fed_tax": 7236.92, "state_deduction": 30153.85,
                   "state_tax": 2065.54, "tax_saved": 9302.46, "after_tax_cost": 68697.54},
        "rows": [("Roof and HVAC (QIP)", 48000, 0, 0), ("CNC router", 30000, 30000, 0)],
        "convention": "half",
    },
}


def assets(*args):
    """assets(("name", cost, cls, kind, date[, election]))"""
    out = []
    for item in args:
        name, cost, cls, kind, date = item[:5]
        asset = {"name": name, "cost": cost, "cls": cls, "kind": kind,
                 "in_service": date, "acquired": date}
        if len(item) > 5:
            asset["election"] = item[5]
        out.append(asset)
    return out


class TestReferenceYears(unittest.TestCase):
    """The engine's three years, reproduced to the cent."""

    def check(self, name):
        expected = REFERENCE[name]
        result = S.compute_year(S.PRESETS[name]())
        for key, value in expected["totals"].items():
            with self.subTest(preset=name, total=key):
                self.assertAlmostEqual(result["totals"][key], value, delta=0.005)
        for row, (title, cost, s179, bonus) in zip(result["rows"], expected["rows"]):
            with self.subTest(preset=name, asset=title):
                self.assertEqual(row["name"], title)
                self.assertAlmostEqual(row["cost"], cost, delta=0.005)
                self.assertAlmostEqual(row["s179"], s179, delta=0.005)
                self.assertAlmostEqual(row["bonus"], bonus, delta=0.005)
        self.assertEqual(result["convention"]["convention"], expected["convention"])
        return result

    def test_california_three_buys(self):
        result = self.check("ca-default")
        # the state column is not the federal one: CA allows no bonus and caps §179
        self.assertAlmostEqual(result["rows"][0]["state_deduction"], 40000, delta=0.005)
        self.assertAlmostEqual(result["rows"][1]["state_deduction"], 3100, delta=0.005)
        self.assertAlmostEqual(result["rows"][2]["state_deduction"], 2240, delta=0.005)

    def test_texas_pickup(self):
        result = self.check("tx-pickup")
        self.assertEqual(result["state"]["no_pit"], True)
        self.assertEqual(result["rows"][0]["state_tax"], 0)

    def test_new_york_roof(self):
        result = self.check("ny-roof")
        # 39-year property is straight line, mid-month: November gives 1.5/12 of a year
        self.assertAlmostEqual(result["rows"][0]["schedule"][0], 153.85, delta=0.005)
        self.assertEqual(len(result["rows"][0]["schedule"]), 40)
        self.assertAlmostEqual(sum(result["rows"][0]["schedule"]), 48000, delta=0.05)

    def test_every_preset_adds_up(self):
        for name in S.PRESETS:
            result = S.compute_year(S.PRESETS[name]())
            for row in result["rows"]:
                with self.subTest(preset=name, asset=row["name"]):
                    self.assertAlmostEqual(row["basis"], row["s179"] + row["bonus"] + row["macrs_base"],
                                           delta=0.02)
                    self.assertAlmostEqual(row["year1"],
                                           min(row["basis"], row["s179"] + row["bonus"]
                                               + row["macrs_year1"]), delta=0.02)


class TestTheRules(unittest.TestCase):
    """The arithmetic a reader can check on a Form 4562."""

    def test_the_heavy_suv_sublimit(self):
        result = S.compute_year({
            "year": 2026, "federal_rate": 24, "state": "TX", "state_rate": 0,
            "business_income": 500000, "assets": assets(("Pickup", 62000, "5", "suv", "2026-12-18")),
        })
        row = result["rows"][0]
        self.assertEqual(row["s179"], 32000)          # 2026 sublimit
        self.assertEqual(row["bonus"], 30000)         # the rest, 100% bonus
        self.assertEqual(row["macrs_base"], 0)
        self.assertTrue(any("stops at $32,000" in w for w in result["warnings"]))

    def test_the_phase_out(self):
        result = S.compute_year({
            "year": 2026, "federal_rate": 24, "state": "TX", "state_rate": 0,
            "business_income": 900000,
            "assets": assets(("Line", 4100000, "7", "equipment", "2026-06-01")),
        })
        self.assertEqual(result["plan"]["dollar"]["reduction"], 10000)
        self.assertEqual(result["plan"]["dollar"]["dollar_limit"], 2550000)
        self.assertTrue(any("phase" in w.lower() or "reduced" in w for w in result["warnings"]))

    def test_the_income_ceiling_and_what_carries_forward(self):
        result = S.compute_year({
            "year": 2026, "federal_rate": 24, "state": "TX", "state_rate": 0,
            "business_income": 50000,
            "assets": assets(("CNC", 85000, "7", "equipment", "2026-02-14")),
        })
        self.assertEqual(result["totals"]["s179"], 50000)
        self.assertEqual(result["totals"]["carried"], 35000)
        self.assertEqual(result["totals"]["bonus"], 35000)   # the disallowed part still gets bonus
        self.assertEqual(result["totals"]["year1"], 85000)

    def test_the_car_cap(self):
        result = S.compute_year({
            "year": 2026, "federal_rate": 24, "state": "CA", "state_rate": 9.3,
            "business_income": 220000,
            "assets": assets(("Sedan", 48000, "5", "car", "2026-04-01")),
        })
        row = result["rows"][0]
        self.assertEqual(row["s179"], 0)               # a car goes through bonus, not §179
        self.assertEqual(row["bonus"], 20300)          # capped at the §280F first-year limit
        self.assertEqual(row["year1"], 20300)
        self.assertTrue(row["cap_hit"])

    def test_bonus_depends_on_the_acquisition_date(self):
        payload = {"year": 2026, "federal_rate": 24, "state": "TX", "state_rate": 0,
                   "business_income": 220000}
        old = dict(payload, assets=[{"name": "Lathe", "cost": 30000, "cls": "7", "kind": "equipment",
                                     "in_service": "2026-05-01", "acquired": "2024-11-01",
                                     "election": "none"}])
        new = dict(payload, assets=[{"name": "Lathe", "cost": 30000, "cls": "7", "kind": "equipment",
                                     "in_service": "2026-05-01", "acquired": "2026-04-01",
                                     "election": "none"}])
        self.assertEqual(S.compute_year(old)["rows"][0]["bonus_rate"], 0.2)   # old phase-down
        self.assertEqual(S.compute_year(new)["rows"][0]["bonus_rate"], 1.0)   # 100%
        self.assertIn("on or before January 19, 2025", S.compute_year(old)["rows"][0]["bonus_rule"])

    def test_the_forty_percent_test(self):
        def year(march, december):
            return S.compute_year({
                "year": 2026, "federal_rate": 24, "state": "TX", "state_rate": 0,
                "business_income": 220000,
                "assets": [
                    {"name": "A", "cost": march, "cls": "7", "kind": "equipment",
                     "in_service": "2026-03-01", "acquired": "2026-03-01",
                     "election": "none", "bonus_mode": "none"},
                    {"name": "B", "cost": december, "cls": "7", "kind": "equipment",
                     "in_service": "2026-12-20", "acquired": "2026-12-20",
                     "election": "none", "bonus_mode": "none"},
                ],
            })

        early = year(10000, 4000)          # 28.6% in Q4 — half-year
        late = year(6000, 6000)            # 50% in Q4 — the whole year switches
        self.assertEqual(early["convention"]["convention"], "half")
        self.assertAlmostEqual(early["convention"]["share"], 4000 / 14000, delta=0.001)
        self.assertEqual(late["convention"]["convention"], "mq")
        self.assertTrue(any("Mid-quarter convention" in w for w in late["warnings"]))
        # the March asset gains from the first-quarter table, the December one loses
        self.assertGreater(late["rows"][0]["schedule"][0], early["rows"][0]["schedule"][0])
        self.assertLess(late["rows"][1]["schedule"][0], early["rows"][1]["schedule"][0])

    def test_state_179_is_not_federal_179(self):
        result = S.compute_year({
            "year": 2026, "federal_rate": 24, "state": "CA", "state_rate": 9.3,
            "business_income": 220000,
            "assets": assets(("CNC", 85000, "7", "equipment", "2026-02-14")),
        })
        self.assertEqual(result["totals"]["s179"], 85000)
        # the CA cap is $25,000 and no bonus: 25,000 + 14.29% of the remaining 60,000
        self.assertEqual(result["totals"]["state_deduction"], 33574)
        self.assertGreater(result["totals"]["state_addback"], 0)

    def test_connecticut_adds_bonus_back(self):
        result = S.compute_year({
            "year": 2026, "federal_rate": 24, "state": "CT", "state_rate": 5,
            "business_income": 220000,
            "assets": assets(("Printer", 30000, "5", "equipment", "2026-03-01", "none")),
        })
        row = result["rows"][0]
        self.assertEqual(row["bonus"], 30000)
        self.assertEqual(row["state_deduction"], 0)      # the whole bonus is added back
        self.assertEqual(row["state_tax"], 0)

    def test_north_carolina_adds_back_eighty_five_percent(self):
        result = S.compute_year({
            "year": 2026, "federal_rate": 24, "state": "NC", "state_rate": 4.5,
            "business_income": 220000,
            "assets": assets(("Printer", 60000, "5", "equipment", "2026-03-01", "none")),
        })
        row = result["rows"][0]
        self.assertAlmostEqual(row["state_deduction"], 60000 - 51000, delta=0.01)
        self.assertAlmostEqual(row["state_tax"], 405.00, delta=0.01)

    def test_georgia_and_texas_are_not_the_same_state(self):
        payload = {"year": 2026, "federal_rate": 24, "business_income": 220000,
                   "assets": assets(("Printer", 30000, "5", "equipment", "2026-03-01", "none"))}
        ga = S.compute_year(dict(payload, state="GA", state_rate=5.19))
        tx = S.compute_year(dict(payload, state="TX", state_rate=0))
        # Georgia allows no bonus: the federal year-1 is 30,000 of bonus, the state's is MACRS only
        self.assertEqual(ga["rows"][0]["year1"], 30000)
        self.assertEqual(ga["rows"][0]["state_deduction"], 6000)
        self.assertAlmostEqual(ga["rows"][0]["state_tax"], 311.40, delta=0.01)
        self.assertEqual(tx["state"]["no_pit"], True)
        self.assertEqual(tx["rows"][0]["state_tax"], 0)

    def test_the_macrs_tables_add_to_one(self):
        for cls in ("3", "5", "7", "10", "15", "20"):
            for convention, q in (("half", 0), ("q1", 1), ("q2", 2), ("q3", 3), ("q4", 4)):
                with self.subTest(cls=cls, convention=convention):
                    self.assertAlmostEqual(sum(S.rates(cls, convention, q)), 1.0, delta=0.0002)
        self.assertAlmostEqual(sum(S.rates("39", "half", 0, 11)), 1.0, delta=1e-9)

    def test_the_limits_follow_the_year(self):
        self.assertEqual(S.limits(2025)["suv"], 31300)
        self.assertEqual(S.limits(2026)["s179"], 2560000)
        self.assertEqual(S.limits(2027)["phase_out"], 4230000)
        self.assertEqual(S.limits(2030)["s179"], 2640000)   # the last published year, not a guess

    def test_the_same_purchase_one_month_apart(self):
        timing = S.compare_timing(S.ca_default())
        self.assertEqual(timing["this_year"]["convention"], "mq")
        self.assertEqual(timing["next_year"]["convention"], "half")
        self.assertAlmostEqual(timing["this_year"]["tax_saved"], 39658.27, delta=0.005)
        self.assertAlmostEqual(timing["next_year"]["tax_saved"], 41210.62, delta=0.005)
        self.assertAlmostEqual(timing["difference"], -1552.35, delta=0.005)

    def test_broken_input_does_not_crash(self):
        result = S.compute_year({"year": 2026, "federal_rate": 24, "state": "CA",
                                 "assets": [{"name": "Junk", "cost": "abc", "cls": "5",
                                             "kind": "equipment", "in_service": "nope"}]})
        self.assertEqual(result["totals"]["cost"], 0)
        self.assertTrue(result["warnings"])


class TestThePage(unittest.TestCase):
    """index.html ships the same arithmetic and nothing it cannot reach."""

    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8")
        cls.script = re.search(r"<script>(.*)</script>", cls.html, re.S).group(1)

    def test_every_element_the_script_reads_exists(self):
        ids = set(re.findall(r'id="([A-Za-z0-9_-]+)"', self.html))
        referenced = set(re.findall(r'\$\("([A-Za-z0-9_-]+)"\)', self.script))
        self.assertTrue(referenced, "the page script reads no element by id")
        self.assertEqual(referenced - ids, set(), "the script reads an id the page does not have")
        duplicates = {i for i in ids if self.html.count('id="%s"' % i) > 1}
        self.assertEqual(duplicates, set(), "duplicate ids")

    def test_the_page_offers_the_online_calculators_and_the_app(self):
        self.assertIn("https://capexdocket.pages.dev/section-179-calculator", self.html)
        self.assertIn("https://capexdocket.pages.dev/macrs-depreciation-calculator", self.html)
        self.assertIn("https://gjsdly.gumroad.com/l/capexdocket-pro", self.html)
        self.assertIn("$19 once", self.html)

    def test_the_limits_on_the_page_are_the_limits_in_the_code(self):
        for year, block in (("2025", "s179:2500000,phase_out:4000000,suv:31300"),
                            ("2026", "s179:2560000,phase_out:4090000,suv:32000"),
                            ("2027", "s179:2640000,phase_out:4230000,suv:33100")):
            self.assertIn(block, self.script.replace(" ", ""))
            self.assertEqual(S.LIMITS[int(year)]["suv"],
                             int(block.split("suv:")[1]))

    def test_no_network_call_leaves_the_page(self):
        self.assertIsNone(re.search(r"\bfetch\s*\(", self.script))
        self.assertIsNone(re.search(r"XMLHttpRequest", self.script))

    @unittest.skipIf(quickjs is None, "QuickJS is not installed")
    def _ctx(self):
        ctx = quickjs.Context()
        ctx.eval(
            "var document={getElementById:function(){return {value:'',textContent:'',innerHTML:'',"
            "hidden:false,className:'',style:{},addEventListener:function(){},appendChild:function(){},"
            "children:[]};},createElement:function(){return {type:'',textContent:'',value:'',selected:false,"
            "setAttribute:function(){},addEventListener:function(){},appendChild:function(){}};}};"
        )
        ctx.eval(self.script)
        return ctx

    @unittest.skipIf(quickjs is None, "QuickJS is not installed")
    def test_page_javascript_reproduces_the_python(self):
        ctx = self._ctx()
        cases = [S.PRESETS[name]() for name in S.PRESETS]
        cases.append({"year": 2026, "federal_rate": 24, "state": "CT", "state_rate": 5,
                      "business_income": 220000,
                      "assets": [{"name": "Printer", "cost": 30000, "use": 100,
                                  "in_service": "2026-03-01", "cls": "5", "kind": "equipment",
                                  "acquired": "2026-02-01", "election": "none"}]})
        for payload in cases:
            with self.subTest(state=payload["state"]):
                ctx.set("IN", json.dumps(payload))
                page = json.loads(ctx.eval("JSON.stringify(computeYear(JSON.parse(IN)))"))
                cli = S.compute_year(payload)
                for key, value in cli["totals"].items():
                    self.assertAlmostEqual(page["totals"][key], value, delta=0.0051, msg=key)
                for got, want in zip(page["rows"], cli["rows"]):
                    for key in ("basis", "s179", "bonus", "macrs_year1", "year1", "fed_tax",
                                "state_deduction", "state_tax", "carried"):
                        self.assertAlmostEqual(got[key], want[key], delta=0.0051,
                                               msg="%s.%s" % (want["name"], key))
                self.assertEqual(page["convention"]["convention"], cli["convention"]["convention"])


class TestCommandLine(unittest.TestCase):
    """The commands a reader copies out of the README."""

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "section179.py"), *args],
                              capture_output=True, text=True, cwd=ROOT)

    def test_default_run_reports_the_reference_year(self):
        out = self.run_cli().stdout
        self.assertIn("123,400.00", out)
        self.assertIn("30,000.00", out)
        self.assertIn("$112,367.38", out)
        self.assertIn("mid-quarter", out)

    def test_presets_compare_three(self):
        out = self.run_cli("--presets").stdout.splitlines()
        self.assertEqual(len(out), 5)   # header, rule, three rows
        self.assertIn("ca-default", out[2])

    def test_an_asset_can_be_typed(self):
        out = self.run_cli("--asset", "Lathe:48000:7:equipment:2026-12-28", "--state", "TX",
                           "--state-rate", "0", "--income", "300000").stdout
        self.assertIn("Lathe", out)
        self.assertIn("48,000.00", out)

    def test_timing_compares_december_and_january(self):
        out = self.run_cli("--timing").stdout
        self.assertIn("31 DEC vs 2 JAN", out)
        self.assertIn("-$1,552.35 for the later date", out)

    def test_json_parses(self):
        payload = json.loads(self.run_cli("--json", "--preset", "ny-roof").stdout)
        self.assertAlmostEqual(payload["totals"]["after_tax_cost"], 68697.54, delta=0.01)
        self.assertEqual(payload["convention"]["convention"], "half")

    def test_csv_has_a_header_and_the_assets(self):
        out = self.run_cli("--csv").stdout.strip().splitlines()
        self.assertTrue(out[0].startswith("asset,placed_in_service,class,cost"))
        self.assertEqual(len(out), 5)      # header, three assets, total
        self.assertTrue(out[-1].startswith("Total"))

    def test_classes_command_lists_the_tables(self):
        out = self.run_cli("--classes").stdout
        self.assertIn("39-year straight line", out)
        self.assertEqual(len(out.strip().splitlines()), 7)

    def test_an_unknown_preset_says_what_is_available(self):
        result = self.run_cli("--preset", "mars")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Unknown preset", result.stderr)

    def test_a_half_typed_asset_is_refused(self):
        result = self.run_cli("--asset", "Lathe:48000")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("NAME:COST:CLASS:KIND:DATE", result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
