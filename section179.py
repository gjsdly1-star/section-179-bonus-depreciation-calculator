#!/usr/bin/env python3
"""Section 179, bonus depreciation and MACRS — one year of equipment, itemised.

What this answers, for a tax year and a list of purchases:

  * the Section 179 deduction, after the dollar limit, the phase-out above the
    purchase threshold and the business-income ceiling,
  * bonus depreciation on what §179 did not take, including the 2025-01-19
    acquisition cut-off that decides 100% against the old phase-down,
  * the MACRS schedule, half-year or mid-quarter, with the 40% test that
    switches the whole year,
  * the state column, for the states whose rule differs from the federal one,
  * and the tax each of those saves, so the purchase has an after-tax price.

Every limit and rate is printed with the document it comes from; see
sources/README.md. The arithmetic is taken, unchanged, from CapExDocket
(https://capexdocket.pages.dev) and the figures in the README are that engine's
output. Standard library only, no account, no key, no network call.

NOT TAX ADVICE. This models the federal rules and the state mechanisms below;
it does not model AMT, NOL valuation, recapture, the §280F caps in later years,
or a state it does not list.

    python3 section179.py                                  # the reference year
    python3 section179.py --preset ny-roof
    python3 section179.py --asset "Lathe:48000:7:equipment:2026-12-28" --state TX
    python3 section179.py --timing                          # 31 Dec against 2 Jan
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import sys

VERSION = "1.0.0"
VERIFIED = "2026-12-12"

# --------------------------------------------------------------------- limits
# Section 179 dollar limit, phase-out threshold and heavy-SUV sublimit by the
# year the property is placed in service.
#   2025: IRC 179(b) as amended by P.L. 119-21; Pub. 946 (2025)
#   2026: Rev. Proc. 2025-32 §4.24
#   2027: Rev. Proc. 2026-35
LIMITS = {
    2025: {"s179": 2_500_000, "phase_out": 4_000_000, "suv": 31_300},
    2026: {"s179": 2_560_000, "phase_out": 4_090_000, "suv": 32_000},
    2027: {"s179": 2_640_000, "phase_out": 4_230_000, "suv": 33_100},
}

# Bonus depreciation. Property ACQUIRED after 2025-01-19 is 100% (IRC
# 168(k)(1)(A) as amended by P.L. 119-21 §70301; IRS Notice 2026-11); property
# acquired on or before that date stays on the old phase-down.
BONUS_CUTOFF = "2025-01-20"
OLD_PHASE_DOWN = {2025: 0.40, 2026: 0.20, 2027: 0.0}

# Passenger automobile §280F first-year limit (Rev. Proc. 2026-15 for 2026).
CAR_CAPS = {
    2025: {"with_bonus": 20_200, "no_bonus": 12_200},
    2026: {"with_bonus": 20_300, "no_bonus": 12_300},
}

# ------------------------------------------------------------------- MACRS
# IRS Publication 946 (2025), Appendix A. A-1 half-year; A-2..A-5 mid-quarter.
# 3-, 5-, 7-, 10-year: 200% declining balance. 15-, 20-year: 150%. The switch to
# straight line is built into the printed rates.
TABLES = {
    "half": {
        "3": [33.33, 44.45, 14.81, 7.41],
        "5": [20.00, 32.00, 19.20, 11.52, 11.52, 5.76],
        "7": [14.29, 24.49, 17.49, 12.49, 8.93, 8.92, 8.93, 4.46],
        "10": [10.00, 18.00, 14.40, 11.52, 9.22, 7.37, 6.55, 6.55, 6.56, 6.55, 3.28],
        "15": [5.00, 9.50, 8.55, 7.70, 6.93, 6.23, 5.90, 5.90, 5.91, 5.90, 5.91, 5.90, 5.91, 5.90, 5.91, 2.95],
        "20": [3.750, 7.219, 6.677, 6.177, 5.713, 5.285, 4.888, 4.522, 4.462, 4.461, 4.462, 4.461,
               4.462, 4.461, 4.462, 4.461, 4.462, 4.461, 4.462, 4.461, 2.231],
    },
    "q1": {
        "3": [58.33, 27.78, 12.35, 1.54],
        "5": [35.00, 26.00, 15.60, 11.01, 11.01, 1.38],
        "7": [25.00, 21.43, 15.31, 10.93, 8.75, 8.74, 8.75, 1.09],
        "10": [17.50, 16.50, 13.20, 10.56, 8.45, 6.76, 6.55, 6.55, 6.56, 6.55, 0.82],
        "15": [8.75, 9.13, 8.21, 7.39, 6.65, 5.99, 5.90, 5.91, 5.90, 5.91, 5.90, 5.91, 5.90, 5.91, 5.90, 0.74],
        "20": [6.563, 7.000, 6.482, 5.996, 5.546, 5.130, 4.746, 4.459, 4.459, 4.459, 4.459, 4.460,
               4.459, 4.460, 4.459, 4.460, 4.459, 4.460, 4.459, 4.460, 0.565],
    },
    "q2": {
        "3": [41.67, 38.89, 14.14, 5.30],
        "5": [25.00, 30.00, 18.00, 11.37, 11.37, 4.26],
        "7": [17.85, 23.47, 16.76, 11.97, 8.87, 8.87, 8.87, 3.34],
        "10": [12.50, 17.50, 14.00, 11.20, 8.96, 7.17, 6.55, 6.55, 6.56, 6.55, 2.46],
        "15": [6.25, 9.38, 8.44, 7.59, 6.83, 6.15, 5.91, 5.90, 5.91, 5.90, 5.91, 5.90, 5.91, 5.90, 5.91, 2.21],
        "20": [4.688, 7.148, 6.612, 6.116, 5.658, 5.233, 4.841, 4.478, 4.463, 4.463, 4.463, 4.463,
               4.463, 4.462, 4.463, 4.462, 4.463, 4.462, 4.463, 4.463, 1.673],
    },
    "q3": {
        "3": [25.00, 50.00, 16.67, 8.33],
        "5": [15.00, 34.00, 20.40, 12.24, 11.30, 7.06],
        "7": [10.71, 25.51, 18.22, 13.02, 9.30, 8.85, 8.86, 5.53],
        "10": [7.50, 18.50, 14.80, 11.84, 9.47, 7.58, 6.55, 6.55, 6.56, 6.55, 4.10],
        "15": [3.75, 9.63, 8.66, 7.80, 7.02, 6.31, 5.90, 5.90, 5.91, 5.90, 5.91, 5.90, 5.91, 5.90, 5.91, 3.69],
        "20": [2.813, 7.289, 6.742, 6.237, 5.769, 5.336, 4.936, 4.566, 4.460, 4.460, 4.460, 4.460,
               4.461, 4.460, 4.461, 4.460, 4.461, 4.460, 4.461, 4.460, 2.788],
    },
    "q4": {
        "3": [8.33, 61.11, 20.37, 10.19],
        "5": [5.00, 38.00, 22.80, 13.68, 10.94, 9.58],
        "7": [3.57, 27.55, 19.68, 14.06, 10.04, 8.73, 8.73, 7.64],
        "10": [2.50, 19.50, 15.60, 12.48, 9.98, 7.99, 6.55, 6.55, 6.56, 6.55, 5.74],
        "15": [1.25, 9.88, 8.89, 8.00, 7.20, 6.48, 5.90, 5.90, 5.90, 5.91, 5.90, 5.91, 5.90, 5.91, 5.90, 5.17],
        "20": [0.938, 7.430, 6.872, 6.357, 5.880, 5.439, 5.031, 4.654, 4.458, 4.458, 4.458, 4.458,
               4.458, 4.458, 4.458, 4.458, 4.458, 4.459, 4.458, 4.459, 3.901],
    },
}

CLASSES = {
    "3": "3-year (tractor units, over-the-road trailers, racehorses)",
    "5": "5-year (computers, office equipment, cars, light trucks, machinery)",
    "7": "7-year (furniture, farm machinery, most manufacturing equipment)",
    "10": "10-year (vessels, barges, tugs, certain agricultural structures)",
    "15": "15-year (land improvements, roads, fences, qualified retail improvement)",
    "20": "20-year (farm buildings, other structures)",
    "39": "39-year straight line (roof, HVAC, fire and alarm — qualified real property)",
}

KINDS = {
    "equipment": {"label": "Equipment, machinery, tools, furniture", "s179": True},
    "software": {"label": "Off-the-shelf software", "s179": True},
    "suv": {"label": "Heavy SUV / pickup, 6,001–14,000 lb GVWR", "s179": True, "suv": True},
    "car": {"label": "Passenger car, 6,000 lb GVWR or less", "s179": True, "car": True},
    "qip": {"label": "Qualified improvement to a building (roof, HVAC, fire, alarm)", "s179": True},
    "land": {"label": "Land, buildings, inventory (not depreciable here)", "s179": False, "real": True},
}

# ------------------------------------------------------------------- states
# Only the states whose rule this build could read are listed with their own
# mechanism; every other state is treated as following the federal figures and
# says so in a warning. Fields: bonus (federal | none | preOBBBA | addback),
# pct (share added back), s179 (federal | {cap, phase_out}), s179_addback.
NO_INCOME_TAX = {"AK", "FL", "NV", "NH", "SD", "TN", "TX", "WA", "WY"}

STATES = {
    "CA": {"name": "California", "bonus": "none", "s179": {"cap": 25_000, "phase_out": 200_000},
           "source": "Cal. Rev. & Tax. Code §17250(a)(11), §17255; FTB 3885A",
           "note": "No federal bonus depreciation. Section 179 capped at $25,000, reduced dollar "
                   "for dollar above $200,000 of qualifying purchases."},
    "CT": {"name": "Connecticut", "bonus": "addback", "pct": 1.0, "s179_addback": 0.8,
           "source": "Conn. add-back rule, 2026 state conformity matrix",
           "note": "Adds back the federal bonus and 80% of the federal §179 amount, then recovers "
                   "25% a year over four years (recovery not modelled)."},
    "DE": {"name": "Delaware", "bonus": "preOBBBA", "source": "Delaware conformity matrix, 2026",
           "note": "Has not adopted the 100% rate; property placed in service in 2026 uses the old "
                   "phase-down percentage."},
    "FL": {"name": "Florida", "bonus": "addback", "pct": 1.0,
           "source": "Florida add-back rule, 2026 state conformity matrix", "no_pit": True,
           "note": "No personal income tax; the corporate tax adds back federal bonus over seven years."},
    "GA": {"name": "Georgia", "bonus": "none",
           "source": "Georgia Department of Revenue (has not adopted §168(k))",
           "note": "Does not follow federal bonus depreciation; a separate Georgia schedule applies."},
    "HI": {"name": "Hawaii", "bonus": "none", "source": "2026 state conformity summary (WeCostSeg)"},
    "MD": {"name": "Maryland", "bonus": "addback", "pct": 1.0,
           "source": "Maryland add-back rule (Form 500DM), 2026",
           "note": "Adds back federal bonus except for qualified manufacturing entities."},
    "MA": {"name": "Massachusetts", "bonus": "none", "source": "2026 state conformity summary (WeCostSeg)"},
    "NC": {"name": "North Carolina", "bonus": "addback", "pct": 0.85,
           "s179": {"cap": 25_000, "phase_out": 200_000}, "s179_addback": 0.85,
           "source": "N.C. Gen. Stat. §105-153.6; D-400 Schedule S",
           "note": "Adds back 85% of federal bonus; a quarter of the state §179 cap applies."},
    "NJ": {"name": "New Jersey", "bonus": "none", "s179": {"cap": 25_000, "phase_out": 0},
           "source": "N.J.S.A. 54:10A-4(k)(12)-(13); Form GIT-DEP",
           "note": "Decoupled from §168(k) and §179; state §179 limit $25,000."},
    "NY": {"name": "New York", "bonus": "none",
           "source": "N.Y. Tax Law §208(9)(b)(17); Form IT-398, IT-225",
           "note": "No federal bonus depreciation for property placed in service on or after "
                   "June 1, 2003; federal §179 follows."},
    "OH": {"name": "Ohio", "bonus": "addback", "pct": 0.8333, "s179_addback": 0.8333,
           "source": "Ohio 5/6 addition rule, 2026 state conformity matrix",
           "note": "Adds back five sixths of federal bonus and of the §179 excess, recovered over five years."},
    "PA": {"name": "Pennsylvania", "bonus": "none",
           "source": "72 Pa. Stat. §7401; PA PIT Guide (depreciation)",
           "note": "Bonus depreciation is not allowed for Pennsylvania personal income tax."},
    "SC": {"name": "South Carolina", "bonus": "none",
           "source": "S.C. Code 12-6-40, 12-6-50 (IRC §168(k)-(n) not adopted)"},
    "VA": {"name": "Virginia", "bonus": "addback", "pct": 1.0,
           "source": "Virginia fixed-date conformity and depreciation additions",
           "note": "Keeps its own depreciation schedule and adds back federal bonus."},
}


# ------------------------------------------------------------------ arithmetic
def _round(value: float, digits: int = 2) -> float:
    """Round half up, the way the engine's Math.round does."""
    p = 10 ** digits
    return math.floor(value * p + 0.5) / p


