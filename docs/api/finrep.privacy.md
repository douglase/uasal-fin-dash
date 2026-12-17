# `finrep.privacy`

Small-cell suppression for published labor tables (plan §9).

Primary suppression hides a group's dollars when it has fewer than `min_cell` people. Because the
report also prints the month's labor total (T1), a single hidden cell could be recovered by
subtraction, so complementary suppression keeps hiding the next-smallest visible group until the
hidden groups together hold at least `min_cell` people (FCSM Statistical Policy Working Paper 22,
Report on Statistical Disclosure Limitation Methodology, rev. 2005: cell suppression for tables).

## Functions

| Function | Summary |
|---|---|
| [`suppress`](#suppress) | Return a boolean mask of rows whose `value` must be hidden. |

### suppress

```python
finrep.privacy.suppress(df: 'pd.DataFrame', people: 'str', value: 'str', by: 'str | None' = None, min_cell: 'int' = 3) -> 'pd.Series'
```

Return a boolean mask of rows whose `value` must be hidden.

Within each `by` group (e.g. a period): hide rows with people < min_cell; then, while the
hidden
rows hold fewer than min_cell people in total and visible rows remain, also hide the visible
row with the fewest people. If any row is hidden, at least two are (or all rows are).
