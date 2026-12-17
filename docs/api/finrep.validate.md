# `finrep.validate`

WBS code normalization and R10 (WBS integrity) validation.

Codes carry NO leading zeros (5.1.7.1).

R10 was "R8" in the WBS implementation prompt until plan P38; R8 is the ITD reconciliation and R9
the labor stream (P12).

## Functions

| Function | Summary |
|---|---|
| [`check_wbs`](#check_wbs) | R10: the WBS integrity rules on a `wbs.csv` table; an empty list means it passes. |
| [`code_key`](#code_key) | Sort key that orders WBS codes numerically segment by segment (root first). |
| [`excel_ambiguous`](#excel_ambiguous) | Tell whether Excel would read `code` as a number and drop a zero (`5.10` -> `5.1`). |
| [`norm_code`](#norm_code) | '05.01.07.01' -> '5.1.7.1'; 4.0 -> '4'; 'L05.01' -> '5.1'. |
| [`read_wbs_csv`](#read_wbs_csv) | Read `wbs.csv` as text, normalizing the `wbs` and `parent` codes by default. |
| [`try_norm`](#try_norm) | Normalize a WBS code, or return it stripped when it is not a valid code. |

## Classes

| Class | Summary |
|---|---|
| [`Issue`](#issue) | One R10 finding: the rule, the WBS code concerned and a message. |

## Module constants

- `WBS_COLUMNS` = `['wbs', 'parent', 'level', 'title', 'nasa_l2', 'mil881_ref', 'element_type', 'chargeable', 'report_in_t2', 'active', 'status', 'institution', 'cam', 'risk', ...`
- `ROOT` = `'0'`
- `YN_COLS` = `('chargeable', 'report_in_t2', 'active')`
- `ELEMENT_TYPES` = `['control_account', 'summary', 'work_package']`
- `STATUSES` = `['confirm', 'confirmed', 'proposed']`

### check_wbs

```python
finrep.validate.check_wbs(df: 'pd.DataFrame') -> 'list[Issue]'
```

R10: the WBS integrity rules on a `wbs.csv` table; an empty list means it passes.

### code_key

```python
finrep.validate.code_key(code: 'str') -> 'tuple'
```

Sort key that orders WBS codes numerically segment by segment (root first).

### excel_ambiguous

```python
finrep.validate.excel_ambiguous(code: 'str') -> 'bool'
```

Tell whether Excel would read `code` as a number and drop a zero (`5.10` -> `5.1`).

### norm_code

```python
finrep.validate.norm_code(x) -> 'str'
```

'05.01.07.01' -> '5.1.7.1'; 4.0 -> '4'; 'L05.01' -> '5.1'.

### read_wbs_csv

```python
finrep.validate.read_wbs_csv(path, normalize: 'bool' = True) -> 'pd.DataFrame'
```

Read `wbs.csv` as text, normalizing the `wbs` and `parent` codes by default.

### try_norm

```python
finrep.validate.try_norm(x) -> 'str'
```

Normalize a WBS code, or return it stripped when it is not a valid code.

### Issue

```python
class finrep.validate.Issue(rule: 'str', code: 'str', message: 'str') -> None
```

One R10 finding: the rule, the WBS code concerned and a message.
