# `finrep.ledger`

Generic ledger adapter: long-format CSV extracts -> `fact_cost` actuals and encumbrances.

Most accounting systems can export three flat files; this adapter reads them and produces the
same `fact_cost` columns the University of Arizona workbook adapter produces, so every table,
figure and check downstream is adapter-agnostic.

Input files (paths from `[paths]` in `finrep.toml`; all columns read as text):

`actuals.csv`
    One row per posted non-payroll transaction:
    `post_date, fiscal_year, fiscal_period, account, object_code, object_name, amount,
    doc_number, vendor, description[, wbs]`.
`payroll.csv`
    One row per payroll distribution line:
    `fiscal_year, fiscal_period, account, object_code, person_id, salary_or_ere, hours, amount`.
    `person_id` is hashed with a local salt at read time (never published); hours on
    `SALARY` rows give FTE-months (hours / 173.33, decision P15).
`encumbrances.csv`
    Encumbrance *transactions* (positive when a commitment is recorded, negative when it is
    relieved): `fiscal_year, fiscal_period, account, object_code, doc_number, vendor, amount,
    description`.
`control_totals.csv`
    The accounting system's own cumulative totals per account and period, used by check R2:
    `fiscal_year, fiscal_period, account, cum_expense, open_encumbrance`.

WBS assignment, in order of precedence: an explicit `wbs` on the row; the purchase order's
pdmbomgen spec (`po_map` -> `costs.csv` `WBS`); the person's `team_map` row (labor);
the account's `default_wbs`. Unmapped rows are warnings CHK01/CHK02/CHK04 and fail R4 when the
account is in scope. Rows posted after the as-of month are dropped with warning CHK19 (the extract
may run past the last closed month; actuals for open months are never reported).

## Functions

