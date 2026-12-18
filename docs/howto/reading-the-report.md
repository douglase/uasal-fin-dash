# Reading the report

_For project managers, financial analysts, and leadership. Open the [example report](example/ledger_cost_report.html ':ignore')
in another tab and follow along._

## The one number: estimate at completion

**Estimate at completion (EAC) = what the project has spent so far + what it still expects to spend.** On NASA Form
533 (NF 533) that is column **9a**, and it is the sum of four columns you will see in every table:

| Column | Name | Plain words |
|---|---|---|
| 7c | cumulative actual | money already spent, from the start of the project to the end of the report month |
| 8a | estimate to complete (ETC), next month | what the project expects to spend next month |
| 8b | ETC, the month after | what it expects to spend the month after next |
| 8c | ETC, balance | what it expects to spend after that, through the end of the project |
| **9a** | **estimate at completion** | **7c + 8a + 8b + 8c** |

Two more columns finish the form's row, and one measure compares them:

| Column | Name | Plain words |
|---|---|---|
| 9b | budget | the frozen baseline plus every change the customer has authorized; it never moves because the forecast moved. The form calls this column contract value |
| 10 | unfilled orders | purchase orders issued and not yet invoiced: money committed, not yet spent, and never counted as cost |
| VAC | variance at completion | 9b − 9a. **A negative VAC is a projected overrun.** |

Every numbered column is NASA Form 533M's, with the form's meaning. VAC is not a form column: it is the gap
between 9a and 9b that the form asks the project to explain, and it appears in section A and the variance table.

Two more pairs describe the month and the past. **7a** and **7b** are this month's actual and planned cost. **7c** and
**7d** are the cumulative actual and planned cost. The difference between actual and plan is the variance. The report
flags any variance that is both larger than a dollar threshold *and* larger than a percentage of plan.

## Budget and estimate: two numbers from two sources

The budget (9b) and the estimate at completion (9a) come from different files, kept by different people, and neither
ever changes the other. The gap between them is the variance at completion.

| | **Budget (9b)**: what was approved | **Estimate at completion (9a)**: what it will cost now |
|---|---|---|
| Source | the budget as routed and approved, frozen in `baseline.csv` (for a University of Arizona project, the internal routing budget spread over work elements and months), plus the authorized changes in `changes.csv` | what has been spent (7c), plus the current best estimate (CBE) of what is left: hardware from the engineering budget's `costs.csv`, staff from the staffing forecast in FTE, other costs from the non-labor forecast, and the indirect rate applied to those |
| Covers | everything: labor, fringe, indirect, travel, hardware | the same, split the same way |
| Kept by | the project manager, with the customer's approval | the hardware lead (`costs.csv`) and the project manager (the forecasts) |
| Changes when | the customer authorizes a change | an estimate, a quote, a need-by date or a staffing plan changes |
| Columns it moves | 9b, and the monthly plan 7b and 7d | 9a, and the estimate to complete 8a, 8b and 8c |
| Never moves | 9a | 9b, 7b, 7d |

**What a hardware estimate change does.** Say the hardware lead raises a specification's quote in `costs.csv` by
$10,000:

- The estimate at completion rises by $10,000 plus the project's indirect rate on it, if one applies to that kind of
  purchase. At 11.11%, materials or a subcontract add $11,111; capital equipment usually carries no indirect, so it
  adds $10,000.
- The variance at completion falls by the same amount, on that specification's work element. The budget does not move.
- The money lands in the specification's *need-by* month, which decides whether it shows in 8a, 8b or 8c.
- An estimate never drops below what is already spent plus on order for that specification: lowering it further
  brings the estimate at completion down only to that floor. The report flags a specification whose spending and
  open orders already exceed its estimate as a stale estimate (check CHK23).

**What a budget change does.** The routed budget is never edited. A change the customer approves is a row in the
change log with the status *authorized*:

- Moving money between tasks (a rebudget) is two rows that cancel: −$20,000 on one work element and +$20,000 on
  another. The budget moves between the two work elements; the total stays the same.
- An award increase is one positive row: the total budget rises.
- *Negotiated* and *under consideration* changes are listed in section H and move nothing until they are authorized.

**Where you see the difference.** By work element, in the bar chart of section C (where each bar ends against its
budget tick), in F8 and in the at-completion rows of the variances table (section D); in total, in the tiles of
section A and the reconciliation of section H.

