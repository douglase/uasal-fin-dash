# `finrep.risk`

Monte Carlo cost risk on the estimate at completion (P77).

Labor is drawn by WBS element and hardware by spec.

The estimate at completion (9a) is the actuals to date (7c) plus the estimate to complete
(8a + 8b + 8c). This module draws the uncertain part of the estimate to complete many times and
reports the spread of the EAC that results:

- **labor**: each WBS leaf's remaining labor (the salary and fringe forecast rows after the
  as-of month) with a 1σ uncertainty from `labor_risk.csv` (`[risk] labor`) for that element
  or its nearest listed ancestor, else `[risk] labor_uncertainty` (default 20%);
- **hardware**: each pdmbomgen spec's remaining estimate with the `Uncertainty` of
  `costs.csv`, else `[risk] hardware_uncertainty` (default 20%);
- each item carries the indirect cost the `[[indirect]]` rates put on it, so indirect moves
  with its base: in the project total only, since F1's labor and hardware parts are direct cost;
- everything else is held at its point value: actuals, the non-labor forecast and its indirect.

Beside the trials, every curve and table carries the **all-realized** value: each item at its
point plus its stated upside σ+ (the `+` side of its uncertainty), summed with the fixed part. It
is a deterministic bound to read the spread against, not a percentile (P78).

The engine is pdmbomgen's (`bomgen.mc`, design D15): its uncertainty grammar
(`20%`, `+40%/-15%`, `2000`, `+3000/-1000`), its split-normal draws with Best as the
median and 1σ to the 16th and 84th percentiles, its Gaussian copula with one correlation
`rho` (default 0.3), its clipping of draws below zero, its seed. Install it with
`pip install -e ".[pdmbomgen]"`. The same items, seed and number of trials give pdmbomgen's
own numbers.

A dollar uncertainty is allowed only on a WBS leaf; a summary element takes a percentage, which
applies to each leaf under it.

## Functions

