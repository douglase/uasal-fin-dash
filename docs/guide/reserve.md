# Reserve, liens and threats (`finrep.reserve`)

A project's reserve is the money it holds for what the plan did not foresee. This page describes how finrep sets
that reserve against the things drawing on it: section K of the cost report, charts F20 and F21, and check CHK34.
Decision P85.

## The definition

The terms are NASA's, and finrep uses them as the NASA Project Planning and Control Handbook defines them
(NASA/SP-2016-3424, section 3.3.2.2, the outputs of the Resource Management function). UFE, unallocated future
expenses, is NASA's name for the reserve a project holds. The handbook's words, verbatim:

> UFE, Liens, and Threats Trends: A comparison of available UFE versus the risk list, often described in terms of
> threats, liens, and sometimes, encumbrances. A threat is a risk that might be realized and needs to be watched. A
> lien is a threat that is likely to be realized or has been realized and may require additional funding or use of
> UFE. A lien identifies a specific task, a justification, and a cost and schedule impact. Encumbrance is the
> process by which a hold against UFE is made. The money has not necessarily been moved yet to the account that
> created the need, but the hold has been placed. Encumbrance is a monetary amount associated with a lien. Trend
> data is useful on these measures.

Each clause is a piece of the feature:

| The handbook says | finrep |
|---|---|
| "A comparison of available UFE versus the risk list" | `[reserve] amount` against the open rows of `liens.csv`: chart F20 and `finrep.reserve.status` |
| "A threat is a risk that might be realized and needs to be watched" | a `liens.csv` row with `kind = threat`: listed and totalled, never held against the reserve |
| "A lien is a threat that is likely to be realized or has been realized" | a row with `kind = lien`; changing a threat's `kind` to `lien` promotes it |
| "A lien identifies a specific task, a justification, and a cost and schedule impact" | the columns `task`, `justification`, `cost` and `schedule_days`; a lien without a task and a justification is an R7 error |
| "Encumbrance is a monetary amount associated with a lien" | the lien's `encumbered` column: the hold placed against the reserve, at most its cost |
| "The money has not necessarily been moved yet" | liens and threats are never in the estimate at completion (9a); see below |
| "Trend data is useful on these measures" | the [report history](history.md) keeps the four totals per report: chart F21 |

## `liens.csv`

```
id,kind,wbs,task,justification,cost,schedule_days,encumbered,opened,closed,note
L-03,lien,5.1.8,Repeat the acceptance test of the second backup tube,The first acceptance run was stopped by a high-voltage supply fault,12000,14,12000,1971-11,,
T-01,threat,5.1.6,Rework of the signal electronics after the vibration test,,18000,30,,1971-07,,Watched until the flight unit passes vibration
```

`id`, `kind` (`lien` or `threat`), `wbs` (any element of `wbs.csv`), `task`, `justification`, `cost` and `opened`
(`YYYY-MM`) are required columns; `schedule_days`, `encumbered`, `closed` and `note` are optional. A row is open
from its `opened` month until the month before `closed`, so the list is also its own record: nothing is deleted,
and a report as of an earlier month sees the list as it stood then. Rule R7 stops the build on a repeated id, an
unknown kind or work element, a cost that is not a number, a month that is not one, a lien without a task and a
justification, an encumbrance above the cost, or an encumbrance on a threat.

## `[reserve]`

| Key | Default | Meaning |
|---|---|---|
| `amount` | 0 | the reserve available now, in dollars, wherever it is held |
| `guideline_pct` | 25 | the unencumbered reserve to hold, as a percentage of the cost to go; NASA's announcements of opportunity ask for at least 25% |

`amount` is a statement by the project, not a figure finrep derives: the budget (9b) is fully distributed to work
elements, and a reserve may sit inside it, above it, or with the sponsor. When some of it is released to a work
element, lower `amount` and record the authorized change in `changes.csv`.

## What is computed

`finrep.reserve.status(project, eac, actual)` returns:

| Key | Value |
|---|---|
| `reserve` | `[reserve] amount` |
| `liens`, `threats` | the cost of the open liens, and of the open threats |
| `encumbered` | the holds placed for the open liens |
| `unencumbered` | `reserve − encumbered` |
| `cost_to_go` | 9a − 7c |
| `unencumbered_pct` | `unencumbered` as a percentage of `cost_to_go` |
| `eac_with_liens` | 9a + `liens`: the cost if every open lien is realized in full |

**Liens are not in the estimate at completion.** 9a comes from the forecast files and the hardware budget, and
only from them (design rule 3). When a lien is realized, its cost is entered there (a forecast row, a new quote in
`costs.csv`) and the lien is closed in the same month, so it is never counted twice. `eac_with_liens` shows the
estimate with the open liens added, for reading beside 9a.

## Check CHK34

A warning, listed in the findings and under *Decisions requested*, when any of these holds:

- the holds placed for liens exceed the reserve;
- the open liens exceed the reserve;
- the unencumbered reserve is under `guideline_pct` of the cost to go.

Otherwise it is information, with the totals. A project with neither `liens.csv` nor `[reserve] amount` has no
CHK34 and an empty section K.

## The report

Section K of the cost report: chart **F20** (the reserve as one bar, the liens as a second bar split into
encumbered and not, the threats as a third), the sentence from `finrep.reserve.sentence`, the open items as a
table, and chart **F21** (reserve, unencumbered reserve, liens and threats, report by report) once the history
holds two reports.

## API

```python
from finrep.config import load_project
from finrep import reserve

project = load_project("examples/carruthers/finrep.toml")
reserve.open_items(project)  # the liens and threats open at the as-of month
s = reserve.status(project, eac=1202425.40, actual=943389.54)
reserve.findings(
    s
)  # ['the unencumbered reserve ($33,000) is 13% of the cost to go, under the 25% guideline']
```

## What it does not do

Threats carry no likelihood, so there is no expected value and no draw in the cost-risk Monte Carlo; that is
addition 9 of the [feature matrix](../development/feature-matrix.md). The reserve is one number, not a log of
draws: its history is what the report history kept each month.
