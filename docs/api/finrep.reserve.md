# `finrep.reserve`

The reserve, and the liens and threats against it (decision P85).

The terms are NASA's. The NASA Project Planning and Control Handbook (NASA/SP-2016-3424, section
3.3.2.2, the outputs of the Resource Management function) defines them, with UFE (unallocated
future expenses) NASA's name for the reserve a project holds:

    UFE, Liens, and Threats Trends: A comparison of available UFE versus the risk list, often
    described in terms of threats, liens, and sometimes, encumbrances. A threat is a risk that
    might be realized and needs to be watched. A lien is a threat that is likely to be realized
    or has been realized and may require additional funding or use of UFE. A lien identifies a
    specific task, a justification, and a cost and schedule impact. Encumbrance is the process by
    which a hold against UFE is made. The money has not necessarily been moved yet to the account
    that created the need, but the hold has been placed. Encumbrance is a monetary amount
    associated with a lien. Trend data is useful on these measures.

finrep follows that definition column for column. `liens.csv` is the list: each row is a
`lien` or a `threat` with a work element, a `task`, a `justification`, a `cost` and a
schedule impact (`schedule_days`); a lien may carry an `encumbered` amount, the hold placed
against the reserve. `[reserve] amount` is the available reserve. `status` makes the
comparison, the history (`finrep.history`) keeps it per report for the trend, and check
CHK34 warns when the holds exceed the reserve or leave less than `[reserve] guideline_pct` of the
cost to go.

Liens and threats never enter the estimate at completion (9a): that comes from the forecast files
and the hardware budget, and a lien that is realized is entered there and closed here.

## Functions

| Function | Summary |
|---|---|
| [`check`](#check) | CHK34: the reserve against its liens; WARN on any of `findings`. |
| [`findings`](#findings) | Return what `status` gives cause to act on, one sentence each (empty: nothing). |
| [`open_items`](#open_items) | Return the liens and threats open at the as-of month, liens first, largest first. |
| [`sentence`](#sentence) | Return `status` in words for the cost report: the reserve, the holds, what is left. |
| [`status`](#status) | Compare the available reserve with the open liens and threats. |

## Module constants

- `CENT` = `0.005`
- `COLUMNS` = `['id', 'kind', 'wbs', 'task', 'justification', 'cost', 'schedule_days', 'encumbered']`

### check

```python
finrep.reserve.check(project: 'Project', s: 'dict') -> 'CheckResult'
```

CHK34: the reserve against its liens; WARN on any of `findings`.

### findings

```python
finrep.reserve.findings(s: 'dict') -> 'list[str]'
```

Return what `status` gives cause to act on, one sentence each (empty: nothing).

### open_items

```python
finrep.reserve.open_items(project: 'Project') -> 'pd.DataFrame'
```

Return the liens and threats open at the as-of month, liens first, largest first.

A row is open from its `opened` month until the month before `closed` (blank: still open).

**Returns**

- **pandas.DataFrame**: `COLUMNS`, with `cost`, `schedule_days` and `encumbered` numeric (0 when blank), plus `opened` and `note` as entered.

### sentence

```python
finrep.reserve.sentence(s: 'dict', budget: 'float') -> 'str'
```

Return `status` in words for the cost report: the reserve, the holds, what is left.

### status

```python
finrep.reserve.status(project: 'Project', eac: 'float', actual: 'float') -> 'dict'
```

Compare the available reserve with the open liens and threats.

**Parameters**

- **project** (*Project*)
- **eac, actual** (*float*): The estimate at completion (9a) and the cumulative actual (7c).

**Returns**

- **dict**: `reserve` (`[reserve] amount`), `liens` and `threats` (the cost of the open ones), `encumbered` (the holds placed for liens), `unencumbered` (reserve − encumbered), `cost_to_go` (9a − 7c), `unencumbered_pct` (of the cost to go; NaN when nothing is left to spend), `guideline_pct`, and `eac_with_liens` (9a + liens: what the project costs if every open lien is realized in full).
