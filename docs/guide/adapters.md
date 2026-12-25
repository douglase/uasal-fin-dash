# Ingestion adapters

An adapter is the only part of `finrep` that knows what the accounting system's export looks like. It reads the raw files and
produces `fact_cost` rows of kind `actual` and `encumbrance` with the columns in [the data model](data-model.md). Everything
after that (forecast, plan, tables, figures, checks R1, R2, R3, R4, R6, R10, and the warnings) is shared.

## The generic ledger adapter (`finrep.ledger`)

Reads four flat CSV files, listed in [Editing the inputs](../howto/editing-inputs.md#the-accounting-extracts). Its rules:

- **Money** parses `$12,000.50` and `12000.5`; anything else is an error, never a silent zero.
- **Periods** are `(fiscal_year, fiscal_period)` in the files; the calendar view is derived from `fy_start_month`.
- **WBS assignment**, in order: an explicit `wbs` on the row; the row's `po_map` entry, matched on its document
  number or else its purchase order number (`po_number`, so a payment, an amendment and the order's F&A follow the
  order; P89): the entry's `wbs`, split by `pct` when the order has several rows, else its pdmbomgen spec's
  (`costs.csv` `WBS`); the person's `team_map` rows (payroll: a person with several rows has each payroll line split across them
  by `alloc_pct`, to the cent, decision P69); the account's `default_wbs`. People who fell back to the default are
  reported (warning CHK04). Non-labor rows on the default WBS are not warned about as such, so keep `po_map` and the
  `wbs` column of the extract complete; when they land on an element with no budget, CHK33 lists it, and
  `finrep build --explain-wbs CODE` shows which rule placed each row ([Getting started](getting-started.md#why-is-money-on-this-wbs-element)).
- **People** are hashed with a per-project salt; see [Privacy](privacy.md).
- **Full-time equivalents (FTE)** on salary rows are `hours / 173.33` (2080 h/yr ÷ 12; decision P15); employee-related
  expense (ERE, the fringe) rows carry no FTE.
- **Encumbrances** are transactions: issue (+) and relief (−). Summing them to a date gives the open balance.
- **Post-as-of rows** are dropped with warning CHK19 (an extract may run past the last closed month).
- **Control totals** feed rule R2: cumulative detail per account and period must equal the system's own `cum_expense` to the cent.

```python
from finrep.config import load_project
from finrep.ledger import read_ledger, build_fact_actuals
from finrep.pdmbom import hardware_model

project = load_project("examples/carruthers/finrep.toml")
ledger = read_ledger(project)
fact, warnings = build_fact_actuals(project, ledger, hardware_model(project))
fact.groupby("kind")["amount"].sum()
```

## The University of Arizona workbook adapter (`finrep.workbook`, `finrep.actuals`, `finrep.build`)

The original adapter, for UA's monthly financial report workbooks (one `.xlsx` per month, many sheets). It classifies sheets by
header signature rather than name, treats monthly sheets as posting windows and inception-to-date (ITD) sheets as
complete by period, derives admin-account history only with evidence, and never reads names, pay rates, or position
numbers. Its checks (R2 and R2a control sheets, R8 replay of a later ITD sheet to an earlier extract date, R9 payroll =
the general ledger's PERS lines, W1–W3 posting windows, X1 against UA's own pivot, FA1 and CHK24 on facilities and
administrative (F&A) charges, CHK20, ENC, PO) were verified on the first real files; the receipts are in the project's
verification log, kept with its data.

It runs with `finrep build` and `finrep report` with no `-c`, exactly as before the generic pipeline existed; its code paths
are not touched by the generic modules, and `tests/test_monthly_workbook.py` guards them.

## The UA Analytics adapter (`finrep.ua_analytics`)

Reads the raw *UA Analytics* reports themselves, as downloaded at each month-end, instead of the hand-assembled monthly
workbook, and fills the same four frames as the generic ledger adapter. Everything downstream (forecast, plan, NF 533
tables, budget report, pdmbomgen bridge, R1–R4, R6, R10) runs unchanged on real UA data. Decisions P57 and P58 record the choices; the column mapping was checked
against an anonymized sample of October 2026 downloads, and that review is kept with the project's data.

```toml
[project]
adapter = "ua_analytics"      # default "ledger"; anything else is an R7 error

[paths]
ua_reports = "data/ua"        # required with this adapter; the four extract keys are not used
```

`data/ua/` holds one sub-folder per month-end (any name, for example `2026-10/`), each with that month's exports
unchanged. A folder with no sub-folders is read as a single month. Files directly in `data/ua/` next to month folders are
listed in UA0 and not read.

**The data dump.** UA Analytics can also deliver a month as one workbook (first received 2026-12-03) with five sheets:
ITD Payroll Data, Monthly Payroll Data, PO Data, Transactions Data, and Transactions & Payroll Data. Each sheet is
recognised by its headers like a separate report, so the dump goes into the month folder as it is. It has no balances
sheet and its name carries no `ME<MM><YY>` code, so the Current Account Balances report must be downloaded beside it
(or added to it as a sheet): without it the as-of is unknown and UA1 stops the build, and R2 has nothing to reconcile.
In the dump, Monthly Payroll Data is contained in ITD Payroll Data and Transactions Data in Transactions & Payroll Data;
D4 reads each row once and CHK25 lists the two sheets as information (decision P65).

**Inception-to-date (decision D1).** Every report is inception-to-date, so the newest month alone supplies all detail.
Earlier months supply their balances files, which become the control history that R2 reconciles month by month, and
the comparison UA2. There is no posting-window logic, derived history or replay, unlike the workbook adapter.

**Reading.**

- Each file is classified by its header signature (`SIGNATURES`), never by its name (D3).
- The header is the first of the top 10 rows that matches a signature, so title rows above it are skipped. Data runs
  to the first blank row, unless the header appears again below it: the next block is then read as part of the same
  table (the dump's ITD Payroll Data and PO Data hold one block per account). A header repeated inside the data is
  skipped the same way; UA0's note gives the rows.
- Rows whose `Account Number` is not all digits (totals rows, `Filters: …` footers, titles, pasted pivots) are dropped
  and counted in UA0. Rows below a table's end whose `Account Number` *is* all digits may be data cut off by a stray
  blank row: they are not read, and CHK30 lists them with their dollars.
- CSV files may be UTF-8 (with or without a byte-order mark), UTF-16 or cp1252, comma- or tab-delimited.
- Every sheet of an `.xlsx` is tried; a sheet that is not a table is skipped. A value written once as a cell merged
  down a column (the balances file's Fiscal Year and Period Number) is read on every row it covers, as Excel shows
  it; UA0's note counts the cells filled.
- Workbooks are streamed (openpyxl's read-only mode) and turned into pandas frames `CHUNK_ROWS` rows at a time;
  merged cells are found in each sheet's XML, which read-only mode does not expose. A workbook the size of the data
  dump (about 200,000 rows) reads in under a minute and a few hundred MB.
- With `[filter] accounts` (see the configuration reference), the UA checks in the table below see only the listed accounts' rows,
  except UA0, UA1 and PRIV, which are about the files.
- A file that matches no signature is listed in UA0 as role `other`.
- Only the columns a reader uses (`READ_COLUMNS`, per role) are stored. The columns in `NOT_READ_HERE` (names,
  supervisors, pay rates, position numbers, and the dump's `ERE Rate` and `Earning Description`) are listed in PRIV as
  dropped. A money cell that does not parse raises an error that names the file, row and column.

**Ledger mapping.**

| Frame | Rows | Columns ← raw |
|---|---|---|
| `actuals` | GL detail, balance type AC, consolidation not labor (D6) | `post_date` ← Post Date (ISO), `fiscal_year` ← Fiscal Year, `fiscal_period` ← Period Number, `account`, `object_code` (4-digit text), `object_name` ← Object Code Name, `amount` ← Current Month Actuals, `doc_number` ← Document Number, `po_number` ← Reference Document Number on purchasing documents only (`PURCHASING_DOCUMENTS`: PO, POA, POC, POV, POR, PREQ, PRNC, CM, CMNC; the order's F&A line is a `PO` line with no vendor), else blank (P89), `vendor` ← Vendor Name (`-` → blank), `description` ← a line-description column if present (`DESCRIPTION_COLUMNS`; `Document Description` is not one), `wbs` blank |
| `encumbrances` | GL detail, balance type EX or IE | as for actuals; `amount` ← Encumbrance Amount (issue +, relief −) |
| `payroll` | every payroll report, after D4 | `fiscal_year`, `fiscal_period` ← Fiscal Period, `account`, `object_code`, `person_id` ← Employee Id (hashed in `fact_cost`), `salary_or_ere`, `hours` ← Hours Worked, `amount` ← Expenditure Amount, `earn_date` ← Pay Period Earn Date when the export has it (`1900-01-01`, UA's value for lines in no pay period, → blank; P90) |
| `purchase_orders` | the newest month's PO report, when it has an `Encumbrance Flag` (otherwise None) | `account`, `po_number` ← PO Number, `frs_po_number`, `vendor` ← Vendor (Ledger Entry Description), `object_code`, `status` ← Encumbrance Flag (open / closed), `fiscal_year`, `fiscal_period` ← Period Number (blank for `BB`), `transaction_date`, `available` ← Available Balance of Encumbrance, `liquidated` ← Liquidated Encumbrance. Management information only: never cost |
| `control_totals` | the balances file of every month | `fiscal_year`, `fiscal_period` ← Period Number, `account`, `cum_expense` ← Total Expense and Transfers Out, `open_encumbrance` ← Encumbrances and Pre-Encumbrances, `budget` ← Budget. An account-period pulled twice takes the later folder's row |

Every row carries its own `src_file` (`<month>/<file>`), `src_sheet`, `src_row` and `src_sha256`
(`Ledger.per_row_sources`), so a `fact_cost` row traces to one row of one export. `Ledger.files` holds one combined entry
per frame and one `ua:<month>/<file>[:<sheet>]` entry per export.

**Crosswalks** (module constants). Balance types: `ACTUALS (BALANCE SHEET)` and `ACTUALS` → AC, `INTERNAL ENCUMBRANCE`
→ IE, `EXTERNAL ENCUMBRANCE` → EX, and the codes AC, IE, EX themselves. Labor consolidations: `PERSONAL SERVICES`, `PERS`.
A row with any other balance type, or a fiscal period outside 1–13, is kept out of the ledger and reported with its
dollars (CHK26). Every `Category Description` is kept; those other than `EXPENSES` are reported (CHK27). Encumbrance
flag (`ENCUMBRANCE_FLAGS`): `Y`, `YES`, `O`, `OPEN` → open; `N`, `NO`, `C`, `CLOSED` → closed; any other value keeps
the PO line out of the open purchase orders and is reported with its available balance (CHK26). These values are
assumed until a real dump is read: a value CHK26 reports belongs in the crosswalk once UA confirms its meaning.

**Duplicates across files (D4).** Within a month, a row of one stream that also appears in another export (the ITD
payroll file repeats rows of the monthly one) is kept once and reported (CHK25). The result is the same whatever order
the files are read in. An export that adds no row (each of its rows appears at least as often in another export) is
read last, so its rows are the ones dropped; CHK25 lists it as information. CHK25 warns only when exports overlap in part.

**Copies inside one export (P71, P88).** The data dump's sheets are several reports pasted one below another, so the
same transaction can appear three to eight times in one sheet. A new report starts a new *stretch*, and a row repeated
in a later stretch is a copy and is dropped. CHK31 reports the copies with their dollars, by stream and sheet. A row
repeated inside one stretch is kept, because it can be a real second transaction (two identical card charges in a
month). A row with no fiscal period (a balance brought forward) starts nothing. What starts a stretch depends on how
the report is sorted:

- **PO report:** in date order within each fiscal period, so the period going back starts a stretch, and so does the
  date going back within one period (a report that starts in the period the one above it ended in).
- **General ledger and payroll:** in post-date order, with lines for a just-closed period posted among the next
  period's. A step back of one month, and a date going back, happen hundreds of times inside one report, so they start
  nothing. A step back of two months or more does, and so does a repeated header row.

**Period 13 in that count (`[project] period_13`, P87).** Period 13 holds the year-end close. By default
(`"merge"`) it counts as period 12 when steps back are measured, so a close entry among June's or July's lines is
at most one month away from them. With `period_13 = "split"` it is a period of its own between period 12 and the
next year's period 1. Two things then change, and nothing else: in the PO report, going from period 13 back to 12
starts a stretch, as it did before P88; in the general ledger and payroll, a period-12 line posted among the next
year's period-1 lines is two months back, so it starts a stretch there too, and a line repeated across that point
is dropped as a copy. Every row keeps its own period in the data with either setting: the setting moves only where
a pasted report is taken to begin.

To tell two payroll lines apart, the row key also uses the pay period earn date, the payroll document number and the
document type (P88). Those columns are read for this only and never reach the outputs. Across exports they count
only when every payroll export in the month has them: the separate payroll reports do not, so a line that is in
one of those and in the data dump is still matched and counted once. A stream with no rule of its own (the
balances file) takes the PO report's.

**Open purchase orders (P71).** At the start of each fiscal year the PO report carries each open order's balance
forward as a row with that year and no period. The open-PO list and PO1 start from the latest such rows that are not
after the as-of, and add the open rows of that year (and later years) through the as-of. Earlier rows are left out,
since their net is already in the balance brought forward. An order closed at the year end has no such row and drops
out. Without these rows, every open row through the as-of is added. The cost report's list (`tables/open_pos.csv`) has
one row per order. The report gives an order one row per object code, plus its F&A encumbrance under the same PO
number with the vendor `ICR Encumbrance PO <number>`, and the list adds these together. `object_codes` names the
object codes, and `fa_available` is the F&A part of `available`. Rows with no PO number (`-`, such as F&A on a labor
pre-encumbrance, `ICR Encumbrance LLPE <document>`) are listed one per document.

**As-of (D5).** The newest month's as-of comes from its balances file's `Fiscal Year` and `Period Number`. Without a
balances file, it comes from the `ME<MM><YY>` month-end code in the file names, when they all agree; UA1 then warns,
because R2 has no control total for that month. UA1 fails if a balances file covers more than one period, if any
`ME<MM><YY>` code disagrees, if a month's as-of is unknown, or if `finrep.toml` `as_of` doesn't match. Fiscal years and
periods are read as the workbook readers read them (`4`, `04`, `4.0`, `2,027`); anything else is CHK26.

**Checks.** They are added to the build's checks before waivers are applied.

| Id | What | Status |
|---|---|---|
| UA0 | inventory: month, file, sheet, role, first and last fiscal period, rows, ignored rows, short hash; each month's last post date | INFO |
| UA1 | the as-of agrees: balances file, file names, `finrep.toml`; one period per balances file | PASS / WARN (a month without a balances file) / FAIL (**non-waivable**: a wrong as-of corrupts every table) |
| BAL1 | per month: Budget − Expense − Encumbrances = Budget Balance Available to the cent; Percent Used = (Expense + Encumbrances) ÷ Budget to the decimals UA printed | PASS / FAIL |
| R9 | GL labor lines (AC, labor consolidation) = payroll reports, per account and period up to the as-of, newest month; says so when the GL detail starts after the payroll (not inception-to-date, so R2 cannot tie) | PASS / WARN |
| UA2 | per pair of consecutive months: changes to actuals (GL AC + payroll) per account-period through the earlier as-of | INFO |
| PO1 | only with a PO report that has an `Encumbrance Flag`: the open orders' available balance (from the latest balances brought forward, P71) = the GL's external encumbrances (EX, issues less reliefs) per account through the as-of, newest month; F&A on labor pre-encumbrances (`ICR Encumbrance LLPE`/`LLPR` lines) is internal, not an order, and is left out (P88); also lists closed lines with money still available | PASS / WARN / INFO |
| ENC1 | open encumbrances = the balances file's Encumbrances and Pre-Encumbrances, per account at the as-of, newest month: external (EX) from inception plus internal (IE: payroll and F&A) of the as-of fiscal year only, since UA closes internal encumbrances at each year end and sets them up again (P88); the table splits the two | PASS / WARN / INFO |
| CHK31 | rows dropped as copies inside one export (a row repeated after the fiscal periods start again: reports pasted one after another), with dollars, by stream and sheet | PASS / WARN |
| CHK25 | rows dropped as copies of rows in another export, with dollars, by stream and file; an export wholly contained in another is information | PASS / INFO / WARN |
| CHK26 | rows outside the crosswalks, with dollars | PASS / WARN |
| CHK27 | GL categories other than `EXPENSES`, with dollars | PASS / INFO |
| CHK30 | rows with an account number below a table's end (after a blank row not followed by the header), not read, with dollars | PASS / WARN |
| FA1 / CHK24 | only with a line-description column: F&A lines (object 7950) recompute from `CHG <rate>% ON <obj> (<n>) <base>` at the `[[indirect]]` rate; CHK24 lists F&A charged on bases whose `object_codes.fa_base` is not True. Otherwise FA1 is INFO "not run" | PASS / WARN / INFO |
| PRIV | the columns dropped at read time | PASS |

The generic R2 then reconciles the newest month's detail to every month's balances file.

**Open questions and the defaults in force** (the plan's decisions P57, P65 and P66): the data dump's general ledger
has the line description (`Description`, the first of two columns of that name, confirmed by Ed), so FA1 and CHK24 run
on it; every sheet of the dump is inception-to-date (confirmed); labor categories still come from `team_map`, although
the dump's payroll carries `ABOR Code Description`; the reports may carry descriptions or codes, and the crosswalks take
both; the dump's PO Data has an `Encumbrance Flag`, which gives the open purchase orders (PO1, the cost report's open-PO
list) while the older PO History, which has none, is listed in UA0 and not used (P15, P46); "Payroll with SET" is
ordinary payroll (D4 removes its overlap); footers and grand totals are dropped and counted, not used as controls;
pre-encumbrances have no detail, so T1 shows the detail encumbrances (EX + IE) and the balances file's figure is the
reconciling item.

```python
from finrep.ua_analytics import read_months, to_ledger, checks

months = read_months("data/ua")  # oldest first
ledger = to_ledger(months)  # the generic Ledger
for r in checks(months):
    print(r.status, r.check_id, r.summary)
```

### Drafting `team_map` from the staff allocation

The payroll is keyed by Employee Id and finrep never reads names, so `team_map.csv` must list Employee Ids. Two tools
draft it from the monthly staff allocation (decision P68). They read names, locally, and refuse to write anywhere git
would track:

```bash
# 1. name -> Employee Id, from the Employee Name / Employee Id columns of the payroll exports
python tools/fill_staff_ids.py StaffAllocation.xlsx data/staff_ids.csv \
    "data/ua/2026-10/Data Dump.xlsx"
# 2. allocation tasks -> team and WBS leaf, one row per person and element, no names
python tools/staff_to_wbs.py StaffAllocation.xlsx data/staff_ids.csv data/team_map.csv --map task_map.csv --wbs wbs.csv
```

`fill_staff_ids.py` matches "Last,First Middle" to "First Last" (suffixes dropped) and keeps ids already in the file;
its `match` column flags `initial (check)` (Ed and Edward), `several ids` and `no match in payroll` for a person to
settle by hand. `staff_to_wbs.py` maps each task label to a team and a chargeable WBS leaf through the project's own `task_map.csv` (`task_key`, `instrument`, `team`, `wbs`), kept with its data, flags a
mapped code that is not an active chargeable leaf, prints the FTE by WBS code with its title and by team, and writes one row per person and element with
that element's FTE in `alloc_pct`; finrep divides a split person's labor across their rows in that proportion (P69).
Then set `team_map = "team_map.csv"` in `[paths]` and check the join with `finrep build -c ... --verbose`.

### Finding the people `team_map` misses

Warning CHK04 counts the people paid but not placed on the WBS; `tools/unmapped_staff.py` names them, so `team_map` can
be fixed in one pass (decision P74). It reads the accounting data as the build does (`finrep.project.read_accounting`:
the adapter, then `[filter] accounts`), takes the people from `finrep.ledger.unmapped_people` (the build's own join, so
the list is exactly what CHK04 counts) and looks up each Employee Id's name in payroll exports or a `staff_ids.csv`:

```bash
python tools/unmapped_staff.py project/finrep.toml          # names from data/staff_ids.csv and the as-of month's reports
python tools/unmapped_staff.py project/finrep.toml data/staff_ids.csv "data/ua/2026-10/Data Dump.xlsx"
python tools/unmapped_staff.py project/finrep.toml --add  # also append the draft rows to team_map.csv
```

```
INSTR, as of Oct 2026: 3 of 70 people in the payroll are not mapped (CHK04): 24 payroll lines, $45,588.00 in all, ...
names from: ME1026_ITD_Payroll_with_SET.csv

person_id  name             reason                                                       accounts  months               lines  hours
00900001   Invented,Ada     not in team_map                                              1000001   Jul 2026 – Oct 2026      8  320.0
00900002   Invented,Bo      not in team_map (team_map has '900002': fix the id there)    1000001   Jul 2026 – Oct 2026      8  160.0
00900003   (no name found)  in team_map without a wbs                                    1000002   Jul 2026 – Oct 2026      8   80.0

Rows to complete (team, wbs, labor_category, ...) and add to team_map.csv (or rerun with --add); team_map holds no names:
person_id,account,team,org,function,wbs,alloc_pct,labor_category,start,end,note
00900001,1000001,,,,,,,2026-07,2026-10,"added by unmapped_staff.py 2026-12-07: fill team, wbs, labor_category"
```

`reason` is `not in team_map` or `in team_map without a wbs`; an id that matches a `team_map` id once spaces, a trailing
`.0` and leading zeros are ignored is named, since that row needs its id retyped (as Text in Excel), not a new row.
The draft rows carry no names. With `--add` they are appended to the project's `team_map.csv` (`[paths] team_map`):
the existing lines are kept byte for byte, only people absent from the file are added (never twice, and not the
mistyped ids), and the file must be one git ignores (as `staff_to_wbs.py` writes it in `data/`). Fill `team`, `wbs`
and `labor_category` there; until the `wbs` is filled the person stays unmapped and a rerun lists them as
`in team_map without a wbs`, with their name. The tool prints names and Employee Ids to the terminal only, never a
person's dollars (only the total), and `--out` writes only where git ignores the file.

## Writing a new adapter

1. Produce a `pandas.DataFrame` with the `FACT_COLUMNS` of `finrep.ledger` for actuals (and encumbrances if you have them).
   The shortest route is to export your system into the four generic CSV files and use `finrep.ledger` unchanged; the
   next is to fill a `finrep.ledger.Ledger` from the native files, as `finrep.ua_analytics` does.
2. If the native export is richer (control sheets, pivots, several streams), write checks for it in the style of
   `finrep.checks`: a function returning `CheckResult` objects with their numbers, so `checks.md` carries the receipts.
3. Give it an entry point. `finrep.project.build` dispatches on `[project] adapter`: add the name to
   `finrep.config.ADAPTERS`, its required `[paths]` keys to `load_project` (as R7 issues), and a branch in `build` that
   returns the `Ledger` and the adapter's checks. A rule whose failure corrupts every table belongs in
   `finrep.checks.NON_WAIVABLE_RULES`.
4. Add a sanitized fixture under `tests/fixtures/`, or a generator that builds one in the test (as
   `tests/ua_synth.py` does), and a test that reproduces the export's own totals.