def r2(value: float) -> float:
    return _round(value, 2)


def num(value, fallback: float = 0.0) -> float:
    if isinstance(value, bool) or value is None:
        return fallback
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and value.strip():
        try:
            parsed = float(value)
        except ValueError:
            return fallback
        return parsed if math.isfinite(parsed) else fallback
    return fallback


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def month_of(date: str) -> int:
    return int(date[5:7]) if isinstance(date, str) and len(date) >= 10 else 0


def year_of(date: str) -> int:
    return int(date[0:4]) if isinstance(date, str) and len(date) >= 10 else 0


def quarter(date: str) -> int:
    m = month_of(date)
    return (m - 1) // 3 + 1 if m else 0


def limits(year):
    y = int(num(year, 2026))
    if y in LIMITS:
        return LIMITS[y]
    keys = sorted(LIMITS)
    return LIMITS[keys[-1]] if y > keys[-1] else LIMITS[keys[0]]


def car_caps(year):
    return CAR_CAPS.get(int(num(year, 2026)), CAR_CAPS[2026])


def state_for(code: str) -> dict:
    c = (code or "").upper()
    if c in STATES:
        s = STATES[c]
        return {
            "code": c, "name": s["name"], "bonus": s.get("bonus", "federal"),
            "pct": s.get("pct", 1.0), "s179": s.get("s179", "federal"),
            "s179_addback": s.get("s179_addback", 0.0),
            "no_pit": bool(s.get("no_pit")) or c in NO_INCOME_TAX,
            "source": s.get("source", ""), "note": s.get("note", ""), "listed": True,
        }
    return {
        "code": c or "?", "name": c or "Unknown", "bonus": "federal", "pct": 1.0,
        "s179": "federal", "s179_addback": 0.0, "no_pit": c in NO_INCOME_TAX,
        "source": "Not listed in this build: assumed to follow the federal figures.",
        "note": "", "listed": False,
    }


