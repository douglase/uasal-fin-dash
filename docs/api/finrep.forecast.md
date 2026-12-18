# `finrep.forecast`

Estimate-to-complete and plan rows (plan §6.1, §6.3, §3.11; milestones M5-M6).

Everything here returns `fact_cost`-shaped rows so that the single long table stays the
only source for every report view (decision P2):

* `kind='forecast'` rows: labor (`labor_fcst`), non-labor (`nonlabor_fcst`), hardware
  from pdmbomgen (`hw_fcst`, see `finrep.pdmbom`) and indirect (`indirect_fcst`).
* `kind='plan'` rows: the frozen baseline (`baseline`) and *authorized* changes
  (`change`). `planned = baseline + authorized changes`, never the forecast
  (NPR 9501.2 §3.5.1(7)).

Forecast rows at or before the as-of period are dropped with warning CHK13: actuals win.

## Functions

| Function | Summary |
|---|---|
| [`funding_by_fy`](#funding_by_fy) | `funding.csv` with numeric `amount_available` summed per fiscal year. |
| [`indirect_etc`](#indirect_etc) | Apply each `[[indirect]]` rate to the forecast rows in its base, per WBS and period. |
| [`labor_etc`](#labor_etc) | Labor ETC: `cost = fte x monthly rate` per `labor_forecast` row after the as-of month. |
| [`labor_run_rate`](#labor_run_rate) | Labor ETC as the run rate: the last closed months' average labor, monthly to `period_end`. |
| [`nonlabor_etc`](#nonlabor_etc) | Non-labor ETC rows as entered in `nonlabor_forecast` (travel, services, materials...). |
| [`plan_rows`](#plan_rows) | Baseline plus *authorized* changes as `kind='plan'` rows, and the full changes log. |
| [`run_rate_window`](#run_rate_window) | Return the closed months the run rate averages. |
| [`trailing_rates`](#trailing_rates) | Return the loaded $/FTE-month per person over the last `months` closed periods. |

## Module constants

- `FORECAST_COLS` = `['fiscal_year', 'fiscal_period', 'account', 'object_code', 'eoc', 'wbs', 'team', 'person_key', 'labor_category', 'source', 'kind', 'amount', 'fte', 'hours', ...`

### funding_by_fy

```python
finrep.forecast.funding_by_fy(project: 'Project') -> 'pd.DataFrame'
```

`funding.csv` with numeric `amount_available` summed per fiscal year.

### indirect_etc

```python
finrep.forecast.indirect_etc(project: 'Project', direct: 'pd.DataFrame') -> 'pd.DataFrame'
```

Apply each `[[indirect]]` rate to the forecast rows in its base, per WBS and period.

**Parameters**

- **project** (*Project*): `[[indirect]]` entries: `object_code, name, rate, base` (list of EOCs).
- **direct** (*pandas.DataFrame*): Forecast rows (labor, non-labor, hardware) to apply the rates to.

**Returns**

- **pandas.DataFrame**: `INDIRECT` forecast rows (`source='indirect_fcst'`), one per (rate, WBS, period).

### labor_etc

```python
finrep.forecast.labor_etc(project: 'Project', fact_actuals: 'pd.DataFrame', salt_fn=None) -> 'tuple[pd.DataFrame, dict]'
```

Labor ETC: `cost = fte x monthly rate` per `labor_forecast` row after the as-of month.

Named people use their trailing three-month actual rate when they have one (warning CHK11
lists those that fell back to the `rates` table); to-be-hired IDs (`TBH-*`) always use
`rates` by `labor_category` and fiscal year. Fringe is added as separate `FRINGE`
rows at the matching fringe rate.

**Parameters**

- **project** (*Project*)
- **fact_actuals** (*pandas.DataFrame*): `fact_cost` actuals (for trailing rates).
- **salt_fn** (*callable, optional*): `person_id -> person_key` (the ledger adapter's hash); identity when omitted.

**Returns**

- **rows** (*pandas.DataFrame*): Forecast rows (`source='labor_fcst'`) with `fte` on salary rows.
- **warnings** (*dict*): `CHK11` (rate fallback) and `CHK13` (forecast rows in closed periods, ignored).

### labor_run_rate

```python
finrep.forecast.labor_run_rate(project: 'Project', fact_actuals: 'pd.DataFrame') -> 'tuple[pd.DataFrame, pd.DataFrame]'
```

Labor ETC as the run rate: the last closed months' average labor, monthly to `period_end`.

Used instead of `labor_etc` when `[forecast] labor = "run_rate"`;
`labor_forecast.csv`
and `rates.csv` are then not used for the forecast (check CHK32 gives the detailed total for
comparison when they rate). Every payroll line in the window (salary and ERE, each
on the account, WBS, team and labor category it was booked to, split people included) is
summed and divided by the number of months in the window, so a month with no charges counts as
zero, and someone paid in only part of the window carries on at that share; that average is
repeated in each month after the as-of through `period_end`. FTE and
hours are averaged the same way, so the workforce forecast (T4) holds too. Indirect cost is
applied afterwards by `indirect_etc`, as for the detailed forecast.

**Parameters**

- **project** (*Project*): `[forecast] run_rate_months` (default 3), `as_of` and `period_end`.
- **fact_actuals** (*pandas.DataFrame*): `fact_cost` actuals; labor is the rows with a `person_key`.

**Returns**

- **rows** (*pandas.DataFrame*): Forecast rows (`source='labor_fcst'`), one per person, account, WBS, element of cost and month to come, with the run rate's `amount`, `fte` and `hours`.
- **window** (*pandas.DataFrame*): The averaged months: `month`, `labor` (`LABOR_DIRECT`), `fringe` (`FRINGE` and any other element of cost on payroll lines), `fte`: the receipt for check CHK32.

### nonlabor_etc

```python
finrep.forecast.nonlabor_etc(project: 'Project') -> 'tuple[pd.DataFrame, dict]'
```

Non-labor ETC rows as entered in `nonlabor_forecast` (travel, services, materials...).

### plan_rows

```python
finrep.forecast.plan_rows(project: 'Project') -> 'tuple[pd.DataFrame, pd.DataFrame]'
```

Baseline plus *authorized* changes as `kind='plan'` rows, and the full changes log.

**Returns**

- **plan** (*pandas.DataFrame*): `source='baseline'` rows from `baseline.csv` and `source='change'` rows for changes with `status == 'authorized'`.
- **changes** (*pandas.DataFrame*): Every change row with `fiscal_year`/`fiscal_period` and a numeric `delta` (for T7: negotiated and under-consideration changes are listed, not planned).

### run_rate_window

```python
finrep.forecast.run_rate_window(project: 'Project') -> 'list[tuple[int, int]]'
```

Return the closed months the run rate averages.

The last `[forecast] run_rate_months` project months up to the as-of month.

### trailing_rates

```python
finrep.forecast.trailing_rates(fact: 'pd.DataFrame', as_of_ord: 'int', months: 'int' = 3) -> 'pd.DataFrame'
```

Return the loaded $/FTE-month per person over the last `months` closed periods.

This is `labor_rate_method = trailing_3mo`.

**Parameters**

- **fact** (*pandas.DataFrame*): Actuals with `person_key`, `salary_or_ere`, `amount`, `fte`, `period_ord`.
- **as_of_ord** (*int*)
- **months** (*int, optional*)

**Returns**

- **pandas.DataFrame**: Index `person_key`; columns `salary_rate` (salary $ per FTE-month) and `fringe_rate` (ERE $ / salary $). People with zero charged FTE in the window are omitted.
