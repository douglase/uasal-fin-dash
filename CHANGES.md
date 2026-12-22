# Changelog

Sections follow astropy's changelog conventions: *New Features*, *API Changes*, *Bug Fixes*, *Other Changes and Additions*.
Dates are ISO; decision ids (`P<n>`) refer to the [decision log](docs/development/decisions.md).

## 0.2.0 (unreleased)

### New Features

- **Open-source release review** (decision P89): SPDX license and copyright lines on every source file; the license
  texts of the vendored docsify and Prism files; a notice in every generated report naming the chart libraries it
  carries; a license scan on every pull request (`.github/workflows/scancode.yml`,
  `scripts/check_scancode_allowlist.py`); Dependabot; and a *License notes* page in the documentation.
- **UA Analytics adapter** (decision P88): genuine repeated transactions in the general ledger and payroll are no
  longer dropped as pasted copies (a stretch starts at a repeated header or a step back of two months or more; the
  PO report keeps its rule); the payroll row key adds the earn date and payroll document, among exports that all
  have them; internal encumbrances count from the as-of fiscal year only; F&A on labor pre-encumbrances in the PO
  report is not a purchase order; new check **ENC1** ties open encumbrances to the balances file per account.
- `[project] period_13 = "merge"` (the default) or `"split"`: whether the UA Analytics adapter counts period 13, the
  year-end close, as period 12 or as a period of its own when it looks for a report pasted again inside one export
  (decision P87).
- **The report remembers** (decisions P81, P82). With `history = "history"` under `[paths]`, each successful
  `finrep build -c` writes a small snapshot, `history/<YYYY-MM>.csv`, to be committed with the project's data; see
  the guide page *Report history and trend*. The monthly cost report gains:
  - chart **F16**, the estimate at completion, budget and funding report by report, and chart **F17**, a waterfall
    of what moved the estimate since the last report (`finrep.history`);
  - the **initial projection**: the first report's cumulative cost curve, dotted, on F1, and its estimate marked on
    F14 of the cost-risk page;
  - chart **F18**, the funding runway by month, with a *Funded through* tile; `funding.csv` takes an optional
    `available_from` column (`finrep.tables.funding_runway`);
  - chart **F19**, a heat map of cumulative variance by work element and month
    (`finrep.tables.variance_by_month`).

  - **Liens and threats against the reserve** (decision P85): `liens.csv` and `[reserve] amount` give section K of
    the cost report, with chart **F20** (the reserve beside the open liens and threats), chart **F21** (their
    trend) and check **CHK34**. The terms are the NASA Project Planning and Control Handbook's, quoted in the
    guide page *Reserve, liens and threats* (`finrep.reserve`).
  - The first report's own **probability curve on F14**: each snapshot now keeps the cost-risk distribution of the
    estimate (decision P86).

  The data-repository template sets the `history` key, and its `scripts/build_reports.sh` commits the month's
  snapshot from the default branch when `HISTORY_PUSH_TOKEN` is set. An existing data repository needs the key and
  `scripts/update_from_template.sh` for the trend; F18 and F19 need neither.
- The documentation has a **cost-control feature matrix** (`docs/development/feature-matrix.md`): what cost-control
  practice asks for, what finrep does about it, and a ranked proposal of additions (decision P80).
- The code is published at `douglase/uasal-fin-dash`, formatted and linted with ruff (PEP 8 at 99 columns,
  numpydoc docstrings), with a `lint` job and a 90% coverage floor in CI (decision P79).
- Every cost-risk chart carries the **all uncertainties realized** curve: each item at its point estimate plus its
  stated upside, summed with the fixed part, dashed and slightly darker than the Monte Carlo trials on F12 and F13,
  a rule on F14 with the share of trials at or below it, a hollow diamond per group on F15, a tile in section A and
  a `realized` column in the tables (`RiskResult.eac_realized`, `realized()`; decision P78).
- `template-data-repo/` has pdmbomgen's shape: `scripts/build_reports.sh` (what the CI job runs; with `BUDGET_REPO_URL`
  it clones the pdmbomgen budget repository into `budget/` before the build, and `VAULT_REPO_URL`/`VAULT_BOM_PATH` add
  the BOM export for check R6), `scripts/update_from_template.sh` (refreshes the machinery, never the data), and
  `requirements.txt` installing `finrep[pdmbomgen]`. `finrep --version` prints the version and commit.
