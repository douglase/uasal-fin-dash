# Cost risk (`finrep.risk`)

The **Cost risk** report (`notebooks/ledger_risk_report.ipynb`, the fourth tab) runs a Monte Carlo on the estimate at
completion. pdmbomgen's own Monte Carlo covers the hardware; this report adds the labor, by WBS element, and draws both
together on pdmbomgen's engine (`bomgen.mc`), so it can say how likely the project is to finish within its budget or
its funding (decision P77). Install the engine with `pip install -e ".[pdmbomgen]"`; without it the report stops
with that message.

## What is drawn

The estimate at completion (9a) is the actuals to date (7c) plus the estimate to complete. `finrep.risk.eac_risk` splits
the estimate to complete into items and draws each one:

| Item | Point value (the median) | Uncertainty (1σ) |
|---|---|---|
| each WBS leaf's remaining **labor** | the labor forecast rows after the as-of month on that leaf (`labor_forecast.csv`, or the run rate), salary and fringe | `labor_risk.csv` for the leaf, else its nearest listed ancestor, else `[risk] labor_uncertainty` (20%) |
| each pdmbomgen **hardware** spec | its remaining estimate (`max(Best − actual, open orders)`, the hardware ETC) | `costs.csv` `Uncertainty`, else `[risk] hardware_uncertainty` (20%) |

Each item carries the indirect cost that the `[[indirect]]` rates put on it, so its indirect moves with it in the
project total; the labor and hardware curves are direct cost, as F1's parts are. What is spent, the non-labor
forecast and its indirect are the same in every trial. The point values of the items plus that fixed part add to 9a
exactly; the notebook shows the tie.

The conventions are pdmbomgen's (design D15, decision P35): the point value is the median; the uncertainty is the
1σ distance to the 16th and 84th percentiles, possibly different on each side (a split normal); every pair of
items has the same correlation `rho` (default 0.3) through a Gaussian copula; draws below zero are set to zero;
and the generator is seeded, so a rerun gives the same numbers. The draws *are* `bomgen.mc.simulate`'s: the same
items, seed and number of trials give pdmbomgen's own percentiles, and its share of the total's variance per item
(the shares add to one) is what section D sorts by.

Each draw scales its item's whole month-by-month forecast: a labor element drawn 20% high costs 20% more in every
remaining month, and a hardware spec drawn high costs more in its need-by month. That gives each trial a cumulative
cost curve for labor (direct labor and fringe), for hardware (subcontracts, materials, equipment), and for the
whole project, in the same parts as F1.

## All uncertainties realized

Beside the trials, every chart and table carries one deterministic curve: **all uncertainties realized**, each item
at its point value plus its stated upside (the `+` side of its uncertainty: `+20%` of `20%`, `+40%` of `+40%/-15%`,
`+3000` of `+3000/-1000`), scaled over its months the way a draw is, and added to the fixed part. It is the cost if
every risk on the list happened at the size written down for it: a bound to read the spread against, not a
percentile, since the trials also allow items to come in under their point and rarely put every item at its upside
at once (decision P78). F12 and F13 draw it as a dashed line slightly darker than the trials, F14 as a rule with
the share of trials at or below it, F15 as a hollow diamond per group; `RiskResult.eac_realized`,
`RiskResult.realized(curve)`, and the `realized` column of `bands`, `summary` and `groups` carry the numbers.

## Uncertainty grammar

The same as `costs.csv`'s, read by `bomgen.mc.parse_uncertainty`: `20%` (either side), `+40%/-15%` (a `%` on either
side makes both sides percentages), `2000` or `$2,000` (dollars either side), `+3000/-1000`; see pdmbomgen's design
note D15 for the full grammar. In `labor_risk.csv` a dollar figure is the labor's 1σ before indirect, and is allowed only on a WBS leaf; a summary
element takes a percentage, which applies to every leaf under it unless a leaf (or a nearer ancestor) is listed too.

## `labor_risk.csv`

```
wbs,uncertainty,note
1,10%,"Project management is level of effort with a steady team"
4.2,+40%/-10%,"Data reduction grows with the film returned"
5.1,+30%/-10%,"Integration and test labor tends to run long"
5.1.6,+50%/-15%,"Signal electronics rework is possible after the vibration test"
```

Columns `wbs` and `uncertainty` are required and `note` is optional. A code that is not in `wbs.csv`, a code listed
twice, an uncertainty outside the grammar, or a dollar figure on a summary element stops the report with the problem
named (`finrep.risk.risk_issues`); the build does not read the file.

## Settings (`[risk]`)

| Key | Default | Meaning |
|---|---|---|
| `labor` | (none) | path of `labor_risk.csv`; without it every labor element takes `labor_uncertainty` |
| `labor_uncertainty` | `"20%"` | labor elements not covered by `labor_risk.csv` (a percentage) |
| `hardware_uncertainty` | `"20%"` | specs with no `costs.csv` `Uncertainty` (a percentage) |
| `rho` | 0.3 | correlation between every pair of items, 0 ≤ rho < 1 |
| `trials` | 50000 | number of trials (at least 1000) |
| `seed` | 0 | seed of the random generator |

`[risk]` is read when the report runs, not by the build, so changing it needs no rebuild (like `[notebooks]` and
`[nav]`), and a wrong value stops only the report.

## The report

| Section | Contents |
|---|---|
| A. At a glance | the point estimate, P50, P70 and P84 of the EAC, the EAC with all uncertainties realized; the share of trials within the budget (9b) and within the funding |
| B. Labor and hardware | F12: 100 trials' cumulative labor and hardware cost on one chart, the point estimate bold, all uncertainties realized dashed; P16/P50/P84 and all-realized at completion |
| C. Total project | F13: the same trials' total cost (the same chart function), with the budget, funding and all-realized curve; F14: the EAC's cumulative probability, with the confidence of finishing within the point estimate, the budget, the funding, the all-realized EAC and, with a [report history](history.md), the first report's estimate at completion and its own curve, dotted (the initial projection); the percentile table |
| D. Where the spread comes from | F15: each labor group and hardware spec, P16 to P84 with P50, the point and the all-realized value, largest share of the variance first; the table |
| E. Inputs and method | the settings, the uncertainties applied and where each came from, `labor_risk.csv`, the tie to 9a |

The total spreads less than labor and hardware added up: a trial where labor runs high is not, on its own, one where
hardware does too. `rho` sets how much they move together; 0.3 is pdmbomgen's default, and a higher value is the
cautious choice when the same cause (a schedule slip) would push both.

**Privacy.** Labor is shown at the deepest WBS level with at least `min_cell_headcount` people in its forecast: a leaf
with fewer is shown with its parent, and so on up; leaves pooled at the top are shown as *Other labor (codes)*. The
uncertain items themselves stay per leaf; only what is shown is grouped. Nothing is written to `out/`.

## API

```python
from finrep.config import load_project
from finrep.project import read_fact_cost
from finrep import risk

project = load_project("examples/carruthers/finrep.toml")
fact = read_fact_cost(project.out_dir)
r = risk.eac_risk(fact, project)  # hardware.csv optional: without it every spec takes the default
r.summary()  # point, P16, P50, P70, P84, mean, realized: labor ETC, hardware ETC, fixed, EAC
r.confidence(r.budget)  # share of trials at or below the budget
r.eac_realized  # the EAC with every uncertainty realized at its stated upside (P78)
r.bands("Labor")  # by month: point, P16, P50, P84 and realized cumulative direct labor
r.spaghetti()  # 100 trials' Labor, Hardware and Total curves, long form
r.items[["key", "point", "share"]]  # each item's share of the EAC's variance
```