| Function | Summary |
|---|---|
| [`build_fact_actuals`](#build_fact_actuals) | Map the ledger to `fact_cost` rows of kind `actual` and `encumbrance`. |
| [`filter_accounts`](#filter_accounts) | Keep only the listed accounts' rows (`[filter] accounts`) in every frame of a ledger. |
| [`open_po_lines`](#open_po_lines) | Return the PO report lines that make up the open commitments at the as-of (P71). |
| [`read_ledger`](#read_ledger) | Read `actuals`, `payroll`, `encumbrances` and `control_totals` for a project. |
| [`sha256`](#sha256) | Hex SHA-256 of a file (provenance for every output). |
| [`split_labor`](#split_labor) | Give each payroll line its person's `team`, `wbs` and `labor_category`. |
| [`unmapped_people`](#unmapped_people) | List the people whose payroll falls back to their account's `default_wbs`, one row each. |

## Classes

| Class | Summary |
|---|---|
| [`Ledger`](#ledger) | The three raw extracts plus the control totals, read as text, with their hashes. |

## Module constants

- `STD_MONTH_HOURS` = `173.33333333333334`
- `FACT_COLUMNS` = `['fiscal_year', 'fiscal_period', 'period_ord', 'cal_year', 'cal_month', 'is_period13', 'account', 'contract', 'product', 'in_scope', 'object_code', 'eoc', 'w...`
- `WBS_RULES` = `{'row': "the row's own wbs column", 'po_map': 'po_map.csv order -> costs.csv spec WBS', 'team_map': "the person's team_map.csv row", 'unmapped': "the account...`
- `FRAMES` = `('actuals', 'payroll', 'encumbrances', 'control_totals')`
- `UNMAPPED_COLUMNS` = `['person_id', 'reason', 'similar_team_map_id', 'accounts', 'first_period', 'last_period', 'lines', 'hours', 'amount']`

### build_fact_actuals

```python
finrep.ledger.build_fact_actuals(project: 'Project', ledger: 'Ledger', hardware: 'pd.DataFrame | None' = None, salt_file: 'Path | None' = None, explain: 'bool' = False) -> 'tuple[pd.DataFrame, dict[str, pd.DataFrame]]'
```

Map the ledger to `fact_cost` rows of kind `actual` and `encumbrance`.

**Parameters**

- **project** (*Project*): Supplies `object_codes`, `accounts`, `team_map` and `po_map`.
- **ledger** (*Ledger*): From `read_ledger`.
- **hardware** (*pandas.DataFrame, optional*): `finrep.pdmbom.hardware_model` output; gives each spec its WBS and EOC so purchase orders mapped in `po_map` land on the hardware element.
- **salt_file** (*pathlib.Path, optional*): Where the per-project hashing salt lives (default `<project>/data/.salt`, git-ignored).
- **explain** (*bool, optional*): Add a `wbs_rule` column saying how each row got its WBS (see `WBS_RULES`); used by `finrep build --explain-wbs` and check CHK33. Off by default, so `fact_cost.csv` is unchanged.

**Returns**

- **fact** (*pandas.DataFrame*): Columns `FACT_COLUMNS` (plus `wbs_rule` with `explain`). Labor rows are person-keyed (salted hash) and must stay local; every published view aggregates them.
- **warnings** (*dict of str to pandas.DataFrame*): `CHK01` unmapped object codes, `CHK02` unmapped accounts, `CHK04` people not in `team_map`, `CHK18` hardware-WBS encumbrances with no `po_map` spec.

**Notes**

WBS placement, in order of precedence (`WBS_RULES`): the row's own `wbs`
(`_place_nonlabor`), the purchase order's spec WBS, the person's `team_map` row
(`_place_labor`), the account's `default_wbs`. The parts are stacked by
`_assemble`; rows after the as-of month are dropped by `_drop_open_months`.

### filter_accounts

```python
finrep.ledger.filter_accounts(ledger: 'Ledger', accounts: 'list[str]') -> 'tuple[Ledger, pd.DataFrame]'
```

Keep only the listed accounts' rows (`[filter] accounts`) in every frame of a ledger.

**Parameters**

- **ledger** (*Ledger*)
- **accounts** (*list of str*): The Account Numbers to keep.

**Returns**

- **ledger** (*Ledger*): A copy whose four frames (and `purchase_orders`) hold only the listed accounts' rows; `files` is unchanged.
- **left_out** (*pandas.DataFrame*): One row per other account found (check CHK28): `account`, `rows`, and the dollars left out: `actuals`, `payroll` and `encumbrances` (sums of `amount`) and `control` (the account's latest cumulative expense in `control_totals`).

### open_po_lines

```python
finrep.ledger.open_po_lines(po: 'pd.DataFrame | None', as_of_ord: 'int') -> 'pd.DataFrame'
```

Return the PO report lines that make up the open commitments at the as-of (P71).

Lines whose `status` is `open`, posted through the as-of. A line with a fiscal year but no
period is a balance brought forward: an order's net at the start of that year. When there are
such lines, the latest year that has them (not after the as-of) is the starting point: its
brought-forward lines and the lines of that year and later are used, and earlier years' lines,
already summed in those balances, are not (an order closed at the year end has no such line and
drops out). Without them, every open line through the as-of is used.

**Parameters**

- **po** (*pandas.DataFrame or None*): `Ledger.purchase_orders`.
- **as_of_ord** (*int*): `fiscal_year * 100 + fiscal_period` of the as-of.

**Returns**

- **pandas.DataFrame**: The lines, in their original order (empty when `po` is None or empty).

### read_ledger

```python
finrep.ledger.read_ledger(project: 'Project') -> 'Ledger'
```

Read `actuals`, `payroll`, `encumbrances` and `control_totals` for a project.

**Parameters**

- **project** (*Project*)

**Returns**

- **Ledger**: Frames with numeric `amount`/`hours` columns coerced; everything else stays text. `Ledger.files` records each file's SHA-256 and row count.

**Raises**

- **FileNotFoundError**: `actuals` or `payroll` is missing (`encumbrances` and `control_totals` may be absent, giving empty frames).

### sha256

```python
finrep.ledger.sha256(path: 'str | Path') -> 'str'
```

Hex SHA-256 of a file (provenance for every output).

### split_labor

```python
finrep.ledger.split_labor(lab: 'pd.DataFrame', shares: 'pd.DataFrame') -> 'pd.DataFrame'
```

Give each payroll line its person's `team`, `wbs` and `labor_category`.

These come from the person's `team_map` rows.

A person with several rows (decision P69) has each line split across them by `share`:
`amount`
to the cent, with any rounding cent on the largest share so every line still sums to its
original
amount; `hours` and `fte` in proportion. A person with one row keeps the line whole; a
person
with none gets empty `team`/`wbs` (the account's default WBS follows, check CHK04).

**Parameters**

- **lab** (*pandas.DataFrame*): Payroll lines with `person_id`, `amount`, `hours` and `fte`.
- **shares** (*pandas.DataFrame*): From `finrep.config.team_map_shares`.

**Returns**

- **pandas.DataFrame**: `lab` with one row per line and `team_map` row (or one, unmatched), in the original order.

### unmapped_people

```python
finrep.ledger.unmapped_people(payroll: 'pd.DataFrame', team_map: 'pd.DataFrame') -> 'pd.DataFrame'
```

List the people whose payroll falls back to their account's `default_wbs`, one row each.

These are the subjects of warning CHK04.

The join is `build_fact_actuals`'s, through `split_labor`, so the people listed are
exactly the ones CHK04 counts: a `person_id` absent from `team_map`, or present only on
rows with no `wbs`. The table holds raw Employee Ids and is for fixing `team_map` locally:
never write it to `out/` or anywhere git tracks. It holds no names (finrep never reads them,
plan
§9).

**Parameters**

- **payroll** (*pandas.DataFrame*): `Ledger.payroll`: `person_id`, `account`, `fiscal_year`, `fiscal_period`, `hours`, `amount`.
- **team_map** (*pandas.DataFrame*): The `team_map` table, read as text (may be empty).

**Returns**

- **pandas.DataFrame**: Columns `UNMAPPED_COLUMNS`: `reason` is `not in team_map` or `in team_map without a wbs`; `similar_team_map_id` is a `team_map` id that matches once spaces, a trailing `.0` and leading zeros are ignored (the id is mistyped there), else `""`; `accounts` is comma-separated; `first_period` and `last_period` are period ordinals (`fiscal_year * 100 + fiscal_period`); `lines`, `hours` and `amount` are the person's payroll lines and their totals. Sorted by `amount`, largest first.

### Ledger

```python
class finrep.ledger.Ledger(actuals: 'pd.DataFrame', payroll: 'pd.DataFrame', encumbrances: 'pd.DataFrame', control_totals: 'pd.DataFrame', files: 'dict[str, dict]' = <factory>, per_row_sources: 'bool' = False, purchase_orders: 'pd.DataFrame | None' = None) -> None
```

The three raw extracts plus the control totals, read as text, with their hashes.

**Attributes**

- **actuals, payroll, encumbrances, control_totals** (*pandas.DataFrame*)
- **files** (*dict of str to dict*): Provenance: one entry per frame (`file`, `sha256`, `rows`); an adapter may add more.
- **per_row_sources** (*bool*): False (the CSV extracts): every row of a frame comes from the one file in `files`. True: the frames carry their own `src_file`, `src_sheet` and `src_sha256` per row (an adapter that reads several exports per frame, `finrep.ua_analytics`), and `build_fact_actuals` keeps them.
- **purchase_orders** (*pandas.DataFrame or None*): Purchase-order lines with an open/closed `status`, when the accounting data has them (the UA Analytics PO report with an `Encumbrance Flag`): `account`, `po_number`, `vendor`, `object_code`, `status`, `fiscal_year`, `fiscal_period`, `transaction_date`, `available`, `liquidated`. Management information for the open-PO list (`finrep.tables.open_purchase_orders`); never part of cost. None when absent.
