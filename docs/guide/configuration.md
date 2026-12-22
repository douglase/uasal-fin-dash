# Configuration reference (`finrep.toml`)

All paths are relative to the file. Loaded by `finrep.config.load_project`, which applies rule R7. finrep reads only
the tables below; any other top-level table or key (a misspelt `[filters]`, say) has no effect, and warning CHK29 names
it in the build.

`finrep report -c` renders what the last `finrep build -c` wrote to `out/`. After any edit to `finrep.toml` other than
`[notebooks]` and `[nav]`, run `finrep build -c` again first: `finrep report -c` refuses an `out/` built from other
settings and says what changed.

## `[project]`

| Key | Required | Meaning |
|---|---|---|
| `name`, `short` | yes / no | the project's name and a short label for console output |
| `adapter` | no (`"ledger"`) | how the accounting data is read: `"ledger"` (the four flat extracts) or `"ua_analytics"` (the raw UA Analytics reports in `[paths] ua_reports`); see [Ingestion adapters](adapters.md). Any other value is an R7 error |
| `performer`, `customer`, `agreement` | no | printed in the report banner |
| `as_of` | yes | last closed month, `YYYY-MM` |
| `period_start`, `period_end` | yes | the project's first and last month, `YYYY-MM` |
| `fy_start_month` | no (7) | first month of the accounting fiscal year (7 for the pre-1976 federal year and UA; 10 for the current federal year) |
| `period_13` | no (`"merge"`) | UA Analytics adapter only: how period 13, the year-end close, is counted when the adapter looks for a report pasted again inside one export. `"merge"` counts it as period 12; `"split"` counts it as a period of its own after 12. Rows keep their own period either way; see [Ingestion adapters](adapters.md). Any other value is an R7 error |
| `report_fy_start_month` | no (= `fy_start_month`) | fiscal year used for T3's fiscal-year buckets and the EAC and funding by fiscal year (F6) |
| `currency_note` | no | printed in the banner |
| `baseline_date` | no | when `baseline.csv` was frozen (printed in T7) |

## `[paths]`

`wbs`, `object_codes`, `accounts` (required); `team_map`, `rates`, `labor_forecast`, `nonlabor_forecast`, `baseline`,
`changes`, `funding`, `milestones`, `po_map`, `waivers`, `narratives`, `liens` (optional tables); `actuals`, `payroll` (required
extracts); `encumbrances`, `control_totals` (optional extracts); `out` (default `out`).

`history` (optional) names the folder of the [report history](history.md); without it nothing is written outside
`out/`.

With `adapter = "ua_analytics"`, `ua_reports` (a folder with one sub-folder per month-end) is required and must exist
(R7), and the four extract keys are not used.

## `[budget]`

`costs`, `specs`, `bom` (the pdmbomgen tables and BOM export), `bomgen_toml` (lets R6 run pdmbomgen's own roll-up when it is
installed), `bomgen_log` (a saved build log as a fallback for R6).

## `[checks]`

