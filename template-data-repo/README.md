# Project financial reports (data repository)
_The month-end accounting downloads and planning tables of one project, and the pipeline that turns them into its
monthly cost reports._

<!-- When creating a repository from this template: rename the title, delete this comment, and work through
     "Set it up once" below. -->

This repository holds a project's **data**. The report **code**, finrep, is public and lives on GitHub; every pipeline
run installs it fresh and builds the reports from the files here, the way a pdmbomgen budget repository installs
pdmbomgen and clones its vault repository:

```
finrep           (code, public, installed on every run)      HOW the reports are built
budget repo      (pdmbomgen: specs.csv + costs.csv, cloned)  WHAT the hardware costs
this repository  (data, private: UA downloads + tables)      WHAT is reported
```

The layout mirrors pdmbomgen's `template-budget-repo`: `requirements.txt` names the tool, `.gitlab-ci.yml` calls
`scripts/build_reports.sh`, and `scripts/update_from_template.sh` refreshes that machinery from finrep without touching
the data.

Nothing in this repository is ever sent to GitHub. The reports are kept with each pipeline run on this GitLab, for
project members only.

## Each month

1. **Download** the month's UA Analytics reports once the month is closed.
2. **Upload them** into a new folder `ua/<year>-<month>/` (for example `ua/2026-11/`) through GitLab's web
   interface (**+** → **Upload file**, on a new branch), exactly as downloaded.
3. **Set the report month**: in `finrep.toml`, change `as_of` to the same month.
4. **Update the forecast and remarks** (`labor_forecast.csv`, `nonlabor_forecast.csv`, `narratives.csv`) if they
   changed.
5. **Open a merge request.** Its pipeline builds the reports. When it finishes, download them from the pipeline's
   `reports` job (**Download artifacts**) and read `checks.md` and the findings at the top of the cost report.
6. **Merge** once the findings are understood. If GitLab Pages is switched on, the reports appear on the project's
   Pages site a few minutes later.

A pipeline that fails has stopped on a *non-waivable* finding (the report would be wrong): the job's artifacts still
hold `out/checks.md`, which says what to fix.

The finrep documentation's how-to pages explain the report, the inputs and every finding.

## Set it up once

1. **Create the repository** on GitLab from this folder (copy it, commit, push), as a **private** project.
2. **Add the salt.** Under **Settings → CI/CD → Variables**, add `FINREP_SALT`: long random text (40 or more
   characters), *Masked* and *Protected*. Never change it afterwards: it is what turns employee IDs into the anonymous
   keys used in the outputs, so a new salt gives every person a new key.
3. **Fill in the tables.** Replace the values marked `REPLACE` in `finrep.toml`, the invented account in
   `accounts.csv` and the placeholder work breakdown structure in `wbs.csv`; fill in the other tables as the
   project's plan takes shape (they may stay empty at first). `task_map.csv` is for `tools/staff_to_wbs.py`, which
   drafts `team_map.csv` from a staff allocation workbook: it maps the allocation's task labels to teams and WBS leaves. The finrep guide's *Editing the inputs* page describes
   every column.
4. **Optional: the hardware budget from pdmbomgen.** If the project keeps a pdmbomgen budget repository, set
   `BUDGET_REPO_URL` in `.gitlab-ci.yml` (or as a CI/CD variable) to it and uncomment `[budget]` in `finrep.toml`:
   `scripts/build_reports.sh` then clones that repository into `budget/` before every build, so `costs.csv` is never
   copied by hand. For a private repository on the same GitLab, the URL form
   `https://gitlab-ci-token:${CI_JOB_TOKEN}@<host>/<group>/<budget-repo>.git` works once that project allowlists
   this one under **Settings → CI/CD → Job token permissions**. Add `VAULT_REPO_URL` and `VAULT_BOM_PATH` the same
   way (the BOM export, as the budget repository's own CI names them) and check R6 reconciles the hardware total
   against pdmbomgen's own roll-up. Ask the budget repository to trigger this pipeline when costs change, as its
   vault repository triggers it.
5. **Optional: a Pages site.** To browse the reports as a website instead of downloading them, first restrict Pages
   to project members (**Settings → General → Visibility → Pages: Only project members**; your GitLab administrator
   must have Pages access control enabled), then add the CI/CD variable `PUBLISH_PAGES` = `1`. The site carries the
   HTML reports, `checks.md` and the summary tables, never the person-keyed `fact_cost.csv`.
6. **Recommended: keep the report history.** Each build writes one small file, `history/<year>-<month>.csv`, with
   the month's headline numbers (no people, no pay). Next month's report reads it to show how the estimate at
   completion moved and why. The file has to be committed to this repository to be there next month. Create a
   project access token (**Settings → Access tokens**; role *Maintainer*, or any role allowed to push to the default
   branch; scope `write_repository`) and add it as the CI/CD variable `HISTORY_PUSH_TOKEN`, *Masked* and
   *Protected*. Every pipeline on the default branch then commits the month's file itself, with a commit that starts
   no new pipeline. Without the token, download `out/history/` from the `reports` job's artifacts once the month is
   merged and upload the month's file into `history/` by hand.
7. **Optional: a weekly schedule** (**Build → Pipeline schedules**), so fixes made to finrep reach the reports even in
   a week when nobody uploads anything.
8. **Optional: freeze the code.** `requirements.txt` follows finrep's main branch. Replace `main` with a commit or
   release tag to hold the code still, for example while a month-end is being reviewed. Every report names the finrep
   version and commit that built it, and this repository's commit.
9. **Later: refresh the machinery.** `bash scripts/update_from_template.sh` overwrites the CI file, the scripts,
   `requirements.txt` and `.gitignore` from the latest finrep template, keeps your `BUDGET_REPO_URL` and `VAULT_*`
   settings, and never touches `finrep.toml`, the tables or `ua/`. Review `git diff --cached`, then commit.

## Running it on your own computer

Not needed: the pipeline does it. For whoever maintains the setup, with Python 3.10 or later:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export FINREP_SALT='the same value as the CI/CD variable'
bash scripts/build_reports.sh            # finrep build -c finrep.toml, then finrep report -c finrep.toml
```

Without `FINREP_SALT`, finrep makes a local salt in `data/.salt` (never committed), and person keys will differ from
the pipeline's.
