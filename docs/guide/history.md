# Report history and trend (`finrep.history`)

A build overwrites `out/`, so nothing in it remembers what last month's report said. The report history is the
small record that lets a report compare itself with the ones before it: how the estimate at completion has moved
(chart F16), and what moved it since the last report (chart F17). Decision P81.

## Turning it on

```toml
[paths]
history = "history"     # a folder next to finrep.toml
```

With that key, every successful `finrep build -c` writes one file, `history/<YYYY-MM>.csv`, for the as-of month.
**The file belongs to the project's data, and has to be committed there**: next month's build runs on a fresh
checkout and finds only what the repository holds. In a data repository built by GitLab CI, the template's
`scripts/build_reports.sh` commits it from the default branch when `HISTORY_PUSH_TOKEN` is set; see
[Public code, private data](deployment.md#keeping-the-report-history).

Without the key, nothing is written outside `out/`, and section A of the cost report says how to turn the history
on. A build stopped by a non-waivable check writes no snapshot: a report that would be wrong is not remembered.

## What a snapshot holds

One long table, `as_of_ord, table, key, period_ord, kind, amount`:

| `table` | `key` | `kind` | Rows |
|---|---|---|---|
| `total` | `budget`, `eac`, `actual`, `open`, `funding` | | 9b, 9a, 7c, 10, and the funding available over the whole project |
| `total` | `reserve`, `liens`, `encumbered`, `threats` | | the reserve and the open liens and threats ([Reserve, liens and threats](reserve.md)) |
| `risk` | a share of trials, `0.01` to `0.99` | | 9a at that share of the cost-risk trials, in whole dollars: the distribution F14 draws, at 21 points |
| `wbs` | a work element at the `report_in_t2` depth | `9a`, `9b` | T2's estimate and budget per element |
| `month` | a part of cost (Labor, Hardware, Indirect, Travel, Other direct) | `actual` through the as-of month, `forecast` after | the five curves of F1, month by month |

Everything in it is already in the published reports: T2, and the monthly series behind F1. There is no person
key, no team and no timestamp. Building the same inputs twice writes the same bytes, so a rebuild of an unchanged
month leaves the repository clean.

## Which report a snapshot stands for

- The last successful build of a month is that month's snapshot. Rebuilding the as-of month (a corrected forecast,
  a late upload) rewrites its file; once `as_of` moves on, earlier files are no longer touched.
- A report reads the files of months **before** its as-of month and makes its own month from `out/`. It never
  reads the file of its own month, so it cannot compare itself with an older build of itself, and files of later
  months (left by a build of a later month) are ignored.
- A month with no file is skipped: the trend has no point there, and the bridge runs from the last report that
  exists, across however many months closed in between.

## The bridge

From two snapshots, `finrep.history.bridge` splits the change in the estimate at completion into three causes,
each by part of cost. With `p` the earlier as-of month and `c` this one:

| Cause | Months | Amount |
|---|---|---|
| closed months | `p < m ≤ c` | this report's actual − the earlier report's forecast |
| remaining forecast | `m > c` | this report's forecast − the earlier report's forecast |
| earlier months restated | `m ≤ p` | this report's actual − the earlier report's actual |

The estimate at completion is the sum of the `month` rows, so the three causes add to the change exactly; there is
no residual. *Closed months* says the month went differently than forecast. *Remaining forecast* says the plan
for the future changed: a new quote, a staffing change, a slipped need-by date. *Earlier months restated* is cost
transferred or corrected in periods the earlier report had already closed.

`bridge(hist, project, small=...)` pools steps under `small` dollars into one *Smaller changes* step; the cost
report pools anything under $100 or 2% of the change, whichever is larger.

## API

```python
from finrep.config import load_project
from finrep.project import read_fact_cost
from finrep import history as H

project = load_project("examples/carruthers/finrep.toml")
fact = read_fact_cost(project.out_dir)
hist = H.read(project, H.snapshot(fact, project))  # earlier months from history/, then this one
H.trend(hist, project)  # one row per report: budget, eac, actual, open, funding, vac, eac_change
H.bridge(hist, project)  # the steps from the report before to this one
H.wbs_change(hist, project)  # each work element's 9a in the two reports, and the change
H.initial_projection(hist, project)  # (report, curve): the first report's cumulative cost by month
H.initial_distribution(hist)  # the first report's cost-risk distribution of 9a: eac, p
H.notes(H.trend(hist, project))  # the movement in words, as the cost report prints it
```

## The initial projection

`initial_projection` returns the month and the cumulative cost curve of the **first** report in the history: that report's
actuals through its own as-of month, then its forecast, summed over the parts of cost. F1 draws it as a dotted
line beside the current curve. F14 (the cost-risk page) marks its last value, that report's estimate at
completion, with the share of trials at or below it, and draws that report's own probability curve, dotted
(`initial_distribution`). The first report in the history is whichever month has the
earliest snapshot, so the line is only as early as the history: a project that turns the history on at its
baseline gets its original projection, and one that turns it on later gets the projection of that month. With a
single report there is nothing to draw. To pin the line to a particular report, keep that month's snapshot and
remove any earlier ones.

## The cost-risk distribution

The build runs the [cost-risk](cost-risk.md) Monte Carlo once more to keep its result: 9a at 21 shares of the
trials. This is what lets F14 draw the first report's own curve beside today's (`initial_distribution`). The rows
are written only when pdmbomgen's engine is installed and `[risk]` is valid; a snapshot without them is complete
in every other respect, and F14 then draws the rule alone. The curve is the one the `[risk]` settings of that
build gave. Being a simulation, these rows can differ in their last digits between versions of numpy; every other
row is exact.

Milestone dates are not in the snapshot; see the [cost-control feature matrix](../development/feature-matrix.md).

## The example

`examples/carruthers/history/` holds six snapshots, July to December 1971. December's is written by the build. The
five before it come from `make_history.py`, which builds the example as of each earlier month with the forecast a
project manager would have held then; see [the worked example](example-carruthers.md#files).