- `finrep build` and `finrep init-inputs` (the UA-workbook mode) take `--inputs DIR`, so a project keeps its seeds and
  waivers in its own data repository; without it the checkout's `inputs/` is read as before. The UA workbook report
  notebook is `notebooks/ua_workbook_report.ipynb`.

- `tools/unmapped_staff.py project/finrep.toml` lists the people warning CHK04 counts (paid, but not placed on the
  WBS by `team_map`) with their Employee Id and the name the payroll exports or `staff_ids.csv` give for it, why the
  join missed (not in `team_map`, no `wbs` there, or the id spelt differently), their accounts, months, lines and
  hours, and drafts the `team_map` rows to add, without names; `--add` appends them to the project's (git-ignored)
  `team_map.csv`, existing lines untouched, to fill in. It prints to the terminal only, never a person's
  dollars, and `--out` writes only where git ignores the file. Behind it, `finrep.ledger.unmapped_people` (the
  build's own join, no names) and `finrep.project.read_accounting` (the accounting data as the build reads it)
  (decision P74).

- `finrep build -c finrep.toml --explain-wbs 5.2` shows why money is on a WBS element: every actual, encumbrance,
  forecast and budget row on it or below it, grouped by account and by how the row got its WBS (the row's own `wbs`,
  a `po_map` order's `costs.csv` spec, the person's `team_map` row, the account's `default_wbs`, or the forecast or
  budget file), with dollars, object codes and orders, and the accounts whose `default_wbs` points there. New check
  CHK33 (warning) lists every WBS element that carries cost but has no budget. `fact_cost.csv` is unchanged
  (`finrep.diagnose.wbs_lines`, `finrep.diagnose.wbs_placement`, `finrep.ledger.WBS_RULES`; decision P76).

- `[forecast] labor = "run_rate"` in `finrep.toml` forecasts labor at the run rate in place of `labor_forecast.csv`:
  the average labor of the last three closed months (`run_rate_months` sets another number), per person, account,
  WBS and element of cost, held every month to `period_end`, with indirect cost added as before. Check CHK32
  (information) gives the months averaged, the monthly cost, the FTE and the total beside the detailed forecast's,
  and the report banner says the run rate is in use. Without `[forecast]`, the labor forecast is as before
  (`finrep.forecast.labor_run_rate`; decision P75).

- A fourth report, **Cost risk** (`notebooks/ledger_risk_report.ipynb`): a Monte Carlo on the estimate at completion
  on pdmbomgen's engine (`bomgen.mc`: Best is the median, 1σ to P16/P84, split normal, correlation rho = 0.3, seeded;
  `pip install -e ".[pdmbomgen]"`), with each WBS element's remaining labor drawn alongside each hardware spec. Labor
  uncertainties come from a new optional `labor_risk.csv` (`wbs, uncertainty, note`; a summary element covers its
  leaves); hardware from `costs.csv`. Each draw is phased over its item's months: F12 overlays 100 trials of cumulative
  labor and hardware cost (direct cost, as F1's parts), F13 the same trials' total project cost (indirect included)
  with budget and funding, F14 the confidence of finishing within the estimate, budget and funding, F15 the P16-P84
  range per item sorted by its share of the EAC's variance. Settings in `[risk]` are read when the report runs; a
  wrong one stops the report, never the build. Labor is shown only for groups of at least `min_cell_headcount`
  people (`finrep.risk`; decision P77).
- The cost report's section C (T2, cost by WBS) is now a labelled bar chart, `finrep.figures.f11_wbs_cost`. Each
  element's bar is spent to date (7c) plus the estimate to complete (8a + 8b + 8c), with the EAC printed at its end
  and the budget marked by a tick. Under the chart, collapsed by default, the same elements are laid out as NASA Form
  533M (SEP 11), columns 6 to 10, with the form's headings and in whole dollars (`finrep.tables.nf533m`). As on the
  form, 8a and 8b are the next two months and 8c the balance of the contract. 9b is the budget and 10 the open
  encumbrances (decision P72).

- `finrep build --verbose` also lists rows that repeat another row exactly (with their source rows) and purchase
  orders with more than one row in the PO report: the open total if the rows are added up (as finrep does), if each
  order's latest row is its balance, and if its largest row is, beside the general ledger's encumbrances on the same
  orders, so an amendment reported as a new running total rather than a change can be seen, and the open total with exact copies
  dropped, with and without rows that have no fiscal period (balances brought forward), beside the balances file's
  encumbrances (decision P70).
- A person can be split across several work elements: give them one `team_map` row per element with their share in
  `alloc_pct`, and each payroll line is divided across those rows in proportion (amount to the cent, hours and FTE
  pro rata). A person with one row is booked as before. A repeated `person_id` without a positive `alloc_pct` on
  each of its rows is an R7 error; previously the first row won without notice. `tools/staff_to_wbs.py` now writes
  every share instead of a home WBS (decision P69).
- `tools/fill_staff_ids.py` and `tools/staff_to_wbs.py` draft `team_map.csv` from the monthly staff allocation: the
  first matches each name to an Employee Id from the payroll exports, the second maps tasks to a team and a WBS leaf,
  one row per person with no names. Both refuse to write where git would track the file (decision P68).
- `finrep build -c ... --verbose` (`-v`) prints each build step's diagnostics to standard error: the settings as
  resolved, what the adapter read, what `[filter] accounts` left out, how the payroll joined `team_map` (with the
  format of the ids on each side, never the ids) and the labor by team. Outputs are unchanged (decision P67).
- The UA Analytics adapter reads the UA Analytics *data dump* (one workbook: ITD Payroll Data, Monthly Payroll Data,
  PO Data, Transactions Data, Transactions & Payroll Data), downloaded with the Current Account Balances report.
  Sheets that repeat the header below a blank row (one block per account) are read whole (decision P65).
- Open purchase orders from the dump's PO Data `Encumbrance Flag`: `out/tables/open_pos.csv`, a list of the largest
  open orders in the cost report's section B, and check PO1, which ties their available balance to the general
  ledger's external encumbrances per account. Flag values outside the crosswalk are reported with their dollars (CHK26;
  decision P66).