def bonus_rate(asset: dict, rules: str = "federal", state: dict | None = None, year: int = 2026) -> dict:
    """The rate on this asset, and the sentence that explains it."""
    mode = asset.get("bonus_mode") or "auto"
    acquired = asset.get("acquired") or asset.get("in_service") or ""
    placed = year_of(placed_date := asset.get("in_service", "")) or year
    state_rule = (state or {}).get("bonus", "federal") if rules == "state" else "federal"

    if mode == "none":
        return {"rate": 0.0, "rule": "Elected out of bonus depreciation"}
    if state_rule == "none":
        return {"rate": 0.0, "rule": "State allows no bonus depreciation"}

    if acquired >= BONUS_CUTOFF and acquired:
        federal = 1.0
        reason = "Acquired after January 19, 2025 — 100% bonus (P.L. 119-21 §70301)"
    else:
        federal = OLD_PHASE_DOWN.get(placed, 0.0)
        reason = "Acquired on or before January 19, 2025 — old phase-down for %d" % placed
    if mode == "forty":
        federal = min(federal, 0.4)
        reason = "Elected 40% instead of 100% for the first tax year ending after January 19, 2025"
    if state_rule == "preOBBBA":
        old = OLD_PHASE_DOWN.get(placed, 0.0)
        return {"rate": min(federal, old),
                "rule": "State has not adopted the 100% rate — old phase-down applies"}
    return {"rate": federal, "rule": reason}


def rates(cls: str, convention: str, quarter_no: int, month: int = 1) -> list:
    """MACRS percentages for a class under a convention, as fractions."""
    c = str(cls)
    if c == "39":
        m = _clamp(month or 1, 1, 12)
        out = [((12 - m + 0.5) / 12) / 39]
        out.extend([1 / 39] * 38)
        out.append(1 - sum(out))
        return out
    key = ("q%d" % (quarter_no or 4)) if convention == "mq" else "half"
    row = TABLES.get(key, TABLES["half"]).get(c)
    return [p / 100.0 for p in row] if row else []


