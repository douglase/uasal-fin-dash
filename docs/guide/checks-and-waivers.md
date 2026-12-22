# Checks and waivers

Every build runs a fixed list of checks and writes `checks.md` (human-readable receipts) and `checks.json`; see the
[example's checks with receipts](../example/checks.md). Statuses: **PASS**, **INFO**, **WARN**, **FAIL**, and, only when waivers are enabled,
**WAIVED** and **DRAFT**.

## Two kinds of rule

| Kind | Rules | A failure means | What happens |
|---|---|---|---|
| **Non-waivable** | R1, R3, R4, R7, R10, R11, UA1 | the report's own arithmetic or structure is wrong, an account the report is limited to has no data (R11), or (UA1) the UA Analytics reports disagree on the as-of month, which would put every number in the wrong period | the build stops (exit code 2), always; no waiver can cover it |
| **Waivable** | everything else (R2, R6, R8, R9, W1–W3, X1, ...) | the data disagrees with an outside reference: a control sheet, pdmbomgen's total, a replay | listed first, under *Findings*, in `checks.md` and at the top of the report; the build continues unless waivers are enabled |

## Rules

| Rule | Statement | Where |
|---|---|---|
| R1 | Σ by WBS = Σ by element of cost = total, every period and cumulative | `finrep.controls.check_r1` |
| R2 | cumulative ledger detail per account and period = the accounting system's control total, to the cent | `check_r2` (one result per difference) |
| R3 | `9a = 7c + 8a + 8b + 8c` on every row (NF 533M instruction 9a) | `check_r3` |
| R4 | every in-scope row has an element of cost and sits on a chargeable, active WBS leaf | `check_r4` |
| R6 | Σ Best over BOM specs = pdmbomgen's own total; cost-only specs excluded and named | `check_r6` |
| R7 | every required table and column present; enumerations valid | `finrep.config.load_project` |
| R10 | WBS integrity (R10.1–R10.6) | `check_r10` |
| R11 | with `[filter] accounts`, every listed account has at least one row in the accounting data (a typing error or a missing download otherwise) | `check_r11` |
| R2a, R8, R9, W1–W3, X1, FA1 | University of Arizona (UA) workbook adapter only: control-sheet totals row, replay, payroll = general ledger, windows, pivots, F&A recomputation | `finrep.checks` |
| ENC1 | UA Analytics adapter only: open encumbrances (purchase orders from inception plus the as-of year's payroll and F&A encumbrances) = the balances file's Encumbrances and Pre-Encumbrances, per account; a warning names the accounts where ours is higher and where lower | `finrep.ua_analytics.check_enc1` |
| UA0, UA1, BAL1, R9, UA2, FA1, PRIV | UA Analytics adapter only: inventory of the exports; as-of agrees (non-waivable); balances-file arithmetic; payroll = general ledger; prior-period changes between months; F&A recomputation (when the line description exists); columns never read | `finrep.ua_analytics` (see [Ingestion adapters](adapters.md#the-ua-analytics-adapter-finrepua_analytics)) |

## Warnings (listed in T8; the build continues)

Warning and information checks are numbered `CHK01` to `CHK34`. Plain `F` numbers (F1 to F21) are the report's
figures, which sit beside its tables T1 to T8; before decision P84 the checks shared that prefix (`F16` then is
`CHK16` now, same number).

| Id | Meaning |
|---|---|
| CHK01 / CHK02 | object code with no element of cost / account not in `accounts.csv` |
| CHK04 | people charged but not in `team_map` (fell back to the account's default WBS); `tools/unmapped_staff.py` names them, locally |
| CHK11 | labor forecast rows priced from `rates.csv` (no trailing actuals) |
| CHK13, CHK13_nonlabor | labor and non-labor forecast rows in closed periods (ignored) |
| CHK14 / CHK15 | hardware specs with no cost / with no WBS |
| CHK16 | funding shortfall by fiscal year |
| CHK17 | negative actuals (credits) by WBS |
| CHK18 | encumbrances on hardware WBS elements with no `po_map` spec (orders `po_map` places there by `wbs` on purpose are left out) |
| CHK19 | rows posted after the as-of month (dropped) |
| CHK23 | hardware specs whose actual + open orders already exceed Best |
| CHK28 | with `[filter] accounts`, the other accounts found in the accounting data, left out of the report, with their rows and dollars |
| CHK29 | top-level tables or keys in `finrep.toml` that finrep does not read (no effect), with the closest table it does read |
| CHK33 | WBS elements that carry cost (actuals, open encumbrances or forecast) but have no budget (9b = 0), with the dollars and how the rows were placed (`default_wbs`, `po_map` spec, forecast file) and their accounts; `finrep build --explain-wbs CODE` gives the detail |
| CHK34 | with `liens.csv` or `[reserve] amount`: the holds placed for liens, or the open liens, exceed the reserve, or the unencumbered reserve is under `guideline_pct` of the cost to go; information otherwise ([Reserve, liens and threats](reserve.md)) |
| CHK32 | with `[forecast] labor = "run_rate"`, information: the labor forecast is the average of the last closed months held to the end, with the months, monthly dollars, FTE, total and the detailed forecast's total |
| CHK20, CHK24, ENC, PO | UA adapter only: payroll account columns differ, F&A on an excluded base, pre-encumbrances without detail, PO ledger not tied to the GL |
| CHK25, CHK31, CHK26, CHK27, CHK30, PO1 | UA Analytics adapter only: rows repeated across exports (kept once; an export wholly contained in another is information), rows repeated inside one export after its order starts again (reports pasted one below another; dropped, with dollars), values outside the crosswalks (kept out of the ledger), general-ledger categories other than EXPENSES (kept), rows with an account number below a table's end (not read), open purchase orders against the GL's external encumbrances |

## Waivers (optional, off by default)

With waivers off (the default) `waivers.csv` is ignored.

Projects that want every accepted exception documented turn waivers on with `[checks] waivers = true` in `finrep.toml`
(or `finrep build --waivers` for one run, in either pipeline). Then a waivable FAIL must be covered by a `waivers.csv`
row whose `check_id` matches (shell wildcards allowed: `R2:JO-7120-03:*`): the check becomes **WAIVED** when both
`approved_by` and `approved_on` are filled, **DRAFT** otherwise, and an uncovered waivable failure stops the build. DRAFT is printed at
the top of every report. A waiver row that matches a non-waivable rule is ignored and noted. Waivers never change a
number: they document that management saw the exception and decided (GAO Green Book, documented exceptions). The reason
and evidence columns are part of the receipt.

The example's row, shortened:

```csv
check_id,reason,evidence,proposed_by,proposed_on,approved_by,approved_on
R2:JO-7120-03:197206,"December voucher keyed to January; the accounting office confirmed",out/checks.md R2:JO-7120-03:197206,Project Manager,1972-01-08,NRL Comptroller (financial analyst),1972-01-10
```

## Reading `checks.md`

A *Findings* block at the top names every failing check, non-waivable first and tagged with what it means for the build.
The table that follows lists every check in the same order (failures, then DRAFT, WAIVED, WARN, then the rest). After
the table, each check that has one prints its first 60 rows: the account-period
differences for R2, the funding arithmetic for CHK16, the specs for CHK23, and so on. Those tables are what a reviewer can take
to the accounting office.

## Practices and their sources

| Practice | Source |
|---|---|
| assess data reliability, trace to source, test electronically | GAO-20-283G |
| documented exceptions, management decides on deviations | GAO Green Book (GAO-25-107721) |
| reconcile accounts at least monthly | institutional finance policy (UA Finance training) |
| raw data read-only, provenance (sha256) recorded | Wilson et al. 2017, *Good enough practices in scientific computing* |
| small-cell suppression with complementary suppression | FCSM SPWP 22 |
| NF 533 structure as a traceability aid | NPR 9501.2E w/Change 4; NF 533M (SEP 11) and its instructions, column by column in *Forecast and EAC* |
