# `finrep.ua_analytics`

UA Analytics adapter: raw University of Arizona reports -> `finrep.ledger.Ledger`.

The monthly workbooks (`finrep.workbook`) were assembled by hand from UA Analytics; this
adapter reads the reports themselves, as downloaded, and fills the four frames of the generic
ledger (`actuals`, `payroll`, `encumbrances`, `control_totals`). Everything downstream
(forecast, NF 533 tables, budget report, pdmbomgen bridge, checks R1-R4, R6, R10) is unchanged.
Select it in `finrep.toml`::

    [project]
    adapter = "ua_analytics"

    [paths]
    ua_reports = "data/ua"      # one sub-folder per month-end, any name; no sub-folders = one
    month

The rules:

* **Every report is inception-to-date (ITD)** (decision D1). The newest month alone supplies all
  detail; earlier months supply control totals (R2 for each month) and prior-period changes
  (UA2). There is no posting-window logic, no derived history and no replay.
* **Files are classified by header signature** (`SIGNATURES`), never by name (D3). The header
  is the first of the top 10 rows that matches a signature; data runs to the first blank row;
  rows whose `Account Number` is not all digits (totals, filter footers) are dropped and
  counted. CSV may be UTF-8 (with or without BOM), UTF-16 or cp1252, comma or tab delimited;
  every sheet of an `.xlsx` is tried and a sheet that is not a table is skipped. A value UA
  writes
  once as a cell merged down a column (the balances file's fiscal year and period) is read on every
  row it covers, as Excel shows it.
* **Columns in** `finrep.workbook.NOT_READ` (names, supervisors, pay rates, position
  numbers) are dropped at read time, before any value is stored (plan §9).
* **Cross-file duplicates** (D4): within a month, a row of one stream that also appears in another
  export is kept once and reported (CHK25).
* **Copies inside one export** (P71): a sheet made by pasting reports one after another (the data
  dump) starts its order again at each report: the fiscal period, or the date within one period,
  goes
  back. A row repeated after such a restart is a copy and is dropped (CHK31); a row repeated inside
  one stretch is kept, as separate transactions.
* **As-of** (D5) comes from the balances file's `Fiscal Year` / `Period Number`; it must agree
  with every `ME<MM><YY>` code in the file names and with `finrep.toml` `as_of` (UA1).
* **Labor** (D6): general-ledger lines whose consolidation is in `LABOR_CONSOLIDATIONS` are
  left out of `actuals`; labor comes from the payroll reports, and R9 checks the two agree.
* **Crosswalks** (`BALANCE_TYPES`): a label outside them, or a fiscal period that is not
  1-13, keeps the row out of the ledger and is reported with its dollars (CHK26).

**Notes**

The ledger frames carry their own `src_file` / `src_sheet` / `src_row` / `src_sha256` per
row (`Ledger.per_row_sources`), so every `fact_cost` row traces to one row of one export.
`Ledger.files` holds one combined entry per frame plus one `ua:<month>/<file>[:<sheet>]` entry
per export.

## Functions

| Function | Summary |
|---|---|
| [`canon_balances`](#canon_balances) | Convert the current account balances to canonical columns. |
| [`canon_gl`](#canon_gl) | General-ledger detail -> canonical columns (`balance_type` crosswalked, else `""`). |
| [`canon_payroll`](#canon_payroll) | Payroll report -> canonical columns. |
| [`canon_po`](#canon_po) | PO report -> canonical columns; `status` is `open`/`closed` from `Encumbrance Flag`. |
| [`check_bal1`](#check_bal1) | BAL1, per month: Budget − Expense − Encumbrances = Balance Available; Percent Used ties. |
| [`check_enc1`](#check_enc1) | ENC1: open encumbrances = the balances file's encumbrances, per account. |
| [`check_f25`](#check_f25) | CHK25: rows dropped because another export of the same stream already holds them (D4). |
| [`check_f26`](#check_f26) | CHK26: rows outside the crosswalks (balance type, fiscal period), kept out of the ledger. |
| [`check_f27`](#check_f27) | CHK27: `Category Description` other than EXPENSES (kept in the ledger). |
| [`check_f30`](#check_f30) | CHK30: rows that look like data (an all-digit `Account Number`) below a table, not read. |
| [`check_f31`](#check_f31) | CHK31: rows dropped as copies inside one export (P71), with dollars, per stream and export. |
| [`check_fa`](#check_fa) | FA1 and CHK24 on the F&A lines (object 7950), when the GL has a line description (Q2). |
| [`check_po1`](#check_po1) | PO1: open purchase orders (`Encumbrance Flag`) = GL external encumbrances, per account. |
| [`check_priv`](#check_priv) | PRIV: names, supervisors, pay rates and position numbers dropped at read time (plan §9). |
| [`check_r9`](#check_r9) | R9: payroll reports = GL labor lines (`AC`, labor consolidation), per account-period. |
| [`check_ua0`](#check_ua0) | UA0: inventory of every export, and each month's latest post date. |
| [`check_ua1`](#check_ua1) | UA1: the as-of agrees across the balances file, `ME<MM><YY>` names and `finrep.toml`. |
| [`check_ua2`](#check_ua2) | UA2: prior-period changes between consecutive months. |
| [`checks`](#checks) | Every UA-specific check on the raw reports. |
| [`encumbrance_lines`](#encumbrance_lines) | Return the general-ledger lines that make up the open encumbrances (P88). |
| [`loose_files`](#loose_files) | List files directly in `ua_reports` when it has month sub-folders (UA0; never read). |
| [`me_code`](#me_code) | Return the fiscal period of an `ME<MM><YY>` (month-end) code in a file name. |
| [`only_accounts`](#only_accounts) | Copy `month` keeping only the listed accounts' rows. |
| [`read_month`](#read_month) | Read every export in one month-end folder. |
| [`read_months`](#read_months) | Read `[paths] ua_reports`: one `Month` per sub-folder, or the folder itself. |
| [`read_report`](#read_report) | Read one downloaded report and classify it by its headers. |
| [`read_ua_analytics`](#read_ua_analytics) | Read `[paths] ua_reports` for a project: the ledger and the UA-specific checks. |
| [`to_ledger`](#to_ledger) | Fill the generic ledger: detail from the newest month, control totals from every month. |

## Classes

| Class | Summary |
|---|---|
| [`Export`](#export) | One table read from one report: a CSV file, or one sheet of a workbook. |
| [`Month`](#month) | Every export of one month-end folder, canonical and de-duplicated. |

## Module constants

- `CENT` = `0.005`
- `NOT_READ` = `['Account Supervisor', 'Annual Rate (Primary Job)', 'Employee Name', 'Position Number', 'Rate', 'Supervisor Name']`
- `HEADER_SEARCH_ROWS` = `10`
- `CHUNK_ROWS` = `50000`
- `TEXT_SUFFIXES` = `('.csv', '.tsv', '.txt')`
- `EXCEL_SUFFIXES` = `('.xlsx', '.xlsm')`
- `BALANCE_TYPE_COLUMNS` = `('Balance Type Description', 'Balance Type Code')`
- `CONSOLIDATION_COLUMNS` = `('Consolidation Object Name', 'Consolidation Code', 'Consolidation Object Code')`
- `DESCRIPTION_COLUMNS` = `('Description', 'Line Description', 'Transaction Line Description', 'Transaction Description', 'Ledger Entry Description', 'Transaction Ledger Entry Descript...`
- `SIGNATURES` = `{'control': ('Fiscal Year', 'Period Number', 'Account Number', 'Budget', 'Total Expense and Transfers Out', 'Encumbrances and Pre-Encumbrances'), 'gl': ('Acc...`
- `NOT_READ_HERE` = `['Account Supervisor', 'Annual Rate (Primary Job)', 'ERE Rate', 'Earning Description', 'Employee Name', 'Position Number', 'Rate', 'Supervisor Name']`
- `READ_COLUMNS` = `{'control': ['Account Number', 'Budget', 'Budget Balance Available', 'Encumbrances and Pre-Encumbrances', 'Fiscal Year', 'Percent Used', 'Period Number', 'To...`
- `RAW_DOLLARS` = `{'control': 'Total Expense and Transfers Out', 'gl': 'Current Month Actuals', 'payroll': 'Expenditure Amount', 'po_ledger': 'Available Balance of Encumbrance'}`
- `STREAMS` = `('control', 'gl', 'payroll', 'po_ledger')`
- `ENCUMBRANCE_FLAGS` = `{'Y': 'open', 'YES': 'open', 'O': 'open', 'OPEN': 'open', 'N': 'closed', 'NO': 'closed', 'C': 'closed', 'CLOSED': 'closed'}`
- `BALANCE_TYPES` = `{'ACTUALS (BALANCE SHEET)': 'AC', 'ACTUALS': 'AC', 'INTERNAL ENCUMBRANCE': 'IE', 'EXTERNAL ENCUMBRANCE': 'EX', 'AC': 'AC', 'IE': 'IE', 'EX': 'EX'}`
- `LABOR_CONSOLIDATIONS` = `['PERS', 'PERSONAL SERVICES']`
- `EXPENSE_CATEGORY` = `'EXPENSES'`
- `FA_OBJECT` = `'7950'`
- `INTERNAL_PO_VENDOR` = `'(?i)ICR Encumbrance LLP[A-Z]\\b'`
- `YEARLY_ENCUMBRANCES` = `['IE']`
- `DOLLARS` = `{'control': 'cum_expense', 'gl': 'amount', 'payroll': 'amount', 'po_ledger': 'available'}`
- `KEY_ONLY` = `('earn_date', 'pay_document', 'pay_document_type')`
- `COPY_RULES` = `{'po_ledger': (1, True), 'gl': (2, False), 'payroll': (2, False)}`
- `SRC` = `['src_file', 'src_sheet', 'src_row', 'src_sha256']`

### canon_balances

```python
finrep.ua_analytics.canon_balances(e: 'Export') -> 'pd.DataFrame'
```

Convert the current account balances to canonical columns.

`percent_used` stays text so check BAL1 can tell how many decimals UA printed. A money column
the file lacks is NaN (BAL1 then reports it as not run).

### canon_gl

```python
finrep.ua_analytics.canon_gl(e: 'Export') -> 'pd.DataFrame'
```

General-ledger detail -> canonical columns (`balance_type` crosswalked, else `""`).

### canon_payroll

```python
finrep.ua_analytics.canon_payroll(e: 'Export') -> 'pd.DataFrame'
```

Payroll report -> canonical columns.

`person_id` is the raw Employee Id: it is hashed with the project salt when `fact_cost`
is built and never written out. `earn_date`, `pay_document` and `pay_document_type`
only tell apart two lines that agree on everything else (a correction posted with the
original, two pay periods paid on one day): they are part of the row key (D4, P71) and never
reach the ledger (P88). A report without those columns gives `""`.

### canon_po

```python
finrep.ua_analytics.canon_po(e: 'Export') -> 'pd.DataFrame'
```

PO report -> canonical columns; `status` is `open`/`closed` from `Encumbrance Flag`.

`status` is `""` for a flag outside `ENCUMBRANCE_FLAGS` (CHK26) and `"n/a"` when
the report has no flag column (the older PO History), whose rows are listed but never used.
It is `"internal"` for F&A on labor pre-encumbrances (`INTERNAL_PO_VENDOR`): the
general ledger carries them as internal encumbrances, so they are not purchase orders (P88).

### check_bal1

```python
finrep.ua_analytics.check_bal1(months: 'list[Month]') -> 'list[CheckResult]'
```

BAL1, per month: Budget − Expense − Encumbrances = Balance Available; Percent Used ties.

Percent Used must equal used ÷ Budget to its printed decimals.

### check_enc1

```python
finrep.ua_analytics.check_enc1(month: 'Month') -> 'CheckResult'
```

ENC1: open encumbrances = the balances file's encumbrances, per account.

The balances file's column is `Encumbrances and Pre-Encumbrances`.

Ours are `encumbrance_lines` through the as-of: external (`EX`) from inception plus
internal (`IE`) of the as-of year. WARN on any difference, split into the two kinds so the
side that differs shows (the internal side is re-set by UA each July, P88).

### check_f25

```python
finrep.ua_analytics.check_f25(months: 'list[Month]') -> 'CheckResult'
```

CHK25: rows dropped because another export of the same stream already holds them (D4).

WARN when some export overlaps another in part. An export none of whose rows is new (wholly
contained in the others, such as a monthly sheet beside an inception-to-date one) is only
information: it is listed, with its rows and dollars, and read once.

### check_f26

```python
finrep.ua_analytics.check_f26(months: 'list[Month]') -> 'CheckResult'
```

CHK26: rows outside the crosswalks (balance type, fiscal period), kept out of the ledger.

### check_f27

```python
finrep.ua_analytics.check_f27(months: 'list[Month]') -> 'CheckResult'
```

CHK27: `Category Description` other than EXPENSES (kept in the ledger).

Reported so transfers or revenue show.

### check_f30

```python
finrep.ua_analytics.check_f30(months: 'list[Month]') -> 'CheckResult'
```

CHK30: rows that look like data (an all-digit `Account Number`) below a table, not read.

A table ends at a blank row unless the header appears again below it. Rows after the end are
usually pasted pivots or notes; ones with an account number may be data cut off by a stray
blank row, so they are listed with their dollars (`RAW_DOLLARS`).

### check_f31

```python
finrep.ua_analytics.check_f31(months: 'list[Month]') -> 'CheckResult'
```

CHK31: rows dropped as copies inside one export (P71), with dollars, per stream and export.

WARN when any row is dropped: the export repeats transactions (reports pasted one after
another),
and the totals rest on the copies being copies. A row repeated inside one stretch is kept and
not
counted here.

### check_fa

```python
finrep.ua_analytics.check_fa(month: 'Month', project: 'Project | None' = None) -> 'list[CheckResult]'
```

FA1 and CHK24 on the F&A lines (object 7950), when the GL has a line description (Q2).

### check_po1

```python
finrep.ua_analytics.check_po1(month: 'Month') -> 'CheckResult'
```

PO1: open purchase orders (`Encumbrance Flag`) = GL external encumbrances, per account.

Both sides are taken at the as-of.

The open orders' `Available Balance of Encumbrance` (`finrep.ledger.open_po_lines`:
from the
latest balances brought forward on) should equal the general ledger's `EX` lines (issues less
reliefs) through the as-of. A closed order line with money still available
is reported too. WARN on any difference: the open-PO list is then not the GL's commitments.

### check_priv

```python
finrep.ua_analytics.check_priv(months: 'list[Month]') -> 'CheckResult'
```

PRIV: names, supervisors, pay rates and position numbers dropped at read time (plan §9).

The columns listed are those in `NOT_READ_HERE`; any other column outside the role's
`READ_COLUMNS` is not stored either.

### check_r9

```python
finrep.ua_analytics.check_r9(month: 'Month') -> 'CheckResult'
```

R9: payroll reports = GL labor lines (`AC`, labor consolidation), per account-period.

Only periods up to the as-of are compared.

Periods after the as-of are left out, as they are from the ledger (CHK19). When the
general-ledger
detail starts after the payroll, the summary says so: the GL export is then not
inception-to-date
(D1), and the non-labor charges before it are missing from the ledger as well (R2).

### check_ua0

```python
finrep.ua_analytics.check_ua0(months: 'list[Month]', loose: 'list[Export]' = ()) -> 'CheckResult'
```

UA0: inventory of every export, and each month's latest post date.

Each export is listed with its month, file, sheet, role, periods covered, rows, ignored rows
and short hash.

### check_ua1

```python
finrep.ua_analytics.check_ua1(months: 'list[Month]', project: 'Project | None' = None) -> 'CheckResult'
```

UA1: the as-of agrees across the balances file, `ME<MM><YY>` names and `finrep.toml`.

FAIL (non-waivable) on any disagreement, a balances file covering several periods, or a month
whose
as-of is unknown. WARN when a month has no balances file but its file names agree: its as-of is
then only as good as the names, and R2 has no control total for that month.

### check_ua2

```python
finrep.ua_analytics.check_ua2(months: 'list[Month]') -> 'list[CheckResult]'
```

UA2: prior-period changes between consecutive months.

Actuals per account-period through the earlier month's as-of are compared.

### checks

```python
finrep.ua_analytics.checks(months: 'list[Month]', project: 'Project | None' = None, loose: 'list[Export]' = ()) -> 'list[CheckResult]'
```

Every UA-specific check on the raw reports.

**Parameters**

- **months** (*list of Month*): From `read_months`.
- **project** (*Project, optional*): Supplies `as_of` (UA1), the F&A rate (`[[indirect]]` entry for object 7950; FA1) and `object_codes.fa_base` (CHK24). Without it those comparisons are skipped.
- **loose** (*list of Export, optional*): From `loose_files`, listed in UA0.

**Returns**

- **list of CheckResult**: UA0, UA1, BAL1 (per month), R9, PO1 and ENC1 (newest month), UA2 (per pair of consecutive months), CHK25, CHK31, CHK26, CHK27, CHK30, FA1 (+ CHK24), PRIV. The generic R2 then reconciles detail to every balances file.

### encumbrance_lines

```python
finrep.ua_analytics.encumbrance_lines(month: 'Month') -> 'pd.DataFrame'
```

Return the general-ledger lines that make up the open encumbrances (P88).

Every `EX` line (purchase orders: issues less reliefs, from inception), and the `IE` lines
(payroll and F&A, `YEARLY_ENCUMBRANCES`) of the as-of fiscal year only: UA closes those
at each year end and sets them up again, so an earlier year's lines are no longer open. With no
as-of (no balances file and no `ME` code), every line is kept.

### loose_files

```python
finrep.ua_analytics.loose_files(root: 'str | Path') -> 'list[Export]'
```

List files directly in `ua_reports` when it has month sub-folders (UA0; never read).

### me_code

```python
finrep.ua_analytics.me_code(name: 'str', fy_start_month: 'int' = 7) -> 'tuple[int, int] | None'
```

Return the fiscal period of an `ME<MM><YY>` (month-end) code in a file name.

**Examples**

```python
>>> me_code("ME1026_TO2-TO4_Payroll.csv")
(2027, 4)
>>> me_code("SOBO_Payroll_with_SET.csv") is None
True
```

### only_accounts

```python
finrep.ua_analytics.only_accounts(month: 'Month', accounts: 'list[str]') -> 'Month'
```

Copy `month` keeping only the listed accounts' rows.

The rows of `gl`, `payroll`, `control`, `po`, `duplicates`, `unknown` and
`copies` are filtered.

### read_month

```python
finrep.ua_analytics.read_month(folder: 'str | Path', name: 'str | None' = None, fy_start_month: 'int' = 7, period_13: 'str' = 'merge') -> 'Month'
```

Read every export in one month-end folder.

**Parameters**

- **folder** (*str or pathlib.Path*)
- **name** (*str, optional*): Month label (default: the folder's name).
- **fy_start_month** (*int, optional*): First month of the fiscal year, to read `ME<MM><YY>` codes (7 for UA).
- **period_13** (*str, optional*): `"merge"` (default) or `"split"`: how period 13 is counted when looking for a report pasted again inside one export (`_stretches`; `[project] period_13`).

**Returns**

- **Month**

### read_months

```python
finrep.ua_analytics.read_months(root: 'str | Path', fy_start_month: 'int' = 7, period_13: 'str' = 'merge') -> 'list[Month]'
```

Read `[paths] ua_reports`: one `Month` per sub-folder, or the folder itself.

**Returns**

- **list of Month**: Ordered by as-of, then folder name; the last is the newest pull. Each gets a unique `key` (its as-of as `YYYYPP`, or its folder name) used in check ids.

### read_report

```python
finrep.ua_analytics.read_report(path: 'str | Path', month: 'str' = '') -> 'list[Export]'
```

Read one downloaded report and classify it by its headers.

**Parameters**

- **path** (*str or pathlib.Path*): A `.csv` / `.tsv` / `.txt` or `.xlsx` / `.xlsm` export.
- **month** (*str, optional*): The month folder's name, recorded on every `Export`.

**Returns**

- **list of Export**: One per table found (a CSV file has at most one; a workbook one per sheet whose headers match a signature). A file in which nothing matches gives a single `other` export, so it is listed in the inventory (UA0) instead of vanishing.

### read_ua_analytics

```python
finrep.ua_analytics.read_ua_analytics(project: 'Project') -> 'tuple[Ledger, list[CheckResult]]'
```

Read `[paths] ua_reports` for a project: the ledger and the UA-specific checks.

**Returns**

- **ledger** (*Ledger*): See `to_ledger`: every account. `finrep.project.build` applies `[filter] accounts`.
- **results** (*list of CheckResult*): See `checks`. With `[filter] accounts` they see only those accounts' rows, except UA0, UA1 and PRIV, which are about the files.

### to_ledger

```python
finrep.ua_analytics.to_ledger(months: 'list[Month]') -> 'Ledger'
```

Fill the generic ledger: detail from the newest month, control totals from every month.

**Parameters**

- **months** (*list of Month*): From `read_months` (oldest first).

**Returns**

- **Ledger**: `actuals`: GL `AC` lines that are not labor (every `Category Description` kept). `encumbrances`: GL `EX` and `IE` lines (`encumbrance_lines`: `IE` of the as-of fiscal year only), `amount` = Encumbrance Amount (issue +, relief -). `payroll`: the payroll reports after D4. `control_totals`: the balances file of every month; an account-period pulled twice takes the newer pull. Fiscal year and period are text, as `finrep.ledger.read_ledger` gives them. `purchase_orders`: the newest month's PO report rows when it has an `Encumbrance Flag` (else None).

### Export

```python
class finrep.ua_analytics.Export(month: 'str', path: 'Path', sheet: 'str', role: 'str', sha256: 'str', header_row: 'int' = 0, headers: 'list[str]' = <factory>, dropped_cols: 'list[str]' = <factory>, frame: 'pd.DataFrame | None' = None, ignored: 'int' = 0, periods: 'str' = '', note: 'str' = '', after_end: 'pd.DataFrame | None' = None, header_repeats: 'list[int]' = <factory>) -> None
```

One table read from one report: a CSV file, or one sheet of a workbook.

**Attributes**

- **month** (*str*): The month folder's name.
- **path** (*pathlib.Path*)
- **sheet** (*str*): Worksheet name; `""` for CSV.
- **role** (*str*): `control`, `gl`, `payroll`, `po_ledger`, or `other` (no signature matched).
- **sha256** (*str*): Hash of the whole file.
- **header_row** (*int*): 1-based row of the header (0 when no header was found).
- **headers** (*list of str*): The file's columns, less `NOT_READ_HERE` (duplicates suffixed `#2`, `#3`).
- **dropped_cols** (*list of str*): `NOT_READ_HERE` columns present in the file and never read.
- **frame** (*pandas.DataFrame or None*): The data rows with `_src_row`, the row number in the file: raw values of the role's `READ_COLUMNS` only.
- **ignored** (*int*): Rows that are neither data nor a header: totals, filter footers, titles, pasted pivots.
- **after_end** (*pandas.DataFrame or None*): Rows after the table's end (a blank row not followed by the header again) whose `Account Number` looks like data: not read, reported with their dollars (CHK30).
- **header_repeats** (*list of int*): Rows where the header appears again; reading goes on below each (a second block).
- **periods** (*str*): First and last fiscal period of the rows (`FY2026 P07 – FY2027 P05`); blank for `other`.
- **note** (*str*): Why an `other` export is not used, or how many merged cells were filled.

#### Properties of Export

- `key`: The export's entry in `finrep.ledger.Ledger.files`.
- `name`: `<month>/<file>` plus `:<sheet>` for a worksheet.
- `rows`: Number of data rows read (0 when the stream has no frame).

### Month

```python
class finrep.ua_analytics.Month(name: 'str', exports: 'list[Export]', gl: 'pd.DataFrame', payroll: 'pd.DataFrame', control: 'pd.DataFrame', duplicates: 'pd.DataFrame', unknown: 'pd.DataFrame', as_of: 'tuple[int, int] | None', as_of_source: 'str', control_periods: 'list[tuple[int, int]]', me_codes: 'list[tuple[str, tuple[int, int]]]', has_description: 'bool', last_post_date: 'str' = '', key: 'str' = '', po: 'pd.DataFrame' = <factory>, copies: 'pd.DataFrame' = <factory>) -> None
```

Every export of one month-end folder, canonical and de-duplicated.

**Attributes**

- **name** (*str*): Folder name (any name; months are ordered by as-of, then name).
- **exports** (*list of Export*)
- **gl, payroll, control** (*pandas.DataFrame*): Canonical rows after D4. `gl` and `payroll` hold only rows inside the crosswalks.
- **duplicates** (*pandas.DataFrame*): Rows dropped as cross-export duplicates (CHK25), with `stream` and `kept_in`.
- **unknown** (*pandas.DataFrame*): Rows kept out of the ledger: unknown balance type or fiscal period (CHK26).
- **as_of** (*tuple of int or None*): `(fiscal_year, fiscal_period)`: the balances file's period, else the file names' code.
- **as_of_source** (*str*): `"balances file"`, `"file names"` or `""` (unknown).
- **control_periods** (*list of tuple*): Distinct periods in the balances file(s); UA1 requires exactly one.
- **me_codes** (*list of tuple*): `(file name, (fiscal_year, fiscal_period))` for every `ME<MM><YY>` code in a file name.
- **has_description** (*bool*): Whether any GL export carries a line-description column (FA1, CHK24; question Q2).
- **last_post_date** (*str*): Latest `Post Date` in the month's GL and payroll rows (ISO), a proxy for when the reports were pulled; `""` when there is none.
- **key** (*str*): Unique label used in check ids (see `read_months`).
- **po** (*pandas.DataFrame*): Purchase-order report rows after D4 (`canon_po`), less unknown flags (CHK26).
- **copies** (*pandas.DataFrame*): Rows dropped as copies inside one export (P71, CHK31), with `stream` and `stretches`.

#### Properties of Month

- `label`: The month's folder name and as-of period, for messages.
- `ord`: `fiscal_year * 100 + fiscal_period` of the as-of (0 when unknown).
