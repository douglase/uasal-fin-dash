# `finrep.snapshots`

Assemble actuals from overlapping monthly snapshots. Plan §5.3, §5.5; decision P12.

PARTITION REPLACEMENT by (fiscal_year, fiscal_period), not row-level dedup:
UA extracts carry no transaction ID and legitimately contain identical lines.
  1. Byte-identical files (same src_sha256) count once.
  2. Rows for periods after a snapshot's as-of are partial -> dropped, reported (CHK19).
  3. Each period is taken from the latest snapshot covering it.
  4. Differences vs. the previous snapshot for the same period -> CHK09.
Required columns: snapshot_id, src_sha256, asof_ord, fiscal_year, fiscal_period,
account, object_code, amount. fiscal_period must already be numeric 1..13
(PO 'BB' is mapped to opening balance at P01 by the loader, decision P11).

## Functions

| Function | Summary |
|---|---|
| [`assemble_from_snapshots`](#assemble_from_snapshots) | Return (chosen_rows, dropped_post_asof_rows, prior_period_adjustments). |

## Module constants

- `ADJ_KEY` = `['account', 'object_code']`
- `CENT` = `0.005`

### assemble_from_snapshots

```python
finrep.snapshots.assemble_from_snapshots(frames: 'list[pd.DataFrame]') -> 'tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]'
```

Return (chosen_rows, dropped_post_asof_rows, prior_period_adjustments).
