# `finrep.figures`

Figures F1-F15 as Vega-Altair charts (plan §2.2), following the dataviz method.

Conventions (from the dataviz skill's reference palette, validated for colour-vision deficiency):
one axis per chart (never a dual axis); categorical hues assigned in **fixed slots** (an element
of cost keeps its colour whatever else is on screen); 2 px lines; ≥ 8 px markers with a surface
ring; bars ≤ 24 px with a 2 px surface gap; recessive hairline grid; a legend whenever two or
more series share a chart; and a table beside every chart in the notebooks (relief rule).

All functions return an `altair.Chart` (or a layered/concatenated chart). The notebooks
render them offline through `vega_bundle_html` and `embed_html`.

## Functions

| Function | Summary |
|---|---|
| [`embed_html`](#embed_html) | Return a `<div>` and a module script rendering `chart` as SVG via the inlined bundle. |
| [`f10_spaghetti`](#f10_spaghetti) | F10: every leaf WBS element's cumulative cost as a thin, slightly transparent line. |
| [`f11_wbs_cost`](#f11_wbs_cost) | F11: T2 as labelled bars, one per WBS element in code order. |
| [`f12_risk_spaghetti`](#f12_risk_spaghetti) | F12/F13: cumulative cost per Monte Carlo trial, one thin line per trial and curve. |
| [`f14_eac_distribution`](#f14_eac_distribution) | F14: the estimate at completion over all trials as a cumulative probability. |
| [`f15_risk_ranges`](#f15_risk_ranges) | F15: each labor WBS group and hardware spec's risk range, ordered by variance share. |
| [`f1_scurve`](#f1_scurve) | F1: cumulative S-curve of the total, with its five parts beneath it. |
| [`f2_monthly_eoc`](#f2_monthly_eoc) | F2: monthly cost by element of cost. |
| [`f3_overall`](#f3_overall) | F3: all teams together: FTE-months charged and headcount by month. |
| [`f4_teams`](#f4_teams) | F4: FTE-months charged per team, every team on one full-width chart. |
| [`f5_hardware`](#f5_hardware) | F5: hardware remaining estimate by spec, coloured by estimate maturity. |
| [`f6_funding`](#f6_funding) | F6: EAC by fiscal year against funding available, as paired bars (one axis). |
| [`f7_encumbrances`](#f7_encumbrances) | F7: open purchase-order commitments over time. |
| [`f8_variance_drivers`](#f8_variance_drivers) | F8: the WBS rows with the largest variance at completion, in diverging colour. |
| [`f9_top_wbs`](#f9_top_wbs) | F9: cumulative cost of the WBS elements that make up most of the EAC, one line each. |
| [`month_axis`](#month_axis) | Return an ordinal month axis labelling only quarter starts, so 27 months never collide. |
| [`theme`](#theme) | Apply the recessive chrome every figure shares (grid, axes, legend, title). |
| [`vega_bundle_html`](#vega_bundle_html) | `<script>` tag inlining the vega-embed bundle so the exported HTML works offline. |

## Module constants

- `EOC_LABEL` = `{'LABOR_DIRECT': 'Direct labor', 'FRINGE': 'Fringe (leave & benefits)', 'INDIRECT': 'Indirect (overhead, G&A)', 'SUBCONTRACT': 'Subcontracts', 'MATERIALS': '...`
- `EOC_ORDER` = `['LABOR_DIRECT', 'FRINGE', 'INDIRECT', 'SUBCONTRACT', 'MATERIALS', 'EQUIPMENT', 'TRAVEL', 'OTHER_DIRECT']`
- `PALETTE` = `['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647']`
- `INK` = `'#191919'`
- `INK2` = `'#666666'`
- `GRID` = `'#e6e8eb'`
- `MUTED` = `'#b8bcc2'`
- `EOC_COLOR` = `{'LABOR_DIRECT': '#257de0', 'FRINGE': '#f47230', 'INDIRECT': '#00b894', 'SUBCONTRACT': '#f2a600', 'MATERIALS': '#ee7fac', 'EQUIPMENT': '#008a17', 'TRAVEL': '...`
- `MATURITY_COLOR` = `{'Quote': '#257de0', 'ROM': '#00b894', 'WAG': '#f2a600', 'uncosted': '#b8bcc2'}`
- `RISK_COLOR` = `{'Labor': '#6a4ce2', 'Hardware': '#f2a600', 'Total': '#257de0'}`
- `REALIZED_COLOR` = `{'Labor': '#4c37a3', 'Hardware': '#ae7800', 'Total': '#1b5aa1'}`

### embed_html

```python
finrep.figures.embed_html(chart, name: 'str') -> 'str'
```

Return a `<div>` and a module script rendering `chart` as SVG via the inlined bundle.

### f10_spaghetti

```python
finrep.figures.f10_spaghetti(cum: 'pd.DataFrame', project, order: 'list[str]')
```

F10: every leaf WBS element's cumulative cost as a thin, slightly transparent line.

Hover for the name.

### f11_wbs_cost

```python
finrep.figures.f11_wbs_cost(t2_table: 'pd.DataFrame')
```

F11: T2 as labelled bars, one per WBS element in code order.

Each bar stacks spent to date (7c) and estimate to complete (8a + 8b + 8c), so its length is
the EAC (9a), labelled at its end; a tick marks the budget (9b).

**Parameters**

- **t2_table** (*pandas.DataFrame*): `finrep.tables.t2` output (the `TOTAL` row is left out; elements with no cost and no budget are not drawn).

### f12_risk_spaghetti

```python
finrep.figures.f12_risk_spaghetti(spag: 'pd.DataFrame', bands: 'dict[str, pd.DataFrame]', months: 'list[str]', as_of_month: 'str', rules: 'dict[str, float] | None' = None, title: 'str' = '', number: 'str' = 'F12')
```

F12/F13: cumulative cost per Monte Carlo trial, one thin line per trial and curve.

The point estimate is drawn bold; the all-realized curve (every uncertainty at its stated
upside, P78) is a dashed line slightly darker than the trials.

Drawn twice in the cost-risk report: the labor and hardware curves (F12), then the total with
the budget and funding as dashed rules (F13).

**Parameters**

- **spag** (*pandas.DataFrame*): `finrep.risk.RiskResult.spaghetti` for the curves to draw.
- **bands** (*dict of str to pandas.DataFrame*): `finrep.risk.RiskResult.bands` per curve; its `point` column is drawn bold and its `realized` column, when present, dashed and darker.
- **months** (*list of str*): Month labels in order (the x axis).
- **as_of_month** (*str*): Drawn as a dotted rule: the lines are one before it and fan out after it.
- **rules** (*dict of str to float, optional*): Horizontal dashed rules with labels, e.g. `{"budget (9b)": 1178042, "funding": 1150000}`.

### f14_eac_distribution

```python
finrep.figures.f14_eac_distribution(eac, point: 'float', budget: 'float', funding: 'float | None' = None, realized: 'float | None' = None)
```

F14: the estimate at completion over all trials as a cumulative probability.

The S-curve of confidence.

Each vertical rule (point estimate, budget, funding, and the EAC with every uncertainty
realized at its stated upside when `realized` is given) is labelled with the share of
trials at or below it: the confidence that the project finishes within that amount.

### f15_risk_ranges

```python
finrep.figures.f15_risk_ranges(groups: 'pd.DataFrame')
```

F15: each labor WBS group and hardware spec's risk range, ordered by variance share.

P16-P84 range (bar), P50 (tick), point estimate (dot) and, when `groups` has a
`realized` column, the group with every uncertainty realized (hollow diamond).

### f1_scurve

```python
finrep.figures.f1_scurve(monthly: 'pd.DataFrame', project, budget: 'float | None' = None, title: 'str | None' = None)
```

F1: cumulative S-curve of the total, with its five parts beneath it.

Series: plan (gray, baseline + authorized changes); total actual, continued by the EAC
projection; and the five parts that add up to it: labor (direct labor + fringe), hardware
(subcontracts, materials, equipment), indirect (overhead, G&A), travel, and other direct.
Each cost series is solid through the as-of month and dashed for the forecast; the budget is a
dashed rule and the as-of month a dotted rule. End labels give each series' value at
completion.

**Parameters**

- **monthly** (*pandas.DataFrame*): `finrep.tables.monthly_series` output.
- **project** (*Project*)
- **budget** (*float, optional*): Current budget (planned at completion), drawn as a dashed rule.
- **title** (*str, optional*)

### f2_monthly_eoc

```python
finrep.figures.f2_monthly_eoc(fact: 'pd.DataFrame', project, title: 'str | None' = None)
```

F2: monthly cost by element of cost.

Actuals solid, forecast hatched (lower opacity), with an as-of rule.

### f3_overall

```python
finrep.figures.f3_overall(workforce: 'pd.DataFrame', project, order: 'list[str]')
```

F3: all teams together: FTE-months charged and headcount by month.

History solid, forecast dashed.

### f4_teams

```python
finrep.figures.f4_teams(workforce: 'pd.DataFrame', project, order: 'list[str]')
```

F4: FTE-months charged per team, every team on one full-width chart.

Each team keeps a fixed colour **and** a fixed dash pattern, so the lines stay apart in print
and for colour-blind readers. History runs to the as-of month at full opacity with point
markers; the forecast continues at reduced opacity to the right of the dotted as-of rule.
Clicking a line or a legend entry highlights that team (shift-click adds another, double-click
clears); the chart is interactive in the exported HTML because the Vega runtime is inlined.

### f5_hardware

```python
finrep.figures.f5_hardware(t5_table: 'pd.DataFrame')
```

F5: hardware remaining estimate by spec, coloured by estimate maturity.

Maturity is one of Quote / ROM / WAG / uncosted.

### f6_funding

```python
finrep.figures.f6_funding(fund: 'pd.DataFrame')
```

F6: EAC by fiscal year against funding available, as paired bars (one axis).

### f7_encumbrances

```python
finrep.figures.f7_encumbrances(fact: 'pd.DataFrame', project, order: 'list[str]')
```

F7: open purchase-order commitments over time.

Cumulative encumbrance transactions: issued minus relieved.

### f8_variance_drivers

```python
finrep.figures.f8_variance_drivers(t2_table: 'pd.DataFrame', top: 'int' = 8)
```

F8: the WBS rows with the largest variance at completion, in diverging colour.

A leadership view; negative = overrun.

### f9_top_wbs

```python
finrep.figures.f9_top_wbs(cum: 'pd.DataFrame', top: 'list[str]', project, order: 'list[str]')
```

F9: cumulative cost of the WBS elements that make up most of the EAC, one line each.

Click a line to highlight it.

**Parameters**

- **cum** (*pandas.DataFrame*): `finrep.tables.cum_by_wbs` output.
- **top** (*list of str*): Leaf codes from `finrep.tables.top_wbs` (at most 8: the palette's fixed slots).

### month_axis

```python
finrep.figures.month_axis(order: 'list[str]', title=None)
```

Return an ordinal month axis labelling only quarter starts, so 27 months never collide.

### theme

```python
finrep.figures.theme(chart)
```

Apply the recessive chrome every figure shares (grid, axes, legend, title).

### vega_bundle_html

```python
finrep.figures.vega_bundle_html() -> 'str'
```

`<script>` tag inlining the vega-embed bundle so the exported HTML works offline.
