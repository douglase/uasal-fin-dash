# `finrep.seeds`

Seed-table builders for the control workbook (plan §3.3–3.5; decisions P13, P14, P20, P23).

Pure Python (no pandas) so it runs in browser sessions. Rules are deliberately simple
and visible; Ed reviews the generated `object_codes` tab before it is authoritative.

## Functions

| Function | Summary |
|---|---|
| [`build_object_codes`](#build_object_codes) | Build the `object_codes.csv` rows from UA's crosswalk, flagging the codes `seen`. |
| [`build_wbs`](#build_wbs) | WBS rows from a WBS CSV (default `WBS_SEED`). Codes carry no leading zeros. |
| [`classify`](#classify) | Map one UA object code to an element of cost. eoc=None => not an expense code. |
| [`is_capital`](#is_capital) | Capital = a capital qr_group, or a 7xxx code rolling up to 0070 (A1). |
| [`write_csv`](#write_csv) | Write `rows` (dicts with the same keys) to `path` as CSV, creating the folder. |

## Module constants

- `TUITION_CODES` = `['2111', '2120', '2130', '2210']`
- `SUBCONTRACT_CODES` = `['3340', '3345', '3350']`
- `CAPITAL_SPONSOR_HW` = `['7760']`
- `CAPITAL_GROUPS` = `['Capital Equipment Acquisitions', 'Land, Buildings & Improvements']`
- `CAPITAL_ROLLUP` = `'0070'`
- `EOC_ENUM` = `['LABOR_DIRECT', 'FRINGE', 'MATERIALS', 'SUBCONTRACT', 'EQUIPMENT', 'TRAVEL', 'OTHER_DIRECT', 'INDIRECT']`
- `OBJECT_CODE_COLUMNS` = `['object_code', 'object_name', 'eoc', 'is_labor', 'is_fringe', 'fa_base', 'include', 'seen_in_project', 'reports_to', 'capital_class', 'note']`
- `NASA_L2` = `[('01', 'Project Management'), ('02', 'Systems Engineering'), ('03', 'Safety & Mission Assurance'), ('04', 'Science/Technology'), ('05', 'Payload(s)'), ('06'...`
- `WBS_SEED` = `PosixPath('<repo>/inputs/seeds/wbs.csv')`

### build_object_codes

```python
finrep.seeds.build_object_codes(crosswalk_csv: 'str | Path', seen: 'set[str]') -> 'list[dict]'
```

Build the `object_codes.csv` rows from UA's crosswalk, flagging the codes `seen`.

### build_wbs

```python
finrep.seeds.build_wbs(path=None) -> 'list[dict]'
```

WBS rows from a WBS CSV (default `WBS_SEED`). Codes carry no leading zeros.

### classify

```python
finrep.seeds.classify(code: 'str', name: 'str', reports_to: 'str', qr_group: 'str') -> 'dict'
```

Map one UA object code to an element of cost. eoc=None => not an expense code.

### is_capital

```python
finrep.seeds.is_capital(code: 'str', reports_to: 'str', qr_group: 'str') -> 'bool'
```

Capital = a capital qr_group, or a 7xxx code rolling up to 0070 (A1).

### write_csv

```python
finrep.seeds.write_csv(rows: 'list[dict]', path: 'str | Path') -> 'None'
```

Write `rows` (dicts with the same keys) to `path` as CSV, creating the folder.
