# `finrep.workbook`

Read UA *Monthly Financial Report* workbooks (one .xlsx per month, many sheets).

Plan refs: §5.1-5.2 (profile first; fail loudly), §5.8 (export quirks), §9 (data handling),
decisions P8 (multi-stream), P11 (time key), P40-P46 (this loader).

What the May/June 2026 workbooks showed (receipts in the project's verification log):
* Stream sheets keep identical headers month to month; only sheet NAMES change
  ("May Transaction Detail" vs "June Transactions Detail"). So sheets are classified by
  HEADER SIGNATURE, and names only decide ITD vs monthly-window scope.
* Monthly transaction/payroll sheets are POSTING WINDOWS (May: posted 2026-05-11..06-08,
  June: 06-08..07-08), not complete fiscal periods. Only "ITD" / "No EE" sheets are
  complete by period.
* SOBO sheets are not decoys: they are the ONLY detail for the project's admin-support
  accounts. Their data block ends at the first blank row; pasted pivots follow.
* Headers carry non-breaking spaces and duplicates (Object Code x3, Document Number x2,
  Account Number x2); duplicates are suffixed "#2", "#3".
* Per-person pay rates, position numbers and names are never read (FORBIDDEN / NOT_READ).

## Functions

| Function | Summary |
|---|---|
| [`asof_from_filename`](#asof_from_filename) | 'May_2026_Monthly_Financial_Report…' -> (2026, 11): UA FY is named by the year it ends. |
| [`code_str`](#code_str) | Codes stay text: 1000001.0 -> '1000001'; '06' stays '06'; width pads with zeros. |
| [`money`](#money) | Parse a money cell: `$`, commas and `(…)` negatives; blank or `-` is 0.0. |
| [`norm_header`](#norm_header) | Normalize a header cell: `'Account\xa0Number' -> 'Account Number'`. |
| [`read_pivot_grand_totals`](#read_pivot_grand_totals) | Read UA's own pivot sheets (cross-checks only, P8). |
| [`read_workbook`](#read_workbook) | Classify every sheet and read each stream sheet's data block (object dtype). |
| [`sha256`](#sha256) | Return the hex SHA-256 digest of a file, read in 1 MiB chunks. |
| [`to_date`](#to_date) | Coerce a cell to `datetime` (`NaT` when it cannot be parsed). |

## Classes

| Class | Summary |
|---|---|
| [`SheetInfo`](#sheetinfo) | What a sheet of a UA Analytics export holds, from its name and header row. |

## Module constants

- `FORBIDDEN_HEADERS` = `['Annual Rate (Primary Job)', 'Position Number', 'Rate']`
- `NOT_READ` = `['Account Supervisor', 'Annual Rate (Primary Job)', 'Employee Name', 'Position Number', 'Rate', 'Supervisor Name']`
- `ROLE_SIGNATURES` = `{'control': ['Account Number', 'Budget', 'Encumbrances and Pre-Encumbrances', 'Total Expense and Transfers Out'], 'payroll': ['Employee Id', 'Expenditure Amo...`
- `MONTHS` = `{'january': 1, 'february': 2, 'march': 3, 'april': 4, 'may': 5, 'june': 6, 'july': 7, 'august': 8, 'september': 9, 'october': 10, 'november': 11, 'december':...`
- `HEADER_SEARCH_ROWS` = `10`

### asof_from_filename

```python
finrep.workbook.asof_from_filename(name: 'str', fy_start_month: 'int' = 7) -> 'tuple[int, int]'
```

'May_2026_Monthly_Financial_Report…' -> (2026, 11): UA FY is named by the year it ends.

### code_str

```python
finrep.workbook.code_str(v, width: 'int' = 0) -> 'str'
```

Codes stay text: 1000001.0 -> '1000001'; '06' stays '06'; width pads with zeros.

### money

```python
finrep.workbook.money(v) -> 'float'
```

Parse a money cell: `$`, commas and `(…)` negatives; blank or `-` is 0.0.

### norm_header

```python
finrep.workbook.norm_header(h) -> 'str'
```

Normalize a header cell: `'Account\xa0Number' -> 'Account Number'`.

Non-breaking spaces become spaces; newlines and runs of spaces collapse to one.

### read_pivot_grand_totals

```python
finrep.workbook.read_pivot_grand_totals(path: 'str | Path', name_regex: 'str' = 'Actuals by Obj Code') -> 'dict[str, dict[str, float]]'
```

Read UA's own pivot sheets (cross-checks only, P8).

Returns `{sheet: {row label: Grand Total}}` for pivots laid out as `Row Labels` x
columns with a `Grand Total` column.

### read_workbook

```python
finrep.workbook.read_workbook(path: 'str | Path') -> 'tuple[list[SheetInfo], dict[str, pd.DataFrame]]'
```

Classify every sheet and read each stream sheet's data block (object dtype).

Returns (sheet infos, {sheet name: DataFrame}). DataFrames carry `_src_row` (Excel row).
NOT_READ columns are dropped before any value is stored.

### sha256

```python
finrep.workbook.sha256(path: 'str | Path') -> 'str'
```

Return the hex SHA-256 digest of a file, read in 1 MiB chunks.

### to_date

```python
finrep.workbook.to_date(v)
```

Coerce a cell to `datetime` (`NaT` when it cannot be parsed).

### SheetInfo

```python
class finrep.workbook.SheetInfo(name: 'str', role: 'str', scope: 'str', header_row: 'int', headers: 'list[str]', n_rows: 'int' = 0, end_row: 'int' = 0, n_below: 'int' = 0, skipped_cols: 'list[str]' = <factory>) -> None
```

What a sheet of a UA Analytics export holds, from its name and header row.
