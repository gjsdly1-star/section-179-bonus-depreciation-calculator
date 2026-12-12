# Section 179, bonus depreciation & MACRS calculator

**A free, dependency-free calculator for one year of equipment purchases.** In one file: the Section 179 deduction after the dollar limit, the phase-out and the business-income ceiling; bonus depreciation on what §179 did not take, with the 2025-01-19 acquisition cut-off; the MACRS schedule under the half-year or mid-quarter convention; the state column where the state does not follow the federal figures; and the tax each one saves, so the purchase has an after-tax price.

[![tests](https://github.com/gjsdly1-star/section-179-bonus-depreciation-calculator/actions/workflows/test.yml/badge.svg)](https://github.com/gjsdly1-star/section-179-bonus-depreciation-calculator/actions/workflows/test.yml)
[![MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
[![python](https://img.shields.io/badge/python-3.9%2B-blue.svg)](section179.py)

```
$ python3 section179.py
PRESET ca-default
SECTION 179, BONUS & MACRS — tax year 2026
==============================================================================
Federal 24.0% · California 9.30% · business income $220,000
Limits: §179 $2,560,000 · phase-out above $4,090,000 · heavy SUV sublimit $32,000
Convention: mid-quarter (the 40% test triggered: 100% of the test basis went in service in Q4)

Asset                               Basis       §179     Bonus  MACRS Y1     Year 1
-----------------------------------------------------------------------------------
CNC router                      85,000.00  85,000.00      0.00      0.00  85,000.00
Pickup (GVWR 9,200 lb)          62,000.00  32,000.00 30,000.00      0.00  62,000.00
Laptops and dock                 6,400.00   6,400.00      0.00      0.00   6,400.00
-----------------------------------------------------------------------------------
TOTAL                          153,400.00 123,400.00 30,000.00      0.00 153,400.00

WHAT IT SAVES
  Federal deduction this year      $153,400.00
  Federal tax at 24.0%             $36,816.00
  CA       deduction              $45,340.00
  CA       tax at 9.30%            $4,216.62
  Tax saved                        $41,032.62
  After-tax cost of the purchase   $112,367.38  (26.7% off the invoice)

WATCH OUT
  - Pickup (GVWR 9,200 lb): §179 on a 6,001–14,000 lb vehicle stops at $32,000; the rest of the basis can still go through bonus depreciation.
  - Mid-quarter convention: $30,000.00 of the year's $30,000.00 test basis went in service in the last three months, so every asset in the year switches to the mid-quarter table.
  - California: No federal bonus depreciation. Section 179 capped at $25,000, reduced dollar for dollar above $200,000 of qualifying purchases. Federal savings are not state savings.
```

That is a real invoice: an $85,000 CNC router, a $62,000 pickup and $6,400 of laptops, bought in California at a 24% federal rate and 9.3% state rate, with $220,000 of business income. **$153,400 of equipment costs $112,367.38 after the tax it saves** — and the state reaches a different answer from the federal one, which is the part most calculators skip.

## Three years, three lessons

Every figure is printed by the CLI and reproduced to the cent by CapExDocket's engine (see [Verified numbers](#verified-numbers)).

| | California, three buys | Texas pickup | New York roof |
|---|---:|---:|---:|
| Cost of the equipment | $153,400 | $68,400 | $78,000 |
| Section 179 | $123,400 | $38,400 | $30,000 |
| Bonus depreciation | $30,000 | $30,000 | $0 |
| MACRS year 1 | $0 | $0 | $153.85 |
| **Year-1 deduction** | **$153,400** | **$68,400** | **$30,153.85** |
| Federal tax saved (24%) | $36,816.00 | $16,416.00 | $7,236.92 |
| State deduction | $45,340.00 | $68,400.00 | $30,153.85 |
| State tax saved | $4,216.62 | $0 | $2,065.54 |
| **After-tax cost** | **$112,367.38** | **$51,984.00** | **$68,697.54** |

```bash
python3 section179.py --presets        # the three side by side
python3 section179.py --preset tx-pickup
python3 section179.py --preset ny-roof
```

Three things to read out of that table:

- **The pickup is capped twice.** §179 stops at $32,000 on a 6,001–14,000 lb vehicle; the remaining $30,000 of basis goes through 100% bonus depreciation, which is why the year-1 deduction is still the whole $62,000.
- **Texas has no state income tax**, so the state column saves nothing — the same purchase costs $16,416 less in tax instead of $20,632.62.
- **New York allows no bonus and a roof is 39-year property.** A $48,000 roof and HVAC job deducts **$153.85** in its first year: 1.5 months of a 39-year straight line, because November is mid-month. The paid deduction is over four decades, which is why the after-tax price is so much higher than the other two columns.

## The same purchase, 31 December against 2 January

```
$ python3 section179.py --timing
PLACED IN SERVICE 31 DEC vs 2 JAN — 2026 against 2027
==============================================================
  31 Dec 2026: year-1 deduction $153,400.00, tax saved $39,658.27 (mq)
   2 Jan 2027: year-1 deduction $153,400.00, tax saved $41,210.62 (half)
  Difference in tax saved: -$1,552.35 for the later date
```

The deduction is the same $153,400 either way — §179 and bonus take the whole basis in both years. What moves is the **convention**: three December purchases land the whole year in the mid-quarter table, which changes the state column, and the 2027 limits are higher. A calculator that only adds up the federal deduction would call these two identical.

## Quick start

Python 3.9 or newer, standard library only. No `pip install`, no account, no key, no network call.

```bash
git clone https://github.com/gjsdly1-star/section-179-bonus-depreciation-calculator.git
cd section-179-bonus-depreciation-calculator

python3 section179.py                      # the reference year above
python3 section179.py --classes            # the MACRS classes and their lives

# your own purchase: a $48,000 lathe, 7-year property, placed in service on 28 December
python3 section179.py --asset "Lathe:48000:7:equipment:2026-12-28" \
    --state TX --state-rate 0 --income 300000

# several purchases: NAME:COST:CLASS:KIND:DATE[:USE[:ACQUIRED[:ELECTION]]]
python3 section179.py --asset "Lathe:48000:7:equipment:2026-12-28" \
                      --asset "Truck:58000:5:suv:2026-06-01:100:2026-05-30:none" \
                      --state CA --state-rate 9.3
```

Useful flags:

| Flag | What it does |
|---|---|
| `--preset` | `ca-default`, `tx-pickup`, `ny-roof` |
| `--asset` | a purchase as `NAME:COST:CLASS:KIND:DATE[:USE[:ACQUIRED[:ELECTION]]]`; repeat it for several and the preset's assets are replaced |
| `--year` | tax year — uses the 2025, 2026 or 2027 limits |
| `--federal-rate`, `--state-rate` | your marginal rates, in percent |
| `--state` | two-letter code; the 15 states with their own mechanism are modelled, the rest assume federal conformity |
| `--income` | business income §179 can offset (the ceiling that stops it creating a loss) |
| `--other179` | §179 already taken on property not listed here |
| `--timing` | place the same purchases on 31 December and on 2 January and compare |
| `--json`, `--csv` | the result for a spreadsheet or another script |

Classes are `3`, `5`, `7`, `10`, `15`, `20` and `39` (straight line). Kinds are `equipment`, `software`, `suv` (6,001–14,000 lb), `car` (a passenger automobile, §280F), `qip` (a qualified building improvement) and `land`.

### The browser version

Open [`index.html`](index.html) — double-click it, no server, no build. The same arithmetic with an asset register you can edit row by row, the four presets as buttons, the warnings as you type, and the federal deduction year by year. It talks to no server and stores nothing.

## What is charged, and where each number comes from

| Rule | Figure used here | Source |
|---|---|---|
| §179 dollar limit, 2026 | **$2,560,000**; phase-out above **$4,090,000**; heavy-SUV sublimit **$32,000** | Rev. Proc. 2025-32 §4.24 |
| §179 dollar limit, 2025 / 2027 | $2,500,000 / $2,640,000; phase-out $4,000,000 / $4,230,000; SUV $31,300 / $33,100 | IRC 179(b) as amended by P.L. 119-21; Rev. Proc. 2026-35 |
| Bonus depreciation | **100%** on property *acquired* after 2025-01-19; the old phase-down (40% in 2025, 20% in 2026, none from 2027) on property acquired on or before that date | IRC 168(k)(1)(A) as amended by P.L. 119-21 §70301; IRS Notice 2026-11 |
| MACRS percentages | Pub. 946 (2025) Appendix A — A-1 half-year, A-2 to A-5 mid-quarter | [IRS Publication 946](https://www.irs.gov/publications/p946) |
| 39-year property | straight line, mid-month, from the month placed in service | Pub. 946 Table A-7a |
| Passenger automobile, first year | **$20,300** with the special allowance, $12,300 without (2026); $20,200 / $12,200 (2025) | Rev. Proc. 2026-15; Rev. Proc. 2025-16 |
| The 40% test | more than 40% of the year's test basis in Q4 switches every asset to mid-quarter; the test basis is **after** §179 and **before** bonus | IRC 168(d)(3); Pub. 946, "Mid-quarter convention" |
| State rules | 15 states with their own mechanism — CA, CT, DE, FL, GA, HI, MD, MA, NC, NJ, NY, OH, PA, SC, VA | each state's code or form, listed in `STATES` in `section179.py` |

Four things worth knowing about the arithmetic:

- **§179 comes first, and it is capped twice.** The dollar limit (reduced dollar for dollar above the phase-out threshold) is applied before the business-income ceiling. A deduction that would create a loss is disallowed and carries forward.
- **Bonus is computed on what §179 did not take.** `bonus = (basis − §179) × rate`, and MACRS then runs on `basis − §179 − bonus`. That order is why a fully expensed pickup can still show §179 of $32,000.
- **The 40% test never sees bonus.** It uses basis after §179, so expensing a large asset can leave a tiny test basis and push a whole year into mid-quarter — which is exactly what happens in the California preset.
- **The state column is not a percentage of the federal one.** California caps §179 at $25,000 and allows no bonus; Connecticut adds the bonus back; North Carolina adds back 85%; Georgia and New York allow no bonus at all; Texas has no income tax.

## Verified numbers

The three years above are not hand-worked examples. They are the output of [CapExDocket](https://capexdocket.pages.dev)'s own engine for the same purchases, and `tests/test_section179.py` asserts this repository still reaches the same cent:

```bash
python3 tests/test_section179.py     # 32 tests: three years, the rules, the page, the CLI
```

The suite also checks every MACRS table sums to 100%, that `basis = §179 + bonus + MACRS base` on every row, that a 2024 purchase still uses the old phase-down, that the §280F car cap bites at $20,300, and that the page's JavaScript returns the same numbers as the Python (run through QuickJS, so `index.html` cannot quietly disagree with the CLI).

## What this free tool does not model

- AMT and the interaction of a large §179 deduction with it
- NOL valuation, and the cost of a deduction you cannot use this year
- §1245/§1250 recapture when the asset is sold
- the §280F caps in years two and later, and the leased-car inclusion rules
- the state's own depreciation schedule beyond the year-1 deduction, and the recovery of a state add-back
- 179D, cost segregation studies, and partial disposition
- the 51 states that are not in `STATES`

Those are in [CapExDocket's free online calculators](https://capexdocket.pages.dev/) — no account and no card:

| Free calculator | What it adds to this file |
|---|---|
| [Section 179 calculator 2026](https://capexdocket.pages.dev/section-179-calculator) | the same deduction in the browser, with the limit KPI and a 12/31 vs 1/2 comparison |
| [MACRS depreciation calculator](https://capexdocket.pages.dev/macrs-depreciation-calculator) | one asset's whole schedule, class by class and convention by convention |

The paid app does what one file cannot: **an asset register, federal and state columns side by side, a year-by-year schedule for every asset, a CSV and a clean PDF for the accountant** — $19 once at [capexdocket.pages.dev](https://capexdocket.pages.dev/) or [gjsdly.gumroad.com/l/capexdocket-pro](https://gjsdly.gumroad.com/l/capexdocket-pro), with a 7-day refund.

This repository is free and MIT-licensed on purpose: take it apart, change a rate to the one in force, ship it inside your own tooling.

## Contributing

Limits and rates move every autumn. A correction is a one-line change in `section179.py` (`LIMITS`, `BONUS_CUTOFF`, `CAR_CAPS`) plus the same numbers in `index.html` — the test suite names whichever one you forgot. A pull request with the Revenue Procedure or the state form that changed the number is the fastest kind to accept.

## Licence and disclaimer

[MIT](LICENSE). A planning estimate, not tax advice: the year the property is placed in service, the business-use percentage and your own facts decide the deduction, and a state that is not in `STATES` is assumed to follow the federal figures. Ask your accountant before you buy the machine.
