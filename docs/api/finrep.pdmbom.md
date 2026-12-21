# `finrep.pdmbom`

Bridge to the pdmbomgen budget tables (plan §6.2, milestone M4).

pdmbomgen's cost model of record is two CSV tables next to the CAD BOM export:
`specs.csv` (`File, Spec[, Note]`: which procurement category covers each CAD file) and
`costs.csv` (`Spec, WAG, ROM, Quote, Note, ...`: what each category costs). *Every extra
column passes through pdmbomgen untouched*, so this bridge needs no pdmbomgen change: the
budget repository adds `WBS`, `EOC` and `Need By` columns and this module reads them.

Rules implemented here

* `Best = Quote, else ROM, else WAG` (pdmbomgen's rule, recomputed; decision P3 forbids
  reading the generated `*_Budget.xlsx`, whose formula cells carry no cached values).
* A *cost-only spec* is a `costs.csv` row whose spec covers no part of the BOM (planned
  ahead of CAD). pdmbomgen omits it from its total and warns V16; finrep carries it as its own
  ETC line and excludes it from the R6 reconciliation (decision P30).
* `remaining = max(Best - actual, open encumbrance)` per spec: the estimate to complete is what
  the cost model still expects, but never less than what is already on order (open purchase
  orders become cost when invoiced). It is phased into the `Need By` month (or the month after
  the as-of date if that is already past); a `Note` containing `[closed]` zeroes the
  remainder. A spec whose `actual + encumbered` already exceeds `Best` is warning CHK23: the
  WAG/ROM/Quote in `costs.csv` is stale and the budget repository should update it.
* The WAG/ROM/Quote maturity travels to the report as *estimate confidence* (T5, F5).

## Functions