def class_life(cls: str) -> int:
    return 39 if str(cls) == "39" else int(num(cls, 7))


# --------------------------------------------------------------- per asset
def detail(asset: dict, ctx: dict) -> dict:
    basis = r2(num(asset.get("cost")) * _clamp(num(asset.get("use"), 100), 0, 100) / 100)
    kind = KINDS.get(asset.get("kind") or "equipment", KINDS["equipment"])
    cls = str(asset.get("cls") or "5")
    real = bool(kind.get("real")) or cls == "39"
    q = quarter(asset.get("in_service") or "")
    is_state = ctx.get("rules") == "state"
    state = ctx.get("state")
    use_ok = num(asset.get("use"), 100) > 50

    s179 = max(0.0, r2(num(ctx.get("s179_allowed"), 0)))
    cap = basis
    if not kind.get("s179") or not use_ok:
        s179 = 0.0
    if kind.get("suv"):
        cap = min(basis, ctx["limits"]["suv"])
    if kind.get("car"):
        cap = 0.0
        s179 = 0.0
    if real:
        s179 = 0.0
    s179 = min(s179, cap)

    bonus = bonus_rate(asset, "state" if is_state else "federal", state, ctx["year"])
    bonus_amount = 0.0
    if not real and use_ok and basis - s179 > 0:
        base = basis - s179
        if kind.get("car"):
            base = max(0.0, min(base, car_caps(ctx["year"])["with_bonus"]))
        bonus_amount = r2(base * bonus["rate"])

    macrs_base = max(0.0, r2(basis - s179 - bonus_amount))
    conv = "mm" if real else ("mq" if ctx.get("convention") == "mq" else "half")
    table = rates(cls, conv, q, month_of(asset.get("in_service") or ""))

    schedule = []
    left = macrs_base
    for y, pct in enumerate(table):
        if left <= 0.004:
            break
        amount = left if y == len(table) - 1 else min(left, r2(macrs_base * pct))
        schedule.append(r2(amount))
        left = r2(left - amount)

    year1 = r2(s179 + bonus_amount + (schedule[0] if schedule else 0))
    cap_hit = False
    if kind.get("car"):
        ceiling = car_caps(ctx["year"])["with_bonus" if bonus_amount > 0 else "no_bonus"]
        if year1 > ceiling:
            cap_hit = True
            year1 = ceiling
            schedule.insert(0, 0.0)

    return {
        "name": asset.get("name") or "Asset",
        "cost": r2(num(asset.get("cost"))),
        "use": _clamp(num(asset.get("use"), 100), 0, 100),
        "cls": cls, "kind": asset.get("kind") or "equipment",
        "in_service": asset.get("in_service") or "",
        "quarter": q, "basis": basis, "s179_cap": r2(cap),
        "s179": s179, "bonus_rate": bonus["rate"], "bonus_rule": bonus["rule"],
        "bonus": bonus_amount, "macrs_base": macrs_base, "convention": conv,
        "year1": year1, "cap_hit": cap_hit, "schedule": schedule,
        "schedule_total": r2(sum(schedule)),
    }


# ------------------------------------------------------------- the §179 plan
def s179_dollar_limit(assets: list, L: dict, other179: float = 0) -> dict:
    total = 0.0
    for a in assets:
        kind = KINDS.get(a.get("kind") or "equipment", KINDS["equipment"])
        if not kind.get("s179") or num(a.get("use"), 100) <= 50:
            continue
        total += r2(num(a.get("cost")) * _clamp(num(a.get("use"), 100), 0, 100) / 100)
    total += num(other179)
    reduced = max(0.0, L["s179"] - max(0.0, total - L["phase_out"]))
    return {
        "total_placed_in_service": r2(total),
        "phase_out_start": L["phase_out"],
        "dollar_limit": r2(reduced),
        "phased": total > L["phase_out"],
        "reduction": r2(max(0.0, total - L["phase_out"])),
    }


def s179_plan(payload: dict, L: dict) -> dict:
    assets = payload["assets"]
    dl = s179_dollar_limit(assets, L, payload.get("other179", 0))
    income = max(0.0, num(payload.get("business_income")))
    remaining = dl["dollar_limit"]
    remaining_income = income
    allocated = []
    for a in assets:
        kind = KINDS.get(a.get("kind") or "equipment", KINDS["equipment"])
        basis = r2(num(a.get("cost")) * _clamp(num(a.get("use"), 100), 0, 100) / 100)
        election = a.get("election", "max")
        if election == "none":
            want = 0.0
        elif election in (None, "", "max"):
            want = basis
        else:
            want = max(0.0, min(basis, num(election)))
        if not kind.get("s179") or num(a.get("use"), 100) <= 50:
            want = 0.0
        if kind.get("suv"):
            want = min(want, L["suv"])
        if kind.get("car"):
            want = min(want, car_caps(payload["year"])["with_bonus"])
        allowed = max(0.0, min(want, remaining, remaining_income))
        remaining = r2(remaining - allowed)
        remaining_income = r2(remaining_income - allowed)
        allocated.append({"want": r2(want), "allowed": r2(allowed),
                          "carried": r2(max(0.0, want - allowed))})
    return {
        "dollar": dl,
        "business_income": income,
        "total_allowed": r2(sum(x["allowed"] for x in allocated)),
        "total_carried": r2(sum(x["carried"] for x in allocated)),
        "per_asset": allocated,
        "income_limited": any(x["carried"] > 0.004 for x in allocated),
    }


