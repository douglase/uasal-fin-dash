# Questions and answers

## Why do the work-element table and the element-of-cost table always add to the same total?

Because both are sums over one table of cost lines, and every line carries both a work breakdown structure (WBS) code
and an element of cost. There is no second spreadsheet to drift. Check R1 proves it every build.

## A failing check is listed at the top of the report. Is the report wrong?

Not necessarily. Failures come in two kinds. A *waivable* one is the usual case: a control total that does not tie, or
a hardware total that differs from pdmbomgen's. It means the data disagrees with an outside reference, and the report is
published with the finding on top so that someone acts on it. A *non-waivable* one means the report itself would be
wrong: totals that do not add up, a line on no work element, a broken WBS. The build stops and nothing is published
until it is fixed.

## The report says DRAFT. What do I do?

Your project has waivers turned on. A waivable check failed and a waiver covers it, but nobody has approved the waiver.
Fill `approved_by` and `approved_on` in `waivers.csv`, or reject the waiver and fix the data. `DRAFT` never changes a
number. With waivers off, the default, `DRAFT` never appears.

## Why is a team's labor cost "suppressed"?

A team with fewer than three people (the `min_cell_headcount` setting) would reveal an individual's pay. The software
hides those dollars and, if needed, the next-smallest team's too, so that nobody can recover the hidden figure by
subtracting from the total. Full-time equivalents (FTE) are still shown, and a headcount under three prints as `<3`.

## How does the report know what last month's estimate was?

From the report history: one small file per monthly report, `history/<year>-<month>.csv`, that the build writes and
the project keeps with its other files. This month's report reads the earlier files to draw the trend (F16) and to
explain the change since the last report (F17). If the files are not kept, the report still builds; it shows no
trend and says why.

## The project is funded for the year. Why does the report say the funding runs out?

The funding runway (F18) compares cost with funding month by month. If an increment is entered with the month it
arrives, and the cost gets there first, the months in between are unfunded even though the year as a whole is
covered. If the report is wrong about when the money arrives, correct `available_from` in `funding.csv`.

## Why are open purchase orders not part of the cost?

Because they are not cost yet. NASA's reporting rules call them unfilled orders and ask for them as management
information below the cost line. They *are* part of the estimate to complete: the hardware forecast never drops below
what is on order.

## Why does the hardware estimate come from engineering's `costs.csv` and not from a budget spreadsheet?

So that the project has one cost model of record for hardware, maintained by the people who know the parts. The
financial report reads it, reconciles its total with pdmbomgen's own (check R6), and adds actuals and open orders per
specification.

## The forecast says the project ends above budget. Who changes the budget?

Nobody, on their own. The budget is the baseline plus authorized changes. An overrun is reported as a negative variance
at completion until the customer authorizes a change, which goes in `changes.csv`, or the forecast comes down.

## Is `costs.csv` the budget?

No. `costs.csv` is engineering's current best estimate (CBE) for hardware: it feeds the estimate at completion (9a).
The budget (9b) is the routed, approved budget in `baseline.csv` plus authorized changes. Neither changes the other;
the difference between them is the variance at completion. See
[Budget and estimate](reading-the-report.md#budget-and-estimate-two-numbers-from-two-sources).

## A quote came in higher. Why did the budget not move?

Because a quote changes the estimate, not the budget. The estimate at completion rises by the quote's increase plus any
indirect rate on it, and the variance at completion falls by the same amount. The budget moves only if the customer
authorizes a change.

## We lowered an estimate in `costs.csv`. Why did the estimate at completion not come down?

Because the estimate never drops below what is already spent plus on order for that specification. A new figure
below that floor brings the estimate at completion down only to the floor (not at all, if it was already there), and
the report flags the specification as a stale estimate (check F23).

## We moved money between tasks. How does the report show it?

As an authorized change in `changes.csv`, written as two rows that cancel: a negative amount on the work element that
gives the money and a positive amount on the one that receives it. The budget by work element changes; the total does
not. The routed budget in `baseline.csv` stays as it was, so the report can always show how the budget got from the
routed version to today's (section H).

## The account budget in UAccess differs from the report's budget. Which is right?

They answer different questions. The report's budget is the routed budget by work element plus authorized changes. The
UAccess account budget is what the university loaded on each account. The report does not compare them; if they
disagree, take the totals by account to the accounting office.

## Can I change a number in the HTML report?

No, and that is the point: every number is computed from the inputs. Change an input, rebuild, and the number changes
with its receipt.

## What if our accounting system is not the University of Arizona's or a plain ledger export?

Export the four generic CSV files, or ask a developer to write an adapter; see
[Ingestion adapters](../guide/adapters.md).

## Money shows up on a work element we never budgeted. Where does it come from?

Check F33 in the data-quality ledger lists every work element that has spending, open orders or a forecast but no
budget, with the dollars and how they got there. A charge lands on a work element in one of four ways: the
accounting row names the element; the purchase order is mapped to a hardware item in `po_map.csv`, whose element
comes from engineering's `costs.csv`; the person is mapped in `team_map.csv`; or, failing those, the account's default
element in `accounts.csv`. Forecasts come from the forecast files and `costs.csv`. The funding profile is by fiscal
year only and never places money on an element. Whoever runs the build can list every row on one element, by account
and by the rule that placed it, and the fix is usually a `default_wbs` in `accounts.csv`, a line in `po_map.csv`, or a
row in `costs.csv`.

## Where are the numbers behind a check?

In `checks.md` (the receipts) and `checks.json`, written on every build. See the
[example's checks with receipts](../example/checks.md).

## Is anything in the Carruthers example real?

The instrument, the institutions, and the dates are historical; every number is invented. See
[Worked example: Carruthers FUVC](../guide/example-carruthers.md#the-scenario).
