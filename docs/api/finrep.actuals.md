# `finrep.actuals`

Assemble `fact_cost` actuals from monthly-report snapshots (plan §4, §5.2-5.5; P40-P46).

Sources, in order of authority (receipts: the project's verification log, kept with its data):
1. ITD sheets (payroll ITD, GL "No EE") are complete by fiscal period -> partition
   replacement across snapshots (finrep.snapshots; P12) is valid for them.
2. Monthly sheets are POSTING WINDOWS: disjoint between reports, so they are UNIONED, never
   partition-replaced. Window rows for an account already covered by a later-or-same ITD GL
   sheet are superseded (the replay check R8 proves the ITD sheet contains them).
3. Accounts with no ITD GL sheet anywhere (admin-support accounts, SOBO sheets only) have no
   detail before their first window. Their pre-window non-labor history is DERIVED from a
   verified control total only if it matches F&A at `fa_rate` on pre-window payroll (CHK22);
   otherwise it is emitted as UNRESOLVED and R4 fails.
GL rows with Consolidation Code PERS are labor summary lines: labor comes from the payroll
stream (R9 proves GL PERS = payroll per window and account).

## Functions

| Function | Summary |
|---|---|
| [`assemble`](#assemble) | Combine monthly snapshots into one set of rows per kind. |
| [`canon_control`](#canon_control) | Split a control sheet into account rows and its totals row, money as float. |
| [`canon_gl`](#canon_gl) | General-ledger (transactions) sheet -> canonical columns. |
| [`canon_payroll`](#canon_payroll) | Payroll sheet -> canonical columns; the Employee Id becomes `person_key`. |
| [`canon_po`](#canon_po) | Purchase-order ledger sheet -> canonical columns. |
| [`load_snapshot`](#load_snapshot) | Read one workbook into a `Snapshot`. |
| [`map_fact_cost`](#map_fact_cost) | Return `(fact_cost, warnings)` for actuals and encumbrances. |
| [`parse_fa_lines`](#parse_fa_lines) | F&A (IDEX) lines with their stated base: 'CHG 11.110% ON 6240 (02)  213.20'. |
| [`person_key`](#person_key) | Salted, truncated SHA-256 of an Employee Id (`p_…`): the only person key published. |

## Classes

| Class | Summary |
|---|---|
| [`Assembly`](#assembly) | The rows chosen from a series of snapshots, by kind, with the evidence tables (§5.3). |
| [`Snapshot`](#snapshot) | One monthly UA workbook as read: its sheets, canonical frames and as-of (§5.2). |

## Module constants

- `STD_MONTH_HOURS` = `173.33333333333334`
- `UNRESOLVED` = `'UNRESOLVED'`
- `CONTROL_MONEY_COLUMNS` = `('Budget', 'Total Expense and Transfers Out', 'Total Actuals and Transfers', 'Encumbrances and Pre-Encumbrances', 'Balance Available Including Encumbrances',...`
- `CONTROL_TEXT_COLUMNS` = `('Account Number', 'Account Name', 'Expiration Date', '_src_row')`

### assemble

```python
finrep.actuals.assemble(snapshots: 'list[Snapshot]', fa_rate: 'float' = 0.1111) -> 'Assembly'
```

Combine monthly snapshots into one set of rows per kind.

The latest snapshot wins; inception-to-date sheets supersede monthly windows, rows posted
after the as-of are dropped (CHK19) and pre-window history is derived only with evidence
(CHK22).

### canon_control

```python
finrep.actuals.canon_control(df: 'pd.DataFrame') -> 'tuple[pd.DataFrame, pd.Series | None]'
```

Split a control sheet into account rows and its totals row, money as float.

Columns in `CONTROL_MONEY_COLUMNS` are coerced strictly. Any other column (except
`CONTROL_TEXT_COLUMNS`) is coerced only when every value parses as money, so a text
column such as an organization name is left out instead of stopping the read, and every
numeric column still reaches check R2a.

### canon_gl

```python
finrep.actuals.canon_gl(df: 'pd.DataFrame', sheet: 'str') -> 'pd.DataFrame'
```

General-ledger (transactions) sheet -> canonical columns.

### canon_payroll

```python
finrep.actuals.canon_payroll(df: 'pd.DataFrame', sheet: 'str', salt: 'bytes') -> 'pd.DataFrame'
```

Payroll sheet -> canonical columns; the Employee Id becomes `person_key`.

### canon_po

```python
finrep.actuals.canon_po(df: 'pd.DataFrame', sheet: 'str') -> 'pd.DataFrame'
```

Purchase-order ledger sheet -> canonical columns.

### load_snapshot

```python
finrep.actuals.load_snapshot(path: 'str | Path', snapshot_id: 'int', salt: 'bytes', asof: 'tuple[int, int] | None' = None) -> 'Snapshot'
```

Read one workbook into a `Snapshot`.

The as-of period comes from the file name unless `asof` is given; every sheet is classified
by its header row (`finrep.workbook.read_workbook`) and canonicalized.

### map_fact_cost

```python
finrep.actuals.map_fact_cost(asm: 'Assembly', object_codes: 'pd.DataFrame', accounts: 'pd.DataFrame', team_map: 'pd.DataFrame | None' = None, fy_start_month: 'int' = 7) -> 'tuple[pd.DataFrame, dict]'
```

Return `(fact_cost, warnings)` for actuals and encumbrances.

Labor stays person-keyed (local file only); every published view aggregates (§9).

### parse_fa_lines

```python
finrep.actuals.parse_fa_lines(nonlabor: 'pd.DataFrame') -> 'pd.DataFrame'
```

F&A (IDEX) lines with their stated base: 'CHG 11.110% ON 6240 (02)  213.20'.

### person_key

```python
finrep.actuals.person_key(emplid, salt: 'bytes') -> 'str'
```

Salted, truncated SHA-256 of an Employee Id (`p_…`): the only person key published.

Names and Employee Ids never leave the local files (§9).

### Assembly

```python
class finrep.actuals.Assembly(snapshots: 'list[Snapshot]', asof_ord: 'int', labor: 'pd.DataFrame', nonlabor: 'pd.DataFrame', encumbrance: 'pd.DataFrame', dropped_post_asof: 'pd.DataFrame', superseded: 'pd.DataFrame', adjustments: 'pd.DataFrame', derived: 'pd.DataFrame', itd_accounts: 'set[str]', notes: 'list[str]' = <factory>) -> None
```

The rows chosen from a series of snapshots, by kind, with the evidence tables (§5.3).

### Snapshot

```python
class finrep.actuals.Snapshot(path: 'Path', sha256: 'str', snapshot_id: 'int', asof_fy: 'int', asof_fp: 'int', asof_ord: 'int', extract_date: 'pd.Timestamp | None', window_start: 'pd.Timestamp | None', infos: 'list[SheetInfo]', payroll: 'dict[str, pd.DataFrame]' = <factory>, gl: 'dict[str, pd.DataFrame]' = <factory>, control: 'pd.DataFrame | None' = None, control_totals: 'pd.Series | None' = None, po_ledger: 'pd.DataFrame | None' = None, people: 'pd.DataFrame | None' = None) -> None
```

One monthly UA workbook as read: its sheets, canonical frames and as-of (§5.2).

#### Properties of Snapshot

- `label`: Short label: as-of period, file name and digest prefix.
