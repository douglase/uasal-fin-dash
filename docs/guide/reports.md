# Reports and notebooks

## Tables (`finrep.tables`)

Pure functions of the assembled `fact_cost` and the project, so they are unit-tested and the notebooks stay thin.

| Function | Table | NF 533 source (see *Forecast and EAC* for each column's trace) |
|---|---|---|
| `t1` | by element of cost, columns 7a–10 (`finrep.model.COLS_533`) | 533M columns 7–10 by element of cost, the form's definitions (NPR 9501.2E §2.5.8; P73); 9b = budget |
| `t2` | by WBS at the `report_in_t2` depth, with titles, in code order | as `t1`, by 533M reporting category (column 6) = WBS element at the chosen depth (§2.5.4) |
| `nf533m` | T2 with NASA Form 533M's printed headings (SEP 11), columns 6 to 10, whole dollars; under the section C chart | 533M as printed (SEP 11), columns 6–10 |
| `t3` | time-phased ETC | 533Q analog: finrep's buckets (3 months, 3 quarters, fiscal years), not the form's Table C period headings |
| `t4`, `workforce` | by team: headcount, FTE-months, $ (suppressed) | H lines |
| `t5` | by pdmbomgen spec | material / subcontract detail |
| `t6` | threshold breaches with narratives | Remarks |
| `t7` | reconciliation of changes; the change list | §3.6.4 |
| `t8` | the data-quality ledger | — |
| `monthly_series`, `eac_by_fy` | the cumulative series for F1 and the table under F2; the funding table for F6 | — |
| `wbs_budget`, `top_wbs`, `cum_by_wbs` | budget report: every WBS element rolled up; the leaves carrying ≥ 80% of the EAC; cumulative cost per leaf | — |
| `funding_by_month`, `funding_runway`, `runway_notes` | cumulative cost (the forecast, and the run rate of the last closed months) against the funding available by month; the month the funding runs out, and the report's sentences about it (chart F18) | — |
| `variance_by_month` | cumulative variance against plan per T2 work element and month, in dollars and as a share of the element's budget (chart F19) | columns 7c, 7d by month |
| `finrep.history.trend`, `bridge`, `wbs_change`, `notes` | the headline numbers of every report in the history; the change in 9a since the report before, split by cause and part of cost; the same change by work element ([Report history](history.md)) | — |
| `parts_month`, `parts_by_pay_period`, `top_expenses` | expense summary: the S-curve's parts as NF 533 columns for the as-of month; the same parts per pay period by transaction date; the largest expense lines of a window with payroll rolled up per team | — |

## Figures (`finrep.figures`)

Vega-Altair charts following the dataviz method: one axis per chart, categorical hues in fixed slots (an element of cost
keeps its color whatever else is shown; the palette is validated for color-vision deficiency), 2 px lines, ≥ 8 px markers
with a surface ring, thin bars with a surface gap, recessive hairline grid, a legend whenever two or more series share a
chart, and a table next to every chart in the notebooks.

| Function | Figure |
|---|---|
| `f1_scurve` | cumulative plan, total actual then EAC, and its five parts: labor, hardware, indirect, travel, other direct (solid history, dashed forecast), budget rule, as-of rule; with `initial=` (`finrep.history.initial_projection`), the first report's cumulative curve as a dotted line |
| `f2_monthly_eoc` | monthly cost by element of cost; forecast lighter |
| `f4_teams`, `f3_overall` | every team's FTE-months worked (by pay period when the payroll has earn dates, P90) on one full-width chart (fixed color and dash per team; forecast lighter; click highlights a team); all teams summed: FTE-months and headcount |
| `f5_hardware` | remaining by spec, colored by estimate maturity |
| `f6_funding` | EAC against funding by fiscal year |
| `f7_encumbrances` | open commitments over time (section B) |
| `f8_variance_drivers` | largest variances at completion (section A) |
| `f11_wbs_cost` | T2 as labelled bars (section C): spent to date plus estimate to complete per WBS element, EAC printed at the bar's end, budget as a tick; `nf533m` under it, collapsed |
| `f9_top_wbs`, `f10_spaghetti` | budget report: cumulative cost of the leaves carrying ≥ 80% of the EAC (click highlights); every leaf as a thin line |
| `f12_risk_spaghetti` | cost-risk report, drawn twice: cumulative labor and hardware cost in 100 Monte Carlo trials on one chart (F12); the same trials' total with the budget and funding as rules (F13); each with the all-uncertainties-realized curve dashed ([Cost risk](cost-risk.md)) |
| `f14_eac_distribution`, `f15_risk_ranges` | cost-risk report: the EAC's cumulative probability with the confidence at the point estimate, budget and funding; P16–P84 per labor group and hardware spec |

| `f16_eac_trend`, `f17_eac_bridge` | section A: the estimate at completion, budget and funding report by report; a waterfall from the last report's estimate to this one's, a bar per cause and part of cost ([Report history](history.md)) |
| `f18_funding_runway` | section E: cumulative cost (forecast, and run rate) against the funding step line by month, with a ring where the funding runs out |
| `f20_reserve`, `f21_reserve_trend` | section K: the reserve beside the open liens (encumbered and not) and threats; the four totals report by report ([Reserve, liens and threats](reserve.md)) |
| `f19_variance_heatmap` | section D: work elements by month, colored on a diverging scale by cumulative variance as a share of the element's budget |

Charts F16 and F17 do not start their value axis at zero: both are read for movement between values that sit close
together, and F17 marks the two estimates with ticks, not bars, so no bar length misstates a total.

`vega_bundle_html` and `embed_html` render charts offline: the exported HTML inlines the vega-embed bundle once and draws
every chart as SVG, so the files work with no network.

## Notebooks

`tools/make_notebooks.py` writes four committed notebooks (outputs empty) into `finrep/notebooks/`, which ships them
with the package, so `[notebooks]` names them (`report = "ledger_cost_report"`) from any project: `ledger_cost_report` (section A
is the leadership page and sections B–J the detail, in the order of [Reading the report](../howto/reading-the-report.md)),
`ledger_budget_report` (the complete budget by WBS: a table collapsed to the leaves that carry ≥ 80% of
the EAC with a one-click expand, F9 and F10), `ledger_expense_summary` (the as-of month and the
last `[pay_periods]` by part of cost, each with its top five expense lines) and `ledger_risk_report` (the
Monte Carlo on the EAC with labor by WBS and hardware by spec; [Cost risk](cost-risk.md)). `finrep report -c` executes every `[notebooks]` entry and exports HTML with
code hidden. Each notebook records its sections in metadata (`finrep_nav`, written by the generator's `sec()` helper),
and `finrep.project.inject_nav` adds a sticky two-row navigation bar to the exported HTML: every report of the project on the top row
(plus the `[nav] links` entries, in the example pdmbomgen's budget dashboard and bill of materials), the current one
marked, and the section links beneath. With `[nav] wbs_dictionary` set, the budget table's WBS codes link to the
[WBS dictionary](../example/WBS_DICTIONARY.md), whose headings carry `:id=wbs-<code>` anchors.

The first code cell is a parameters cell (`CONFIG = ...`, papermill-compatible); `finrep report` rewrites it to the project's
`finrep.toml`. The notebooks read only `out/`, never the raw extracts, and call `finrep.tables` / `finrep.figures` for every
number and chart, so a change in the logic is a change in a tested module, not in a cell. Edit the generator, not the `.ipynb`.

`notebooks/ua_workbook_report.ipynb` (from `tools/make_notebook.py`) is the University of Arizona actuals-only report and
is unchanged.