- finrep runs as an installed library, so a project's data can live in its own (private) repository and its CI can
  build the reports from a public finrep: the three ledger reports ship inside the package and `[notebooks]` names them
  (`report = "ledger_cost_report"`), and `meta.json`, `checks.md` and every report record the finrep version, the code
  commit (a checkout's own, or the commit pip installed from git) and the data repository's commit, marked
  `+ uncommitted changes` when the project's files differ from it (decision P61).
- `template-data-repo/`: the starting point for a project's private GitLab data repository (UA Analytics downloads
  in `ua/<month>/`, the project's tables, `finrep.toml`). Its `.gitlab-ci.yml` installs finrep from GitHub, builds
  and renders the reports on every merge request, default-branch push and schedule, and keeps `out/` as job artifacts
  for Developers only; a GitLab Pages job publishes the reports (never `fact_cost.csv`) once `PUBLISH_PAGES` is set.
  The job refuses to run without the `FINREP_SALT` variable. New guide page *Public code, private data* (decision P62).
- `[filter] accounts` in `finrep.toml` limits a report to the listed Account Numbers: every other account's rows are
  left out as soon as the accounting data is read, so every table, figure and check covers only the listed accounts.
  Warning CHK28 names each account left out with its rows and dollars; R11 (non-waivable) stops the build when a
  listed account has no data. The report banner and `checks.md` name the accounts (decision P60).
- Generic ledger pipeline: `finrep build -c project/finrep.toml` reads four flat accounting extracts (`finrep.ledger`),
  the project's planning tables (`finrep.config`) and a pdmbomgen budget (`finrep.pdmbom`), adds labor, non-labor,
  hardware and indirect estimates to complete and the baseline/change plan (`finrep.forecast`), assembles `fact_cost`
  (`finrep.model`), runs checks R1, R2, R3, R4, R6, R10, CHK16 and warnings CHK01–CHK23 with receipts (`finrep.controls`) and
  writes `out/`. The University of Arizona workbook pipeline is untouched and still runs without `-c`.
- NF 533 column arithmetic (NF 533M columns 7a–10), time-phased ETC (533Q), threshold variances with narratives, and the
  reconciliation of changes, as pure functions (`finrep.tables`); figures F1–F8 as Vega-Altair charts following the dataviz
  method (`finrep.figures`).
- One generic report notebook rendered by `finrep report -c` (`ledger_cost_report.ipynb`): section A is a one-page
  at-a-glance view for leadership (tiles, S-curve, variance drivers with remarks, decisions requested, findings);
  sections B–J are the NF 533-style detail, including a pdmbomgen Monte Carlo range on the remaining hardware. (An
  earlier draft split these into two documents; they were merged without dropping content.)
- `finrep check -c` (load and validate) and `finrep wbs-doc -c` (generated WBS dictionary, plan step 7).
- pdmbomgen bridge (plan M4): `WBS`, `EOC`, `Need By` pass-through columns in `costs.csv`; Best recomputed; R6 against
  pdmbomgen's own roll-up through its API; cost-only specs carried and excluded (P30); remaining never below open orders;
  stale-estimate warning CHK23.
- Worked example `examples/carruthers/`: NRL's Apollo 16 Far Ultraviolet Camera/Spectrograph as performer-to-NASA project,
  reported as of December 1971, with a deterministic synthetic ledger (`make_data.py`), pdmbomgen's Carruthers budget tables,
  narratives, a waived data-quality finding and a funding shortfall.
- Documentation site (docsify, vendored assets): a landing page and how-to pages for managers and analysts, an astropy-style
  user guide, a generated API reference (`tools/build_api_docs.py`), development pages, design records; `scripts/build_site.sh`
  and a GitHub Pages workflow that compiles the example reports and the pdmbomgen dashboard into the site.
- A waiver row counts as approved only when both `approved_by` and `approved_on` are filled.
- Waivers are optional and **off by default**. Rules are now *non-waivable* (R1, R3, R4, R7, R10: a failure always
  stops the build and no waiver can cover it) or *waivable* (everything else: a failure is listed under *Findings* at the
  top of `checks.md` and of the report and does not stop the build). `[checks] waivers = true` in `finrep.toml`, or
  `finrep build --waivers` in either pipeline, restores the documented-waiver discipline (WAIVED / DRAFT, uncovered
  waivable failures block). `CheckResult` gains `waivable`; `checks.json` and `meta.json` record `waivable`,
  `waivers_enabled` and `waivable_failures`.
- F1 gains the five parts of the total as cumulative curves: labor (direct labor + fringe), hardware (subcontracts,
  materials, equipment), indirect (overhead, G&A), travel, and other direct; they add up to the EAC.
  `tables.monthly_series` returns `cum_labor`, `cum_hardware`, `cum_indirect`, `cum_travel` and `cum_other`. Travel is
  its own element of cost in both pipelines: the UA seed maps every object code of the crosswalk's *Travel* group
  (6xxx) to `TRAVEL`, now guarded by a test.

- F4 is one full-width chart of every team's FTE-months (fixed color and dash pattern per team, forecast lighter) and
  F3 sums the teams (FTE-months and headcount); chart type is larger throughout. `f3_team` and `f4_small_multiples`
  are replaced by `f4_teams` and `f3_overall`. Clicking a line or legend entry in F4 highlights that team.
- The example's budget tables follow pdmbomgen's updated Carruthers example (`ECCN` column; pdmbomgen itself now reads
  the `WBS` column for its cost-growth Sankey, so the bridge accepts `code title` cells).

- Recent expenses report (`notebooks/ledger_expense_summary.ipynb`): the S-curve's parts as NF 533 columns for the
  as-of month, the same parts per pay period by transaction date (`[pay_periods]` calendar, `Project.pay_periods`),
  and the five largest expense lines of each window with payroll rolled up per team (`tables.parts_month`,
  `tables.parts_by_pay_period`, `tables.top_expenses`). `payroll.csv` takes an optional `post_date` (pay date), which
  the generic adapter carries into `fact_cost`; the Carruthers payroll is now one line per pay date.
- `[nav] links` adds entries (the example: pdmbomgen's budget dashboard and bill of materials, and a
  right-floated link to the documentation site) to the reports row of the navigation bar; `[nav] wbs_dictionary` links every WBS code in the budget report to its WBS dictionary
  entry (`WBS_DICTIONARY.md` headings now carry `:id=wbs-<code>` anchors, `finrep.project.wbs_anchor`).
- F4 and F9 highlight the series under the pointer on hover, so a reader sees the lines are clickable before clicking.
- Budget by WBS report (`notebooks/ledger_budget_report.ipynb`): the complete budget by WBS element with leaf costs
  rolled up to every ancestor, collapsed by default to the leaves that carry at least 80% of the EAC with a one-click
  expand; F9 (cumulative cost of those elements, click to highlight) and F10 (every leaf as a thin transparent line).
  `tables.wbs_budget`, `tables.top_wbs`, `tables.cum_by_wbs`, `figures.f9_top_wbs`, `figures.f10_spaghetti`.
- Every exported report carries a sticky two-row navigation bar (every report on top, the current one marked; this report's sections beneath), injected by
  `finrep.project.inject_nav` from the notebook's `finrep_nav` metadata.
- UA Analytics adapter (`finrep.ua_analytics`, decisions P57–P58): with `[project] adapter = "ua_analytics"` and
  `[paths] ua_reports`, `finrep build -c` reads the raw UA Analytics month-end reports, as downloaded, into the generic
  pipeline. Every report is treated as inception-to-date, and each month's balances file is a control total for R2.
  New checks: UA0 (inventory), UA1 (the as-of agrees; non-waivable), BAL1, R9, UA2, CHK25–CHK27, FA1/CHK24 and PRIV. See
  *Ingestion adapters* in the user guide.

### API Changes

- **Check ids `Fnn` are now `CHKnn`** (same numbers: `F16` is `CHK16`), so they no longer share a prefix with the
  report's figures F1 to F19. `checks.md`, `checks.json`, T8 and the console change accordingly, in both pipelines;
  anything that reads `check_id` or `rule` from `checks.json` must follow (decision P84).

- T1, T2 and every `finrep.model.columns_533` table now have NASA Form 533M's columns with the form's definitions:
  `COLS_533` is `7a 7b 7c 7d 8a 8b 8c 9a 9b 10`. 8b is the month after 8a (was: the rest of the reporting fiscal
  year) and 8c the balance after it (was: later fiscal years); the sum 8a + 8b + 8c and 9a are unchanged. `budget` is
  renamed `9b` (same figure, Σ plan rows) and the new column `10` is the open encumbrances through the as-of. The
  `vac` column is gone; `finrep.model.vac(t)` gives 9b − 9a, and the variance table, F8 and the cost report's tile
  use it. `tables.nf533m` is now `columns_533` with the form's headings, in whole dollars. `report_fy_start_month` no
  longer affects T1 or T2 (only T3 and the EAC and funding by fiscal year). The cost report's notebook generator
  (`tools/make_notebooks.py`) again writes the committed notebooks, which earlier changes had edited directly
  (decision P73).
- `finrep.ledger.Ledger` gains `purchase_orders` (None unless the adapter has open/closed PO lines), which
  `filter_accounts` trims like the other frames; `finrep.tables.open_purchase_orders` and `OPEN_PO_COLUMNS`.
- `finrep.ua_analytics`: `po_ledger` is now a read stream (`canon_po`, `Month.po`, `ENCUMBRANCE_FLAGS`);
  `Export.after_end` and `Export.header_repeats`; `Export.headers` excludes `NOT_READ_HERE` and `Export.frame` holds
  only `READ_COLUMNS`; `check_po1` and `check_f30`; the duplicates `_union` drops carry `whole_export`. `out/meta.json`
  gains `open_pos` (orders, lines, available; None without a flagged PO report).

- finrep's repository is meant to be public, so project material left it (decision P63): the project plan and its
  decision log P1–P60, the verification log and the adapter review moved to the project's data repository, and the
  UA workbook pipeline's own inputs (`inputs/seeds/accounts.csv`, `wbs.csv`, `splits.csv`, `inputs/waivers.csv`) are
  no longer committed. They keep their paths: copy them into a checkout and `finrep build` without `-c` runs as
  before; without them it says what is missing. `finrep.seeds.ACCOUNTS` is removed and `finrep init-inputs` reads
  its seeds from `finrep.init_inputs.main(seeds=...)` when given. New decisions are logged in
  `docs/development/decisions.md`.
- The ledger notebooks moved from `notebooks/` to `finrep/notebooks/`. A `[notebooks]` entry still pointing at
  `../notebooks/ledger_*.ipynb` is an R7 error that names the fix (`report = "ledger_cost_report"`). `meta.json` gains
  `finrep_version` and `data_commit`; `git_commit` stays the code commit.

- `finrep.cli`: `build` and `report` gain `-c/--config`; `build` gains `--waivers`. UA-mode arguments (`raw_dir`, `--out`,
  `--fa-rate`) are unchanged; `finrep.build.build` gains a trailing `waivers=False` keyword (ingestion untouched).
- `finrep.checks.apply_waivers(results, waivers, enabled=False)`: no longer applies waivers unless `enabled`; new
  `blocking_failures`, `findings_first`, `findings_lines`, `NON_WAIVABLE_RULES`.
- `pyproject.toml`: new optional dependency group `pdmbomgen`; `requires-python` stays `>=3.10` (`tomli` is installed
  automatically on 3.10).
- `finrep.config`: new `ADAPTERS` and `Project.adapter`; `load_project` reports an unknown `[project] adapter`, and a
  missing `[paths] ua_reports` (or folder) with the UA Analytics adapter, as R7 issues.
- `finrep.ledger.Ledger` gains `per_row_sources` (default False): when True, `build_fact_actuals` keeps the frames' own
  `src_file` / `src_sheet` / `src_sha256` instead of one value per file.
- `finrep.checks.NON_WAIVABLE_RULES` gains `UA1`.
- `finrep.actuals.canon_control` coerces to money only its known money columns (`CONTROL_MONEY_COLUMNS`) and any other
  column whose every value parses; text columns such as an organization name are left out. `Account Name` is optional.
- `finrep.workbook.NOT_READ` gains `Supervisor Name` (the balances file's column).

### Bug Fixes

- `tools/fill_staff_ids.py` reads payroll listings saved as UTF-16 or tab-separated text, as UA Analytics can
  deliver them; it read only comma-separated UTF-8 before (P74).
- UA Analytics adapter: a transaction that one export lists more than once, because the sheet is several reports
  pasted one below another (as in the data dump), is now counted once. A copy is a row repeated after the fiscal
  periods start again. Rows repeated within one stretch are still kept as separate transactions. The dropped copies
  are reported with their dollars by the new check CHK31. The open-PO list and PO1 now start from each fiscal year's
  balances brought forward (the PO report's rows with no period) and add that year's rows, instead of adding every
  year's rows on top of them. Before this, the dump's totals were several times too high (decision P71).
  A pasted report that starts in the period the one above it ended in is also caught, by the date going back
  within that period (F&A encumbrance lines dated in July were counted twice).

- `finrep build -c` prints a settings error (rule R7) as a message and exits 2 instead of a Python traceback, and
  an R7 missing-columns error names the file it read.
- UA1 named an older month folder as "the newest month" when a newer folder had no balances file and no
  `ME<MM><YY>` code (a folder whose as-of is unknown sorts first). It now says that the older folder supplied the
  detail and which folder needs its Current Account Balances report, and skips the misleading `finrep.toml` comparison.
- `finrep.ua_analytics` stopped reading a sheet at its first blank row, so a second block of data below a blank row
  (as in the data dump) was dropped and only counted in UA0. A repeated header now starts another block, and rows
  with an account number below a table's end are reported with their dollars (warning CHK30).
- `finrep report -c` rendered whatever `out/` held, so after adding `[filter] accounts` without rebuilding the report
  still showed every account. `finrep build -c` now records a fingerprint of the build settings in `out/meta.json`, and
  `finrep report -c` stops with the command to run when `out/` is missing or was built from other settings (an edit to
  `[notebooks]` or `[nav]` needs no rebuild). Warning CHK29 names a top-level table that finrep does not read, such as a
  misspelt `[filters]`, with the table it probably meant (decision P64).

- A project with no pdmbomgen `[budget]`, or with no forecast rows yet, no longer stops the build with a traceback: it
  has no hardware rows and no estimate to complete.

- `finrep.actuals.canon_control` no longer fails on a control sheet with a text column (`could not convert string to
  float`); every all-numeric sheet reads exactly as before (byte-identical `fact_cost.csv` on the workbook pipeline).
- `finrep.checks.check_f20` compared payroll rows against a blank column when an export has no second `Account Number`
  column, and would have warned on every row; it now compares only sheets that have the column and is INFO "not
  applicable" when none does.
- R2 (`finrep.controls.check_r2`) compared a control total for a period in which the account posted nothing with $0.00
  instead of the cumulative detail through that period; it now carries the cumulative total forward.
- The monthly cost report failed at figure F4 when every person is in one team (no `team_map` yet); it now draws
  the single team. With no budget loaded, its "Variance at completion" tile says so instead of printing a
  divide-by-zero warning and "-inf% of budget".

### Other Changes and Additions

- The repository is `uasal-fin-dash` (the package stays `finrep`); install and badge URLs updated.
- The code follows PEP 8 at 99 columns and numpydoc docstrings throughout, checked by `ruff` in CI
  (settings in `pyproject.toml`); every public function has a docstring and the API pages are regenerated.
  Tests cover 95% of `finrep` (every chart builder, the UA workbook build end to end, the command line in
  process), with a 90% floor in CI. The exploration scripts `tools/compact_xlsx.py`, `tools/verify_independent.py`
  and the bootstrap helpers `tools/minigit.py`, `tools/sync_repo.py` are gone.
- The long functions are now short orchestrations over named steps: `finrep.project.build` (one helper per
  stage, from reading the ledger to writing `out/`), `finrep.config.load_project` (one check per helper),
  `finrep.ledger.build_fact_actuals` (the WBS placement rules as functions), `finrep.cli.main` (one handler per
  subcommand) and the notebook generator and staff tools. Outputs are byte-identical.

- The guides for managers say plainly where the budget and the estimate come from: the budget (9b) is the routed,
  approved budget in `baseline.csv` plus authorized changes; the estimate at completion (9a) is spent to date plus the
  current best estimate, with hardware from engineering's `costs.csv`. *Reading the report* gains a section on what a
  change to each does, the questions and answers cover quotes, lowered estimates, rebudgets and the UAccess account
  budget; the design record for building `baseline.csv` from the UA routing workbook is kept with the project's data.
- Documentation and the cost report's header trace each NF 533 column to NASA Form 533M (SEP 11) and its
  instructions; the column-by-column trace is in *Forecast and EAC* and in `finrep.model`; T3 is labelled a 533Q
  analog (decisions P72, P73).
  The UA workbook report (`ua_workbook_report`, from `tools/make_notebook.py`) says the same in its text only:
  it shows 533M columns 7a and 7c, as on the form, and names what it leaves out or adds; no number changes.

- The open purchase orders list (`tables/open_pos.csv`) has one row per order. It replaces the earlier row per order
  and object code, which listed the order's F&A encumbrance on a separate row. New columns: `object_codes`, and
  `fa_available` (the F&A part of `available`). `meta.json` `open_pos.orders` counts these rows and `lines` the
  PO report lines behind them (decision P71).

- `finrep.ua_analytics` streams workbooks (openpyxl read-only, pandas frames built `CHUNK_ROWS` rows at a time, merged
  cells read from the sheet XML) and stores only the columns a reader uses (`READ_COLUMNS`): the data dump's
  200,000 rows read in about 50 s and 350 MB, where loading the whole workbook took an estimated 3 GB.
  `ERE Rate` and `Earning Description` are dropped at read time and listed in PRIV.
- CHK25 is information, not a warning, when an export adds no row of its own (a monthly sheet beside the
  inception-to-date one); it warns only on a partial overlap. Such an export is the one whose rows are dropped,
  whatever the order of the files.

- `pip install -e .` now installs the report packages (`altair`, `vl-convert-python`, `nbformat`, `nbclient`,
  `nbconvert`, `ipykernel`); the `report` extra is kept, empty, so `".[test,report]"` still works. When one is
  missing, `finrep report -c` prints the command that installs it instead of a traceback (decision P59).
- The GitHub Pages workflow deploys the built site through GitHub Actions from the mainline branch; `docs/.nojekyll`
  keeps `_sidebar.md` servable when a folder is served from a branch.
- Documentation review for consistency with the code, style, and redundancy. The inert `adapter` key is gone from the
  example configuration; `agreement` now prints in the report banner; F7 (open commitments) is rendered in section B.
- Repository renamed to `findash`.
- `tests/test_ledger_pipeline.py` and `tests/test_build_site.py` added; the UA suite is unchanged apart from a new seed
  test for the travel mapping.
- `tests/test_ua_io_fixes.py` and `tests/test_ua_analytics.py` added, with a generator of synthetic month-end exports
  (`tests/ua_synth.py`, invented accounts); no report file is committed.
- MIT license added.

## 0.1.0 (2026-12-01)

The University of Arizona monthly-workbook pipeline: ingestion with receipts (M3), actuals-only report (M7), independent
recompute (M8), WBS seed and validation (R10), complementary small-cell suppression (P50); receipts in the project's verification log.