def convention_test(assets: list, plan: dict) -> dict:
    """The 40% test: more than 40% of the year's test basis in the last quarter.

    Basis for the test ignores bonus depreciation and is reduced by §179
    (Pub. 946, "Mid-quarter convention").
    """
    total = q4 = 0.0
    rows = []
    for i, a in enumerate(assets):
        kind = KINDS.get(a.get("kind") or "equipment", KINDS["equipment"])
        if kind.get("real") or str(a.get("cls")) == "39":
            continue
        basis = r2(num(a.get("cost")) * _clamp(num(a.get("use"), 100), 0, 100) / 100)
        test_basis = max(0.0, basis - (plan["per_asset"][i]["allowed"] if plan["per_asset"] else 0))
        total += test_basis
        if quarter(a.get("in_service") or "") == 4:
            q4 += test_basis
        rows.append({"name": a.get("name") or "Asset", "basis": r2(test_basis),
                     "quarter": quarter(a.get("in_service") or "")})
    total, q4 = r2(total), r2(q4)
    share = q4 / total if total > 0 else 0.0
    applies = total > 0 and q4 > 0 and share > 0.4
    return {
        "basis": total, "q4_basis": q4, "share": share,
        "applies": applies, "convention": "mq" if applies else "half",
        "rows": rows,
    }


def compute_year(payload: dict) -> dict:
    year = int(num(payload.get("year"), 2026))
    assets = []
    for i, a in enumerate(payload.get("assets") or []):
        item = dict(a)
        item.setdefault("name", "Asset %d" % (i + 1))
        assets.append(item)
    L = limits(year)
    plan = s179_plan({"assets": assets, "year": year, "other179": payload.get("other179", 0),
                      "business_income": payload.get("business_income")}, L)
    test = convention_test(assets, plan)

    fed_rate = _clamp(num(payload.get("federal_rate"), 24), 0, 60) / 100
    state = state_for(payload.get("state", ""))
    state_rate = 0.0 if state["no_pit"] else _clamp(num(payload.get("state_rate"), 0), 0, 25) / 100

    fed_rows = [detail(a, {"year": year, "limits": L, "convention": test["convention"],
                           "s179_allowed": plan["per_asset"][i]["allowed"], "rules": "federal"})
                for i, a in enumerate(assets)]

    # The state column: same assets, the state's mechanism and its §179 ceiling.
    state_limit = state["s179"] if isinstance(state["s179"], dict) else None
    state_remaining = float(state_limit["cap"]) if state_limit else float("inf")
    if state_limit and state_limit.get("phase_out"):
        base = 0.0
        for a in assets:
            kind = KINDS.get(a.get("kind") or "equipment", KINDS["equipment"])
            if not kind.get("s179") or num(a.get("use"), 100) <= 50:
                continue
            base += r2(num(a.get("cost")) * _clamp(num(a.get("use"), 100), 0, 100) / 100)
        state_remaining = max(0.0, state_limit["cap"] - max(0.0, base - state_limit["phase_out"]))

    state_rows = []
    for i, a in enumerate(assets):
        allowed = plan["per_asset"][i]["allowed"]
        if state_limit:
            allowed = min(allowed, max(0.0, state_remaining))
            state_remaining = max(0.0, r2(state_remaining - allowed))
        if state["bonus"] == "addback":
            fed = detail(a, {"year": year, "limits": L, "convention": test["convention"],
                             "s179_allowed": plan["per_asset"][i]["allowed"], "rules": "federal"})
            addback = state["pct"] * fed["bonus"]
            if state["s179_addback"] > 0:
                excess = max(0.0, fed["s179"] - allowed) if state_limit else fed["s179"]
                addback += state["s179_addback"] * excess
            state_rows.append({"year1": r2(fed["year1"] - addback), "s179": fed["s179"],
                               "bonus": fed["bonus"], "macrs_base": fed["macrs_base"],
                               "schedule": fed["schedule"], "addback": r2(addback)})
        else:
            row = detail(a, {"year": year, "limits": L, "convention": test["convention"],
                             "s179_allowed": allowed, "rules": "state", "state": state})
            row["addback"] = 0.0
            state_rows.append(row)

    rows = []
    for i, f in enumerate(fed_rows):
        s = state_rows[i]
        rows.append({
            "name": f["name"], "cost": f["cost"], "use": f["use"], "cls": f["cls"],
            "kind": f["kind"], "in_service": f["in_service"], "quarter": f["quarter"],
            "basis": f["basis"], "s179_cap": f["s179_cap"], "s179": f["s179"],
            "bonus_rate": f["bonus_rate"], "bonus": f["bonus"], "bonus_rule": f["bonus_rule"],
            "macrs_base": f["macrs_base"], "macrs_year1": r2(f["schedule"][0] if f["schedule"] else 0),
            "year1": f["year1"], "cap_hit": f["cap_hit"],
            "carried": plan["per_asset"][i]["carried"],
            "fed_tax": r2(f["year1"] * fed_rate),
            "state_deduction": s["year1"],
            "state_addback": r2(f["year1"] - s["year1"]),
            "state_tax": r2(s["year1"] * state_rate),
            "schedule": f["schedule"], "state_schedule": s["schedule"],
        })

    totals = {
        "cost": r2(sum(r["cost"] for r in rows)),
        "basis": r2(sum(r["basis"] for r in rows)),
        "s179": r2(sum(r["s179"] for r in rows)),
        "bonus": r2(sum(r["bonus"] for r in rows)),
        "macrs_year1": r2(sum(r["macrs_year1"] for r in rows)),
        "year1": r2(sum(r["year1"] for r in rows)),
        "fed_tax": r2(sum(r["fed_tax"] for r in rows)),
        "state_deduction": r2(sum(r["state_deduction"] for r in rows)),
        "state_addback": r2(sum(r["state_addback"] for r in rows)),
        "state_tax": r2(sum(r["state_tax"] for r in rows)),
        "carried": r2(sum(r["carried"] for r in rows)),
    }
    totals["tax_saved"] = r2(totals["fed_tax"] + totals["state_tax"])
    totals["after_tax_cost"] = r2(totals["cost"] - totals["tax_saved"])
    totals["effective_discount"] = totals["tax_saved"] / totals["cost"] if totals["cost"] else 0.0

    years = []
    length = max([len(r["schedule"]) for r in rows], default=0)
    for y in range(length):
        amount = sum(r["schedule"][y] if y < len(r["schedule"]) else 0 for r in rows)
        if y == 0:
            amount += totals["s179"] + totals["bonus"]
        years.append({"year": year + y, "amount": r2(amount)})

    return {
        "version": VERSION, "verified": VERIFIED, "year": year, "limits": L,
        "federal_rate": fed_rate, "state_rate": state_rate, "state": state,
        "plan": plan, "convention": test, "rows": rows, "totals": totals, "years": years,
        "warnings": warnings_for(rows, plan, test, state, L, totals, year),
    }


