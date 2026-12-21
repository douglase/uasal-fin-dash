# `finrep.tables`

Report tables T1-T8 as pure pandas builders (plan §2.1).

Every builder takes the assembled, rolled-up `fact_cost` and the `finrep.config.Project`
and returns a DataFrame, so the notebooks stay thin and the tables are unit-testable. NF 533
column letters are kept in the headers as a traceability aid (decision P1), and T1 and T2 carry the
form's
columns 7 to 10 with the form's definitions (decision P73; each column's trace is in
`finrep.model`).
`nf533m` gives T2 with the form's printed headings, in whole dollars.

| Table | Content | NF 533 analog |
|---|---|---|
| T1 | by element of cost: 7a 7b 7c 7d 8a 8b 8c 9a 9b 10 (10: unfilled | 533M |
|  | orders, management information only) |  |
| T2 | the same by WBS at the `report_in_t2` depth | 533M detail |
|  | (`nf533m`: the same rows as the form, columns 6-10) | 533M as printed |
| T3 | time-phased ETC: 3 months, 3 quarters, fiscal years, balance | 533Q analog |
| T4 | workforce by team: headcount, FTE, $ (history + forecast), | H lines |
|  | small-cell suppression applied before publication |  |
| T5 | hardware by pdmbomgen spec: WBS, Best, maturity, actual, | material detail |
|  | encumbered, remaining, need-by |  |
| T6 | variances breaching the thresholds, blank narrative cells | emarks |
| T7 | reconciliation: baseline -> authorized changes -> budget -> EAC | §3.6.4 Fig. 2 |
| T8 | data-quality ledger (every check) | — |

## Functions

