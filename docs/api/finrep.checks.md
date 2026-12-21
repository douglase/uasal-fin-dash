# `finrep.checks`

Validation with receipts (plan §7; GAO-20-283G electronic testing and tracing).

Every check returns a CheckResult carrying its numbers, so out/checks.md is the receipt.
Status: PASS | INFO | WARN | FAIL (| WAIVED | DRAFT when waivers are enabled).

Two kinds of rule. **Non-waivable** rules (NON_WAIVABLE_RULES: R1, R3, R4, R7, R10, and UA1, the
UA Analytics as-of, because a wrong as-of corrupts every table) prove the
report's own arithmetic and structure; a failure means the numbers are wrong, so it always stops
the build (exit code 2) and no waiver can cover it. Every other rule is **waivable**: it compares
the data with an outside reference (a control sheet, pdmbomgen's total, a replay) and a failure
is a finding for the project to act on. Waivable failures are listed at the top of the report and
of checks.md; by default they do not stop the build.

The waiver mechanism is optional and OFF by default. With it enabled (`[checks] waivers = true`
in finrep.toml, or `finrep build --waivers`), a waivable FAIL must be covered by a matching row
of waivers.csv to let the build finish: an approved waiver -> WAIVED, an unapproved one -> DRAFT
(printed on every report page), none -> the build stops. Waivers never change numbers.

## Functions

| Function | Summary |
|---|---|
| [`apply_waivers`](#apply_waivers) | Mark each result waivable or not and, when waivers are enabled, apply `waivers.csv`. |
| [`blocking_failures`](#blocking_failures) | Return the failures that stop a build. |
| [`check_control_totals_row`](#check_control_totals_row) | R2a: each control sheet's 'Account Totals' row = Σ account rows, per column. |
| [`check_control_vs_detail`](#check_control_vs_detail) | R2b/R8: each snapshot's control 'Total Expense' = ITD detail at its extraction time. |
| [`check_encumbrances`](#check_encumbrances) | Compare control encumbrances with the GL EX+IE detail. |
| [`check_f20`](#check_f20) | CHK20: the payroll sheets' two `Account Number` columns (E and AA) agree (Q8 guard). |
| [`check_fa`](#check_fa) | Check the F&A lines (object 7950): rate, base and the excluded-base warning. |
| [`check_fact`](#check_fact) | Check the finished `fact_cost` table: R1 (views agree), R4 and R10 (WBS placement). |
| [`check_fact_wbs`](#check_fact_wbs) | R10: every fact row lands on a chargeable, active WBS element. |
| [`check_pivots`](#check_pivots) | X1: UA's 'Actuals by Obj Code' pivot grand totals = finrep's read of the same window GL. |
| [`check_r9`](#check_r9) | R9: GL PERS lines = payroll expenditure, per report window and account. |
| [`check_windows`](#check_windows) | Check the monthly windows: disjoint, contiguous, and consistent with the ITD sheets. |
| [`findings_first`](#findings_first) | Order results for a report. |
| [`findings_lines`](#findings_lines) | Markdown lines for the 'findings' block at the top of checks.md. |

## Classes

| Class | Summary |
|---|---|
| [`CheckResult`](#checkresult) | One check's outcome with its numbers (the receipt). |

## Module constants

- `UNRESOLVED` = `'UNRESOLVED'`
- `CENT` = `0.005`
- `USED_CONTROL_COLS` = `('Budget', 'Total Expense and Transfers Out', 'Encumbrances and Pre-Encumbrances')`
- `NON_WAIVABLE_RULES` = `['R1', 'R10', 'R11', 'R3', 'R4', 'R7', 'UA1']`

### apply_waivers

```python
finrep.checks.apply_waivers(results: 'list[CheckResult]', waivers: 'pd.DataFrame | None', enabled: 'bool' = False) -> 'list[CheckResult]'
```

Mark each result waivable or not and, when waivers are enabled, apply `waivers.csv`.

**Parameters**

- **results** (*list of CheckResult*)
- **waivers** (*pandas.DataFrame or None*): The waivers table (`check_id` may hold shell wildcards). Ignored unless `enabled`.
- **enabled** (*bool, optional*): The project's `[checks] waivers` setting (default False: waivers are not applied; a waivable FAIL stays FAIL and is listed, not blocking).

**Returns**

- **list of CheckResult**: The same objects: `waivable` set on every result; a waivable FAIL covered by a waiver becomes `WAIVED` when both `approved_by` and `approved_on` are filled, else `DRAFT`. A waiver row matching a non-waivable rule is recorded in `waiver` with a note and changes nothing.

### blocking_failures

```python
finrep.checks.blocking_failures(results: 'list[CheckResult]', waivers_enabled: 'bool' = False) -> 'list[CheckResult]'
```

Return the failures that stop a build.

Every non-waivable FAIL, plus waivable FAILs when waivers are enabled.

With waivers off (the default) a waivable FAIL is a listed finding, not a blocker; with waivers
on, an uncovered waivable FAIL blocks until a waiver row documents the decision.

### check_control_totals_row

```python
finrep.checks.check_control_totals_row(asm: 'Assembly') -> 'list[CheckResult]'
```

R2a: each control sheet's 'Account Totals' row = Σ account rows, per column.

### check_control_vs_detail

```python
finrep.checks.check_control_vs_detail(asm: 'Assembly') -> 'list[CheckResult]'
```

R2b/R8: each snapshot's control 'Total Expense' = ITD detail at its extraction time.

For a snapshot without its own ITD GL sheet, the detail is the LATER ITD sheet replayed to
this snapshot's extract date (R8: consistency between consecutive snapshots). Accounts
with derived pre-window history (CHK22) are shown separately: they match by construction.

### check_encumbrances

```python
finrep.checks.check_encumbrances(asm: 'Assembly', verified: 'set[str] | None' = None) -> 'list[CheckResult]'
```

Compare control encumbrances with the GL EX+IE detail.

Only snapshots whose control passed R2/R8 are compared (a stale control sheet makes the
comparison meaningless).

### check_f20

```python
finrep.checks.check_f20(asm: 'Assembly') -> 'list[CheckResult]'
```

CHK20: the payroll sheets' two `Account Number` columns (E and AA) agree (Q8 guard).

Only rows from sheets that carry the second column are compared. When no payroll sheet has
it the check is INFO "not applicable": a missing column is not a mismatch.

### check_fa

```python
finrep.checks.check_fa(asm: 'Assembly', object_codes: 'pd.DataFrame', fa_rate: 'float') -> 'list[CheckResult]'
```

Check the F&A lines (object 7950): rate, base and the excluded-base warning.

### check_fact

```python
finrep.checks.check_fact(fc: 'pd.DataFrame', wbs: 'pd.DataFrame') -> 'list[CheckResult]'
```

Check the finished `fact_cost` table: R1 (views agree), R4 and R10 (WBS placement).

### check_fact_wbs

```python
finrep.checks.check_fact_wbs(fact: 'pd.DataFrame', wbs: 'pd.DataFrame') -> 'list[Issue]'
```

R10: every fact row lands on a chargeable, active WBS element.

An unknown code is R4; a known code that is not chargeable or not active is R10.

### check_pivots

```python
finrep.checks.check_pivots(asm: 'Assembly') -> 'list[CheckResult]'
```

X1: UA's 'Actuals by Obj Code' pivot grand totals = finrep's read of the same window GL.

### check_r9

```python
finrep.checks.check_r9(asm: 'Assembly') -> 'list[CheckResult]'
```

R9: GL PERS lines = payroll expenditure, per report window and account.

### check_windows

```python
finrep.checks.check_windows(asm: 'Assembly') -> 'list[CheckResult]'
```

Check the monthly windows: disjoint, contiguous, and consistent with the ITD sheets.

### findings_first

```python
finrep.checks.findings_first(results: 'list[CheckResult]') -> 'list[CheckResult]'
```

Order results for a report.

Non-waivable FAIL, waivable FAIL, DRAFT, WAIVED, WARN, then the rest.

### findings_lines

```python
finrep.checks.findings_lines(results: 'list[CheckResult]', waivers_enabled: 'bool') -> 'list[str]'
```

Markdown lines for the 'findings' block at the top of checks.md.

### CheckResult

```python
class finrep.checks.CheckResult(check_id: 'str', rule: 'str', title: 'str', status: 'str', summary: 'str', table: 'pd.DataFrame | None' = None, evidence: 'str' = '', waiver: 'dict' = <factory>, waivable: 'bool' = True) -> None
```

One check's outcome with its numbers (the receipt).

**Attributes**

- **check_id** (*str*): Unique id, `rule` plus a scope, e.g. `"R2:JO-7120-03:197206"`.
- **rule** (*str*): The rule family (`R2`, `CHK16`, ...).
- **title, summary** (*str*): What the check proves and what it found, in words with numbers.
- **status** (*str*): `PASS`, `INFO`, `WARN`, `FAIL`, or `WAIVED` / `DRAFT` once a waiver applied.
- **table** (*pandas.DataFrame, optional*): The rows behind the finding.
- **waiver** (*dict*): The waivers.csv row that covered a failure, if any.
- **waivable** (*bool*): False for `NON_WAIVABLE_RULES`; set by `apply_waivers`.
