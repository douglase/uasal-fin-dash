# `finrep.config`

Project configuration (`finrep.toml`) and fiscal-period helpers for the generic pipeline.

A *project* is one directory holding a `finrep.toml` and the human-maintained input
tables it names (WBS, cost elements, accounts, team map, rates, forecasts, baseline,
changes, funding, milestones, purchase-order map, waivers), plus the raw ledger
extracts under `data/` and the pdmbomgen budget tables under `budget/`.

This module reads and validates that configuration (rule R7: every required table and
column is present, enumerations are valid). It never reads the raw ledger itself; see
`finrep.ledger`, or `finrep.ua_analytics` when `[project] adapter = "ua_analytics"`.

**Notes**

The University of Arizona workbook adapter (`finrep.workbook`, `finrep.actuals`,
`finrep.build`) does not use this module and is unchanged by it.

**Examples**

```python
>>> from finrep.config import load_project
>>> p = load_project("examples/carruthers/finrep.toml")
>>> p.as_of
(1972, 6)
>>> p.cal_to_period(1971, 12)
(1972, 6)
```

## Functions

| Function | Summary |
|---|---|
| [`cal_to_fiscal`](#cal_to_fiscal) | Convert a calendar month to `(fiscal_year, fiscal_period)`. |
| [`load_project`](#load_project) | Read `finrep.toml` and every table it names, applying rule R7. |
| [`month_range`](#month_range) | Inclusive list of `(year, month)` from `start` to `end`. |
| [`parse_month`](#parse_month) | Parse `'YYYY-MM'` (or a full ISO date) into `(year, month)`. |
| [`period_ord`](#period_ord) | Sortable period key `fy * 100 + fp` (decision P11). |
| [`team_map_shares`](#team_map_shares) | Each person's share of their labor per `team_map` row (decision P69). |

## Classes

| Class | Summary |
|---|---|
| [`ConfigError`](#configerror) | Raised when `finrep.toml` or one of its tables fails rule R7. |
| [`Project`](#project) | A loaded `finrep.toml` with every input table read and validated. |

## Module constants

- `EOC_ENUM` = `['LABOR_DIRECT', 'FRINGE', 'MATERIALS', 'SUBCONTRACT', 'EQUIPMENT', 'TRAVEL', 'OTHER_DIRECT', 'INDIRECT']`
- `REQUIRED_COLUMNS` = `{'object_codes': ['object_code', 'object_name', 'eoc'], 'accounts': ['account', 'contract', 'product', 'default_wbs', 'in_scope'], 'team_map': ['person_id', ...`
- `OPTIONAL_TABLES` = `['baseline', 'changes', 'funding', 'labor_forecast', 'liens', 'milestones', 'narratives', 'nonlabor_forecast', 'po_map', 'rates', 'team_map', 'waivers']`
- `CHANGE_STATUSES` = `['authorized', 'negotiated', 'under_consideration']`
- `LIEN_KINDS` = `('lien', 'threat')`
- `ADAPTERS` = `('ledger', 'ua_analytics')`
- `PERIOD_13` = `('merge', 'split')`
- `TABLES` = `('project', 'paths', 'budget', 'checks', 'thresholds', 'pay_periods', 'indirect', 'filter', 'forecast', 'reserve', 'risk', 'notebooks', 'nav')`
- `RENDER_TABLES` = `('notebooks', 'nav', 'risk')`
- `LABOR_FORECASTS` = `('detailed', 'run_rate')`
- `NOTEBOOK_DIR` = `PosixPath('<repo>/finrep/notebooks')`
- `BUILTIN_NOTEBOOKS` = `('ledger_cost_report', 'ledger_budget_report', 'ledger_expense_summary', 'ledger_risk_report')`

### cal_to_fiscal

```python
finrep.config.cal_to_fiscal(year: 'int', month: 'int', fy_start_month: 'int' = 7) -> 'tuple[int, int]'
```

Convert a calendar month to `(fiscal_year, fiscal_period)`.

The fiscal year is named by the calendar year in which it *ends*: with a July start,
July 1970 is FY1971 period 1 (the inverse of `finrep.periods.ua_period_to_calendar`).

**Parameters**

- **year, month** (*int*): Calendar year and month (1-12).
- **fy_start_month** (*int, optional*): First month of the fiscal year (7 for the pre-1976 federal year and for UA; 10 for the current federal year).

**Returns**

- **tuple of int**: `(fiscal_year, fiscal_period)` with `fiscal_period` in 1..12.

**Examples**

```python
>>> cal_to_fiscal(1970, 7)
(1971, 1)
>>> cal_to_fiscal(1971, 6)
(1971, 12)
>>> cal_to_fiscal(2026, 11, fy_start_month=10)
(2027, 2)
```

### load_project

```python
finrep.config.load_project(toml_path: 'str | Path', strict: 'bool' = True) -> 'Project'
```

Read `finrep.toml` and every table it names, applying rule R7.

**Parameters**

- **toml_path** (*str or pathlib.Path*): The project configuration file.
- **strict** (*bool, optional*): If True (default), raise `ConfigError` on any hard error; otherwise collect them in `Project.issues` and return.

**Returns**

- **Project**

**Raises**

- **ConfigError**: A required table or column is missing, a WBS integrity rule (R10) fails, a `changes.status` value is outside the enumeration, `[project] adapter` is not one of `ADAPTERS`, `adapter = "ua_analytics"` without an existing `[paths] ua_reports` folder (with that adapter the four `[paths]` extract keys are not used), `[filter]` without a non-empty `accounts` list, or a `[forecast]` value that is not allowed (`labor` other than `"detailed"`/`"run_rate"`, `run_rate_months` not a whole number of 1 or more), or a `[notebooks]` entry that is neither a report shipped with finrep (`BUILTIN_NOTEBOOKS`) nor an existing file.

### month_range

```python
finrep.config.month_range(start: 'tuple[int, int]', end: 'tuple[int, int]') -> 'list[tuple[int, int]]'
```

Inclusive list of `(year, month)` from `start` to `end`.

**Examples**

```python
>>> month_range((1971, 11), (1972, 2))
[(1971, 11), (1971, 12), (1972, 1), (1972, 2)]
```

### parse_month

```python
finrep.config.parse_month(s: 'str') -> 'tuple[int, int]'
```

Parse `'YYYY-MM'` (or a full ISO date) into `(year, month)`.

**Parameters**

- **s** (*str*): A month such as `'1971-12'` or a date such as `'1971-12-17'`.

**Returns**

- **tuple of int**: `(calendar_year, calendar_month)`.

**Examples**

```python
>>> parse_month("1971-12")
(1971, 12)
>>> parse_month("1972-02-15")
(1972, 2)
```

### period_ord

```python
finrep.config.period_ord(fy: 'int', fp: 'int') -> 'int'
```

Sortable period key `fy * 100 + fp` (decision P11).

### team_map_shares

```python
finrep.config.team_map_shares(tm: 'pd.DataFrame') -> 'tuple[pd.DataFrame, list[Issue]]'
```

Each person's share of their labor per `team_map` row (decision P69).

A person with one row has share 1 there, whatever `alloc_pct` says (as before P69). A person
with several rows is split across them in proportion to `alloc_pct`, which must then be a
positive number on each of those rows; the shares are normalized to sum to 1, so 50/50, 0.4/0.4
and 25/25 all split evenly.

**Parameters**

- **tm** (*pandas.DataFrame*): The `team_map` table, read as text.

**Returns**

- **shares** (*pandas.DataFrame*): `person_id`, `team`, `wbs`, `labor_category` and `share`, one row per `team_map` row.
- **issues** (*list of Issue*): R7 for a repeated `person_id` without a positive `alloc_pct` on each of its rows (the ids are not printed: §9).

### ConfigError

```python
class finrep.config.ConfigError(...)
```

Raised when `finrep.toml` or one of its tables fails rule R7.

### Project

```python
class finrep.config.Project(root: 'Path', cfg: 'dict', tables: 'dict[str, pd.DataFrame]' = <factory>, issues: 'list[Issue]' = <factory>) -> None
```

A loaded `finrep.toml` with every input table read and validated.

**Attributes**

- **root** (*pathlib.Path*): Directory holding `finrep.toml`; all paths resolve against it.
- **cfg** (*dict*): The raw TOML mapping.
- **tables** (*dict of str to pandas.DataFrame*): Input tables keyed by name (`wbs`, `object_codes`, `accounts`, ...); every value is read as text (`dtype=str`) so codes are never mangled.
- **issues** (*list of finrep.validate.Issue*): R7/R10 problems found while loading (hard errors raise `ConfigError` instead).

#### Project.cal_to_period

```python
cal_to_period(self, year: 'int', month: 'int') -> 'tuple[int, int]'
```

Calendar `(year, month)` -> `(fiscal_year, fiscal_period)` of this project.

#### Project.has

```python
has(self, key: 'str') -> 'bool'
```

Tell whether `[paths]` or `[budget]` names `key`.

#### Project.month_frame

```python
month_frame(self) -> 'pd.DataFrame'
```

Return every month of the project as `period_ord, month` (`Mon YYYY`), in order.

#### Project.month_label

```python
month_label(self, fy: 'int', fp: 'int') -> 'str'
```

Format a fiscal period as `Mon YYYY`.

#### Project.months

```python
months(self) -> 'list[tuple[int, int]]'
```

Every `(fiscal_year, fiscal_period)` from `period_start` to `period_end`.

#### Project.path

```python
path(self, key: 'str') -> 'Path'
```

Resolve `[paths].key` (or `[budget].key`) against the project root.

#### Project.pay_periods

```python
pay_periods(self, count: 'int | None' = None) -> 'list[tuple[dt.date, dt.date]]'
```

Return the last `count` pay periods ending on or before the end of the as-of month.

Read from `[pay_periods]`: `end` (any period's last day, `YYYY-MM-DD`), `days`
(length, default 14) and `count` (default 4). Returns `(first_day, last_day)` pairs,
oldest first, or `[]` when the section is absent.

#### Project.period_to_cal

```python
period_to_cal(self, fy: 'int', fp: 'int') -> 'tuple[int, int]'
```

`(fiscal_year, fiscal_period)` -> calendar `(year, month)` of this project.

#### Project.report_fy

```python
report_fy(self, fy: 'int', fp: 'int') -> 'int'
```

Fiscal year of a period in the *reporting* calendar (`report_fy_start_month`).

#### Project.table

```python
table(self, key: 'str') -> 'pd.DataFrame'
```

Return an input table; an absent optional table is an empty frame with its columns.

#### Properties of Project

- `adapter`: `[project] adapter`: `"ledger"` (default) or `"ua_analytics"`.  See `ADAPTERS`.
- `as_of`: `(fiscal_year, fiscal_period)` of the last closed month.
- `as_of_label`: The as-of month as `Mon YYYY`.
- `as_of_ord`: The as-of month as `fiscal_year * 100 + fiscal_period`.
- `build_settings_sha256`: SHA-256 of every `finrep.toml` setting a build reads (all but `RENDER_TABLES`).  `finrep build` stores it in `out/meta.json`; `finrep report` refuses an `out/` built from other settings.
- `filter_accounts`: `[filter] accounts`: the Account Numbers a build reads, as text.  None (no `[filter]`) reads every account.
- `fy_start_month`: `[project] fy_start_month`: the calendar month fiscal period 1 starts (default 7).
- `indirect`: The `[[indirect]]` rate entries, in file order.
- `labor_forecast_method`: `[forecast] labor`: `"detailed"` (default) or `"run_rate"`.  `"detailed"` reads `labor_forecast.csv`.
- `name`: `[project] name`.
- `notebooks`: `[notebooks]` entries as files.  A name in `BUILTIN_NOTEBOOKS` is a report shipped with finrep; anything else is a `.ipynb` path relative to the project root.
- `out_dir`: `[paths] out` resolved against the project root (default `<root>/out`).
- `period_13`: `[project] period_13`: `"merge"` (default) or `"split"` (`PERIOD_13`).  How the UA Analytics adapter counts the year-end close period when it looks for a report pasted again inside one export (`finrep.ua_analytics.read_month`).
- `report_fy_start_month`: `[project] report_fy_start_month`: the sponsor's fiscal year start.  Defaults to the project's own `fy_start_month`.
- `reserve`: `[reserve]`: `amount` (the reserve held, USD; 0 unless set) and `guideline_pct`.  `guideline_pct` is the unencumbered reserve a project should hold, as a percentage of its cost to go (25 unless set).
- `run_rate_months`: `[forecast] run_rate_months`: closed months the run rate averages (default 3).
- `short`: `[project] short`, the name used in labels (default: `name`).
- `thresholds`: `[thresholds]` over the defaults.  Variance percent and dollars, whether both are needed, and the minimum cell headcount.
- `unknown_tables`: Top-level keys of `finrep.toml` that are not in `TABLES`.  finrep ignores them; check CHK29 names them.
- `waivers_enabled`: `[checks] waivers` (default False): whether waivers are applied.  When True, waivers.csv is applied and uncovered waivable failures block the build.
