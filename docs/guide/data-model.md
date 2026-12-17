# The data model

## `fact_cost`

One row per source line after normalization. The columns every adapter must produce, and the ones the pipeline adds:

| Column | Type | Meaning |
|---|---|---|
| `fiscal_year`, `fiscal_period` | int | the accounting period; FY named by the calendar year in which it ends |
| `period_ord` | int | `fiscal_year * 100 + fiscal_period`, the sortable time key (decision P11) |
| `cal_year`, `cal_month`, `is_period13`, `report_fy`, `month` | derived | calendar view and the reporting fiscal year |
| `account`, `contract`, `product`, `in_scope` | text, bool | the accounting account and what `accounts.csv` says about it |
| `object_code`, `eoc` | text | the accounting code and its element of cost (`LABOR_DIRECT`, `FRINGE`, `MATERIALS`, `SUBCONTRACT`, `EQUIPMENT`, `TRAVEL`, `OTHER_DIRECT`, `INDIRECT`) |
| `wbs` | text | the chargeable WBS leaf (never a summary element: rule R4/R10) |
| `team`, `person_key`, `labor_category`, `salary_or_ere` | text | labor attributes; `person_key` is a salted hash, never a name |
| `source` | text | `ledger_actual`, `ledger_payroll`, `ledger_encumbrance`, `ua_actual`, `ua_encumbrance`, `ua_derived`, `labor_fcst`, `nonlabor_fcst`, `hw_fcst`, `indirect_fcst`, `baseline`, `change` |
| `kind` | text | `actual`, `encumbrance`, `forecast`, `plan` |
| `amount` | float | USD, two decimals |
| `fte`, `hours` | float | charged FTE-months and hours, salary rows only |
| `spec`, `doc_number`, `vendor`, `description`, `post_date` | text | procurement attributes (`spec` ties to pdmbomgen through `po_map`) |
| `src_file`, `src_sheet`, `src_row`, `src_sha256`, `snapshot_id` | provenance | which file, sheet and row the line came from |
| `t2_wbs`, `t2_title`, `wbs_title`, `nasa_l2`, `l2`, `l3`, `l4` | roll-up | added by `finrep.model.rollup` |

The four `kind` values are the whole story of the report (the NF 533 columns are defined in
[Forecast and estimate at completion](forecast-and-eac.md#the-columns)):

- **actual** rows at or before the as-of period are columns 7a and 7c;
- **plan** rows (baseline + authorized changes) are 7b, 7d and the budget;
- **forecast** rows after the as-of period are 8a, 8b, 8c; actual + forecast is the EAC;
- **encumbrance** rows are management information: the open-commitments tile, footer, and F7, never cost.

## Why one table

NPR 9501.2 §2.1.4 asks for a single data base sliceable by WBS, by organization and by element of cost, and §2.5.8 asks that
WBS detail sum to the summary total. With one long table both are properties of `groupby`, not of discipline. Rule R1 checks it
anyway, every period, by three routes.

## Keys and identities

- `period_ord` orders periods across fiscal years (`197112` < `197201`); period 13 (year-end adjustments) sorts after
  period 12 and is mapped to the last calendar month with a flag.
- The NF 533 identity `9a = 7c + 8a + 8b + 8c` is how `finrep.model.columns_533` *defines* 9a, so rule R3 cannot fail unless
  the frame is edited afterwards.
- `9b = Σ plan rows` over the whole project (the budget); `10` = encumbrance rows through the as-of; VAC = 9b − 9a.

## Files on disk

`finrep build -c` writes, under the project's `out/`:

| File | Contents | Share? |
|---|---|---|
| `fact_cost.csv` | everything, person-keyed | **no** (local only) |
| `hardware.csv` | per-spec status (T5 inputs) | yes |
| `tables/T1.csv` … `T7_changes.csv`, `workforce.csv`, `monthly.csv`, `eac_by_fy.csv` | the report tables | yes (labor tables are suppressed) |
| `tables/history.csv`, `runway.csv`, `variance_by_month.csv` | the headline numbers of every report in the history; cost against funding by month; cumulative variance per T2 element and month | yes |
| `checks.md`, `checks.json` | receipts | yes (aggregates only) |
| `meta.json` | provenance: hashes, as-of, git commit, pdmbomgen upstream commit | yes |

With `[paths] history`, the build also writes one file **outside** `out/`: `<history>/<YYYY-MM>.csv`, the as-of
month's snapshot, which is committed with the project's inputs ([Report history and trend](history.md)). It holds
aggregates only.