| Function | Summary |
|---|---|
| [`eac_risk`](#eac_risk) | Monte Carlo on the estimate at completion, with each draw phased over the months. |
| [`parse_uncertainty`](#parse_uncertainty) | `(sigma_minus, sigma_plus)` in dollars: `bomgen.mc.parse_uncertainty` on `text`. |
| [`published_labor_groups`](#published_labor_groups) | Map each item to the WBS code it is shown under, so no group has under `floor` people. |
| [`read_labor_risk`](#read_labor_risk) | `labor_risk.csv` (`[risk] labor`): `wbs, uncertainty[, note]`, checked. |
| [`risk_issues`](#risk_issues) | Problems with `[risk]` and `labor_risk.csv`, as `(field, message)`. |
| [`risk_items`](#risk_items) | Return the uncertain items (`ITEM_COLUMNS`) and the forecast rows behind them. |
| [`settings`](#settings) | `[risk]` with defaults filled in (see `RISK_DEFAULTS`). |

## Classes

| Class | Summary |
|---|---|
| [`RiskResult`](#riskresult) | What `eac_risk` returns. |

## Module constants

- `HARDWARE_EOCS` = `['SUBCONTRACT', 'MATERIALS', 'EQUIPMENT']`
- `LABOR_EOCS` = `['LABOR_DIRECT', 'FRINGE']`
- `RISK_DEFAULTS` = `{'labor': '', 'labor_uncertainty': '20%', 'hardware_uncertainty': '20%', 'rho': 0.3, 'trials': 50000, 'seed': 0}`
- `LEVELS` = `{'P16': 0.16, 'P50': 0.5, 'P70': 0.7, 'P84': 0.84}`
- `CURVES` = `{'Labor': ['LABOR_DIRECT', 'FRINGE'], 'Hardware': ['SUBCONTRACT', 'MATERIALS', 'EQUIPMENT'], 'Total': None}`
- `ITEM_COLUMNS` = `['kind', 'key', 'wbs', 'title', 'direct', 'point', 'uncertainty', 'source', 'people', 'person_keys']`

### eac_risk

```python
finrep.risk.eac_risk(fact: 'pd.DataFrame', project, hw: 'pd.DataFrame | None' = None) -> 'RiskResult'
```

Monte Carlo on the estimate at completion, with each draw phased over the months.

**Parameters**

- **fact** (*pandas.DataFrame*): `fact_cost` (`finrep.project.read_fact_cost`); labor is person-keyed, so run locally.
- **project** (*Project*): `[risk]` settings, `labor_risk.csv`, `[[indirect]]`, `funding.csv`.
- **hw** (*pandas.DataFrame, optional*): `out/hardware.csv` (spec `uncertainty`); without it every spec takes the default.

**Raises**

- **ValueError**: A `[risk]` setting or `labor_risk.csv` problem (`risk_issues`), or an uncertainty outside pdmbomgen's grammar.

### parse_uncertainty

```python
finrep.risk.parse_uncertainty(text: 'str', best: 'float') -> 'tuple[float, float]'
```

`(sigma_minus, sigma_plus)` in dollars: `bomgen.mc.parse_uncertainty` on `text`.

`text` is never blank here.

**Raises**

- **ValueError**: `text` is empty or outside pdmbomgen's grammar (`bomgen.mc.UncertaintyError` is a `ValueError`).

### published_labor_groups

```python
finrep.risk.published_labor_groups(items: 'pd.DataFrame', project, floor: 'int | None' = None) -> 'pd.Series'
```

Map each item to the WBS code it is shown under, so no group has under `floor` people.

A labor leaf with fewer people in its forecast than `[thresholds] min_cell_headcount` is
shown with its parent, and so on up, until each shown group has enough people (or is the
root). Hardware items keep their spec. Labels are `"<code> <title>"` for labor, and
`"Other labor (<codes>)"` for leaves pooled at the root.

### read_labor_risk

```python
finrep.risk.read_labor_risk(project) -> 'tuple[pd.DataFrame, list[tuple[str, str]]]'
```

`labor_risk.csv` (`[risk] labor`): `wbs, uncertainty[, note]`, checked.

**Returns**

- **table** (*pandas.DataFrame*): `wbs` (normalized), `uncertainty`, `note`; empty when `[risk] labor` is not set.
- **issues** (*list of (str, str)*): A missing file or column, a WBS code not in `wbs.csv`, a code listed twice, an uncertainty outside the grammar, or a dollar uncertainty on a summary element.

### risk_issues

```python
finrep.risk.risk_issues(project) -> 'list[tuple[str, str]]'
```

Problems with `[risk]` and `labor_risk.csv`, as `(field, message)`.

`[risk]` only changes the report, so these are checked when the report runs
(`eac_risk` raises on them), never by `finrep build`.

### risk_items

```python
finrep.risk.risk_items(fact: 'pd.DataFrame', project, hw: 'pd.DataFrame | None' = None) -> 'tuple[pd.DataFrame, pd.DataFrame]'
```

Return the uncertain items (`ITEM_COLUMNS`) and the forecast rows behind them.

Each forecast row is tagged with its item.

One labor item per WBS leaf with labor forecast rows after the as-of month, one hardware
item per pdmbomgen spec with a remainder. `direct` is the item's forecast before indirect;
`point` adds the `[[indirect]]` rows its base attracts, computed once for all items.

### settings

```python
finrep.risk.settings(project) -> 'dict'
```

`[risk]` with defaults filled in (see `RISK_DEFAULTS`).

### RiskResult

```python
class finrep.risk.RiskResult(items: 'pd.DataFrame', draws: 'np.ndarray', fixed: 'float', eac_point: 'float', budget: 'float', funding: 'float | None', settings: 'dict' = <factory>, months: 'list' = <factory>, as_of_month: 'str' = '', profile: 'np.ndarray | None' = None, direct_profile: 'np.ndarray | None' = None, fixed_curve: 'dict' = <factory>) -> None
```

What `eac_risk` returns.

**Attributes**

- **items** (*pandas.DataFrame*): `ITEM_COLUMNS` plus `sigma_minus`, `sigma_plus` (dollars, on `point`) and `share` (the item's share of the EAC's variance, pdmbomgen's measure; shares sum to 1). `person_keys` is for `published_labor_groups` and is never published.
- **draws** (*numpy.ndarray*): `(trials, items)` draws of each item's `point`, from `bomgen.mc.simulate`.
- **fixed** (*float*): The part of the EAC held at its point value.
- **eac_point, budget** (*float*): 9a and 9b.
- **funding** (*float or None*): Total of `funding.csv`; None when there is none.
- **settings** (*dict*): `trials`, `rho`, `seed` and the default uncertainties used.
- **months** (*list of str*): The project's months, the columns of the profiles.
- **as_of_month** (*str*): The as-of month's label.
- **profile, direct_profile** (*numpy.ndarray*): `(items, months)`: each item's point forecast by month, with and without its indirect.
- **fixed_curve** (*dict of str to numpy.ndarray*): Per `CURVES` entry, by month: what every trial has in common (the actuals to the as-of month and the forecast not drawn).

#### RiskResult.bands

```python
bands(self, curve: 'str' = 'Total') -> 'pd.DataFrame'
```

By month: a curve's point cumulative cost, its P16, P50, P84 and all-realized cost.

The percentiles are over all trials; `realized` is `realized` (P78).

#### RiskResult.confidence

```python
confidence(self, amount: 'float') -> 'float'
```

Share of trials in which the EAC is at or below `amount`.

#### RiskResult.cumulative

```python
cumulative(self, curve: 'str' = 'Total', trials: 'np.ndarray | slice' = slice(None, None, None)) -> 'np.ndarray'
```

`(trials, months)` cumulative cost per trial of one `CURVES` entry.

Each item's draw scales its whole monthly profile (a labor element drawn 20% high costs
20% more in every remaining month). `Labor` and `Hardware` scale the direct profiles
of their items; `Total` scales every item with its indirect, and ends at `eac`.

#### RiskResult.groups

```python
groups(self, by: 'pd.Series') -> 'pd.DataFrame'
```

Point, percentiles, all-realized value and variance share of the items by a grouping.

`by` holds one label per item; `realized` is the group's `Σ (point + sigma_plus)`.

#### RiskResult.realized

```python
realized(self, curve: 'str' = 'Total') -> 'np.ndarray'
```

By month: the cumulative cost of one `CURVES` entry with every upside realized.

Each item's monthly profile is scaled by `realized_factor`, as a trial scales it by
its draw; `Total` ends at `eac_realized`.

#### RiskResult.spaghetti

```python
spaghetti(self, curves: 'list[str]' = ('Labor', 'Hardware', 'Total'), n: 'int' = 100, seed: 'int' = 1) -> 'pd.DataFrame'
```

Long table (`curve, trial, month, usd`) of `n` trials' cumulative curves.

The same trials are picked for every curve.

#### RiskResult.summary

```python
summary(self) -> 'pd.DataFrame'
```

Point value, percentiles, mean and all-realized value of the ETCs and of the EAC.

Rows: the labor and hardware ETCs (the uncertain items), the part held at its point
value, and the estimate at completion. `realized` is each row with every upside
realized (P78).

#### Properties of RiskResult

- `eac`: The EAC in each trial.
- `eac_realized`: The EAC with every uncertainty realized at its stated upside (P78).  `fixed + Σ (point + sigma_plus)`; a bound to read the trials against, not a percentile.
- `realized_factor`: Per item, `(point + sigma_plus) / point`: its cost with its stated upside realized.  An item with a zero point value keeps the factor 1 (nothing to scale).