**A third budget, for University of Arizona projects.** UA's balances report also has a Budget column: the account
budget loaded in UAccess. The report uses it only to check that report's own arithmetic; it never feeds 9b. If the
routed budget and UAccess's account budget disagree, compare their totals by account with the accounting office: the
report will not flag it.

## Section A: at a glance

The report opens with one page for leadership.

- **Eight tiles**: budget (9b), EAC (9a), VAC (9b − 9a), percent complete, funding gap, open commitments (10),
  the change in the EAC since the last report, and the month the project is funded through.
- **F1, the S-curve.** The chart shows cumulative plan (gray), cumulative actual (blue), and the projected EAC
  (dashed) against the budget line. If the dashed total ends above the budget line, the project is projecting an
  overrun. Five more curves sit under the total and add up to it: **labor** (direct labor and fringe), **hardware**
  (subcontracts, materials, and equipment), **indirect** (overhead and general and administrative cost, G&A),
  **travel**, and **other direct** costs. Each is solid to the as-of month and dashed for the forecast, so a reader
  sees which part is driving the shape. Once the project has a report history, a black dotted line gives the
  **initial projection**: the cumulative cost the first report in the history held for every month, ending at that
  report's estimate at completion. The gap between it and the blue line is how far the project has moved from where
  it first expected to go, and the month the two part is when that started.
- **Is the estimate moving? Charts F16 and F17.** F16 draws the estimate at completion, the budget and the funding as each
  monthly report gave them, one point per report. A single report can look healthy with the estimate just under
  the budget; the same estimate after four months of rising is a different message, and this is the chart that
  shows it. F17 then explains the change since the last report as a waterfall, from that report's estimate at the
  top to this one's at the bottom. Each bar is one cause, red for an increase and blue for a decrease, and there
  are two kinds. *Spent in the month, against its forecast* means the month that just closed cost more or less than
  the last report expected. *Forecast for the months ahead* means the plan for the future changed: a new quote, a
  staffing change, a later need-by date. The first asks what happened; the second asks who decided. A third kind,
  *restated*, appears when cost was transferred or corrected in a month the last report had already closed. The
  bars add up to the change exactly. Under the chart, collapsed, are the change per work element and the figures of
  every report in the history. A project's first report has nothing to compare with and says so.
- **F8, variance drivers**, with the project manager's remark on each at-completion variance that breached the
  thresholds.
- **Decisions requested.** The software writes this list from the checks: funding to ask for, findings to resolve,
  estimates to update, remarks still owed, and change requests awaiting a decision. Each item points at the detail
  section that backs it.
