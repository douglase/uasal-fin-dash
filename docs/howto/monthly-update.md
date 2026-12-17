# The monthly update, step by step

_For the person who runs the cycle, usually the project's financial analyst or project manager. No Python is needed:
the build runs when the files are pushed, or whoever maintains the software runs it for you._

## Each month

1. **Close the month.** Wait until the accounting office has closed the period. Set the report month (`as_of` in the
   settings file, for example `1971-12`), or ask whoever maintains the settings to set it. Anything posted after that
   month is left out and reported next month, which is why the as-of month must be a closed one.
2. **Drop in the extracts.** Replace the four files in `data/` with the new exports: `actuals.csv`, `payroll.csv`,
   `encumbrances.csv`, and `control_totals.csv`. Each export is cumulative from the start of the project, so each
   month's file supersedes the last; a partial export would make the cumulative columns wrong. The columns are listed in
   [Editing the inputs](editing-inputs.md#the-accounting-extracts). Do not open and re-save them in Excel (see the
   rules at the top of that page). A project that reads the University of Arizona's UA Analytics downloads instead
   gets a new folder each month, named for the month (for example `ua/2026-11/`), holding that month's downloads
   exactly as downloaded; earlier months' folders stay where they are.
3. **Update the forecast.** In `labor_forecast.csv`, adjust the full-time equivalents (FTE) by person and month for the
   open months. In `nonlabor_forecast.csv`, adjust travel, services, and materials. Hardware needs nothing here: it
   comes from the engineering budget's `costs.csv`. Ask the hardware lead to update the `WAG`, `ROM`, and `Quote`
   values and the `Need By` dates there. All of these move the estimate at completion, never the budget. A project
   set to forecast labor at the run rate (check F32 in the report) skips the FTE step: its labor forecast follows the
   last three months' actual pay.
4. **Log changes.** A newly authorized change goes in `changes.csv` with the status `authorized`. Anything still being
   negotiated goes in with `negotiated` or `under_consideration`, so it is listed but not counted: the budget moves only
   when the customer has agreed. Never edit `baseline.csv`: it stays the routed budget.
5. **Push.** Save the files and push them, or upload them through the repository's web interface. If your project is
   wired into a site build, as the example project is, the report appears on the site a few minutes later. Otherwise
   the software maintainer runs the three build commands and sends you the report. When the project's data has its
   own GitLab repository, upload the files on a new branch and open a merge request: its pipeline builds the reports,
   and the pipeline's *reports* job offers them under **Download artifacts**. Once merged, they also appear on the
   project's GitLab Pages site, if it has one. That repository's own front page lists the steps.
6. **Read the findings.** Open the report's first section. For each finding:
   - *A control total does not tie* (a waivable failure, listed first): find the transaction, ask the accounting
     office, and fix the extract. If the project has waivers turned on, record a waiver instead (step 8).
   - *A failure marked "not waivable"* (totals do not add up, a line on no work element, a broken work breakdown
     structure): the build stops and nothing is published until the input is fixed. These mean the report itself
     would be wrong.
   - *Funding shortfall*: nothing to fix in the data; it is a decision for leadership, and the report's
     **Decisions requested** list already carries it, with the month the funding runs out.
   - *The estimate moved* (F17 in section A): each bar should have an explanation you recognize. A change in the
     forecast for the months ahead that nobody decided on is usually a forecast file that was not updated.
   - *Stale hardware estimate* (check F23, listed in the findings): see step 3.
   - *People not in the team map* (warning F04): their pay sits on their account's default work element. Ask for the
     unmapped-staff listing, which names them and can add their rows to the team map for you to fill in (see
     [Editing the inputs](editing-inputs.md#team_mapcsv-people-mapped-to-team-account-and-work-element)).
   - *Remarks owed*: write the cause, impact, and corrective action (step 7).
7. **Explain variances.** Every row of the variances table (T6, section D) needs a remark. Add or edit rows in
   `narratives.csv`, keyed by the work element and the variance type: `month`, `cumulative`, or `at completion`.
8. **Waivers, only if your project turned them on.** Record a row in `waivers.csv` as described in
   [Editing the inputs](editing-inputs.md#waiverscsv-approved-exceptions-used-only-when-waivers-are-on); until it is
   approved the report prints `DRAFT` at the top.
9. **Send it.** The HTML file is self-contained and works with no network connection. Attach it or send the link.
10. **Keep the month's history file.** The build wrote `history/<year>-<month>.csv`. If your repository commits it
    automatically, there is nothing to do. Otherwise commit it with the month's other files, or download it from
    the pipeline's artifacts (`out/history/`) and upload it into `history/`. Next month's report needs it to show
    how the estimate moved.

## Once, at the start of a project

1. Write `wbs.csv`; see [Work breakdown structure](../guide/wbs.md). Push it and read the findings: a broken WBS is a
   non-waivable failure, so the build tells you exactly what to fix.
2. Fill `accounts.csv`, `object_codes.csv` (the accounting system's codes mapped to elements of cost),
   `team_map.csv`, and `rates.csv`.
3. Freeze the baseline in `baseline.csv`: the approved budget by work element, element of cost and month; for a
   University of Arizona project, the routed budget (see [Editing the inputs](editing-inputs.md#baselinecsv-the-frozen-plan)).
4. Record `funding.csv` and `milestones.csv`.
5. Ask the hardware lead to add `WBS`, `EOC` (element of cost), and `Need By` columns to the engineering budget's
   `costs.csv`, and point the settings file's `[budget]` section at those tables.

## Who owns what

| File | Owner | Changes |
|---|---|---|
| the four files in `data/` | accounting office export | monthly |
| the report month in the settings file | financial analyst | monthly |
| `labor_forecast.csv`, `nonlabor_forecast.csv` | project manager with team leads | monthly |
| `labor_risk.csv` (the labor uncertainties on the cost-risk page) | project manager with team leads | when the forecast's confidence changes |
| `narratives.csv`, `waivers.csv` | project manager; approvals by the designated approver | as needed |
| `changes.csv`, `funding.csv`, `milestones.csv` | project manager | when something changes |
| `history/` (one file per report) | written by the build; never edited | monthly |
| `budget/costs.csv`, `budget/specs.csv` | hardware lead, in the engineering budget repository | as estimates mature |
| `wbs.csv`, `accounts.csv`, `object_codes.csv`, `team_map.csv`, `rates.csv` | project office | rarely |