| Key | Default | Meaning |
|---|---|---|
| `waivers` | false | Apply `waivers.csv` and require a waiver for every waivable failure; see [Checks and waivers](checks-and-waivers.md#waivers-optional-off-by-default). `finrep build --waivers` turns it on for one run |

## `[filter]`

Optional. `accounts` lists the Account Numbers the report covers, as text or numbers
(`accounts = ["1000001", "1000003"]`). Every other account's rows are left out right after the accounting data is
read, so every table, figure and check (R2 included) sees only these accounts. Warning CHK28 names each account left out,
with its rows and dollars; R11 stops the build when a listed account has no data at all. The report banner and
`checks.md` say which accounts the report covers. With `adapter = "ua_analytics"` the UA checks see only these
accounts too, except UA0, UA1 and PRIV, which are about the files. After adding or changing `[filter]`, run
`finrep build -c` before `finrep report -c`; the report refuses the old build.

The planning tables (`baseline`, the forecasts, `funding`, the budget) are not keyed by account; for a report on some
accounts, give its `finrep.toml` planning tables for those accounts. One `finrep.toml` per report, each with its own
`out`, gives several reports from the same downloads. Without `[filter]`, every account is read, as before. An empty
list is an R7 error.

## `[forecast]`

Optional. How the labor estimate to complete is made.

| Key | Default | Meaning |
|---|---|---|
| `labor` | `"detailed"` | `"detailed"`: `labor_forecast.csv` (FTE per person and month) at each person's trailing rate. `"run_rate"`: the average labor of the last closed months is assumed to hold every month to `period_end`; `labor_forecast.csv` is not used for the forecast |
| `run_rate_months` | 3 | how many closed months, ending at `as_of`, the run rate averages; a month with no labor counts as zero |

With `labor = "run_rate"`, check CHK32 (information) gives the months averaged, the monthly labor and fringe, the FTE,
the total to the end, and the detailed forecast's total for comparison; the report banner says the run rate is in use.
Indirect cost is applied to the run rate as to the detailed forecast. Any other value is an R7 error. See
[Forecast and estimate at completion](forecast-and-eac.md#labor-run-rate-labor_run_rate).

## `[reserve]`

`amount` (default 0): the reserve available now, in dollars. `guideline_pct` (default 25): the unencumbered reserve
to hold, as a percentage of the cost to go. With `[paths] liens`, they drive section K and check CHK34; see
[Reserve, liens and threats](reserve.md).

## `[risk]`

Optional. The cost-risk report's Monte Carlo: `labor` (path of `labor_risk.csv`), `labor_uncertainty` and
`hardware_uncertainty` (defaults, `"20%"`), `rho` (0.3), `trials` (50000), `seed` (0). Read when the report runs, not
by the build. See [Cost risk](cost-risk.md#settings-risk).

## `[thresholds]`

| Key | Default | Meaning |
|---|---|---|
| `var_pct` | 10 | percent of plan |
| `var_usd` | 25000 | dollars |
| `require_both` | true | breach needs both (`false`: either) |
| `min_cell_headcount` | 3 | privacy floor for published labor dollars |

## `[[indirect]]`

Repeatable. `object_code`, `name`, `rate`, `base` (list of elements of cost the rate applies to).

## `[notebooks]`

`key = "value"` entries executed by `finrep report -c`; `--only key` selects a subset. A value naming a report shipped
with finrep (`ledger_cost_report`, `ledger_budget_report`, `ledger_expense_summary`) runs the copy installed with the
package, so a project needs no checkout of this repository; any other value is the path of a project's own `.ipynb`, relative to
`finrep.toml`. An entry that is neither is an R7 error, which names the shipped report when the path ends in one
(`../notebooks/ledger_cost_report.ipynb` is where these reports lived before 0.2.0).

## `[pay_periods]`

Optional; drives the expense summary's pay-period tables. `end` is any pay period's last day (`YYYY-MM-DD`), `days`
its length (default 14) and `count` how many recent periods to show (default 4). `Project.pay_periods()` returns the
last `count` periods ending on or before the end of the as-of month. Payroll lines need a `post_date` (the pay date) to
land in a period; see [Editing the inputs](../howto/editing-inputs.md#the-accounting-extracts).

## `[nav]`

Optional. `links` is a list of `{ title, href }` tables appended to the **Reports** row of every exported report's
navigation bar after the `[notebooks]` entries, with `href` relative to `out/` (the example links pdmbomgen's budget
dashboard and bill of materials, which `scripts/build_site.sh` writes to `out/budget/`, and a link to this
documentation site). An entry with `side = "right"` floats to the far end of the row, where a help link belongs. `wbs_dictionary` is a URL
template with `{code}` for the element's anchor (`wbs-5-1-7-1` for `5.1.7.1`, see `finrep.project.wbs_anchor`); when
set, every WBS code in the budget report links to its entry in the WBS dictionary. The example's
`"../#/example/WBS_DICTIONARY?id={code}"` resolves on the published docsify site.

## Required columns

See `finrep.config.REQUIRED_COLUMNS` in the [API reference](../api/finrep.config.md) and
[Editing the inputs](../howto/editing-inputs.md).
