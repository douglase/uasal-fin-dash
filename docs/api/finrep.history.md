# `finrep.history`

The report history: what each month's report said, kept so the next one can compare.

A build overwrites `out/`, so nothing in it remembers last month's estimate at completion. With
`[paths] history` set, `finrep build -c` also writes one small snapshot per report month,
`<history>/<YYYY-MM>.csv`, into the project (the data repository), where it is committed like
any other input (decision P81). A report reads the snapshots of earlier months from there and
makes the current month's from `out/`, so a rebuild of the current month never compares a
report with itself.

A snapshot holds only aggregates the reports already publish: the project totals, the NF 533
columns 9a and 9b per work element at the `report_in_t2` depth, and the monthly cost by part
of cost (the five curves of F1), actual through the as-of month and forecast after it. It has no
person key, no team and no timestamp: building the same inputs twice writes the same bytes.

From two snapshots, `bridge` splits the change in the estimate at completion (9a) exactly
into three causes per part of cost:

* **closed months**: what was spent in the months closed since the earlier report, less what that
  report forecast for those months;
* **remaining forecast**: the forecast for the months still ahead, less the earlier report's
  forecast for the same months;
* **earlier months restated**: changes to months the earlier report had already closed (transfers
  and corrections posted since).

## Functions

| Function | Summary |
|---|---|
| [`bridge`](#bridge) | Split the change in the estimate at completion since the report before, by cause and part. |
| [`history_dir`](#history_dir) | Return the folder `[paths] history` names, or None when the project keeps no history. |
| [`initial_distribution`](#initial_distribution) | Return the cost-risk distribution of 9a that the first report in the history kept. |
| [`initial_projection`](#initial_projection) | Return the cumulative cost curve of the first report in the history. |
| [`notes`](#notes) | Return the estimate's movement in words, for the cost report. |
| [`read`](#read) | Return every snapshot of a month before the as-of month, then `current`. |
| [`snapshot`](#snapshot) | Return this report's snapshot: totals, 9a and 9b per work element, monthly cost by part. |
| [`trend`](#trend) | Return the headline numbers of every report in `hist`, one row per report month. |
| [`wbs_change`](#wbs_change) | Return each work element's estimate at completion in the last two reports, and the change. |
| [`write`](#write) | Write `snap` as `<history>/<YYYY-MM>.csv`; do nothing for a project without history. |

## Module constants

- `CENT` = `0.005`
- `PARTS` = `[('Labor', ['LABOR_DIRECT', 'FRINGE']), ('Hardware', ['SUBCONTRACT', 'MATERIALS', 'EQUIPMENT']), ('Indirect', ['INDIRECT']), ('Travel', ['TRAVEL']), ('Other ...`
- `COLUMNS` = `['as_of_ord', 'table', 'key', 'period_ord', 'kind', 'amount']`
- `TOTALS` = `('budget', 'eac', 'actual', 'open', 'funding')`
- `RESERVE` = `('reserve', 'liens', 'encumbered', 'threats')`
- `QUANTILES` = `(0.01, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 0.99)`
- `CAUSES` = `('closed months', 'remaining forecast', 'earlier months restated')`

### bridge

```python
finrep.history.bridge(hist: 'pd.DataFrame', project: 'Project', small: 'float' = 0.0) -> 'pd.DataFrame'
```

Split the change in the estimate at completion since the report before, by cause and part.

**Parameters**

- **hist** (*pandas.DataFrame*): `read` output.
- **project** (*Project*)
- **small** (*float, optional*): Steps smaller than this many dollars are pooled into one `Smaller changes` step, so a chart is not crowded with cents. 0 (the default) keeps every step.

**Returns**

- **pandas.DataFrame**: `label, cause, delta, start, end`: a first row for the earlier report's estimate, one row per non-zero cause and part (`CAUSES` order, then `finrep.tables.PARTS` order, then the pooled step) running from `start` to `end`, and a last row for this report's estimate. The deltas add to the difference of the two estimates exactly. Empty when `hist` holds fewer than two reports.

### history_dir

```python
finrep.history.history_dir(project: 'Project') -> 'Path | None'
```

Return the folder `[paths] history` names, or None when the project keeps no history.

### initial_distribution

```python
finrep.history.initial_distribution(hist: 'pd.DataFrame') -> 'pd.DataFrame | None'
```

Return the cost-risk distribution of 9a that the first report in the history kept.

**Returns**

- **pandas.DataFrame or None**: `eac, p`: the estimate at completion at each share of trials in `QUANTILES`, as that report's Monte Carlo drew it. None with fewer than two reports, or when the first one kept no distribution (the engine was not installed when it was built).

### initial_projection

```python
finrep.history.initial_projection(hist: 'pd.DataFrame', project: 'Project') -> 'tuple[str, pd.DataFrame] | None'
```

Return the cumulative cost curve of the first report in the history.

What that report held for every month of the project: its actuals through its own as-of
month, then its forecast. Drawn on F1 beside the current curve, it shows how far the project
has moved from where it first expected to go.

**Returns**

- **tuple or None**: `(report, curve)`: the first report's month (`Mon YYYY`) and `period_ord, month, cum` for every month of the project; the last `cum` is that report's 9a. None when the history holds fewer than two reports: the first one is then this report.

### notes

```python
finrep.history.notes(trend: 'pd.DataFrame', initial: 'tuple[str, pd.DataFrame] | None' = None) -> 'dict'
```

Return the estimate's movement in words, for the cost report.

**Parameters**

- **trend** (*pandas.DataFrame*): `trend` output.
- **initial** (*tuple, optional*): `initial_projection` output.

**Returns**

- **dict**: `tile`: the `(label, value, note)` of the *EAC since the last report* tile; `bridge`: the sentence introducing F17, `""` with fewer than two reports; `initial`: the sentence under F1 about the initial projection, `""` without one.

### read

```python
finrep.history.read(project: 'Project', current: 'pd.DataFrame | None' = None) -> 'pd.DataFrame'
```

Return every snapshot of a month before the as-of month, then `current`.

**Parameters**

- **project** (*Project*)
- **current** (*pandas.DataFrame, optional*): This report's `snapshot`. The file of the as-of month is never read in its place, and files of later months (left by a build of a later month) are ignored.

**Returns**

- **pandas.DataFrame**: `COLUMNS`, the snapshots one after another in report order.

### snapshot

```python
finrep.history.snapshot(fact: 'pd.DataFrame', project: 'Project', hw: 'pd.DataFrame | None' = None) -> 'pd.DataFrame'
```

Return this report's snapshot: totals, 9a and 9b per work element, monthly cost by part.

**Parameters**

- **fact** (*pandas.DataFrame*): The assembled `fact_cost` (with the roll-up columns).
- **project** (*Project*)
- **hw** (*pandas.DataFrame, optional*): The hardware status (`out/hardware.csv`). With it, the snapshot also keeps the cost-risk distribution of the estimate at completion, as `risk` rows.

**Returns**

- **pandas.DataFrame**: `COLUMNS`. `table` is `total` (`key` in `TOTALS` and `RESERVE`), `risk` (`key` a share of trials from `QUANTILES`, the amount 9a there), `wbs` (`key` a `report_in_t2` code, `kind` `9a` or `9b`) or `month` (`key` a part of cost, `kind` `actual` through the as-of month and `forecast` after it). The `month` rows add to the estimate at completion, and so do the `9a` rows.

### trend

```python
finrep.history.trend(hist: 'pd.DataFrame', project: 'Project') -> 'pd.DataFrame'
```

Return the headline numbers of every report in `hist`, one row per report month.

**Returns**

- **pandas.DataFrame**: `as_of_ord, report` (`Mon YYYY`), the `TOTALS` and `RESERVE` columns (NaN where a snapshot has none), `vac` (budget − eac), `eac_change` (against the report before; NaN on the first) and `unencumbered` (reserve − encumbered).

### wbs_change

```python
finrep.history.wbs_change(hist: 'pd.DataFrame', project: 'Project') -> 'pd.DataFrame'
```

Return each work element's estimate at completion in the last two reports, and the change.

**Returns**

- **pandas.DataFrame**: `wbs, title, eac_before, eac, change, budget` in WBS code order, then a `TOTAL` row. An element absent from one report counts as zero there. Empty with fewer than two reports.

### write

```python
finrep.history.write(project: 'Project', snap: 'pd.DataFrame') -> 'None'
```

Write `snap` as `<history>/<YYYY-MM>.csv`; do nothing for a project without history.
