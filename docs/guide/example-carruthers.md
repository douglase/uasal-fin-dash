# Worked example: the Carruthers Far Ultraviolet Camera/Spectrograph (FUVC)

`examples/carruthers/` is a complete project: inputs, a synthetic accounting ledger, the pdmbomgen budget, the rendered
report, checks with receipts, and a work breakdown structure (WBS) dictionary. It exists so that every feature can be seen working on consistent
numbers, and so that a new project has something to copy.

## The scenario

George Carruthers of the Naval Research Laboratory built the Far Ultraviolet Camera/Spectrograph (Apollo experiment S-201):
an electrographic Schmidt camera with an objective grating and a potassium-bromide photocathode, carried to the Moon by
Apollo 16 and operated from the lunar surface by John Young on 21–23 April 1972, the first astronomical observatory on another
world. NRL designed and built it and delivered it to NASA's Manned Spacecraft Center in Houston; two backup units later went to
the Smithsonian. The pdmbomgen project ships a mockup of its bill of materials and budget as its own worked example, and
this project reuses those tables.

The example reports **as of December 1971**, with 18 months of actuals since authority to proceed in July 1970, the qualification
unit tested, the flight unit two weeks late for delivery in February 1972, launch in April and close-out in September 1972.
NRL is the performer; NASA MSC is the customer funding the work through a reimbursable order in three fiscal-year increments
(the federal fiscal year then ran July to June). The report is written for both: NRL's and NASA's leadership read section A,
at a glance; NASA's financial management office reads the NF 533-style detail in sections B to J.

**What is historical**: the instrument, the institutions, the Apollo 16 dates, the people's roles (a principal investigator,
a project manager, and small optics, electronics, mechanical, and detector teams), and the procurement names and
uncertainties in pdmbomgen's `costs.csv`.
**What is invented**: every dollar, every person and transaction, the team size (15 people, about 13 full-time
equivalents at peak), the
milestone slips, the funding increments, the change requests, the data-quality finding and the waiver. Where the public record
was silent the example makes a reasonable guess and says so in `make_data.py`.

## The story the numbers tell

From the build (`finrep build -c examples/carruthers/finrep.toml`):

| Quantity | Amount |
|---|---|
| Baseline (frozen July 1970) | $1,086,962 |
| Authorized change CR-01 (second backup unit, NASA request, June 1971) | +$91,080 |
| Current budget (9b) | $1,178,042 |
| Cumulative actual through December 1971 (7c) | $943,390 |
| Estimate to complete (8a + 8b + 8c) | $259,036 |
| **Estimate at completion (9a)** | **$1,202,425** |
| Variance at completion (9b − 9a) | −$24,383 (2.1% overrun) |
| Unfilled orders outstanding (10) | $55,800 |
| Funding available (FY1971–FY1973) | $1,150,000 → **$52,425 short** |

The estimate to complete splits as NASA Form 533M defines it: 8a is January 1972 ($98,780), 8b February 1972
($36,656) and 8c the balance through close-out in September 1972 ($123,600). The two sides come from different
files. The budget is plan rows only: the frozen baseline (an NRL plan here, not a University of Arizona routed budget)
plus CR-01. The estimate is the actuals to date plus the estimate to complete: staff from `labor_forecast.csv`
($101,641), other costs from `nonlabor_forecast.csv` ($24,100), hardware from pdmbomgen's `costs.csv` ($61,100), and
the `[[indirect]]` rates on those ($72,195).

In the cost report, section C draws each work element as a bar (figure F11): spent to date plus the estimate to
complete, the estimate at completion printed at its end, the budget (9b) as a tick. Under the chart, collapsed, the same
elements are laid out as NASA Form 533M, columns 7a to 10.

The drivers, each with a remark in `narratives.csv`: the electrographic detector (a WAG of $120,000 that has already cost
$135,000 with $45,000 more on order, flagged CHK23 as a stale estimate), the optics (an $85,000 ROM that ran to $105,500 after a
refigure), partly offset by instrument integration and test running under plan. CR-02, a Skylab reflight study, is under consideration and
listed but not counted. One December travel voucher was keyed to January by the accounting office: the December control
total therefore differs from the detail by $1,860 and check R2 fails for that account-period: a *waivable* failure, listed
first. `waivers.csv` carries an approved waiver for it that applies only with waivers on.

## Where an element's money comes from

`finrep build -c examples/carruthers/finrep.toml --explain-wbs 5.1.3` lists every row on Thermal Control and how it got
there: a $4,500 hardware remainder from `costs.csv` spec `RFQ-THERMAL-001` and $270 of G&A on it, against a $4,770
budget from `baseline.csv`. Check CHK33, which lists elements that carry cost but no budget, passes on the example; the tests
blank the `wbs` column on one account's rows to see it fire.