def warnings_for(rows, plan, test, state, L, totals, year) -> list:
    out = []
    if not rows:
        out.append("No assets yet — add the purchase you are deciding on.")
    for r in rows:
        if r["use"] <= 50 and r["cost"] > 0:
            out.append("%s: business use is %.0f%% — §179 is not allowed at 50%% or less and the "
                       "asset is listed property." % (r["name"], r["use"]))
        if r["cap_hit"]:
            out.append("%s: the first-year deduction is capped by §280F for a passenger automobile "
                       "($%s with the special allowance); later years are capped too."
                       % (r["name"], format(car_caps(year)["with_bonus"], ",")))
        if r["kind"] == "suv" and r["s179_cap"] < r["basis"]:
            out.append("%s: §179 on a 6,001–14,000 lb vehicle stops at $%s; the rest of the basis "
                       "can still go through bonus depreciation."
                       % (r["name"], format(L["suv"], ",")))
        if r["bonus"] == 0 and r["bonus_rate"] == 0 and r["kind"] != "land" and r["use"] > 50 and r["cls"] != "39":
            out.append("%s: no bonus depreciation applies (%s). Only §179 and MACRS reduce this year."
                       % (r["name"], r["bonus_rule"]))
    if test["share"] > 0.4:
        out.append("Mid-quarter convention: $%s of the year's $%s test basis went in service in the "
                   "last three months, so every asset in the year switches to the mid-quarter table."
                   % (format(test["q4_basis"], ",.2f"), format(test["basis"], ",.2f")))
    elif test["share"] > 0.3:
        out.append("Watch the 40%% line: %d%% of this year's basis is already in Q4."
                   % round(test["share"] * 100))
    if plan["dollar"]["phased"]:
        out.append("The §179 dollar limit is reduced dollar for dollar above $%s of qualifying "
                   "purchases: the limit this year is $%s."
                   % (format(plan["dollar"]["phase_out_start"], ","),
                      format(plan["dollar"]["dollar_limit"], ",.0f")))
    if plan["income_limited"]:
        out.append("§179 cannot create or add to a loss: $%s of the election is disallowed this "
                   "year and carries forward." % format(plan["total_carried"], ",.0f"))
    if state["bonus"] != "federal" or state["s179"] != "federal":
        out.append("%s: %s Federal savings are not state savings." % (state["name"], state["note"]))
    if not state["listed"]:
        out.append("%s is not one of the states verified in this build, so the state column assumes "
                   "the state follows the federal figures. Check it before you rely on the number."
                   % state["name"])
    return out


def compare_timing(payload: dict) -> dict:
    """The same purchase on 31 December against 2 January."""
    year = int(num(payload.get("year"), 2026))
    dec = {"year": year, "assets": [], "federal_rate": payload.get("federal_rate"),
           "state": payload.get("state"), "state_rate": payload.get("state_rate"),
           "business_income": payload.get("business_income"), "other179": payload.get("other179")}
    jan = dict(dec, year=year + 1, assets=[])
    for a in payload.get("assets") or []:
        dec["assets"].append(dict(a, in_service="%d-12-31" % year))
        jan["assets"].append(dict(a, in_service="%d-01-02" % (year + 1)))
    this_year = compute_year(dec)
    next_year = compute_year(jan)
    return {
        "this_year": {"year": year, "year1": this_year["totals"]["year1"],
                      "tax_saved": this_year["totals"]["tax_saved"],
                      "convention": this_year["convention"]["convention"]},
        "next_year": {"year": year + 1, "year1": next_year["totals"]["year1"],
                      "tax_saved": next_year["totals"]["tax_saved"],
                      "convention": next_year["convention"]["convention"]},
        "difference": r2(this_year["totals"]["tax_saved"] - next_year["totals"]["tax_saved"]),
    }


# ------------------------------------------------------------------- presets
def ca_default() -> dict:
    """Three purchases, California: the SUV sublimit, the 40% test, no state bonus."""
    return {
        "year": 2026, "federal_rate": 24, "state": "CA", "state_rate": 9.3,
        "business_income": 220_000, "other179": 0,
        "assets": [
            {"name": "CNC router", "cost": 85_000, "use": 100, "in_service": "2026-02-14",
             "cls": "7", "kind": "equipment", "acquired": "2026-02-10", "election": "max"},
            {"name": "Pickup (GVWR 9,200 lb)", "cost": 62_000, "use": 100, "in_service": "2026-12-18",
             "cls": "5", "kind": "suv", "acquired": "2026-12-15", "election": "max"},
            {"name": "Laptops and dock", "cost": 6_400, "use": 100, "in_service": "2026-03-02",
             "cls": "5", "kind": "equipment", "acquired": "2026-02-28", "election": "max"},
        ],
    }


