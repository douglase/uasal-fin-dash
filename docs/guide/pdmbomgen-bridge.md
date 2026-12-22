# pdmbomgen bridge

[pdmbomgen](https://github.com/douglase/pdmbomgen) turns a SOLIDWORKS product data management (PDM) export of a bill of
materials (BOM) into BOM pages, budget dashboards, and cost-risk roll-ups. Its cost model of record is two CSV tables kept next to the BOM in a *budget repository*:

- `specs.csv` (`File, Spec, Note`): which procurement specification covers each computer-aided design (CAD) file (an
  assembly's spec covers its subtree);
- `costs.csv` (`Spec, WAG, ROM, Quote, Note, Uncertainty, Issue, Due, …`): what each specification costs and how mature the
  estimate is.

`finrep.pdmbom` reads those two tables and the BOM export directly (never the generated `*_Budget.xlsx`, whose formula cells
carry no cached values: decision P3) and needs **no change to pdmbomgen**, because pdmbomgen passes every extra `costs.csv`
column through untouched. The budget repository adds three:

| Column | Meaning |
|---|---|
| `WBS` | the chargeable element the spec belongs to; the code may be followed by a title (`5.1.7.1 Schmidt Optics`), which pdmbomgen uses as the lane label of its cost-growth Sankey while finrep reads the code |
| `EOC` | `SUBCONTRACT`, `MATERIALS` or `EQUIPMENT` |
| `Need By` | when the remaining money lands (falls back to `Due`) |

## Rules

- **Best = Quote, else ROM, else WAG**, recomputed with pdmbomgen's own parser when it is installed.
- **Rule R6**: Σ Best over specs that cover BOM parts must equal pdmbomgen's own total. When pdmbomgen is installed, finrep runs
  pdmbomgen's `budget_rollup` on the same files (`finrep.pdmbom.bomgen_api_total`) and compares; otherwise it reads a saved
  build log (`[budget].bomgen_log`) or reports INFO.
- **Cost-only specs**: `costs.csv` rows whose spec covers no BOM file (planned ahead of CAD). The pdmbomgen total omits them
  (warning V16); finrep carries them as their own lines, marks them `in_bom = False`, and excludes them from R6 (decision P30).
- **Per-spec status** (`hardware_status`): `actual` and `encumbered` come from `fact_cost` rows tied to the spec through
  `po_map.csv` (by document or purchase order number; F&A on the order is left out, since Best is a direct cost; P89);
  `remaining = max(Best − actual, encumbered)`, so the forecast never drops below what is already on order.
  `[closed]` in the note zeroes it. Uncosted specs (no WAG/ROM/Quote) are warning CHK14 and are shown as *uncosted*, never $0.
  A spec whose actual + open orders already exceed Best is warning CHK23: the estimate is stale.
- **Phasing** (`hardware_etc_rows`): the remainder is a forecast row in the `Need By` month, or the month after the as-of month if
  that is already past.
- **Maturity** travels to T5 and F5 as estimate confidence: that is the most useful thing pdmbomgen gives the financial view.
- **Uncertainty** (`Uncertainty` column, 1σ around Best as the median) feeds the report's Monte Carlo on the remaining
  hardware through `bomgen.mc.simulate`; it never changes the EAC. pdmbomgen's dashboard now shows the cell beside each
  spec's Best, and its `ECCN` column (export classification) passes through untouched.

## The example budget

`examples/carruthers/budget/` holds pdmbomgen's own Carruthers tables with the three columns added; see
[the worked example's files](example-carruthers.md#files). The site build runs pdmbomgen on it and publishes the
[BOM page](example/budget/index.html ':ignore') and [budget dashboard](example/budget/dashboard.html ':ignore') next to
the financial report, so the hardware numbers can be followed from the dashboard tile to T5 to T1.