## Trying the labor run rate

`finrep.toml` carries a commented-out `[forecast]` table. With `labor = "run_rate"` the labor forecast is no longer
`labor_forecast.csv` but the average of the last three closed months, October to December 1971 ($18,051 a month of
salary and $2,527 of fringe, 11.93 FTE), held for the nine months to September 1972: $185,206 before indirect, against
$101,641 from the staffing plan. Check CHK32 (information) gives those numbers. With indirect on top, the estimate at
completion rises to $1,341,144, the variance at completion to −$163,102, and the FY1973 funding shortfall (check CHK16) to
$191,144. The staffing plan winds the team down after delivery; a run rate cannot, which is why it is a cross-check
and not the forecast here.

## Cost risk

The fourth report runs the Monte Carlo of [Cost risk](cost-risk.md) on the example: the remaining labor of each WBS
element with the uncertainties in `labor_risk.csv` (signal electronics `+50%/-15%`, the instrument `+30%/-10%`, data
reduction `+40%/-10%`, project management 10%, crew training 25%; 20% elsewhere) and the four open hardware specs
with their `costs.csv` uncertainties. The uncertainties lean high, so the median EAC sits above the point estimate
and fewer than a fifth of the trials finish within the budget; the published page carries the numbers. The widest
single range, and half the EAC's variance, is the electrographic detector's remaining cost (`+75%/-40%`); among the
labor, the data reduction.

## What the example does not show

The example reads the generic ledger extracts, so the University of Arizona adapters' features do not appear in it:
copies inside a UA Analytics export (CHK31), the open-purchase-order list one row per order with its F&A, and check PO1
are exercised by synthetic tests (`tests/test_ua_analytics.py`, `tests/ua_synth.py`) instead. Nor does it start from a
routing workbook; that conversion is a design record kept with the project's data.

## Files

| File | Purpose |
|---|---|
| `finrep.toml` | the configuration (annotated) |
| `wbs.csv` | 40 elements, 22 chargeable leaves: NASA Level 2 + MIL-STD-881 payload Level 4 |
| `object_codes.csv`, `accounts.csv` | NRL-style cost elements and four job orders |
| `team_map.csv`, `rates.csv` | 15 people in five teams; loaded monthly rates by category for FY1971 to FY1973 |
| `labor_forecast.csv`, `nonlabor_forecast.csv` | the estimate to complete (January–September 1972) |
| `labor_risk.csv` | 1σ uncertainty of the remaining labor by WBS element, for the cost-risk report |
| `baseline.csv`, `changes.csv`, `funding.csv`, `milestones.csv` | plan, change log, funding, schedule |
| `po_map.csv`, `narratives.csv`, `waivers.csv` | purchase orders → specs; variance remarks; an approved waiver (applied only with waivers on) |
| `budget/` | pdmbomgen's own Carruthers FUVC tables (`fuvc_pdmout.csv`, `specs.csv`, `bomgen.toml`, `costs.csv`; upstream commit in `UPSTREAM_COMMIT.txt`) with `WBS`, `EOC`, and `Need By` added to `costs.csv` and one cost-only row, `RFQ-FILTER-001` (corrector plates not yet in the CAD export) |
| `data/` | the generated ledger: 478 transactions, 1,106 payroll lines (553 salary, 553 fringe), 19 commitment events, 72 control rows |
| `liens.csv` | four liens and three threats against the `[reserve]` of $45,000; two liens were realized and closed in November 1971 ([Reserve, liens and threats](reserve.md)) |
| `history/` | the report history: one snapshot per report, July to December 1971 ([Report history](history.md)). December's is written by the build |
| `make_history.py` | writes the five earlier snapshots by building the example as of each earlier month, with labor forecast at the planned FTE and the purchase orders open that month (a test asserts the committed files are byte-identical) |
| `make_data.py` | the deterministic generator (fixed seed; a test asserts the committed files are byte-identical) |
| `README.md` | a short pointer to this page |

## Rebuild it

```bash
python3 examples/carruthers/make_data.py        # only if you changed the scenario
finrep build -c examples/carruthers/finrep.toml
finrep report -c examples/carruthers/finrep.toml
finrep wbs-doc -c examples/carruthers/finrep.toml
```

The published site ([report](example/ledger_cost_report.html ':ignore'), [budget by WBS](example/ledger_budget_report.html ':ignore'),
[checks](../example/checks.md), [WBS dictionary](../example/WBS_DICTIONARY.md), [pdmbomgen dashboard](example/budget/dashboard.html ':ignore'))
is rebuilt from these files on every push by `scripts/build_site.sh`.
