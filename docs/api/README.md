# API reference

_Generated from the numpydoc docstrings by `tools/build_api_docs.py`; do not edit by hand. One page per module, in the layout of astropy's `automodapi`: module summary, function and class tables, then every public object with its signature and docstring._

| Module | Purpose |
|---|---|
| [`finrep.actuals`](finrep.actuals.md) | Assemble `fact_cost` actuals from monthly-report snapshots (plan §4, §5.2-5.5; P40-P46). |
| [`finrep.build`](finrep.build.md) | `finrep build`: monthly-report workbooks -> fact_cost + receipts (plan M3, §5, §7). |
| [`finrep.checks`](finrep.checks.md) | Validation with receipts (plan §7; GAO-20-283G electronic testing and tracing). |
| [`finrep.cli`](finrep.cli.md) | `finrep` command line. |
| [`finrep.config`](finrep.config.md) | Project configuration (`finrep.toml`) and fiscal-period helpers for the generic pipeline. |
| [`finrep.controls`](finrep.controls.md) | Checks with receipts for the generic (ledger) pipeline. |
| [`finrep.diagnose`](finrep.diagnose.md) | Step-by-step diagnostics for `finrep build -c ... --verbose` (P67). |
| [`finrep.figures`](finrep.figures.md) | Figures F1-F21 as Vega-Altair charts (plan §2.2), following the dataviz method. |
| [`finrep.forecast`](finrep.forecast.md) | Estimate-to-complete and plan rows (plan §6.1, §6.3, §3.11; milestones M5-M6). |
| [`finrep.history`](finrep.history.md) | The report history: what each month's report said, kept so the next one can compare. |
| [`finrep.ingest_ua_raw`](finrep.ingest_ua_raw.md) | Direct UA Analytics export loader: PLACEHOLDER (decision P10). |
| [`finrep.init_inputs`](finrep.init_inputs.md) | `finrep init-inputs`: build the UA workbook pipeline's control workbook from its seed tables. |
| [`finrep.ledger`](finrep.ledger.md) | Generic ledger adapter: long-format CSV extracts -> `fact_cost` actuals and encumbrances. |
| [`finrep.model`](finrep.model.md) | The `fact_cost` model: assembly, WBS roll-up and the NF 533 column arithmetic. |
| [`finrep.pdmbom`](finrep.pdmbom.md) | Bridge to the pdmbomgen budget tables (plan §6.2, milestone M4). |
| [`finrep.periods`](finrep.periods.md) | UA fiscal-period helpers. Plan §5.2 step 6; decision P11 (periods are the time key). |
| [`finrep.privacy`](finrep.privacy.md) | Small-cell suppression for published labor tables (plan §9). |
| [`finrep.project`](finrep.project.md) | Drive the generic pipeline: `finrep build` and `finrep report` with `-c finrep.toml`. |
| [`finrep.report`](finrep.report.md) | `finrep report`: execute the notebook on out/ and export offline HTML (plan M7). |
| [`finrep.reserve`](finrep.reserve.md) | The reserve, and the liens and threats against it (decision P85). |
| [`finrep.risk`](finrep.risk.md) | Monte Carlo cost risk on the estimate at completion (P77). |
| [`finrep.seeds`](finrep.seeds.md) | Seed-table builders for the control workbook (plan §3.3–3.5; decisions P13, P14, P20, P23). |
| [`finrep.snapshots`](finrep.snapshots.md) | Assemble actuals from overlapping monthly snapshots. Plan §5.3, §5.5; decision P12. |
| [`finrep.tables`](finrep.tables.md) | Report tables T1-T8 as pure pandas builders (plan §2.1). |
| [`finrep.ua_analytics`](finrep.ua_analytics.md) | UA Analytics adapter: raw University of Arizona reports -> `finrep.ledger.Ledger`. |
| [`finrep.validate`](finrep.validate.md) | WBS code normalization and R10 (WBS integrity) validation. |
| [`finrep.wbs_workbook`](finrep.wbs_workbook.md) | Control-workbook WBS tabs. |
| [`finrep.workbook`](finrep.workbook.md) | Read UA *Monthly Financial Report* workbooks (one .xlsx per month, many sheets). |
