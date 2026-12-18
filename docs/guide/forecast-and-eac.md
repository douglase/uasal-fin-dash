# Forecast and estimate at completion

`finrep.forecast` produces `fact_cost` rows of kind `forecast` (the estimate to complete) and kind `plan` (the baseline and
authorized changes). `finrep.model.columns_533` turns them into the NF 533 columns.

## Labor ETC (`labor_etc`)

`cost = fte × monthly rate` for each `labor_forecast.csv` row after the as-of month.

- **Named people** use their trailing three-month actual rate (Σ salary ÷ Σ charged FTE over the last three closed months,
  with the fringe ratio observed in the same window). People without trailing actuals fall back to `rates.csv` by labor category
  and fiscal year, listed in warning CHK11.
- **To-be-hired** ids (`TBH-*`) always use `rates.csv`.
- Fringe is added as separate `FRINGE` rows.
- Forecast rows at or before the as-of month are ignored (warning CHK13): actuals win, never a blend.

Because the forecast is entered in FTE, nobody types salaries into a shared file (decision P4).

## Labor run rate (`labor_run_rate`)

With `[forecast] labor = "run_rate"` in `finrep.toml`, the labor ETC is not built from `labor_forecast.csv`. Instead
the labor of the last `run_rate_months` closed months (3 unless set) is assumed to go on unchanged until `period_end`:

- every payroll line in those months (salary and fringe, on the account, WBS, team and labor category it was charged to)
  is summed and divided by the number of months, so a month with no labor counts as zero;
- that monthly average is entered in every month after the as-of month through `period_end`, with the averaged FTE,
  so the workforce table (T4) shows the same people at the same effort;
- someone paid in only part of the window carries on at that share, and nobody new is added: planned hires, departures
  and the end of a phase are not in a run rate;
- indirect cost is added by `indirect_etc` as for the detailed forecast.

Check CHK32 (information) lists the months averaged and gives the monthly labor and fringe, the FTE, the months to the
end, the total, and, when `labor_forecast.csv` can be rated, the detailed forecast's total for comparison. The run rate
is a cross-check on the detailed forecast, or a forecast for a project without one; it is not a plan.

## Non-labor ETC (`nonlabor_etc`)

`nonlabor_forecast.csv` as entered: travel, services, materials, facilities. Hardware is *not* entered here; it comes from
pdmbomgen (previous page).

## Indirect ETC (`indirect_etc`)

Each `[[indirect]]` entry in `finrep.toml` applies a rate to the forecast rows in its base, per WBS and period:

```toml
[[indirect]]
object_code = "9100"
name = "Laboratory overhead"
rate = 0.60
base = ["LABOR_DIRECT", "FRINGE"]
```

The Carruthers example carries two (laboratory overhead on labor and fringe; general and administrative cost, G&A, on all
direct cost except equipment). A university facilities and administrative (F&A) rate on a modified total direct cost base
is the same mechanism with one entry.

## Plan rows (`plan_rows`)

`baseline.csv` (frozen once; `baseline_date` in `finrep.toml`) plus `changes.csv` rows with `status = authorized`. Negotiated
and under-consideration changes are returned separately for T7 and are never planned (NPR 9501.2 §3.2.2, §3.5.1(7)).

## The columns

For any grouping (element of cost, T2 row, team), `columns_533` computes the columns below. The letters are NASA
Form 533M's (SEP 11 edition, the form and the instructions on its reverse; NPR 9501.2E Appendix B), and each has
the form's definition (decision P73). The last column says what finrep enters.

| Column | NF 533M heading and instruction | finrep |
|---|---|---|
| 7a, 7c | 7. Cost incurred: a. during month, actual; c. cum. to date, actual | actual rows in the as-of period; through it |
| 7b, 7d | 7. b. during month, planned; d. cum. to date, planned (time-phased baseline plus authorized changes) | plan rows in the as-of period; through it |
| 8a | 8. Estimated cost to complete: a. next month | forecast rows in the month after the as-of |
| 8b | 8. b. the month after 8a (or a period the NASA Contracting Officer directs) | forecast rows in the month after 8a |
| 8c | 8. c. balance of contract, excluding 8a and 8b | forecast rows after 8b |
| 9a | 9. Estimated final cost: a. contractor estimate = 7c + 8a + 8b + 8c | 7c + 8a + 8b + 8c (check R3) |
| 9b | 9. b. contract value (agrees with block 3), distributed to the reporting categories | the budget: Σ plan rows (baseline plus authorized changes) over the whole project |
| 10 | 10. Unfilled orders outstanding | encumbrance rows through the as-of: open purchase orders, never cost |

9b is the budget because finrep's projects have no NASA contract value; for a NASA contract the two are the same
figure when the baseline is the contract. The form also asks that unfilled orders be included in columns 8 and 9;
finrep's estimate to complete comes from the forecast and does not add them (decision P72).
`finrep.tables.nf533m` (the collapsed table under the section C chart) is T2 with the form's printed headings, in
whole dollars.

**Variance at completion (VAC) = 9b − 9a** (`finrep.model.vac`; negative = projected overrun) is not a form column.
It is the 9a/9b difference the form's narrative remarks explain, with the earned-value sign (ANSI/EIA-748), and the
report shows it in the at-a-glance tile, F8 and T6, not in T1 or T2.

`time_phased` (T3) buckets the forecast into the next three months, three quarters, then fiscal years, with a balance column.

## Variances (`variances`)

Three variances per row: month (7b − 7a), cumulative (7d − 7c), at completion (9b − 9a). A row breaches when
`|variance| ≥ var_usd` **and** `100 × |variance| / plan ≥ var_pct` (`var_pct` is a percentage, 10 by default;
`require_both = true`, the default; set `false` for either).
Breaches become T6 with the remarks from `narratives.csv`.

## Funding (`funding_by_fy`, warning CHK16)

EAC per reporting fiscal year (actuals through the as-of month, forecast after it) against `funding.csv`, cumulatively. Any
year in which cumulative EAC exceeds cumulative funding is a shortfall, listed in the findings and under *Decisions
requested* in section A of the report.

`finrep.tables.funding_runway` makes the same comparison by month (chart F18). Each `funding.csv` row lands in its
`available_from` month, or the first month of its reporting fiscal year (`funding_by_month`). Cumulative cost is
compared with cumulative funding twice: at the forecast, and at the run rate, the average total cost of the last
`[forecast] run_rate_months` closed months (3 unless set) held every month after the as-of month. The first month
either exceeds the funding is where it runs out. With `available_from`, a month can be short inside a fiscal year
that ends funded, which check CHK16 does not report; the cost report lists it under *Decisions requested*. Open purchase
orders are not cost and are not counted.
