# Editing the inputs

Every input is a plain CSV table that opens in Excel, Numbers, or a text editor. Three rules keep them safe:

- Keep the header row exactly as it is.
- Keep codes as text. Format the column as Text before typing `5.10`, or Excel turns it into `5.1`.
- Save as CSV in UTF-8. Dates are `YYYY-MM-DD`, months are `YYYY-MM`, and money is a plain number (`18500` or
  `$18,500` both work).

Paths on this page are relative to the project folder, the one that holds the settings file `finrep.toml`. The
[configuration reference](../guide/configuration.md) lists every setting; this page is about the tables people edit.

## The project's own tables

### `wbs.csv`: the work breakdown structure

One row per work element. The columns that matter day to day:

| Column | Meaning |
|---|---|
| `wbs`, `parent`, `level`, `title` | the code (`5.1.8.1`), its parent (`5.1.8`), its depth, and its name |
| `element_type` | `summary`, `control_account`, or `work_package` |
| `chargeable` | `Y` only on *leaves* that may carry cost. Money can never sit on a summary element |
| `report_in_t2` | `Y` to show this element as its own row in the work-element table; `N` rolls it into the nearest ancestor with `Y` |
| `active`, `status` | `active` is `N` for elements not used on this project; `status` is `proposed`, `confirm` (awaiting the principal investigator's confirmation), or `confirmed` |
| `nasa_l2`, `mil881_ref`, `basis` | which NASA Level 2 element and MIL-STD-881 element this maps to, and where it came from |
| `institution`, `cam`, `risk`, `description`, `hw_deliverables`, `data_deliverables` | the WBS dictionary; the site's WBS dictionary page is generated from them |

Rules the software enforces (check R10): codes unique, every parent exists one level up, `chargeable` is `Y` exactly on
active leaves, and no active summary without an active child. See [Work breakdown structure](../guide/wbs.md).

### `accounts.csv`: which accounts belong to the project

`account, sub_account, contract, product, default_wbs, fund_source, in_scope, note`. `default_wbs` is where a
transaction lands when nothing more specific (a purchase-order map or a person's team) says otherwise.

### `object_codes.csv`: the accounting system's codes mapped to elements of cost

`object_code, object_name, eoc, ...`. `eoc` (element of cost) is one of `LABOR_DIRECT`, `FRINGE`, `MATERIALS`,
`SUBCONTRACT`, `EQUIPMENT`, `TRAVEL`, `OTHER_DIRECT`, or `INDIRECT`. A code that is missing here shows up as warning
CHK01 and fails check R4 if it carries project money.

### `team_map.csv`: people mapped to team, account, and work element

`person_id, account, team, org, function, wbs, alloc_pct, labor_category, start, end, note`. `person_id` is the id
used in the payroll extract, never a name. `labor_category` must match `rates.csv`. If this file carries names, keep it
out of anything published; the software only ever publishes team totals.

The `person_id` must be the Employee Id exactly as the payroll report prints it, leading zeros included: in Excel,
format the column as Text before typing or pasting ids, or Excel drops the zeros and the person no longer matches.
A person who works on several work elements gets one row for each, with their share of time in `alloc_pct` (for
example 50 and 50, or 75 and 25); their pay is divided across those rows in the same proportion. A person with a
single row needs no `alloc_pct`. Anyone paid but not found here is shown as
"(unmapped)" on their account's default work element, and warning CHK04 counts them. To fix them, ask whoever runs the
build for the unmapped-staff listing. It shows, on their own screen only, each unmapped person's name and Employee Id,
the reason (not in this file; in it with no work element; or the id typed differently here, for example without its
leading zeros), their accounts and months, and the rows to add, without names. It never shows anyone's pay. It can
also add those rows to this file for you, one per missing person with the id, account and months filled in, so you
only fill in the team, work element and labor category; a person stays unmapped until their work element is filled.

For a University of Arizona project, the file can be drafted from the monthly staff allocation: one helper matches each name in the allocation to an
Employee Id from the payroll download, and a second turns the allocation's tasks into one team and work element per
person (see [Ingestion adapters](../guide/adapters.md#drafting-team_map-from-the-staff-allocation)). Both keep
their files in the git-ignored data folder, because the name list holds names next to ids. A person split across
several work elements gets one row per element.

### `rates.csv`: monthly rates by labor category and fiscal year

`labor_category, fiscal_year, monthly_loaded_rate, fringe_rate`. A *loaded* rate is the monthly salary cost used to
price the forecast; fringe is added from `fringe_rate`. The rates price the staffing forecast for anyone without recent
actuals and for to-be-hired positions. They are never published.

### `labor_forecast.csv`: the staffing forecast, in FTE

`person_id, team, wbs, labor_category, period, fte, note`. One row per person per month for the open months. Enter
full-time equivalents (FTE), not dollars: the software prices them, so no salaries are typed into a shared file. A
to-be-hired position uses an id such as `TBH-IT-01` and needs a `labor_category`. Rows for closed months are ignored
(warning CHK13): actuals win.

Instead of this file, the project's settings can ask for a **run rate**: the average labor of the last three closed
months (or another number of months) is assumed to continue every month until the end of the project. This file is
then not used for the forecast, and check CHK32 says so, with the run rate's monthly cost and total and this file's
total beside it. A run rate has no planned hires, departures or end of a phase; use it as a cross-check, or until a
staffing forecast exists. See [Configuration](../guide/configuration.md#forecast).

### `labor_risk.csv`: how uncertain the labor forecast is

`wbs, uncertainty, note`. Used only by the cost-risk page. One row per work element whose remaining labor is more
or less certain than the default (20%). The uncertainty is written as in `costs.csv`: `15%` for 15% either side,
`+40%/-10%` when the labor is more likely to run long than short, or a dollar figure such as `5000` on a single
lowest-level element. A row for a summary element (`5.1`) covers every element under it, unless one of those has a
row of its own. Say why in `note`. Leave the file out and every element uses the default.

### `nonlabor_forecast.csv`: everything else that is not hardware

`wbs, eoc, period, amount, basis, note`: travel, services, materials, and test facilities.

### `baseline.csv`: the frozen plan

`wbs, eoc, period, amount`. Written once at authority to proceed (the formal go-ahead; `baseline_date` in the settings
file) and then never edited. Changes go through `changes.csv`. For a University of Arizona project it is the routed
budget: the internal routing budget's categories mapped to elements of cost, spread over the work elements and over
the months of each budget period, so that its total equals the routed total to the cent. Use the same elements of
cost the accounting codes map to in `object_codes.csv`, so that plan and actual can be compared line for line. The
project's budget-from-routing design record (kept with its data) lists the conversion's steps and the checks
that tie it to the routing workbook. This
file is the budget (9b); it is not the estimate (see
[Budget and estimate](reading-the-report.md#budget-and-estimate-two-numbers-from-two-sources)).

### `changes.csv`: the change log

`change_id, date, status, wbs, eoc, period, delta, description`. `status` is `authorized` (counts toward the budget),
`negotiated`, or `under_consideration` (listed only). One change may span several rows: several work elements, months,
or elements of cost. Moving money between tasks is two rows whose amounts cancel; an award increase is positive rows
only.

### `funding.csv`: the money available, and when

`fiscal_year, source, amount_available, available_from, note`. One row per funding increment. `available_from` is
optional: the month (`2027-01`) the increment can first be spent. Leave it blank, or leave the column out, and the
increment counts from the first month of its fiscal year. Fill it in when an increment arrives partway through a
year: the funding runway (chart F18) then shows the months before it arrives as unfunded if the cost gets there first,
which the fiscal-year comparison cannot see. Enter only money the sponsor has made available or firmly committed;
an increment that is requested but not yet obligated belongs in `note` until it is.

### `milestones.csv`

`milestone, planned, actual, status, note`.

### The report history: `history/`

Nobody edits these files. Each build writes one, `history/<year>-<month>.csv`, with the report's headline numbers
and nothing about people. Next month's report reads it to show how the estimate moved (charts F16 and F17), so it
must be kept with the project's other files: a data repository on GitLab can commit it automatically (its front
page says how); otherwise download it from the pipeline's artifacts (`out/history/`) and upload it into
`history/`. A month whose file is missing is a gap in the trend, nothing worse.

### `po_map.csv`: purchase orders mapped to hardware specifications

`doc_number, spec, wbs, account, pct, note` (`wbs`, `account` and `pct` optional). Ties invoices and open purchase
orders (PO) in the accounting extract to the engineering budget's specification ids, so the hardware table can show
actual against estimate per specification, or to a work element for an order that buys no hardware (a subaward, a
consultant).

- `doc_number` is a document number of the extract or a purchase order number. A line matches its own document
  first, then its purchase order, so one row for the order also catches its payments, amendments and F&A. Map a
  document on its own when one order buys items for different specifications.
- Each row names a `spec` or a `wbs`, not both. F&A on an order lands on the order's work element but is never
  counted in the specification's actual or open order.
- Several rows for one `doc_number` split it: give each a `wbs` and a `pct`, adding to 100. Lines are split to
  the cent. A specification cannot be split.
- `account` limits a row to one account (for an order charged to two task orders); a row naming the account wins
  over a row for every account.

Unless a row is right, the build stops (rule R7).

### `liens.csv`: liens and threats against the reserve

`id, kind, wbs, task, justification, cost, schedule_days, encumbered, opened, closed, note`. One row per item the
project manager is carrying against the reserve. A **threat** (`kind` is `threat`) is a risk that might happen and
is being watched. A **lien** (`kind` is `lien`) is one that is likely to happen or already has: it must name the
task, say why (`justification`), and give its cost and its schedule impact in days. `encumbered` is the part of
the reserve already set aside for a lien. `opened` is the month the item went on the list; fill in `closed` when
it comes off, and leave the row in the file. When a lien is realized, put its cost in the forecast (or the new
quote in `costs.csv`) and close the lien in the same month, so it is not counted twice. The reserve itself is one
number in the settings file. Section K of the report shows the list against it; see
[Reserve, liens and threats](../guide/reserve.md) for the definitions, which are NASA's.

### `narratives.csv`: the variance remarks

`wbs, variance, cause, impact, corrective_action`, with `variance` one of `month`, `cumulative`, or `at completion`.
The work element is the row shown in the work-element table (T2), not necessarily a leaf.

### `waivers.csv`: approved exceptions (used only when waivers are on)

`check_id, reason, evidence, proposed_by, proposed_on, approved_by, approved_on`. The `check_id` is the id printed in
the findings (for example `R2:JO-7120-03:197206`); `*` wildcards are allowed. A row counts as approved only when both
`approved_by` and `approved_on` are filled; otherwise the report prints `DRAFT`. With waivers off, the default, the file
is ignored (see [Questions and answers](faq.md#a-failing-check-is-listed-at-the-top-of-the-report-is-the-report-wrong)).

## The accounting extracts

These four files in `data/` come from the accounting system; nobody edits them by hand.

| File | One row per | Columns |
|---|---|---|
| `actuals.csv` | posted non-payroll transaction | `post_date, fiscal_year, fiscal_period, account, object_code, object_name, amount, doc_number, vendor, description, wbs` (`wbs` optional) |
| `payroll.csv` | payroll distribution line | `fiscal_year, fiscal_period, account, object_code, person_id, salary_or_ere, hours, amount` (`post_date`, the pay date, optional: needed for the expense summary's pay-period view) |
| `encumbrances.csv` | commitment transaction | `fiscal_year, fiscal_period, account, object_code, doc_number, vendor, amount, description` (positive when a PO is issued, negative when relieved) |
| `control_totals.csv` | account and period | `fiscal_year, fiscal_period, account, cum_expense, open_encumbrance` |

If your accounting system exports something else, an adapter translates it; see
[Ingestion adapters](../guide/adapters.md). Two University of Arizona adapters are built in: one for the monthly
financial workbook, and one for the UA Analytics reports as downloaded (next section).

### University of Arizona: the UA Analytics reports, month by month

A University of Arizona project can use the UA Analytics reports, as downloaded, instead of the four files above. Its
`finrep.toml` then names the UA Analytics adapter and a reports folder (usually `data/ua`); whoever set up the project
does that once. It can also limit a report to some account numbers: the report then names them at the top, lists any
other account found in the downloads with its dollars, and stops if a listed account has no data at all.

Each month, after month-end:

1. Make a new folder inside `data/ua` named for the month, for example `data/ua/2026-10` for October 2026.
2. Put that month's downloads in it unchanged: the Current Account Balances workbook, the GFM Account Detail reports
   (main and SOBO accounts), the payroll reports (including the inception-to-date and SOBO ones) and the PO History.
   Keep the file names UA gives them; the `ME1026` in a name is the month-end code and is checked against the balances
   file. If UA sends the month as one *data dump* workbook instead (sheets ITD Payroll Data, Monthly Payroll Data, PO
   Data, Transactions Data, and Transactions & Payroll Data), put that workbook in the folder unchanged, **together
   with the Current Account Balances workbook**: the dump has no balances, and without them the build cannot tell
   which month it is and stops.
3. Change `as_of` in `finrep.toml` to the new month and rebuild.

Leave the earlier months' folders in place: their balances files are what each month's totals are checked against,
and comparing consecutive months shows charges posted late to an earlier month. Don't edit or rename columns, and don't
remove title rows, totals rows or footers; the adapter recognises each report by its column headings and skips those
rows itself, counting them in the inventory (check UA0). Don't add blank rows inside a sheet either: anything below a
blank row is read only if the column headings are repeated there, and rows that look like data below a blank row are
listed with their dollars (check CHK30). Names, supervisors, pay rates, position numbers and leave types are never read.
Like everything in `data/`, these files stay on your machine and are never committed.

If a report is missing, or comes from a different month, the findings at the top of `checks.md` say which file and what
to do. A month whose as-of disagrees with `finrep.toml` stops the build (check UA1).

## The engineering budget

`budget/costs.csv` and `budget/specs.csv` are maintained by the hardware lead in the pdmbomgen budget repository and
copied or linked here. The financial report needs three extra columns in `costs.csv`, which pdmbomgen passes through
untouched:

| Column | Meaning |
|---|---|
| `WBS` | the chargeable work element the specification's cost belongs to; the code may be followed by its title |
| `EOC` | `SUBCONTRACT`, `MATERIALS`, or `EQUIPMENT` |
| `Need By` | the month the remaining money will be spent (falls back to `Due`) |

These figures are the current best estimate for hardware: they move the estimate at completion (9a) and never the
budget (9b). A higher quote raises the estimate at completion by the increase plus any indirect rate on it, in the
specification's `Need By` month.

A specification whose actuals plus open orders already exceed its estimate is flagged (check CHK23, listed in the
findings): update the `WAG`, `ROM`, or `Quote` value. Write `[closed]` in the `Note` column when a procurement is
finished so that no remainder is forecast.
