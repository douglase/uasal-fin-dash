# `finrep.model`

The `fact_cost` model: assembly, WBS roll-up and the NF 533 column arithmetic.

Every table in the report is a `groupby` over the one long table assembled here, so the
identities the NPR requires hold by construction (rule R1: Σ by WBS = Σ by element of cost =
total; rule R3: EAC = 7c + 8a + 8b + 8c on every row).

The columns are NASA Form 533M's (SEP 11 edition; instructions on the form's reverse, NPR 9501.2E
Appendix B), with the form's definitions (decision P73):

|  |  |
|---|---|
| 7a | cost incurred during month, actual |
| 7b | cost incurred during month, planned (time-phased baseline + authorized changes) |
| 7c | cost incurred cumulative to date, actual |
| 7d | cost incurred cumulative to date, planned |
| 8a | estimated cost to complete, next month |
| 8b | estimated cost to complete, the month after 8a (the form's default period) |
| 8c | estimated cost to complete, balance of contract (after 8a and 8b) |
| 9a | estimated final cost, contractor estimate = 7c + 8a + 8b + 8c |
| 9b | estimated final cost, contract value: the budget, Σ plan rows (baseline + changes) |
| 10 | unfilled orders outstanding: open encumbrances through the as-of, never cost |

Variance at completion is not a form column. Where finrep shows it (the at-a-glance tile, F8, T6),
it is `vac` = 9b − 9a: the 9a/9b difference the form asks the contractor to explain in its
narrative remarks, with the earned-value sign (negative = projected overrun; ANSI/EIA-748).

## Functions

| Function | Summary |
|---|---|
| [`ancestors`](#ancestors) | Map each WBS code to its ancestor chain, root first. |
| [`assemble`](#assemble) | Concatenate actuals, forecast and plan rows into one `fact_cost` with calendar columns. |
| [`columns_533`](#columns_533) | Compute the NF 533M columns per group. |
| [`eac_rows`](#eac_rows) | Return the rows that add to the estimate at completion. |
| [`rollup`](#rollup) | Attach WBS roll-up columns to `fact`. |
| [`sort_codes`](#sort_codes) | Sort WBS codes numerically by segment (`5.1.10` after `5.1.9`), `TOTAL` last. |
| [`time_phased`](#time_phased) | NF 533Q analog (T3): ETC by month for three months, then quarters, then fiscal years. |
| [`vac`](#vac) | Variance at completion, `9b - 9a`, for a `columns_533` table. |
| [`variances`](#variances) | Rows of a `columns_533` table whose variances breach the thresholds (T6). |

## Module constants

- `COLS_533` = `['7a', '7b', '7c', '7d', '8a', '8b', '8c', '9a', '9b', '10']`

### ancestors

```python
finrep.model.ancestors(wbs: 'pd.DataFrame') -> 'dict[str, list[str]]'
```

Map each WBS code to its ancestor chain, root first.

For example `'5.1.7.1' -> ['0','5','5.1','5.1.7']`.

### assemble

```python
finrep.model.assemble(actuals: 'pd.DataFrame', project: 'Project', *forecast_and_plan: 'pd.DataFrame') -> 'pd.DataFrame'
```

Concatenate actuals, forecast and plan rows into one `fact_cost` with calendar columns.

**Parameters**

- **actuals** (*pandas.DataFrame*): From `finrep.ledger.build_fact_actuals` (already carries calendar columns).
- **project** (*Project*)
- ***forecast_and_plan** (*pandas.DataFrame*): Any number of forecast/plan frames (`finrep.forecast`, `finrep.pdmbom`).

**Returns**

- **pandas.DataFrame**: One row per source line, `kind` in {`actual`, `encumbrance`, `forecast`, `plan`}, with `period_ord`, `cal_year`, `cal_month`, `report_fy` and `month` labels.

### columns_533

```python
finrep.model.columns_533(fact: 'pd.DataFrame', project: 'Project', by: 'str | list[str]') -> 'pd.DataFrame'
```

Compute the NF 533M columns per group.

**Parameters**

- **fact** (*pandas.DataFrame*): Assembled `fact_cost` (actuals, forecasts, plans; encumbrances are ignored here).
- **project** (*Project*): Supplies the as-of period and reporting fiscal year.
- **by** (*str or list of str*): Grouping column(s), e.g. `'eoc'` or `'t2_wbs'`.

**Returns**

- **pandas.DataFrame**: Indexed by `by` with columns `COLS_533` (NF 533M 7a to 10, as in the module docstring): `9b` is Σ plan rows over the whole period, `10` the encumbrance transactions through the as-of (issued less relieved). A `TOTAL` row is appended.

**Notes**

Rule R3 (`9a == 7c + 8a + 8b + 8c`) holds exactly because `9a` is computed as that sum.

### eac_rows

```python
finrep.model.eac_rows(fact: 'pd.DataFrame', as_of_ord: 'int') -> 'pd.DataFrame'
```

Return the rows that add to the estimate at completion.

Actuals through the as-of period and forecast after it.

### rollup

```python
finrep.model.rollup(fact: 'pd.DataFrame', wbs: 'pd.DataFrame', to: 'str' = 'report_in_t2') -> 'pd.DataFrame'
```

Attach WBS roll-up columns to `fact`.

**Parameters**

- **fact** (*pandas.DataFrame*): Rows with a `wbs` column (leaf codes).
- **wbs** (*pandas.DataFrame*): The WBS dictionary.
- **to** (*str, optional*): A `Y`/`N` WBS column; each leaf maps to its nearest ancestor-or-self with `Y` (NPR 9501.2 §2.5.4 selective depth). Default `report_in_t2`.

**Returns**

- **pandas.DataFrame**: `fact` plus `t2_wbs`, `t2_title`, `nasa_l2`, `l2`, `l3`, `l4` (ancestor codes at Levels 2-4, or the row's own code when shallower) and `wbs_title`.

**Notes**

Changing the `report_in_t2` flags changes the number of T2 rows but never the total:
every leaf maps to exactly one reported row.

### sort_codes

```python
finrep.model.sort_codes(codes) -> 'list[str]'
```

Sort WBS codes numerically by segment (`5.1.10` after `5.1.9`), `TOTAL` last.

### time_phased

```python
finrep.model.time_phased(fact: 'pd.DataFrame', project: 'Project', by: 'str' = 'eoc') -> 'pd.DataFrame'
```

NF 533Q analog (T3): ETC by month for three months, then quarters, then fiscal years.

**Returns**

- **pandas.DataFrame**: Indexed by `by`; columns are month labels (3), quarter labels (up to 3), fiscal-year labels for remaining years, `balance` (anything later) and `total ETC`; `TOTAL` row.

### vac

```python
finrep.model.vac(t: 'pd.DataFrame') -> 'pd.Series'
```

Variance at completion, `9b - 9a`, for a `columns_533` table.

Negative = projected overrun.

### variances

```python
finrep.model.variances(t: 'pd.DataFrame', project: 'Project') -> 'pd.DataFrame'
```

Rows of a `columns_533` table whose variances breach the thresholds (T6).

Three variances are tested: month (`7b - 7a`), cumulative (`7d - 7c`) and at completion
(`9b - 9a`, `vac`). A breach needs `|variance| >= var_usd` **and** `|variance| /
plan >= var_pct`
when `require_both` is set (default), else either.

**Returns**

- **pandas.DataFrame**: One row per breached (group, variance type) with blank `cause`, `impact` and `corrective_action` narrative columns (NPR 9501.2 §3.6.1).
