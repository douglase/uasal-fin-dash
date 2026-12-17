# Public code, private data

finrep is published as public code; a project's accounting downloads, payroll and plan are not. The two live in
separate repositories, the way pdmbomgen's budget repositories work:

```text
finrep (GitHub, public)                  the code: pip-installable, with the three reports as package data
  └─ installed by ─┐
project data repository (GitLab, private)
  finrep.toml, wbs.csv, accounts.csv, ...  the project's tables
  ua/2026-10/, ua/2026-11/, ...            each month's UA Analytics downloads, unchanged
  history/2026-10.csv, ...                 each report's headline numbers, written by the build and committed
  requirements.txt                         finrep @ git+https://github.com/douglase/uasal-fin-dash.git@main
  .gitlab-ci.yml                           build + report on every push, merge request and schedule
```

Data never travels to GitHub: the GitLab runner pulls the code to the data. `template-data-repo/` in the finrep
repository is the starting point for a new data repository; its `README.md` lists the one-time steps and the monthly
routine.

## The pipeline

`.gitlab-ci.yml` has two jobs.

| Job | Runs on | Does | Keeps |
|---|---|---|---|
| `reports` | merge requests, the default branch, schedules, manual runs | installs `requirements.txt`; refuses to start without `FINREP_SALT`; `finrep build -c finrep.toml` then `finrep report -c finrep.toml` | `out/` as a job artifact for one year, downloadable by members with the Developer role or above (`artifacts:access: developer`), uploaded even when the build fails so `checks.md` can be read |
| `pages` | the default branch, only when `PUBLISH_PAGES` is `1` | copies the HTML reports, `checks.md`, `meta.json` and `tables/` into `public/` | a GitLab Pages site; never `fact_cost.csv` |

A non-waivable failure (R1, R3, R4, R7, R10, R11, UA1) makes `finrep build` exit 2, so the job and the pipeline fail
and no Pages site is published from it. Waivable findings are listed in the reports and do not stop the pipeline,
unless `[checks] waivers = true`.

CI/CD variables:

| Variable | Required | Purpose |
|---|---|---|
| `FINREP_SALT` | yes | the hashing salt for person keys ([Privacy](privacy.md)); masked and protected, never changed |
| `PUBLISH_PAGES` | no | `1` builds the Pages site from the default branch |
| `HISTORY_PUSH_TOKEN` | no | a project access token that may push to the default branch; lets the pipeline commit each month's history file (next section) |
| `FINDASH_TOKEN` | no | a read-only GitHub token, only while finrep's repository is private |

Without `FINREP_SALT`, `finrep` would make a random salt in each fresh runner, and every person would get a new key on
every run; the job stops instead. A person-keyed `labor_forecast.csv` only lines up with the actuals while the salt
stays the same.

## Keeping the report history

The trend and bridge in the cost report need last month's snapshot ([Report history and trend](history.md)), and a
pipeline starts from a fresh checkout: whatever is not committed is gone. `scripts/build_reports.sh` therefore ends
by handling `history/`:

- It copies the folder to `out/history/`, so the month's file is in the job's artifacts.
- On the default branch, with `HISTORY_PUSH_TOKEN` set, it commits `history/` and pushes that one commit back. The
  commit message carries `[skip ci]`, so it starts no pipeline. Nothing but `history/` is ever committed.
- On a merge request, or without the token, it commits nothing and says so. The merge request's report still shows
  the trend, because it reads the earlier months from the repository and makes its own month from the build.

The token is a project access token with the `write_repository` scope and a role allowed to push to the default
branch (*Maintainer* when the branch is protected). Stored as a masked, protected variable, it is available only to
pipelines on protected branches. Without it, someone uploads the month's file from the artifacts by hand; a month
that is never committed is a gap in the trend, not an error.

A weekly scheduled pipeline rebuilds the current month and may update its file (a finrep fix, a changed budget
repository). That is intended: a month's snapshot is its last build. Once `as_of` moves on, the file is not
touched again.

## Who can see what

- **The repository** holds raw employee IDs (in the payroll downloads) and must be private.
- **Job artifacts** hold all of `out/`, including the person-keyed `fact_cost.csv`. They are restricted to Developers
  and above, who can already read the raw downloads. On GitLab older than 16.11, replace `access: developer` with
  `public: false`.
- **The Pages site** holds what [the data model](data-model.md#files-on-disk) marks as publishable: the reports (labor
  dollars suppressed below `min_cell_headcount`), `checks.md` and the summary tables. Restrict Pages to project
  members before setting `PUBLISH_PAGES`; without Pages access control, a Pages site is readable by anyone who can
  reach the GitLab host.

## Which code built a report

`requirements.txt` tracks finrep's `main` branch, so a fix reaches the next run with no change in the data
repository, and so would a breaking change. Replace `main` with a commit or a tag to hold the code still. Either way,
each build records both repositories: `meta.json` has `finrep_version`, `git_commit` (the commit pip installed, read
from the distribution's PEP 610 `direct_url.json`) and `data_commit` (the data repository's commit, with
`+ uncommitted changes` when its files differ from it). The line under the title of `checks.md`, the report banners and
the provenance sections print the same.

## The UA workbook pipeline

`finrep build` and `finrep report` without `-c` (the hand-assembled monthly workbooks) still read this repository checkout's
`data/raw/` and `inputs/`, as before. They are not used by a data repository: its projects use the UA Analytics
adapter, which reads the raw downloads.

## Updating a data repository from the template

The template changes rarely. Compare a data repository's `.gitlab-ci.yml`, `requirements.txt` and `.gitignore` with
the template's and copy what changed; the tables and `finrep.toml` belong to the project.
