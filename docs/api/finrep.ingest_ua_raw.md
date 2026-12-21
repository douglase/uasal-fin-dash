# `finrep.ingest_ua_raw`

Direct UA Analytics export loader: PLACEHOLDER (decision P10).

Plan refs: §5.2 steps 3-9, §5.7.3 (must reproduce profiler counts/sums),
§3.2 (source_map), decisions P8 (multi-stream), P11 (periods as time key).

## Functions

| Function | Summary |
|---|---|
| [`load_ua_analytics_export`](#load_ua_analytics_export) | Load one raw UA Analytics export (one stream per file) to canonical columns. |
| [`missing_headers`](#missing_headers) | Header-contract check (implemented): which expected headers are absent. |

## Module constants

- `EXPECTED_HEADERS` = `{'gl': ['AccountNumber', 'Sub Account Number', 'Object Code', 'Object Code Name', 'Consolidation Code', 'Current Month Actuals', 'Encumbrance Amount', 'Fisca...`
- `FORBIDDEN_HEADERS` = `['Annual Rate (Primary Job)', 'Position Number', 'Rate']`

### load_ua_analytics_export

```python
finrep.ingest_ua_raw.load_ua_analytics_export(path: 'str', stream: 'str', source_map: 'pd.DataFrame | None' = None) -> 'pd.DataFrame'
```

Load one raw UA Analytics export (one stream per file) to canonical columns.

TODO
----
1. Snapshot + sha256 (§5.2.1); refuse to open a non-read-only copy.
2. Header row via source_map alias hits (§5.2.3); occurrence selector for
   duplicate headers (Object Code x3, Document Number x2, Account Number x2).
3. dtype=str for all ID/code columns; exclude FORBIDDEN_HEADERS via usecols.
4. Stop at first blank row where configured (SOBO pasted pivots).
5. Periods: keep fiscal_year/fiscal_period; P13 and PO 'BB' per decision P11.
6. Labor: assert Account Number col E == col AA, else CHK20 (open Q8).
7. GL: drop Consolidation PERS rows (labor comes from labor stream, R9).
8. Encumbrance: detect layout by column set (July Open/Closed/Outstanding vs
   Sept Available/Liquidated); only the former feeds T1 (decision P15).
9. Reproduce profiler data-row count and per-column sums for the same sha (§5.7.3).
10. Replace EXPECTED_HEADERS with UA's documented column list.

### missing_headers

```python
finrep.ingest_ua_raw.missing_headers(columns: 'list[str]', stream: 'str') -> 'list[str]'
```

Header-contract check (implemented): which expected headers are absent.