| Function | Summary |
|---|---|
| [`cum_by_wbs`](#cum_by_wbs) | Cumulative cost per leaf WBS element and month. |
| [`eac_by_fy`](#eac_by_fy) | Actuals through the as-of month plus forecast beyond it, per reporting fiscal year. |
| [`funding_by_month`](#funding_by_month) | Return the funding available, by the month each `funding.csv` row becomes available. |
| [`funding_runway`](#funding_runway) | Set cumulative cost against cumulative funding month by month, and find where it runs out. |
| [`monthly_series`](#monthly_series) | Per-month actual, forecast and plan totals with cumulative columns (F1 and F2 inputs). |
| [`nf533m`](#nf533m) | T2 laid out as NASA Form 533M (SEP 11), columns 6 to 10, in whole dollars. |
| [`open_encumbrances`](#open_encumbrances) | Σ encumbrance transactions through the as-of month = open commitments (T1 footer, F7). |
| [`open_purchase_orders`](#open_purchase_orders) | Open purchase orders at the as-of: one row per order. |
| [`part_of`](#part_of) | Map an `eoc` column onto the `PARTS` labels. |
| [`parts_by_pay_period`](#parts_by_pay_period) | Actual cost per part of cost in each of the last pay periods, by transaction date. |
| [`parts_month`](#parts_month) | Return the S-curve's values as a table: NF 533 columns per part of cost for the as-of month. |
| [`pay_period_label`](#pay_period_label) | `Nov 13 – Nov 26, 1971` for a `(first_day, last_day)` pair. |
| [`runway_notes`](#runway_notes) | Return the runway in words, for the cost report: its tile, decision line and paragraph. |
| [`signed_usd`](#signed_usd) | Format a change in whole dollars with its sign: `+$1,485` or `−$310`. |
| [`t1`](#t1) | T1: NF 533M columns by element of cost, in `EOC_ORDER`, with a `TOTAL` row. |
| [`t2`](#t2) | T2: NF 533M columns by WBS at the `report_in_t2` depth, in WBS code order, with titles. |
| [`t3`](#t3) | T3: time-phased ETC by element of cost (NF 533Q analog). |
| [`t4`](#t4) | T4: workforce by team in the as-of month and cumulative, publication-safe (suppressed $). |
| [`t5`](#t5) | T5: hardware by pdmbomgen spec. |
| [`t6`](#t6) | T6: T2 rows breaching the variance thresholds, with WBS titles and narrative cells. |
| [`t7`](#t7) | T7: reconciliation of changes. |
| [`t8`](#t8) | T8: the data-quality ledger from `checks.json`. |
| [`top_expenses`](#top_expenses) | Return the `n` largest expense lines in a window, with payroll rolled up per team. |
| [`top_wbs`](#top_wbs) | Leaf WBS codes that together make up at least `share` of the EAC, largest first. |
| [`variance_by_month`](#variance_by_month) | Cumulative variance against plan per work element (`report_in_t2` depth) and month. |
| [`wbs_budget`](#wbs_budget) | Return the budget by WBS: every element of `wbs.csv`, leaf costs rolled up to ancestors. |
| [`workforce`](#workforce) | Long workforce table by team and month: headcount, FTE-months and labor $. |

## Module constants

- `CENT` = `0.005`
- `EOC_ORDER` = `['LABOR_DIRECT', 'FRINGE', 'INDIRECT', 'SUBCONTRACT', 'MATERIALS', 'EQUIPMENT', 'TRAVEL', 'OTHER_DIRECT']`
- `LABOR_EOCS` = `['LABOR_DIRECT', 'FRINGE']`
- `HARDWARE_EOCS` = `['SUBCONTRACT', 'MATERIALS', 'EQUIPMENT']`
- `INDIRECT_EOCS` = `['INDIRECT']`
- `TRAVEL_EOCS` = `['TRAVEL']`
- `OTHER_EOCS` = `['OTHER_DIRECT']`
- `PARTS` = `[('Labor', ['LABOR_DIRECT', 'FRINGE']), ('Hardware', ['SUBCONTRACT', 'MATERIALS', 'EQUIPMENT']), ('Indirect', ['INDIRECT']), ('Travel', ['TRAVEL']), ('Other ...`
- `EOC_LABEL` = `{'LABOR_DIRECT': 'Direct labor', 'FRINGE': 'Fringe (leave & benefits)', 'INDIRECT': 'Indirect (overhead, G&A)', 'SUBCONTRACT': 'Subcontracts', 'MATERIALS': '...`
- `OPEN_PO_COLUMNS` = `['account', 'po_number', 'vendor', 'object_codes', 'available', 'fa_available', 'liquidated', 'last_transaction', 'lines']`
- `NF533M_COLUMNS` = `[('7. COST INCURRED/HOURS WORKED', 'DURING MONTH', 'ACTUAL a.'), ('7. COST INCURRED/HOURS WORKED', 'DURING MONTH', 'PLANNED b.'), ('7. COST INCURRED/HOURS WO...`
- `RUNWAY_COLUMNS` = `['period_ord', 'month', 'funding', 'cum_funding', 'cum_cost', 'cum_run_rate', 'gap']`
- `VARIANCE_COLUMNS` = `['wbs', 'label', 'period_ord', 'month', 'phase', 'cum_plan', 'cum_cost', 'variance', 'budget', 'variance_pct']`

### cum_by_wbs

```python
finrep.tables.cum_by_wbs(fact: 'pd.DataFrame', project: 'Project') -> 'pd.DataFrame'
```

Cumulative cost per leaf WBS element and month.

Actual through the as-of month, forecast after it.

**Returns**

- **pandas.DataFrame**: `wbs, title, period_ord, month, phase, cum` with the as-of month repeated in the `forecast` phase so the two halves join.

### eac_by_fy

```python
finrep.tables.eac_by_fy(fact: 'pd.DataFrame', project: 'Project') -> 'pd.Series'
```

Actuals through the as-of month plus forecast beyond it, per reporting fiscal year.

### funding_by_month

```python
finrep.tables.funding_by_month(project: 'Project') -> 'tuple[pd.DataFrame, float]'
```

Return the funding available, by the month each `funding.csv` row becomes available.

A row lands in its `available_from` month (`YYYY-MM`, an optional column) or, without
one, in the first month of its reporting fiscal year. A row available before `period_start`
lands in the first month.

**Returns**

- **monthly** (*pandas.DataFrame*): `period_ord, month, funding, cum_funding` for every month of the project.
- **later** (*float*): The funding that becomes available only after `period_end`, left out of `monthly`.

### funding_runway

```python
finrep.tables.funding_runway(fact: 'pd.DataFrame', project: 'Project') -> 'tuple[pd.DataFrame, dict]'
```

Set cumulative cost against cumulative funding month by month, and find where it runs out.

Two cost lines are compared with the funding of `funding_by_month`: the report's own
(actual through the as-of month, the forecast after it) and the **run rate**, the average
total cost of the last `[forecast] run_rate_months` closed months (3 unless set) held every
month after the as-of month. Open purchase orders are not cost and are not counted.

**Returns**

- **monthly** (*pandas.DataFrame*): `RUNWAY_COLUMNS`. `cum_run_rate` is NaN before the as-of month, and `gap` is `cum_cost − cum_funding` where positive, else 0.
- **summary** (*dict*): `short_month`: the first month cumulative cost exceeds cumulative funding (`""` when it never does); `funded_through`: the month before it, else the project's last month; `rr_short_month`: the same first month at the run rate; `run_rate` (USD a month) and `run_rate_months`; `funding_later`: funding available only after `period_end`.

### monthly_series

```python
finrep.tables.monthly_series(fact: 'pd.DataFrame', project: 'Project') -> 'pd.DataFrame'
```

Per-month actual, forecast and plan totals with cumulative columns (F1 and F2 inputs).

**Returns**

- **pandas.DataFrame**: `period_ord, month, actual, forecast, plan, cum_actual, cum_plan, cum_eac, cum_labor, cum_hardware, cum_indirect, cum_travel, cum_other` where `cum_eac` continues the actual curve with the forecast after the as-of month, and the five `cum_*` part columns (`LABOR_EOCS`, `HARDWARE_EOCS`, `INDIRECT_EOCS`, `TRAVEL_EOCS`, `OTHER_EOCS`) are the same actual-then-forecast cumulation per group of elements; they partition every element of cost, so they sum to `cum_eac`.

### nf533m

```python
finrep.tables.nf533m(fact: 'pd.DataFrame', project: 'Project', by: 'str' = 't2_wbs') -> 'tuple[pd.DataFrame, dict]'
```

T2 laid out as NASA Form 533M (SEP 11), columns 6 to 10, in whole dollars.

The same figures as `finrep.model.columns_533` (T2), with the form's three-level column
headings and its whole-dollar amounts.

**Parameters**

- **fact** (*pandas.DataFrame*)
- **project** (*Project*)
- **by** (*str, optional*): Reporting category column (default `t2_wbs`, the `report_in_t2` depth).

**Returns**

- **table** (*pandas.DataFrame*): Index `6. REPORTING CATEGORY` (`<wbs> <title>`, then `TOTAL`); three-level columns `NF533M_COLUMNS`; whole dollars, each row's 9a and the `TOTAL` row summed from the rounded figures (so they may differ from T1 by a few dollars).
- **periods** (*dict*): `{"8a": label, "8b": label}`: the months columns 8a and 8b cover.

### open_encumbrances

```python
finrep.tables.open_encumbrances(fact: 'pd.DataFrame', project: 'Project') -> 'float'
```

Σ encumbrance transactions through the as-of month = open commitments (T1 footer, F7).

### open_purchase_orders

```python
finrep.tables.open_purchase_orders(po: 'pd.DataFrame | None', project: 'Project') -> 'pd.DataFrame'
```

Open purchase orders at the as-of: one row per order.

The PO report gives an order one line per object code, and its F&A encumbrance lines under the
same PO number with the vendor `ICR Encumbrance PO <number>`; they are one order here, the
F&A part shown apart. Lines with no PO number (`-`, such as F&A on a labor pre-encumbrance,
`ICR Encumbrance LLPE <document>`) are one row per document.

**Parameters**

- **po** (*pandas.DataFrame or None*): `finrep.ledger.Ledger.purchase_orders`.
- **project** (*Project*): `as_of_ord`, and `indirect` for the F&A object codes.

**Returns**

- **pandas.DataFrame**: `OPEN_PO_COLUMNS`, largest `available` first: the lines of `finrep.ledger.open_po_lines` (open, through the as-of, from the latest balances brought forward on) summed per order. `vendor` is that of the order's largest line that is not F&A; `object_codes` lists every object code; `fa_available` is the part of `available` on the `[[indirect]]` object codes. Empty when `po` is None.

### part_of

```python
finrep.tables.part_of(eoc: 'pd.Series') -> 'pd.Series'
```

Map an `eoc` column onto the `PARTS` labels.

### parts_by_pay_period

```python
finrep.tables.parts_by_pay_period(fact: 'pd.DataFrame', project: 'Project', periods=None) -> 'pd.DataFrame'
```

Actual cost per part of cost in each of the last pay periods, by transaction date.

A line belongs to the pay period that contains its `post_date` (for payroll, the pay date);
lines without a date are counted in an `undated` column so the table still reconciles to
the ledger. Pay periods straddle months, so these columns are *meant* to differ from
`parts_month`: that is the comparison a reader makes against a payroll system that
reports by pay period.

**Returns**

- **pandas.DataFrame**: Indexed by part (then `TOTAL`), one column per period labelled by `pay_period_label`, then `all periods` (their sum) and `undated in window` (lines inside the window's months that carry no date).

### parts_month

```python
finrep.tables.parts_month(fact: 'pd.DataFrame', project: 'Project') -> 'pd.DataFrame'
```

Return the S-curve's values as a table: NF 533 columns per part of cost for the as-of month.

**Returns**

- **pandas.DataFrame**: Indexed by part (`PARTS` order, then `TOTAL`) with `7a` (this month's actual), `7b` (this month's plan), `7c` (cumulative actual: where each F1 curve stands at the as-of month), `7d` (cumulative plan), `8a`-`8c`, `9a` (EAC: where each curve ends), `9b` (budget) and `10`, as `finrep.model.columns_533`. The `TOTAL` row equals T1's.

### pay_period_label

```python
finrep.tables.pay_period_label(start, end) -> 'str'
```

`Nov 13 – Nov 26, 1971` for a `(first_day, last_day)` pair.

### runway_notes

```python
finrep.tables.runway_notes(runway: 'pd.DataFrame', summary: 'dict') -> 'dict'
```

Return the runway in words, for the cost report: its tile, decision line and paragraph.

**Returns**

- **dict**: `tile`: the *Funded through* tile's `(value, note)`; `decision`: the line for *Decisions requested*, `""` when the forecast stays within the funding; `text`: the paragraph under F18.

### signed_usd

```python
finrep.tables.signed_usd(value: 'float') -> 'str'
```

Format a change in whole dollars with its sign: `+$1,485` or `−$310`.

### t1

```python
finrep.tables.t1(fact: 'pd.DataFrame', project: 'Project') -> 'pd.DataFrame'
```

T1: NF 533M columns by element of cost, in `EOC_ORDER`, with a `TOTAL` row.

### t2

```python
finrep.tables.t2(fact: 'pd.DataFrame', project: 'Project') -> 'pd.DataFrame'
```

T2: NF 533M columns by WBS at the `report_in_t2` depth, in WBS code order, with titles.

### t3

```python
finrep.tables.t3(fact: 'pd.DataFrame', project: 'Project') -> 'pd.DataFrame'
```

T3: time-phased ETC by element of cost (NF 533Q analog).

### t4

```python
finrep.tables.t4(fact: 'pd.DataFrame', project: 'Project') -> 'pd.DataFrame'
```

T4: workforce by team in the as-of month and cumulative, publication-safe (suppressed $).

### t5

```python
finrep.tables.t5(hw_status: 'pd.DataFrame') -> 'pd.DataFrame'
```

T5: hardware by pdmbomgen spec.

Columns: WBS, Best, maturity, actual, encumbered, remaining, need-by, in BOM.

### t6

```python
finrep.tables.t6(t2_table: 'pd.DataFrame', project: 'Project') -> 'pd.DataFrame'
```

T6: T2 rows breaching the variance thresholds, with WBS titles and narrative cells.

The `cause`, `impact` and `corrective_action` columns are filled from the project's
`narratives.csv` (keyed by `wbs` and `variance` in {`month`, `cumulative`,
`at completion`}); a breach with no narrative row stays blank, which is the signal that the
project manager still owes an explanation (NPR 9501.2 §3.6.1).

### t7

```python
finrep.tables.t7(fact: 'pd.DataFrame', changes: 'pd.DataFrame', project: 'Project') -> 'tuple[pd.DataFrame, pd.DataFrame]'
```

T7: reconciliation of changes.

Baseline -> authorized changes -> current budget -> EAC -> VAC.

**Returns**

- **recon** (*pandas.DataFrame*): Two columns (`item`, `amount`) in reading order.
- **changes** (*pandas.DataFrame*): Change requests summarized by `change_id` and `status` with their totals.

### t8

```python
finrep.tables.t8(checks: 'list[dict]') -> 'pd.DataFrame'
```

T8: the data-quality ledger from `checks.json`.

### top_expenses

```python
finrep.tables.top_expenses(fact: 'pd.DataFrame', project: 'Project', start=None, end=None, n: 'int' = 5, period_ord: 'int | None' = None) -> 'pd.DataFrame'
```

Return the `n` largest expense lines in a window, with payroll rolled up per team.

Non-labor lines are listed as posted (date, vendor, description, element of cost, work
element). Payroll is never listed per person: salary and fringe are summed per team over
the window and compete as one line each, `Payroll: <team> (k people)`; a team under the
privacy floor (`[thresholds] min_cell_headcount`) is merged into `Payroll: other teams`.

**Parameters**

- **start, end** (*datetime.date, optional*): Transaction-date window (a pay period). Lines without a date are excluded.
- **period_ord** (*int, optional*): Instead of a date window, an accounting month (`fiscal_year * 100 + fiscal_period`).

### top_wbs

```python
finrep.tables.top_wbs(budget: 'pd.DataFrame', share: 'float' = 0.8, cap: 'int' = 8) -> 'list[str]'
```

Leaf WBS codes that together make up at least `share` of the EAC, largest first.

At most `cap` codes.

### variance_by_month

```python
finrep.tables.variance_by_month(fact: 'pd.DataFrame', project: 'Project') -> 'pd.DataFrame'
```

Cumulative variance against plan per work element (`report_in_t2` depth) and month.

The heat map F19's data. Cost is actual through the as-of month and the forecast after it, so
the last month's variance is the variance at completion (9b − 9a).

**Returns**

- **pandas.DataFrame**: `VARIANCE_COLUMNS`, in WBS code order, then month. `label` is the code and its title; `variance` is `cum_plan − cum_cost` (negative = over plan, the sign of VAC); `budget` is the element's 9b and `variance_pct` the variance as a percentage of it, NaN for an element with no budget.

### wbs_budget

```python
finrep.tables.wbs_budget(fact: 'pd.DataFrame', project: 'Project') -> 'pd.DataFrame'
```

Return the budget by WBS: every element of `wbs.csv`, leaf costs rolled up to ancestors.

**Parameters**

- **fact** (*pandas.DataFrame*): Assembled `fact_cost` (actuals, forecasts, plans).
- **project** (*Project*)

**Returns**

- **pandas.DataFrame**: One row per WBS element in code order: `wbs, level, title, active, chargeable, budget` (baseline + authorized changes), `actual` (7c), `etc` (8a + 8b + 8c), `eac` (9a), `vac`, `share` (of the project EAC) and `leaf` (bool). Summary rows are sums of their descendants, so every level adds to the project total (rule R1 by construction).

### workforce

```python
finrep.tables.workforce(fact: 'pd.DataFrame', project: 'Project') -> 'pd.DataFrame'
```

Long workforce table by team and month: headcount, FTE-months and labor $.

History and forecast.

**Returns**

- **pandas.DataFrame**: `team, period_ord, month, kind, headcount, fte, labor_usd, published_usd` where `published_usd` is `labor_usd` with primary **and** complementary small-cell suppression (`finrep.privacy.suppress`) at `min_cell_headcount`; `headcount` under the floor is reported as `<n`.
