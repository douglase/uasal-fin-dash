# `finrep.diagnose`

Step-by-step diagnostics for `finrep build -c ... --verbose` (P67).

Each function returns plain text lines describing one step of `finrep.project.build`: what
the
settings resolved to, what the adapter read, what the account filter kept and how the payroll
joined
`team_map`. The lines are safe to paste into a ticket or a chat: they carry counts, account
numbers, WBS codes and dollar totals by account, never a name, an Employee Id or a person's pay
(plan §9). Employee Ids are described by their *format* only ("8 digits, leading 0"), which is
usually enough to see why two files do not join.

## Functions

| Function | Summary |
|---|---|
| [`duplicate_lines`](#duplicate_lines) | Rows identical to another row of the same frame in every column but their source row. |
| [`emit`](#emit) | Print `title` and indented `lines` to stderr (`finrep build --explain-wbs`). |
| [`fact_lines`](#fact_lines) | Actual rows by source, and payroll headcount and FTE by team (no dollars per team). |
| [`filter_lines`](#filter_lines) | Describe what `[filter] accounts` left out, and the rows each frame kept. |
| [`id_shape`](#id_shape) | Describe an id's format without showing it. |
| [`ledger_lines`](#ledger_lines) | Rows, accounts, fiscal periods and dollars of each frame the adapter returned. |
| [`purchase_order_lines`](#purchase_order_lines) | List purchase orders with more than one PO-report row, and what each reading totals. |
| [`settings_lines`](#settings_lines) | List the settings file, the adapter and each `[paths]`/`[budget]` entry's rows. |
| [`team_map_lines`](#team_map_lines) | Explain how the payroll's Employee Ids join `team_map`. |
| [`wbs_lines`](#wbs_lines) | Explain why money is on WBS `code`. |
| [`wbs_placement`](#wbs_placement) | How each `fact_cost` row got its WBS, as text. |

## Classes

| Class | Summary |
|---|---|
| [`Trace`](#trace) | Print diagnostic steps with the time since the build started; silent when disabled. |

## Module constants

- `FRAMES` = `('actuals', 'payroll', 'encumbrances', 'control_totals')`
- `SHOW` = `12`
- `SOURCE_RULES` = `{'labor_fcst': 'labor_forecast.csv wbs column', 'nonlabor_fcst': 'nonlabor_forecast.csv wbs column', 'hw_fcst': 'costs.csv WBS of the hardware spec', 'indire...`

### duplicate_lines

```python
finrep.diagnose.duplicate_lines(ledger: 'Ledger', limit: 'int' = 10) -> 'list[str]'
```

Rows identical to another row of the same frame in every column but their source row.

The UA Analytics adapter has already dropped copies across exports (D4, CHK25) and copies from
reports pasted one after another into one sheet (P71, CHK31); what is left here is kept, as
separate transactions. These lines count them with their
dollars and, for the general ledger, list the documents involved so they can be looked up.

### emit

```python
finrep.diagnose.emit(title: 'str', lines: 'list[str]', stream: 'TextIO | None' = None) -> 'None'
```

Print `title` and indented `lines` to stderr (`finrep build --explain-wbs`).

### fact_lines

```python
finrep.diagnose.fact_lines(fact: 'pd.DataFrame') -> 'list[str]'
```

Actual rows by source, and payroll headcount and FTE by team (no dollars per team).

### filter_lines

```python
finrep.diagnose.filter_lines(left_out: 'pd.DataFrame', ledger: 'Ledger') -> 'list[str]'
```

Describe what `[filter] accounts` left out, and the rows each frame kept.

### id_shape

```python
finrep.diagnose.id_shape(v: 'str') -> 'str'
```

Describe an id's format without showing it.

For example `"8 digits, leading 0"` or `"has letters or spaces"`.

### ledger_lines

```python
finrep.diagnose.ledger_lines(ledger: 'Ledger') -> 'list[str]'
```

Rows, accounts, fiscal periods and dollars of each frame the adapter returned.

### purchase_order_lines

```python
finrep.diagnose.purchase_order_lines(ledger: 'Ledger', as_of_ord: 'int', limit: 'int' = 20) -> 'list[str]'
```

List purchase orders with more than one PO-report row, and what each reading totals.

finrep adds `Available Balance of Encumbrance` over an order's rows (open lines through the
as-of). If a report row carries the order's balance after an amendment rather than the change,
the
sum counts the order more than once; then the latest row (or the largest) is the order's
balance.
The three totals are printed next to the general ledger's encumbrances on the same document
numbers, and the orders where the readings differ most are listed row by row.

### settings_lines

```python
finrep.diagnose.settings_lines(project: 'Project', config) -> 'list[str]'
```

List the settings file, the adapter and each `[paths]`/`[budget]` entry's rows.

### team_map_lines

```python
finrep.diagnose.team_map_lines(project: 'Project', ledger: 'Ledger') -> 'list[str]'
```

Explain how the payroll's Employee Ids join `team_map`.

Lists matches, misses, and why ids may not match.

### wbs_lines

```python
finrep.diagnose.wbs_lines(code: 'str', project: 'Project', fact: 'pd.DataFrame', rule: 'pd.Series', limit: 'int' = 15) -> 'list[str]'
```

Explain why money is on WBS `code`.

Every actual, open order, forecast and budget row on it or below it is listed.

For `finrep build -c ... --explain-wbs CODE`. Rows are grouped by WBS leaf, kind, account
and how they were placed (`wbs_placement`), with their rows and dollars, the object codes
of accounting rows, the purchase orders of `po_map` rows and the people (a count) of labor
rows. No name or Employee Id is shown, and a labor group of fewer people than
`[thresholds] min_cell_headcount` (3) shows no dollars of its own (they are in the total
line).

**Parameters**

- **code** (*str*): A WBS code as in `wbs.csv` (`5.2`); rows on its descendants count too, as in T1/T2.
- **project** (*Project*)
- **fact** (*pandas.DataFrame*): The assembled `fact_cost` with roll-up columns.
- **rule** (*pandas.Series*): `wbs_placement` of `fact`.
- **limit** (*int, optional*): Groups shown per kind before "... and N more".

### wbs_placement

```python
finrep.diagnose.wbs_placement(fact: 'pd.DataFrame', placed: 'pd.Series | None') -> 'pd.Series'
```

How each `fact_cost` row got its WBS, as text.

**Parameters**

- **fact** (*pandas.DataFrame*): The assembled `fact_cost` (actual rows first, in `finrep.ledger.build_fact_actuals` order).
- **placed** (*pandas.Series or None*): `wbs_rule` of the actual and encumbrance rows (index `0..n-1`), from `explain=True`.

**Returns**

- **pandas.Series**: One rule per row of `fact`; a row with no WBS says so, with the reason.

### Trace

```python
class finrep.diagnose.Trace(enabled: 'bool', stream: 'TextIO | None' = None)
```

Print diagnostic steps with the time since the build started; silent when disabled.

**Parameters**

- **enabled** (*bool*): False: `step` does nothing (the default build).
- **stream** (*file-like, optional*): Where to write; standard error by default, so the normal summary on standard output is unchanged.

#### Trace.step

```python
step(self, title: 'str', lines) -> 'None'
```

Print `title` and the lines `lines` returns or holds.

A callable `lines` is not called when disabled.
