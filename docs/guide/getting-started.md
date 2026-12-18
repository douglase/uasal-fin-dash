# Getting started

Three commands take a project directory to a rendered cost report, checks with receipts, and a work breakdown
structure (WBS) dictionary. The worked example is the quickest way to see them.

## Build the example

```bash
finrep build -c examples/carruthers/finrep.toml
```

```
FUVC: 2,943 fact rows · as of Dec 1971 · 7c $943,389.54 · EAC $1,202,425.40 · budget (9b) $1,178,042.13
  FAIL (waivable)      R2:JO-7120-03:197206: control $28,536.91 vs detail $26,676.91: Δ $1,860.00
  WARN                 CHK11: 2 row(s)
  WARN                 CHK16: FY1972: EAC exceeds cumulative funding by $56,282.40; FY1973: EAC exceeds cumulative funding by $52,425.40
  WARN                 CHK19: 4 row(s)
  WARN                 CHK23: 2 row(s)
  WARN                 R2: 71 of 72 account-periods tie to the cent; 1 differ (listed separately)
wrote /path/to/uasal-fin-dash/examples/carruthers/out/ (release; waivers off)
```

The one failing check is *waivable*, so it is listed first and the build still succeeds; `finrep build --waivers`
applies the example's approved waiver instead (see [Checks and waivers](checks-and-waivers.md)).

`out/` now holds the files listed under [Files on disk](data-model.md#files-on-disk); `fact_cost.csv` is local only.

## Render the report

```bash
finrep report -c examples/carruthers/finrep.toml
```

executes the notebook named under `[notebooks]` in `finrep.toml` and writes `out/ledger_cost_report.html` (section A at a glance, then sections B to J of NF 533-style detail) and
`out/ledger_budget_report.html` (the budget by WBS) and `out/ledger_expense_summary.html` (the month and the last pay
periods with their top expenses), self-contained HTML files with a navigation bar between them.

## Generate the WBS dictionary

```bash
finrep wbs-doc -c examples/carruthers/finrep.toml
```

writes `out/WBS_DICTIONARY.md` from `wbs.csv`: an indented tree and one section per element.

## Start your own project

1. Copy `examples/carruthers/` to a new directory and delete `data/`, `make_data.py` and `out/`.
2. Edit `finrep.toml`: name, performer, customer, `as_of`, `period_start`, `period_end`, `fy_start_month`, the indirect rates.
3. Replace the tables (see [Editing the inputs](../howto/editing-inputs.md)); keep the column headers.
4. Export the four accounting files into `data/` (or write an [adapter](adapters.md)).
5. Point `[budget]` at your pdmbomgen tables, with `WBS`, `EOC` and `Need By` columns in `costs.csv`.
6. Run `finrep check -c yourproject/finrep.toml`, then `finrep build -c yourproject/finrep.toml`, then
   `finrep report -c yourproject/finrep.toml`.

## When a build does not do what you expect

```bash
finrep build -c yourproject/finrep.toml --verbose
```

prints each step to standard error as it runs (module `finrep.diagnose`): every `[paths]` and `[budget]` entry as
resolved, with its rows or `MISSING`; what the adapter read (rows, accounts, fiscal periods and dollars per frame, and
the files); what `[filter] accounts` left out; rows that still repeat another row exactly after the
adapter has dropped copies (kept, as separate transactions); purchase orders with more than one row in the PO report,
with the open total read several ways (rows added up; each order's latest row; its largest row; from the balances
brought forward, as finrep does) next to the general ledger's encumbrances on
the same order numbers, and the orders where the readings differ most listed row by row with their source rows; how
the payroll joined `team_map`; the labor by team; and every check that did not pass. The files written are the same with or without it. For example, a `team_map` that does not join:

```
[debug    0.3s] payroll -> team_map join
    payroll: 3 people · id format: 6 digits: 3
    team_map: 4 rows · 4 distinct person_id · id format: number ending .0 (read as a decimal): 1; ...
    join: 1 of 3 payroll people found in team_map; 2 not found ($32,488.00, shown as (unmapped), check CHK04)
    hint: 1 of the missing would match if spaces, a trailing .0 or leading zeros were ignored; ...
```

Employee Ids are described by their format, never shown, and no name or per-person pay is printed, so the output can
be pasted into a ticket ([Privacy](privacy.md)).

### Why is money on this WBS element?

```bash
finrep build -c yourproject/finrep.toml --explain-wbs 5.2
```

lists, on standard error, every row on element 5.2 and below it (and any element `report_in_t2` rolls up into it):
the element's place in `wbs.csv`, the accounts whose `default_wbs` points here, its budget (9b), and then the actuals
(7c), encumbrances (10), forecast (8a–8c) and budget rows, grouped by leaf, account and *how the row got its WBS*:

```
why money is on WBS 5.1.1 (as of Dec 1971)
    accounts.csv sends unplaced rows of these accounts here (default_wbs): JO-7120-01 -> 5.1.1.1
    budget (9b) on 5.1.1 and below: $67,353.51
    actual to the as-of (7c): 178 rows · $173,141.13
      5.1.1.1 · account JO-7120-01 · the account's default_wbs in accounts.csv: 126 rows · $138,491.37 · object codes 9100
      5.1.1.4 · account JO-7120-01 · the person's team_map.csv row: 30 rows · dollars not shown (under 3 people) · 1 person
```

The rules are those of the adapter ([WBS assignment](adapters.md)): the row's own `wbs`, a purchase order's `po_map`
spec and its `costs.csv` WBS, the person's `team_map` row, or the account's `default_wbs`; forecast and budget rows
name the file they came from (`labor_forecast.csv`, `nonlabor_forecast.csv`, `costs.csv`, `[[indirect]]`,
`baseline.csv`, `changes.csv`). Give `--explain-wbs` more than once for several elements. `funding.csv` is by fiscal
year and places nothing on the WBS. A labor group of fewer people than `min_cell_headcount` shows no dollars of its
own. Check CHK33 lists every element that carries cost but has no budget, so the elements worth explaining are named
in every build.

## In Python

Everything the command does is importable, which is how the notebooks and tests work:

```python
from finrep.config import load_project
from finrep.project import build, read_fact_cost
from finrep import tables as T

build("examples/carruthers/finrep.toml", quiet=True)
project = load_project("examples/carruthers/finrep.toml")
fact = read_fact_cost(project.out_dir)
t1 = T.t1(fact, project)
print(t1.loc["TOTAL", ["7c", "9a", "9b", "10"]])  # NF 533M columns
```

## The University of Arizona workbook path

The original pipeline, built for the University of Arizona instrument project this package started on, runs
with no `-c`; see [Ingestion adapters](adapters.md#the-university-of-arizona-workbook-adapter-finrepworkbook-finrepactuals-finrepbuild).
