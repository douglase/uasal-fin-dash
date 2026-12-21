# Design: cost-control feature matrix

_What project cost control and reporting practice asks for, what finrep does about each practice today, and which
additions are proposed next. The matrix describes the code as of decision P86; the ranking is a proposal, not a
commitment, and an addition is implemented only once a decision-log row says so. Additions 1, 6 and 7 are (P81),
and addition 2 (P85)._

## Scope of the review

finrep was built from one rule set, NASA's contractor financial reporting (NPR 9501.2E and NASA Form 533), and does
that job fully. A report that satisfies the form tells a reader what was spent and what the project now expects to
spend. Controlling cost needs more: early warning that the estimate is moving, a reserve and a record of what is
drawing on it, a measure of progress that does not depend on spending, and a view of the schedule, because on an
instrument project a month of delay costs a month of the team. This page sets finrep against that wider practice.

| Area | Sources reviewed |
|---|---|
| Financial reporting | NPR 9501.2E and NF 533M/Q; 2 CFR 200 (Uniform Guidance, as revised in 2024) |
| Project management | NPR 7120.5F (space flight projects) and NPR 7120.8A (research and technology projects); SPD-48, the NASA Science Mission Directorate's policy for Class D projects; the NASA Project Planning and Control Handbook (NASA/SP-2016-3424); the NSF Research Infrastructure Guide |
| Cost estimating and risk | NASA Cost Estimating Handbook, version 4.0, with its joint confidence level appendix; GAO-20-195G, *Cost Estimating and Assessment Guide* |
| Performance measurement | EIA-748, *Earned Value Management Systems*, and the NASA Earned Value Management Implementation Handbook; earned schedule (Lipke 2003) |
| Schedule | GAO-16-89G, *Schedule Assessment Guide*; NASA Schedule Management Handbook, revision 2 (2024) |
| Margins and reserves | the NASA standard announcement of opportunity (at least 25% unencumbered cost reserve against the cost to go, liens excluded); GSFC-STD-1000 (the Goddard "Gold Rules", technical margins) |
| Why projects overrun | Bitten, Emmons and Freaner, "Using historical NASA cost and schedule growth to set future program and project reserve guidelines" (IEEE Aerospace Conference, 2007); National Research Council, *Controlling Cost Growth of NASA Earth and Space Science Missions* (2010); NASA Office of Inspector General, IG-12-021; GAO's yearly *NASA: Assessments of Major Projects* |
| Data reliability and controls | GAO-20-283G; the GAO Green Book (already finrep's basis for checks and waivers) |

The NASA documents were read at their source for this review. The GAO, NSF and National Research Council documents
were not reachable and are cited from their published summaries.

Three findings from that literature shape the ranking further down:

1. **Schedule is the largest driver of cost growth.** A project team is close to a fixed monthly cost, so a late
   delivery is paid for at the team's burn rate until the delivery happens. Bitten, Emmons and Freaner studied 40
   NASA missions: cost grew 27% and schedule 22% on average, and instrument development problems were the most
   common cause. The National Research Council found that instrument schedule growth tracks mission cost growth.
2. **Trends warn earlier than levels.** An estimate at completion that sits just under the budget looks healthy in
   any single report. The same estimate, having risen four months in a row, is a different message. Every source
   above asks for the history of the estimate, the reserve, and the milestone dates, not only their current values.
   The NASA Project Planning and Control Handbook lists the indicators to trend: reserve use, cost and obligations
   against plan, staffing against plan, the estimate at completion, slack before key milestones, and the value of the
   liens and threats lists.
3. **Formal earned value is not expected at this size.** NPR 7120.5F requires earned value management above a
   life-cycle cost of $250 million, and SPD-48 exempts Class D projects below $150 million, asking for a monthly
   status "in a format normally produced by the project". NPR 7120.8A asks research projects for planned against
   actual cost. The useful core of earned value, a measure of work done that is independent of money spent, can be
   had from weighted milestones.

## The matrix

Status: **Yes** (implemented), **Partly**, or **No** (not implemented). *Chart* names the figure that shows the
practice today, or `—` where the report gives a table or a check only. Table, figure and check numbers are those of
[Reports and notebooks](../guide/reports.md) and [Checks and waivers](../guide/checks-and-waivers.md).

### Cost collection and data integrity

| Practice | Asked for by | Status | finrep today | Chart |
|---|---|---|---|---|
| One cost database, sliced by work element, element of cost and period | NPR 9501.2E; EIA-748 | **Yes** | `fact_cost`; rule R1 proves the three sums agree every period | — |
| Reconcile to the accounting system every month | GAO-20-283G; institutional policy | **Yes** | R2 against the control totals, to the cent; payroll against the general ledger (R9); balances arithmetic (BAL1) | — |
| Trace every figure to its source file and row | GAO-20-283G | **Yes** | `src_file`, `src_row`, `src_sha256` on every row; code and data commits in `meta.json` | — |
| Standard work breakdown structure with a dictionary | NPR 7120.5; NASA WBS Handbook; MIL-STD-881 | **Yes** | `wbs.csv`, rule R10, the generated WBS dictionary | — |
| Documented exceptions, approved by management | GAO Green Book | **Yes** | optional waivers, with the report marked `DRAFT` until approved | — |
| Open commitments shown apart from cost | NPR 9501.2E (column 10) | **Yes** | encumbrance rows, the open purchase order list, check PO1 | F7 |
| Protect personal pay in shared reports | FCSM Working Paper 22 | **Yes** | salted person keys, complementary small-cell suppression | — |
| Prior-period adjustments and cost transfers reported | 2 CFR 200; NPR 9501.2E | Partly | UA2 lists changes to closed periods between downloads (UA Analytics adapter only); the bridge (F17) shows their total since the last report as *restated*; no list of the transfers | F17 |
| Accrue cost incurred but not yet posted | NPR 9501.2E (accrual basis, section 3.3.2.1); EIA-748 | No | actuals are what the ledger has posted; a subaward that invoices a quarter late understates cost until then | — |

### Baseline, budget and change control

| Practice | Asked for by | Status | finrep today | Chart |
|---|---|---|---|---|
| Time-phased baseline, frozen | EIA-748; GAO-20-195G | **Yes** | `baseline.csv` with `baseline_date`; never derived from the forecast | F1 |
| Change log; only authorized changes move the budget | NPR 9501.2E; EIA-748 | **Yes** | `changes.csv`, reconciled in T7 | — |
| Budget kept apart from funding | NPR 7120.5 | **Yes** | budget (9b) against `funding.csv` by fiscal year, check CHK16 | F6 |
| A named manager for each control account | EIA-748 | Partly | `wbs.csv` has a `cam` column, shown in the WBS dictionary; no report is grouped by it | — |
| Reserve held apart from the distributed budget | NPR 7120.5 (unallocated future expenses); NSF Research Infrastructure Guide (contingency) | Partly | `[reserve] amount` states the reserve available; it is the project's figure, not tied to the budget's arithmetic | F20 |
| Reserve use logged, and unencumbered reserve tracked against the cost to go | NASA standard announcement of opportunity; NASA Project Planning and Control Handbook; NSF Research Infrastructure Guide | Partly | unencumbered reserve as a share of the cost to go against a guideline (check CHK34), kept per report; no log of each draw | F21 |
| Liens and threats listed against the reserve, and their value over time | NASA Project Planning and Control Handbook | **Yes** | `liens.csv`: threats, and liens with task, justification, cost, schedule impact and encumbrance, as the handbook defines them; totals kept per report | F20, F21 |

### Performance measurement

| Practice | Asked for by | Status | finrep today | Chart |
|---|---|---|---|---|
| Cumulative plan against actual | NPR 9501.2E; EIA-748 | **Yes** | columns 7a to 7d; the S-curve with its five parts | F1 |
| Variance thresholds, each breach explained | NPR 9501.2E; EIA-748 | **Yes** | month, cumulative and at-completion variances; T6 with cause, impact and corrective action | F8 |
| Variance by work element | EIA-748 | **Yes** | T2 and the budget-by-WBS page | F11, F9, F10 |
| Variance by work element over time | EIA-748 (trend analysis) | **Yes** | cumulative variance against plan per element and month, as a share of the element's budget (`variance_by_month`) | F19 |
| Progress measured independently of spending (earned value, CPI, SPI) | EIA-748; GAO-20-195G | No | percent complete is cost spent over estimate at completion, which reads 100% for any project that has spent its estimate | — |
| To-complete performance index; an independent estimate from performance to date | EIA-748; GAO-20-195G | No | — | — |
| Milestones, planned against actual | NPR 7120.5; GAO-16-89G | Partly | `milestones.csv` printed as a table in section I; no baseline date kept apart from the current date, no link to cost | — |
| Milestone trend, schedule margin burn-down | GAO-16-89G; NASA Schedule Management Handbook; NASA Project Planning and Control Handbook | No | — | — |
| Technical margins (mass, power) as a leading indicator | NASA Systems Engineering Handbook; GSFC-STD-1000 | No | out of scope for a financial report; closer to pdmbomgen, which has the bill of materials | — |

### Forecasting

| Practice | Asked for by | Status | finrep today | Chart |
|---|---|---|---|---|
| Bottom-up estimate to complete | NPR 9501.2E; GAO-20-195G | **Yes** | labor in FTE at each person's trailing rate, non-labor as entered, hardware from pdmbomgen with a floor at spent plus on order, indirect by rate | F1, F2 |
| Time-phased estimate to complete | NF 533Q | **Yes** | T3: three months, three quarters, fiscal years | F2 |
| Estimate maturity by item | NASA Cost Estimating Handbook | **Yes** | Quote, ROM or WAG per specification; stale estimates flagged (CHK23) | F5 |
| Cross-check the estimate by a second method | GAO-20-195G | Partly | the labor run rate (CHK32) against the detailed labor forecast; the whole project at its run rate on the funding runway, but no second estimate at completion | F18 |
| Staffing plan against actual | NASA Project Planning and Control Handbook; NPR 9501.2E (workforce lines) | Partly | FTE by team, history then forecast; the baseline holds dollars only, so there is no planned FTE to compare with | F3, F4 |
| History of the estimate at completion, report over report | NASA Project Planning and Control Handbook; GAO-20-195G | **Yes** | one snapshot per report month, committed with the project's data (`[paths] history`); the estimate, budget and funding in every report | F16 |
| Explain what moved the estimate since the last report | NPR 9501.2E (remarks) | **Yes** | the change since the report before, split exactly into the closed months against their forecast, the forecast for the months ahead, and earlier months restated, by part of cost and by work element | F17 |
| Rates that change by year (fringe, indirect, escalation) | 2 CFR 200; institutional rate agreements | Partly | `rates.csv` is by fiscal year but prices only people without recent pay; each `[[indirect]]` rate is one number for the whole project | — |
| Forecast accuracy (was last month's 8a right?) | GAO-20-195G | No | — | — |
| What-if scenarios (a slip, a staffing change) | NASA Cost Estimating Handbook | No | editing the forecast files and rebuilding | — |

### Risk

| Practice | Asked for by | Status | finrep today | Chart |
|---|---|---|---|---|
| Quantified cost risk with a confidence level | GAO-20-195G; NASA Cost Estimating Handbook | **Yes** | Monte Carlo on the estimate at completion, labor by work element and hardware by specification, on pdmbomgen's engine | F12, F13, F14 |
| What drives the spread | GAO-20-195G (sensitivity analysis) | **Yes** | each item's share of the variance | F15 |
| A bound to read the spread against | — | **Yes** | the all-uncertainties-realized curve | F12 to F15 |
| Discrete risks: likelihood, cost and schedule consequence, owner | NPR 8000.4; NASA Risk Management Handbook | No | uncertainty is a range on each item; an event that either happens or does not has no place to go | — |
| Risk exposure set against the reserve | NPR 7120.5; NSF Research Infrastructure Guide | Partly | the open threats' cost beside the reserve; threats carry no likelihood, so there is no expected exposure | F20 |
| Confidence level tracked over time | NASA Cost Estimating Handbook | Partly | each snapshot keeps the cost-risk distribution of the estimate; F14 draws the first report's curve beside today's; no trend of P50 or P70 yet | F14 |
| Joint cost and schedule confidence level | NPR 7120.5 (large projects only) | No | no schedule model | — |

### Funding, commitments and procurement

| Practice | Asked for by | Status | finrep today | Chart |
|---|---|---|---|---|
| Funding against the estimate, by fiscal year | NPR 7120.5 | **Yes** | cumulative shortfall by fiscal year (check CHK16), listed under *Decisions requested* | F6 |
| Open purchase orders, tied to the ledger | institutional policy | **Yes** | the largest open orders with the balance available on each; PO1 | F7 |
| Hardware status by procurement | NPR 9501.2E | **Yes** | T5: estimate, invoiced, on order and remaining per specification | F5 |
| Procurement schedule: need date, quote, order, delivery | GAO-16-89G | Partly | `Need By` phases the money; dates of quote, order and receipt are in the data but are not shown as a schedule | — |
| Burn rate and the month the funding runs out | grant practice | **Yes** | cumulative cost against funding by month, at the forecast and at the run rate of the last closed months; an increment can carry the month it arrives (`available_from`) | F18 |
| Cost and obligations against the funding plan; unspent funding carried over | NASA Project Planning and Control Handbook | No | — | — |
| Cost share, effort commitments, the period of performance | 2 CFR 200 | No | `period_end` bounds the forecast and nothing else | — |

### Reporting

| Practice | Asked for by | Status | finrep today | Chart |
|---|---|---|---|---|
| One page for leadership, then the detail | SPD-48 (monthly status); NASA's Astrophysics Pioneers program (a one-page monthly template) | **Yes** | section A, then sections B to J | tiles, F1, F8 |
| Decisions requested, generated from the data | — | **Yes** | written from the checks | — |
| The sponsor's own format | NPR 9501.2E | **Yes** | NF 533M layout under the section C chart | F11 |
| Recent spending, largest lines first | institutional practice | **Yes** | the recent expenses page, by month and by pay period | — |
| Reproducible, automated, versioned | Wilson et al. 2017 | **Yes** | continuous integration on the data repository; hashes and commits in every report | — |
| Status at a glance per work element | NASA Schedule Management Handbook (stoplight charts) | Partly | F8 and F11 show at-completion variance; there is no red, yellow, green status with stated thresholds | F8, F11 |

### Summary

| Area | Yes | Partly | No |
|---|---|---|---|
| Cost collection and data integrity | 7 | 1 | 1 |
| Baseline, budget and change control | 4 | 3 | 0 |
| Performance measurement | 4 | 1 | 4 |
| Forecasting | 5 | 3 | 2 |
| Risk | 3 | 2 | 2 |
| Funding, commitments and procurement | 4 | 1 | 2 |
| Reporting | 5 | 1 | 0 |

finrep is strongest where the form is prescriptive: collecting cost, checking it, and laying it out. Before P81 the
gaps clustered in three places: nothing was remembered from one report to the next, there was no reserve, and the
schedule was a table of dates with no connection to the money. P81 closed the first and P85 the second. The schedule
remains.

## Proposed additions, ranked

The ranking asks one question of each gap: **on a university-built flight instrument, how much would closing it
help the project manager hold the cost, and what does it add to the tool?** Three things about such a project weigh
on the answer.

- Labor and the indirect cost on it are most of the cost, and much of the labor is students and staff whose
  appointments, not the project plan, set when they start and stop. Cost follows the calendar more than the work.
- Hardware is a small number of long-lead purchases. The price of each matters less than its delivery date.
- The team is small. An addition that needs a new table kept up to date every month costs the same people who do
  the engineering, so a chart drawn from data finrep already holds is worth more than a better measure that needs
  new bookkeeping.

A preference for visual tools is applied as a tiebreaker: where two additions score alike, the one that puts a new
chart in front of the reader ranks first. The reserve and schedule-margin burn-downs, staffing against plan and the
stoplight views are charts the NASA handbooks name. The bridge of item 1 and the milestone trend chart of item 3 are
common project-controls charts that those handbooks do not name; they are proposed here on their merits.

![Scatter of the fifteen proposed additions: effect on cost control against complexity added](img/feature-ranking.svg)

**Effect** and **complexity** are judgments on a scale of 1 to 5. Complexity counts new inputs someone must maintain
more heavily than new code.

| Rank | Addition | Effect | Complexity | New inputs | What the reader sees |
|---|---|---|---|---|---|
| 1 | **History of the estimate, and a bridge from last month** (implemented, P81) | 5 | 2 | none | F16: budget, estimate at completion and funding by report month. F17: a waterfall from last month's estimate to this month's, by cause and part of cost. Not yet: P50 and P70 on the trend, and the bridge's forecast step split into hardware estimates, staffing and rates. |
| 2 | **Reserve burn-down, with liens and threats** (implemented, P85) | 5 | 3 | `[reserve] amount`; `liens.csv` | F20: the reserve beside the liens (encumbered and not) and the threats. F21: reserve, unencumbered reserve, liens and threats by report. Check CHK34 against a guideline share of the cost to go. |
| 3 | **Milestone trend, and the cost of a month of slip** | 4.5 | 2.5 | a baseline date per milestone | A milestone trend chart: each milestone's forecast date at each report month, so a slipping milestone is a rising line. A tile: what one more month before delivery costs at the current burn rate. |
| 4 | **Staffing against plan** | 4 | 2 | planned FTE in the baseline | The planned FTE line on F3 and F4. Labor variance split into *more or fewer people* and *a different rate*. |
| 5 | **Procurement timeline** | 4 | 2.5 | quote and delivery dates in `costs.csv` (optional) | One row per specification on a time axis: needed, quoted, ordered, delivered, invoiced, with late items marked and the dollars still at ROM or WAG maturity shaded. |
| 6 | **Funding runway** (implemented, P81) | 3 | 1 | optional month on `funding.csv` rows | F18: the funding step line against cumulative cost at the forecast and at the run rate, and a tile: the month the project is funded through. |
| 7 | **Variance heat map** (implemented, P81) | 3 | 1.5 | none | F19: work elements by month, colored by cumulative variance against plan on a diverging scale: where an overrun started and whether it is growing. |
| 8 | **Milestone-weighted earned value** | 4 | 4 | a work element and a budget weight per milestone | An earned line on the S-curve; cost and schedule performance indices by month; an estimate at completion from performance to date beside the bottom-up one. |
| 9 | **Discrete risks in the Monte Carlo** | 3.5 | 3.5 | `risks.csv` | A likelihood-by-consequence grid; expected exposure against the reserve; risks drawn as events in the cost-risk trials. |
| 10 | **Rates by fiscal year** | 3 | 2 | dated rates in `finrep.toml` | A table. The estimate changes; no chart. |
| 11 | **Forecast accuracy** | 2.5 | 1.5 | none (needs 1) | Each month's forecast for the next month against what was then spent, by part of cost. |
| 12 | **Accrual estimates** | 2.5 | 3 | `accruals.csv` | A separate column for cost incurred and not yet posted. No chart. |
| 13 | **Slip scenarios** | 3.5 | 4 | a scenario file | The S-curve redrawn for a named scenario beside the current one. |
| 14 | Joint cost and schedule confidence level | 2 | 5 | a resource-loaded schedule | Not proposed. |
| 15 | A full earned value system | 1.5 | 5 | control accounts, work packages, a schedule | Not proposed. |

### Why this order

**1. History of the estimate, and a bridge from last month.** *Implemented (P81).* This is the cheapest addition
and the one everything else leans on. Before it, each build overwrote the last, so the report could not say that
the estimate rose $40,000 since October, which is the first thing a manager asks. The addition keeps the headline
numbers of each report (estimate, budget, funding, by work element and part of cost) in a small file per month
that the data repository commits. The trend line and the waterfall are then ordinary charts.
The waterfall matters as much as the line: it separates *we spent more than we said we would this month* from *we
changed our minds about the future*, which call for different actions. Complexity is in the persistence, which is
new for finrep, and in the rule for a rebuilt month. Items 2, 3, 9 and 11 reuse the same store.

**2. Reserve burn-down, with liens and threats.** The reserve is the only money a project manager controls directly,
and the standard test of a project's health is the unencumbered reserve, what is left after the liens, as a share
of the cost still to go. NASA's announcements of opportunity ask for at least 25% at each decision point, which
gives the chart its guideline. A project that
has spent half its reserve with three quarters of the work ahead is in trouble long before its estimate crosses its
budget. finrep cannot draw this today because its budget is fully distributed. The addition holds a reserve apart
from the work elements, lets an authorized change draw on it, and lists liens and threats in a table the manager
keeps. University budgets often have no line called reserve, since sponsors do not always allow one; the same chart
works for whatever the project holds back, including descoped options with a decision date. The complexity is a new
concept in the budget arithmetic (9b gains an undistributed part) and one new table.

**3. Milestone trend, and the cost of a month of slip.** Because schedule drives cost, the earliest warning of an
overrun is a milestone date that keeps moving. A milestone trend chart needs only the dates finrep already reads
plus their history, which item 1 provides. The slip tile turns the schedule into money without a schedule model:
the forecast monthly cost of labor and its indirect in the months before delivery is, to a good approximation, what
one more of those months costs. It gives every schedule conversation a price.

**4. Staffing against plan.** Labor is most of the cost and finrep already shows actual and forecast FTE by team.
What is missing is the plan to compare with. Keeping planned FTE with the baseline lets the workforce charts carry a
plan line and lets the labor variance be split into its two causes. A project that is under plan on labor because it
could not hire is behind schedule, not under budget, and this is the chart that shows it.

**5. Procurement timeline.** For the handful of long-lead purchases, the dates are the risk. Most of them are in the
data already: the need date and the due date in `costs.csv`, the order in the encumbrances, the invoice in the
ledger. A timeline per specification, with late items marked, shows at a glance which purchase is about to hold up
integration. It also shows how much of the remaining hardware cost is still an early estimate as each review
approaches.

**6. Funding runway** and **7. Variance heat map** are small. Both draw on data finrep already holds, and both
answer a question the current report answers only in a table. They rank below the first five on effect, not on
cost, and either could be done first as a warm-up.

**8. Milestone-weighted earned value.** This is the classical answer to finrep's weakest number, percent complete,
and the only addition that measures work done independently of money spent. It ranks eighth, not second, because
of what it asks of the team: every milestone needs a work element and a weight, the weights must be fixed with the
baseline, and someone must hold the line on what *complete* means. Where that discipline exists it is worth doing,
and items 1 and 3 build most of what it needs. Without the discipline the indices are noise. A project that adopts
it should use the simplest crediting rules (nothing until a milestone is complete, or half at start and half at
completion) and no others.

**9. Discrete risks in the Monte Carlo.** The cost-risk page models how far each estimate could be off. It does not
model an event such as a failed vibration test that either adds three months or adds nothing. A short risk
register, with likelihood and cost per risk, fills that gap and feeds the threats list of item 2. It follows item 2
because exposure is only meaningful against a reserve.

**10 to 13.** *Rates by fiscal year* corrects a quiet error in multi-year labor forecasts when fringe and indirect
rates change each July; it is worth doing for accuracy but controls nothing. *Forecast accuracy* is nearly free
after item 1 and helps set the labor uncertainties honestly. *Accrual estimates* matter mainly where a subaward
invoices late, and must be kept out of the actual columns to honor design rule 3. *Slip scenarios* overlap the
slip tile of item 3, which gives most of the value for a fraction of the work.

**14 and 15, not proposed.** A joint confidence level needs a resource-loaded schedule with its own risk model, and
a full earned value system needs control accounts, work packages and a scheduling tool. NASA does not ask either of
a project this size, and both would move finrep from a report on the accounting data to a project controls system
with several new inputs to maintain.

### A possible sequence

| Step | Additions | What it gives |
|---|---|---|
| A (done, P81) | 1, 6, 7 | the report remembers; four new charts; no new input files |
| B | 3, 4, 5 | schedule and staffing in the same picture as cost; a few optional columns |
| C | 2, 9 | a reserve, and what threatens it; two new tables for the manager to keep |
| D | 8, 10, 11 | independent progress measurement, for a project ready to maintain it |

Step A is useful alone and is in place. Each later step builds on its report history
([Report history and trend](../guide/history.md)).