- **Findings from the checks**, worst first. A *waivable* finding is listed and the report still goes out; a
  *non-waivable* one stops the build (see [Words you will meet](#words-you-will-meet)).

## Sections B to J: the detail

1. **B. T1, cost by element of cost.** Labor, fringe, indirect, subcontracts, materials, equipment, travel, and other
   direct cost, with all the columns described earlier. The footer gives the *open commitments* (see
   [Words you will meet](#words-you-will-meet)). **F2** shows the monthly cost by element,
   solid bars for history and lighter bars for the forecast to the right of the dotted as-of line: look for the spikes
   (a procurement landing) and for a forecast that steps down or up without a reason. **F7** shows the open commitments
   over time. When UA's PO report says which orders are still open, the section also lists the largest open purchase
   orders with the money still available on each; check PO1 says whether their total agrees with the open
   commitments in the general ledger.
2. **C. T2, cost by work element.** A bar for each work breakdown structure (WBS) element. The blue part is spent to
   date (7c) and the orange part is the estimate to complete (8a + 8b + 8c), so the whole bar is the estimate at
   completion (9a), whose amount is printed at its end. The black tick marks the budget (9b), so a bar that reaches past
   its tick is projected to overrun. Hover a bar for its figures. Below the chart, collapsed, the same elements are laid
   out exactly as NASA Form 533M, columns 6 to 10, with the form's headings, in whole dollars. The
   project chooses the depth per element, so a reader sees the level the project manages at, not every leaf.
3. **D. T6, variances and remarks.** The section opens with **F19**, a heat map: one row per work element, one
   column per month, each cell colored by how far the element's cost to date stands from its plan to date, as a
   share of the element's budget. Red is over plan, blue is under, gray is on plan. Read along a row to see when an
   overrun started and whether it is growing or was a one-time step; read down the as-of column (the dotted line)
   for where the project stands today. Right of the line the cost is the forecast, so the last column is the
   variance at completion. Hover a cell for its dollars. Then the table: every threshold breach, with the project manager's *cause, impact, and corrective
   action*. A blank remark means an explanation is still owed.
4. **E. T3, time-phased estimate to complete** (modeled on the quarterly form, NF 533Q, with finrep's own periods): the next three months, the next three
   quarters, then fiscal years. **F18**, the funding runway, sets cumulative cost against the funding available
   month by month. The black step line is the funding, rising in the month each increment arrives; the blue line
   is cost, solid to the as-of month and dashed for the forecast; the orange dashed line is the *run rate*, what
   the project would spend if every coming month cost the average of the last three. Where the blue line crosses
   above the black one, marked with a ring, the money runs out: the month is on the *Funded through* tile and
   under **Decisions requested**. If the orange line crosses earlier than the blue one, the forecast is counting on
   spending slowing down, which is worth a second look. **F6** and its table set the EAC in each fiscal year against the funding available,
   cumulatively. A *shortfall* means the project will run out of money before it runs out of work unless funding is
   added.
5. **F. T5, hardware by specification.** Straight from the engineering budget (pdmbomgen): what each procurement was
   estimated at, how firm that estimate is (**Quote** is firm, **ROM** is a rough order of magnitude, **WAG** is a
   guess), what has been invoiced, what is on order, and what remains. **F5** charts the remainder by estimate
   maturity. Beneath it is a simulated range for the remaining hardware: P50 is the median outcome and P70 the value
   exceeded only 30% of the time.
6. **G. T4, workforce.** Headcount and full-time equivalents (FTE) by team, history and forecast, with **F4** (every
   team's FTE-months on one chart, each team with its own color and dash pattern, the forecast lighter to the right of
   the as-of line; hover over a line to preview it, click a line or legend entry to keep that team highlighted, double-click to clear) and **F3** (all teams
   summed: FTE-months and headcount). Dollars are hidden for small teams and a headcount
   under three prints as `<3`; see [Privacy](../guide/privacy.md). The word *suppressed* is deliberate, not an error.
7. **H. T7, reconciliation of changes.** Baseline → authorized changes → current budget → EAC → VAC, plus the change
   requests not yet authorized.
8. **I. Schedule.** Milestones planned against actual or forecast.
9. **J. T8, data-quality ledger.** Every check the software ran, with its result. The numbers behind each are in the
   [checks with receipts](../example/checks.md).

10. **K. Reserve, liens and threats.** The reserve the project holds, set against what may draw on it. A *threat*
    is a risk being watched; a *lien* is one that is likely to happen or has, with its task, reason, cost and
    schedule impact; the *encumbered* part of a lien is reserve already set aside for it. **F20** draws three bars
    on one scale: the reserve, the liens (split into encumbered and not), and the threats. A liens bar longer
    than the reserve bar means the reserve will not cover them. The sentence under it gives the *unencumbered*
    reserve as a share of the cost still to go, against the project's guideline (25% unless set): a project with
    most of its work ahead and little unencumbered reserve is exposed, whatever its variance at completion says.
    The table lists each open item, and **F21** shows the four totals report by report. None of these amounts is
    in the estimate at completion until the lien is realized and entered in the forecast.

## The budget by WBS page

A second page, listed in the **Reports** row of the bar at the top of every page, gives the complete budget by work element: every element,
with leaf costs rolled up to each parent, and budget, actual, ETC, EAC, VAC and share of EAC per row. Each WBS code is
a link to the element's entry in the [WBS dictionary](../example/WBS_DICTIONARY.md): what it covers, who is
accountable, and what it delivers. The same row of the bar also opens the hardware budget dashboard and the bill of
materials from pdmbomgen, and **Documentation** at its right end opens this site. It opens on the
elements that together carry at least 80% of the EAC (and their parents); **Expand all elements** shows the rest. Below
the table, **F9** draws the cumulative cost of those largest elements (hover to preview, click a line or legend entry to keep it highlighted) and
**F10** draws every chargeable element as a thin line, so an element growing out of pattern stands out.

## The recent expenses page

The third page answers *what did we spend lately, and on what?* in two views that are meant to be compared:

- **This month** is the S-curve as a table: one row per part of cost (labor, hardware, indirect, travel, other
  direct), with this month's actual and plan (7a, 7b), the cumulative actual and plan (7c, 7d) and the EAC (9a). Its
  total row is T1's.
- **The last pay periods** place every transaction in the pay period that contains its date (the pay date for
  payroll). A pay period can straddle two months, so a period column will not match a month column; the
  **all periods** total is the number to set against a payroll system's own report for the same dates.
- Under each view, the **five largest expense lines**: invoices and other postings as recorded, and payroll as one
  line per team (never per person; small teams are merged).

## The cost-risk page

The fourth page answers *how sure is the estimate at completion?* The estimate at completion is one number, but
what is left to do is uncertain: a work element's labor can run long, a quote can come in high. The page draws the
remaining cost 50,000 times, each time picking every work element's labor and every hardware item's cost within its
stated uncertainty, and adds what is already spent. Read it in this order:

- **At a glance**: the estimate at completion, then **P50** (half the trials finish below it), **P70** (a common
  level to budget at) and **P84**; and the share of trials that finish within the budget and within the funding.
  A project whose estimate sits just under its budget can still have only even odds of finishing within it.
- **Labor and hardware** (F12): one faint line per trial, the estimate in bold. The lines agree up to the as-of
  month, because that money is spent, and fan out after it. A wide fan is an uncertain forecast.
- **Total project** (F13 and F14): the same trials with everything added. F14 reads off the confidence of finishing
  at or below the estimate, the budget and the funding. With a report history it also marks the initial
  projection, the first report's estimate at completion: the share of trials at or below it is the chance, as
  things stand now, of still finishing where the project first said it would. The dotted curve is that first
  report's own confidence curve. Where today's solid curve sits to its right, the project has become more
  expensive; where it is steeper, the estimate has become more certain.
- **Where the spread comes from** (F15): each work element's labor and each hardware item, longest bar first. The
  longest bars are where better estimates (a quote in place of a rough estimate, a firmer staffing plan) narrow the
  range most.
- **Inputs and method**: which uncertainty each item used and where it came from.

The labor uncertainties are set per work element in `labor_risk.csv` (see
[Editing the inputs](editing-inputs.md#labor_riskcsv-how-uncertain-the-labor-forecast-is)); the hardware ones are
the `Uncertainty` column of engineering's `costs.csv`. Labor is shown only for groups of at least three people.

## Words you will meet

- **As-of month**: the last *closed* accounting month. Nothing posted after it is in the report; it will be in next
  month's.
- **Baseline**: the time-phased plan frozen at the start: for a University of Arizona project, the routed budget
  spread over work elements and months. It is only ever changed through the change log.
- **Budget (9b)**: the baseline plus every authorized change. It moves only when the customer approves a change.
- **Current best estimate (CBE)**: today's estimate of what is left to spend, from the engineering budget
  (`costs.csv`, for hardware) and the forecasts. Spent to date plus the CBE is the estimate at completion (9a).
- **Authorized change**: a change the customer has approved; it moves the budget. *Negotiated* and *under
  consideration* changes are listed but not counted.
- **Open commitment** (also *encumbrance*): a purchase order issued but not yet invoiced. Shown separately; it becomes
  cost when invoiced.
- **Element of cost**: the accountant's categories (labor, materials, and so on). **Work element (WBS)**: the project's
  categories, what the money built. Every dollar has both, which is why the two views always add to the same total.
- **FTE-month**: one person working full time for one month (173.33 hours).
- **Report history**: one small file per monthly report, kept with the project's files, holding that report's
  headline numbers. It is how this month's report knows what last month's said.
- **Reserve**: money the project holds for what the plan did not foresee. NASA calls it unallocated future
  expenses (UFE). **Lien**, **threat** and **encumbered** are explained under section K.
- **Run rate**: the average monthly cost of the last three closed months, assumed to continue.
- **Runway**: how long the funding available lasts at the forecast or at the run rate.
- **Waivable and non-waivable**: a waivable failure is a disagreement with an outside reference (the ledger's control
  total, the hardware budget's total); it is listed and the report goes out. A non-waivable failure is an internal
  inconsistency; nothing goes out until it is fixed.
- **Waiver**: optional, off by default. When a project turns waivers on, every waivable failure needs a documented,
  approved reason before the report goes out; until it is approved the report prints `DRAFT`. Waivers never change
  numbers.
