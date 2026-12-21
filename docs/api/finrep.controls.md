# `finrep.controls`

Checks with receipts for the generic (ledger) pipeline.

R1, R2, R3, R4, R6, R10, CHK16 and warnings.

The UA workbook pipeline has its own checks in `finrep.checks` (R2 control sheets, R8
replay, R9, W1-W3, X1). This module reuses its `finrep.checks.CheckResult` and
`finrep.checks.apply_waivers` so both pipelines write the same `out/checks.md`.

## Functions

| Function | Summary |
|---|---|
| [`check_f16`](#check_f16) | CHK16: EAC by fiscal year vs funding available (cumulative); WARN on any shortfall. |
| [`check_f28`](#check_f28) | CHK28: accounts in the accounting data but not in `[filter] accounts`. |
| [`check_f29`](#check_f29) | CHK29: top-level keys of `finrep.toml` that finrep does not read. |
| [`check_f32`](#check_f32) | CHK32: the labor forecast is the run rate of the last closed months. |
| [`check_f33`](#check_f33) | CHK33: WBS elements with cost (actuals, open orders or forecast) but no budget (9b = 0). |
| [`check_r1`](#check_r1) | R1: Σ by WBS = Σ by element of cost = grand total, per period and cumulative (actuals). |
| [`check_r10`](#check_r10) | R10: WBS integrity (codes, parents, levels, chargeable leaves, enumerations). |
| [`check_r11`](#check_r11) | R11: every account in `[filter] accounts` has rows in the accounting data (non-waivable). |
| [`check_r2`](#check_r2) | R2: cumulative ledger expense per account and period equals the control total, to the cent. |
| [`check_r3`](#check_r3) | R3: `9a == 7c + 8a + 8b + 8c` on every row of a 533 table. |
| [`check_r4`](#check_r4) | R4: every in-scope row has an element of cost and sits on a chargeable, active WBS leaf. |
| [`check_r6`](#check_r6) | R6: finrep's Σ Best over BOM specs equals bomgen's build-log total. |
| [`md_table`](#md_table) | Render a DataFrame as a GitHub-flavoured Markdown table (no extra dependency). |
| [`warnings_to_results`](#warnings_to_results) | Turn the adapter/forecast warning frames into `WARN`/`PASS` results for T8. |
| [`write_checks`](#write_checks) | Write `checks.md` (receipts) and `checks.json` (machine-readable) to `out_dir`. |

## Module constants

- `CENT` = `0.005`
- `NON_WAIVABLE_RULES` = `['R1', 'R10', 'R11', 'R3', 'R4', 'R7', 'UA1']`

### check_f16

```python
finrep.controls.check_f16(eac_by_fy: 'pd.Series', funding: 'pd.DataFrame') -> 'CheckResult'
```

CHK16: EAC by fiscal year vs funding available (cumulative); WARN on any shortfall.

### check_f28

```python
finrep.controls.check_f28(left_out: 'pd.DataFrame') -> 'CheckResult'
```

CHK28: accounts in the accounting data but not in `[filter] accounts`.

They are left out of the build with their dollars.

`left_out` comes from `finrep.ledger.filter_accounts`.

### check_f29

```python
finrep.controls.check_f29(project) -> 'CheckResult'
```

CHK29: top-level keys of `finrep.toml` that finrep does not read.

Their settings have no effect.

A misspelt table (`[filters]`) or a key above the first table header would otherwise be
ignored without a word; the summary suggests the closest known table.

### check_f32

```python
finrep.controls.check_f32(project, rows: 'pd.DataFrame', receipt: 'pd.DataFrame', detailed: 'float | None') -> 'CheckResult'
```

CHK32: the labor forecast is the run rate of the last closed months.

Applies when `[forecast] labor = "run_rate"`.

Information, so the report says plainly that `labor_forecast.csv` was not used. The summary
gives the months averaged, the monthly labor and fringe, the FTE, the months to the end and
the total; the table has one row per averaged month.

**Parameters**

- **project** (*Project*)
- **rows** (*pandas.DataFrame*): The run-rate forecast rows (`finrep.forecast.labor_run_rate`).
- **receipt** (*pandas.DataFrame*): The averaged months (`month`, `labor`, `fringe`, `fte`).
- **detailed** (*float or None*): Total of the detailed forecast (`labor_forecast.csv`) for comparison; `None` when there is none.

### check_f33

```python
finrep.controls.check_f33(fact: 'pd.DataFrame', rule: 'pd.Series', as_of_ord: 'int') -> 'CheckResult'
```

CHK33: WBS elements with cost (actuals, open orders or forecast) but no budget (9b = 0).

Money on an element that `baseline.csv` and `changes.csv` never budgeted is usually a row
placed by a fallback: an account's `default_wbs`, a purchase order's `po_map` spec, a
`costs.csv` WBS or a forecast row. The table gives each element's dollars and how its rows
were placed, with the accounts; `finrep build -c ... --explain-wbs CODE` lists them in
detail.

**Parameters**

- **fact** (*pandas.DataFrame*): The assembled `fact_cost`.
- **rule** (*pandas.Series*): `finrep.diagnose.wbs_placement` of `fact`.
- **as_of_ord** (*int*): Actuals and encumbrances count through this period, forecasts after it (as in T1/T2).

### check_r1

```python
finrep.controls.check_r1(fact: 'pd.DataFrame') -> 'CheckResult'
```

R1: Σ by WBS = Σ by element of cost = grand total, per period and cumulative (actuals).

### check_r10

```python
finrep.controls.check_r10(wbs: 'pd.DataFrame') -> 'CheckResult'
```

R10: WBS integrity (codes, parents, levels, chargeable leaves, enumerations).

### check_r11

```python
finrep.controls.check_r11(ledger, accounts: 'list[str]') -> 'CheckResult'
```

R11: every account in `[filter] accounts` has rows in the accounting data (non-waivable).

An account listed but absent is a typing error or a missing download; the build stops.

### check_r2

```python
finrep.controls.check_r2(fact: 'pd.DataFrame', control: 'pd.DataFrame', project: 'Project') -> 'list[CheckResult]'
```

R2: cumulative ledger expense per account and period equals the control total, to the cent.

One result per (account, period) that differs; one PASS summary when none do.

### check_r3

```python
finrep.controls.check_r3(t1: 'pd.DataFrame') -> 'CheckResult'
```

R3: `9a == 7c + 8a + 8b + 8c` on every row of a 533 table.

### check_r4

```python
finrep.controls.check_r4(fact: 'pd.DataFrame', wbs: 'pd.DataFrame') -> 'CheckResult'
```

R4: every in-scope row has an element of cost and sits on a chargeable, active WBS leaf.

### check_r6

```python
finrep.controls.check_r6(r6: 'dict') -> 'CheckResult'
```

R6: finrep's Σ Best over BOM specs equals bomgen's build-log total.

Cost-only specs are excluded.

### md_table

```python
finrep.controls.md_table(df: 'pd.DataFrame') -> 'str'
```

Render a DataFrame as a GitHub-flavoured Markdown table (no extra dependency).

### warnings_to_results

```python
finrep.controls.warnings_to_results(warn: 'dict[str, pd.DataFrame]') -> 'list[CheckResult]'
```

Turn the adapter/forecast warning frames into `WARN`/`PASS` results for T8.

### write_checks

```python
finrep.controls.write_checks(results: 'list[CheckResult]', meta: 'dict', out_dir, name: 'str' = 'checks') -> 'tuple'
```

Write `checks.md` (receipts) and `checks.json` (machine-readable) to `out_dir`.
