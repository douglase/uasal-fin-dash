# `finrep.wbs_workbook`

Control-workbook WBS tabs.

`wbs` (editable), `_lists` (hidden, CHARGEABLE_WBS) and `wbs_tree` (read-only).

## Functions

| Function | Summary |
|---|---|
| [`add_wbs_dropdown`](#add_wbs_dropdown) | Give the `header` column of `ws` a `CHARGEABLE_WBS` dropdown. |
| [`chargeable_codes`](#chargeable_codes) | List the chargeable, active WBS codes in code order (the `CHARGEABLE_WBS` list). |
| [`write_wbs_tabs`](#write_wbs_tabs) | Write (or replace) the `wbs`, `wbs_tree` and hidden `_lists` tabs of a workbook. |

## Module constants

- `ELEMENT_TYPES` = `['control_account', 'summary', 'work_package']`
- `STATUSES` = `['confirm', 'confirmed', 'proposed']`
- `WBS_COLUMNS` = `['wbs', 'parent', 'level', 'title', 'nasa_l2', 'mil881_ref', 'element_type', 'chargeable', 'report_in_t2', 'active', 'status', 'institution', 'cam', 'risk', ...`
- `YN_COLS` = `('chargeable', 'report_in_t2', 'active')`
- `EDIT_ROWS` = `1000`

### add_wbs_dropdown

```python
finrep.wbs_workbook.add_wbs_dropdown(ws, header: 'str') -> 'bool'
```

Give the `header` column of `ws` a `CHARGEABLE_WBS` dropdown.

Returns False when the sheet has no such column.

### chargeable_codes

```python
finrep.wbs_workbook.chargeable_codes(wbs) -> 'list[str]'
```

List the chargeable, active WBS codes in code order (the `CHARGEABLE_WBS` list).

### write_wbs_tabs

```python
finrep.wbs_workbook.write_wbs_tabs(wb, wbs) -> 'None'
```

Write (or replace) the `wbs`, `wbs_tree` and hidden `_lists` tabs of a workbook.