def tx_pickup() -> dict:
    """A December pickup and laptops in Texas: the §179 SUV cap, and no state income tax."""
    return {
        "year": 2026, "federal_rate": 24, "state": "TX", "state_rate": 0,
        "business_income": 220_000, "other179": 0,
        "assets": [
            {"name": "Pickup (GVWR 9,200 lb)", "cost": 62_000, "use": 100, "in_service": "2026-12-18",
             "cls": "5", "kind": "suv", "acquired": "2026-12-15", "election": "max"},
            {"name": "Laptops and dock", "cost": 6_400, "use": 100, "in_service": "2026-03-02",
             "cls": "5", "kind": "equipment", "acquired": "2026-02-28", "election": "max"},
        ],
    }


def ny_roof() -> dict:
    """A roof and HVAC job in New York: 39-year straight line, and no state bonus at all."""
    return {
        "year": 2026, "federal_rate": 24, "state": "NY", "state_rate": 6.85,
        "business_income": 220_000, "other179": 0,
        "assets": [
            {"name": "Roof and HVAC (QIP)", "cost": 48_000, "use": 100, "in_service": "2026-11-20",
             "cls": "39", "kind": "qip", "acquired": "2026-11-18", "election": "max"},
            {"name": "CNC router", "cost": 30_000, "use": 100, "in_service": "2026-05-10",
             "cls": "7", "kind": "equipment", "acquired": "2026-05-08", "election": "max"},
        ],
    }


PRESETS = {"ca-default": ca_default, "tx-pickup": tx_pickup, "ny-roof": ny_roof}


# -------------------------------------------------------------------- output
def money(value, digits: int = 2) -> str:
    if value is None:
        return "—"
    value = float(value)
    return "%s$%s" % ("-" if value < 0 else "", format(abs(value), ",.%df" % digits))


def report(result: dict, title: str = "") -> str:
    t, p, c, st = result["totals"], result["plan"], result["convention"], result["state"]
    L = result["limits"]
    out = []
    if title:
        out.append(title)
    out.append("SECTION 179, BONUS & MACRS — tax year %d" % result["year"])
    out.append("=" * 78)
    out.append("Federal %.1f%% · %s %.2f%% · business income %s"
               % (result["federal_rate"] * 100, st["name"], result["state_rate"] * 100,
                  money(p["business_income"], 0)))
    out.append("Limits: §179 %s · phase-out above %s · heavy SUV sublimit %s"
               % (money(L["s179"], 0), money(L["phase_out"], 0), money(L["suv"], 0)))
    if c["convention"] == "mq":
        convention_text = ("mid-quarter (the 40%% test triggered: %.0f%% of the test basis "
                           "went in service in Q4)" % (c["share"] * 100))
    else:
        convention_text = "half-year"
    out.append("Convention: %s" % convention_text)
    out.append("")
    head = "%-30s %10s %10s %9s %9s %10s" % ("Asset", "Basis", "§179", "Bonus", "MACRS Y1", "Year 1")
    out.append(head)
    out.append("-" * len(head))
    for r in result["rows"]:
        out.append("%-30s %10s %10s %9s %9s %10s" % (
            r["name"][:30], format(r["basis"], ",.2f"), format(r["s179"], ",.2f"),
            format(r["bonus"], ",.2f"), format(r["macrs_year1"], ",.2f"), format(r["year1"], ",.2f")))
    out.append("-" * len(head))
    out.append("%-30s %10s %10s %9s %9s %10s" % (
        "TOTAL", format(t["basis"], ",.2f"), format(t["s179"], ",.2f"),
        format(t["bonus"], ",.2f"), format(t["macrs_year1"], ",.2f"), format(t["year1"], ",.2f")))
    out.append("")
    out.append("WHAT IT SAVES")
    out.append("  Federal deduction this year      %s" % money(t["year1"]))
    out.append("  Federal tax at %.1f%%             %s" % (result["federal_rate"] * 100, money(t["fed_tax"])))
    out.append("  %-8s deduction              %s" % (st["code"], money(t["state_deduction"])))
    out.append("  %-8s tax at %.2f%%            %s" % (st["code"], result["state_rate"] * 100, money(t["state_tax"])))
    out.append("  Tax saved                        %s" % money(t["tax_saved"]))
    out.append("  After-tax cost of the purchase   %s  (%.1f%% off the invoice)"
               % (money(t["after_tax_cost"]), t["effective_discount"] * 100))
    if result["years"]:
        out.append("")
        out.append("FEDERAL DEDUCTION BY YEAR")
        row = "  ".join("%d %s" % (y["year"], format(y["amount"], ",.2f")) for y in result["years"][:6])
        out.append("  " + row)
    if result["warnings"]:
        out.append("")
        out.append("WATCH OUT")
        for w in result["warnings"]:
            out.append("  - " + w)
    return "\n".join(out)


def summary_table(results: list) -> str:
    head = "%-12s %-12s %10s %10s %9s %10s %11s" % (
        "Preset", "State", "§179", "Bonus", "Year 1", "Tax saved", "After tax")
    out = [head, "-" * len(head)]
    for name, r in results:
        out.append("%-12s %-12s %10s %10s %9s %10s %11s" % (
            name, r["state"]["code"], format(r["totals"]["s179"], ",.0f"),
            format(r["totals"]["bonus"], ",.0f"), format(r["totals"]["year1"], ",.0f"),
            format(r["totals"]["tax_saved"], ",.2f"), format(r["totals"]["after_tax_cost"], ",.2f")))
    return "\n".join(out)