| Function | Summary |
|---|---|
| [`bom_files`](#bom_files) | Filenames (`Number` column, case-folded, stripped) present in a PDM BOM export. |
| [`bomgen_api_total`](#bomgen_api_total) | Run pdmbomgen's own budget roll-up on the project's BOM and return its Best total. |
| [`bomgen_log_total`](#bomgen_log_total) | Pull `total Best $…` out of a saved bomgen build log, if the file exists. |
| [`hardware_etc_rows`](#hardware_etc_rows) | Phase each spec's `remaining` into forecast rows. |
| [`hardware_model`](#hardware_model) | Join `costs.csv`, `specs.csv` and the BOM into one hardware cost model. |
| [`hardware_status`](#hardware_status) | Per-spec actuals, open encumbrance and remaining estimate-to-complete (T5). |
| [`parse_money`](#parse_money) | Parse `'$18,500'` -> `18500.0`; blank or unparseable -> `None`. |
| [`read_costs`](#read_costs) | Read `costs.csv` and compute `best` and `maturity` per spec. |
| [`read_specs`](#read_specs) | Read `specs.csv` (`File, Spec, Note`). |
| [`reconcile_r6`](#reconcile_r6) | Rule R6: Σ Best over specs **in the BOM** must equal bomgen's own total. |

## Module constants

- `MATURITY` = `['Quote', 'ROM', 'WAG']`

### bom_files

```python
finrep.pdmbom.bom_files(path: 'str | Path') -> 'set[str]'
```

Filenames (`Number` column, case-folded, stripped) present in a PDM BOM export.

### bomgen_api_total

```python
finrep.pdmbom.bomgen_api_total(project: 'Project') -> 'float | None'
```

Run pdmbomgen's own budget roll-up on the project's BOM and return its Best total.

Uses the installed `bomgen` package (`pip install "pdmbomgen @
git+https://github.com/douglase/pdmbomgen"`)
exactly as the `bomgen` command does, so R6 compares finrep's recomputation with the tool of
record rather than with a saved log. Returns `None` when pdmbomgen is not installed or the
project has no `[budget].bomgen_toml`.

### bomgen_log_total

```python
finrep.pdmbom.bomgen_log_total(path: 'str | Path') -> 'float | None'
```

Pull `total Best $…` out of a saved bomgen build log, if the file exists.

### hardware_etc_rows

```python
finrep.pdmbom.hardware_etc_rows(status: 'pd.DataFrame', project: 'Project', accounts_default: 'str') -> 'pd.DataFrame'
```

Phase each spec's `remaining` into forecast rows.

The rows carry `kind='forecast'` and `source='hw_fcst'`.

The remainder lands in the `need_by` month, or in the month after the as-of date when
`need_by` is blank or already past (plan §6.2 default: lump in the need-by month).

**Parameters**

- **status** (*pandas.DataFrame*): From `hardware_status`.
- **project** (*Project*)
- **accounts_default** (*str*): Account to book hardware forecasts to (the hardware task's job order).

**Returns**

- **pandas.DataFrame**: `fact_cost`-shaped rows (subset of columns) with `spec` set.

### hardware_model

```python
finrep.pdmbom.hardware_model(project: 'Project') -> 'pd.DataFrame'
```

Join `costs.csv`, `specs.csv` and the BOM into one hardware cost model.

**Parameters**

- **project** (*Project*): Uses `[budget].costs`, `[budget].specs` and `[budget].bom`. Without `[budget].costs` (no pdmbomgen budget) the model has no rows.

**Returns**

- **pandas.DataFrame**: `read_costs` columns plus `in_bom` (the spec covers at least one BOM file: False marks a *cost-only spec*), `files` (count of specs.csv rows) and `need_by_ord` (`fiscal_year*100 + fiscal_period` of `need_by`, or NaN).

### hardware_status

```python
finrep.pdmbom.hardware_status(hw: 'pd.DataFrame', fact: 'pd.DataFrame', as_of_ord: 'int') -> 'pd.DataFrame'
```

Per-spec actuals, open encumbrance and remaining estimate-to-complete (T5).

**Parameters**

- **hw** (*pandas.DataFrame*): `hardware_model` output.
- **fact** (*pandas.DataFrame*): `fact_cost` actuals and encumbrances carrying a `spec` column (from `po_map`).
- **as_of_ord** (*int*): Period key of the as-of month; only rows at or before it count.

**Returns**

- **pandas.DataFrame**: `spec, wbs, eoc, maturity, best, actual, encumbered, remaining, need_by, in_bom, closed, vendor, note, over_best`. `remaining` is `max(best - actual, encumbered)`, 0 for closed specs, the open encumbrance for uncosted specs that have one and NaN otherwise (never 0; warning CHK14). `over_best` (CHK23) flags `actual + encumbered > best`.

### parse_money

```python
finrep.pdmbom.parse_money(s: 'str') -> 'float | None'
```

Parse `'$18,500'` -> `18500.0`; blank or unparseable -> `None`.

Delegates to pdmbomgen's parser when it is installed so both tools agree.

**Examples**

```python
>>> parse_money("$18,500")
18500.0
>>> parse_money("TBD") is None
True
```

### read_costs

```python
finrep.pdmbom.read_costs(path: 'str | Path') -> 'pd.DataFrame'
```

Read `costs.csv` and compute `best` and `maturity` per spec.

**Returns**

- **pandas.DataFrame**: One row per spec with the pass-through columns preserved and these added: `wag, rom, quote` (floats or NaN), `best`, `maturity` (`Quote`/`ROM`/`WAG` or `uncosted`), `wbs` (normalized from `WBS`), `eoc` (from `EOC`), `need_by` (from `Need By`, else `Due`), `closed` (`[closed]` in the note). A `WBS` cell may be `"5.1.7.1 Schmidt Optics"`: the code is its first token, the rest is pdmbomgen's lane label.

### read_specs

```python
finrep.pdmbom.read_specs(path: 'str | Path') -> 'pd.DataFrame'
```

Read `specs.csv` (`File, Spec, Note`).

### reconcile_r6

```python
finrep.pdmbom.reconcile_r6(hw: 'pd.DataFrame', log_total: 'float | None') -> 'dict'
```

Rule R6: Σ Best over specs **in the BOM** must equal bomgen's own total.

**Returns**

- **dict**: `finrep_total`, `bomgen_total` (None when no log), `delta`, `cost_only` (list of specs excluded), `status` (`PASS`/`FAIL`/`INFO` when no log is available).