def to_csv(result: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    head = ["asset", "placed_in_service", "class", "cost", "business_use_pct", "basis",
            "section_179", "bonus", "macrs_base"]
    length = max([len(r["schedule"]) for r in result["rows"]], default=0)
    head += ["year_%d" % (result["year"] + y) for y in range(length)]
    w.writerow(head)
    for r in result["rows"]:
        line = [r["name"], r["in_service"], r["cls"], r2(r["cost"]), r["use"], r2(r["basis"]),
                r2(r["s179"]), r2(r["bonus"]), r2(r["macrs_base"])]
        for y in range(length):
            amount = r["schedule"][y] if y < len(r["schedule"]) else 0
            if y == 0:
                amount = r2(amount + r["s179"] + r["bonus"])
            line.append(r2(amount))
        w.writerow(line)
    total = ["Total", "", "", r2(result["totals"]["cost"]), "", r2(result["totals"]["basis"]),
             r2(result["totals"]["s179"]), r2(result["totals"]["bonus"]),
             r2(result["totals"]["basis"] - result["totals"]["s179"] - result["totals"]["bonus"])]
    for y in range(length):
        total.append(result["years"][y]["amount"] if y < len(result["years"]) else 0)
    w.writerow(total)
    return buf.getvalue().strip()


# ------------------------------------------------------------------------ CLI
def parse_asset(text: str) -> dict:
    """NAME:COST:CLASS:KIND:DATE[:USE[:ACQUIRED[:ELECTION]]]"""
    parts = text.split(":")
    if len(parts) < 5:
        raise argparse.ArgumentTypeError(
            "an asset needs NAME:COST:CLASS:KIND:DATE, e.g. \"Lathe:48000:7:equipment:2026-12-28\"")
    name, cost, cls, kind, date = parts[0], parts[1], parts[2], parts[3], parts[4]
    if kind not in KINDS:
        raise argparse.ArgumentTypeError("unknown kind %r — one of %s" % (kind, ", ".join(KINDS)))
    if cls not in CLASSES:
        raise argparse.ArgumentTypeError("unknown class %r — one of %s" % (cls, ", ".join(CLASSES)))
    asset = {"name": name, "cost": num(cost), "cls": cls, "kind": kind, "in_service": date,
             "acquired": parts[6] if len(parts) > 6 and parts[6] else date,
             "election": parts[7] if len(parts) > 7 and parts[7] else "max"}
    if len(parts) > 5 and parts[5]:
        asset["use"] = num(parts[5], 100)
    return asset


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Section 179, bonus depreciation and MACRS for one tax year.",
        epilog="Examples: python3 section179.py --preset ny-roof | python3 section179.py --timing")
    p.add_argument("--preset", default="ca-default", help=", ".join(PRESETS))
    p.add_argument("--asset", action="append", type=parse_asset, default=[],
                   metavar="NAME:COST:CLASS:KIND:DATE[:USE[:ACQUIRED[:ELECTION]]]",
                   help="your own purchase; repeat for several (replaces the preset's assets)")
    p.add_argument("--presets", action="store_true", help="compare the three presets and stop")
    p.add_argument("--classes", action="store_true", help="list the MACRS classes and stop")
    p.add_argument("--year", type=int, help="tax year (2025, 2026 or 2027 limits)")
    p.add_argument("--federal-rate", type=float, help="your marginal federal rate, percent")
    p.add_argument("--state", help="two-letter state code")
    p.add_argument("--state-rate", type=float, help="state income tax rate, percent")
    p.add_argument("--income", type=float, dest="business_income", help="business income that §179 can offset")
    p.add_argument("--other179", type=float, help="§179 taken on property not listed here")
    p.add_argument("--timing", action="store_true", help="31 December against 2 January")
    p.add_argument("--json", action="store_true", help="the whole result as JSON")
    p.add_argument("--csv", action="store_true", help="the asset rows as CSV")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    if args.classes:
        for cls, label in CLASSES.items():
            print("%-3s %s" % (cls, label))
        return 0
    if args.presets:
        print(summary_table([(name, compute_year(fn())) for name, fn in PRESETS.items()]))
        return 0
    if args.preset not in PRESETS:
        print("Unknown preset %r. Choose one of: %s" % (args.preset, ", ".join(PRESETS)), file=sys.stderr)
        return 2

    payload = PRESETS[args.preset]()
    if args.asset:
        payload["assets"] = args.asset
        payload["name"] = "custom"
    if args.year is not None:
        payload["year"] = args.year
    if args.federal_rate is not None:
        payload["federal_rate"] = args.federal_rate
    if args.state:
        payload["state"] = args.state
    if args.state_rate is not None:
        payload["state_rate"] = args.state_rate
    if args.business_income is not None:
        payload["business_income"] = args.business_income
    if args.other179 is not None:
        payload["other179"] = args.other179

    if args.timing:
        timing = compare_timing(payload)
        if args.json:
            print(json.dumps(timing, indent=2))
            return 0
        a, b = timing["this_year"], timing["next_year"]
        print("PLACED IN SERVICE 31 DEC vs 2 JAN — %d against %d" % (a["year"], b["year"]))
        print("=" * 62)
        print("  31 Dec %d: year-1 deduction %s, tax saved %s (%s)"
              % (a["year"], money(a["year1"]), money(a["tax_saved"]), a["convention"]))
        print("   2 Jan %d: year-1 deduction %s, tax saved %s (%s)"
              % (b["year"], money(b["year1"]), money(b["tax_saved"]), b["convention"]))
        print("  Difference in tax saved: %s%s" % (
            money(timing["difference"]), " for the later date" if timing["difference"] < 0 else " for December"))
        return 0

    result = compute_year(payload)
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    if args.csv:
        print(to_csv(result))
        return 0
    title = "PRESET %s" % args.preset if args.preset and not args.asset else ""
    print(report(result, title))
    return 0


if __name__ == "__main__":
    sys.exit(main())
