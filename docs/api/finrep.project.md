# `finrep.project`

Drive the generic pipeline: `finrep build` and `finrep report` with `-c finrep.toml`.

`build` reads a project (`finrep.config`), the ledger (`finrep.ledger`, or the raw
UA Analytics reports through `finrep.ua_analytics` when `[project] adapter =
"ua_analytics"`) and the
pdmbomgen tables (`finrep.pdmbom`), adds the forecast and plan rows (`finrep.forecast`),
assembles `fact_cost` (`finrep.model`), runs the checks (`finrep.controls`) and writes
`out/`. `render` executes the project's notebooks on `out/` and exports offline HTML.

Outputs under `<project>/out/` (git-ignored by default)

`fact_cost.csv`
    Every row, person-keyed labor included: **local only**.
`hardware.csv`
    T5 inputs per pdmbomgen spec.
`tables/T1.csv` ... `tables/T7_changes.csv`
    The report tables as CSV, for people who want the numbers without the notebook.
`checks.md` / `checks.json`
    Every check with its numbers (the receipts); safe to share (aggregates only).
`tables/history.csv`, `tables/runway.csv`, `tables/variance_by_month.csv`
    The headline numbers of every report in the history, cost against funding by month, and the
    cumulative variance per work element and month (F16, F18, F19).
`meta.json`
    Provenance: input hashes, as-of, finrep's version and commit (`code_version`), the
    project repository's commit (`data_commit`), pdmbomgen upstream commit, build time.

With `[paths] history`, `build` also writes the as-of month's snapshot into the project's
history folder, outside `out/`, to be committed with the project's data (`finrep.history`).

## Functions

| Function | Summary |
|---|---|
| [`build`](#build) | Run the whole generic pipeline for one project and write `out/`. |
| [`check_built`](#check_built) | Refuse to report on an `out/` that `finrep build` did not make from these settings. |
| [`code_version`](#code_version) | Finrep's version and the commit of its code. |
| [`data_commit`](#data_commit) | Return the commit of the repository holding the project. |
| [`inject_nav`](#inject_nav) | Add a sticky two-row navigation bar after `<body>`. |
| [`read_accounting`](#read_accounting) | Return the accounting data as `build` reads it. |
| [`read_fact_cost`](#read_fact_cost) | Read `out/fact_cost.csv` back with the right dtypes (codes as text, money as float). |
| [`render`](#render) | Execute each `[notebooks]` entry on the project's `out/` and export offline HTML. |
| [`wbs_anchor`](#wbs_anchor) | Return the heading id of a WBS element's entry in `WBS_DICTIONARY.md`. |
| [`wbs_dictionary`](#wbs_dictionary) | Write `out/WBS_DICTIONARY.md`: an indented tree and one section per element. |

## Classes

| Class | Summary |
|---|---|
| [`StaleBuild`](#stalebuild) | Raised by `render` when `out/` was not built from the current `finrep.toml`. |

## Module constants

- `NOTEBOOK_DIR` = `PosixPath('<repo>/finrep/notebooks')`
- `ROOT` = `PosixPath('<repo>')`
- `NAV_CSS` = `'<style>\n#finrep-nav{position:sticky;top:0;z-index:1000;background:#14213D;color:#FBFBF8;\nfont:13px/1.4 Inter,system-ui,sans-serif;\npadding:6px 16px 7px;b...`

### build

```python
finrep.project.build(config: 'str | Path', quiet: 'bool' = False, waivers: 'bool | None' = None, verbose: 'bool' = False, explain_wbs: 'list[str] | None' = None) -> 'int'
```

Run the whole generic pipeline for one project and write `out/`.

**Parameters**

- **config** (*str or pathlib.Path*): Path to `finrep.toml`.
- **quiet** (*bool, optional*): Suppress the console summary.
- **waivers** (*bool, optional*): Apply `waivers.csv` and require a waiver for every waivable failure. `None` (default) takes `[checks] waivers` from `finrep.toml`, itself False by default.
- **verbose** (*bool, optional*): Print each step's diagnostics to standard error (`finrep.diagnose`): the settings as resolved, what the adapter read, the account filter, the payroll's join to `team_map` and the labor by team. Counts, accounts, WBS codes and dollars by account only, never a name or an Employee Id. Outputs are the same with or without it.
- **explain_wbs** (*list of str, optional*): WBS codes to explain on standard error (`finrep.diagnose.wbs_lines`): every actual, open order, forecast and budget row on each code or below it, grouped by account and by how the row got its WBS. Outputs are the same with or without it.

**Returns**

- **int**: 0 on success; 2 when a **non-waivable** check fails (R1, R3, R4, R7, R10: the report's own arithmetic or structure; R11: an account in `[filter] accounts` with no data; UA1: the UA Analytics as-of), or, with waivers enabled, when a waivable check fails without a covering waiver. Outputs are still written so the failure can be inspected. With waivers off, waivable failures are listed at the top of the report and do not block.

### check_built

```python
finrep.project.check_built(project, config: 'str | Path') -> 'None'
```

Refuse to report on an `out/` that `finrep build` did not make from these settings.

`finrep report` only renders `out/`; after an edit to `finrep.toml` (a new
`[filter] accounts`, say) the old build would be reported as if it were the new one.
Edits to `[notebooks]` and `[nav]` change only the rendering and are allowed.

**Raises**

- **StaleBuild**: `out/meta.json` is missing, predates the settings fingerprint, or records other settings; the message names the `[filter] accounts` change when there is one.

### code_version

```python
finrep.project.code_version() -> 'tuple[str, str]'
```

Finrep's version and the commit of its code.

**Returns**

- **version** (*str*): The installed distribution's version, or `"unknown"` when finrep runs from a `PYTHONPATH` without being installed.
- **commit** (*str*): A checkout's own `git` commit (`pip install -e .`); for a copy pip-installed from git (`finrep @ git+https://...`, as a data repository's CI does), the commit pip recorded in the distribution's `direct_url.json` (PEP 610); otherwise `"unknown"`.

### data_commit

```python
finrep.project.data_commit(root: 'Path') -> 'str'
```

Return the commit of the repository holding the project.

`"<sha>"`, or `"<sha> + uncommitted changes"` when files under `root` differ from
it; `""` outside git.

### inject_nav

```python
finrep.project.inject_nav(html: 'str', sections: 'list', reports: 'list', current: 'str') -> 'str'
```

Add a sticky two-row navigation bar after `<body>`.

The top row lists every report of the project (`reports`: `(title, href)` pairs in
`[notebooks]` order followed by the `[nav] links` entries, such as pdmbomgen's budget
dashboard and bill of materials; the one whose title is `current` is marked; a third tuple
element `"right"` floats the entry to the far end, as the example does with its link to the
documentation site); the second, smaller row
holds this report's section links. `sections` is a list of `[label, anchor_id]` pairs
(notebook metadata `finrep_nav`); the notebook writes
`<a id="anchor" class="finrep-anchor"></a>` before each section heading.

### read_accounting

```python
finrep.project.read_accounting(project: 'Project') -> 'Ledger'
```

Return the accounting data as `build` reads it.

The project's adapter is applied first, then `[filter] accounts`.

**Parameters**

- **project** (*Project*)

**Returns**

- **Ledger**: Payroll rows carry the raw Employee Id in `person_id` (`build` hashes it before anything is stored): for local tools such as `tools/unmapped_staff.py`, never for output.

### read_fact_cost

```python
finrep.project.read_fact_cost(out_dir: 'str | Path') -> 'pd.DataFrame'
```

Read `out/fact_cost.csv` back with the right dtypes (codes as text, money as float).

### render

```python
finrep.project.render(config: 'str | Path', kernel: 'str' = 'python3', which: 'list[str] | None' = None) -> 'list[Path]'
```

Execute each `[notebooks]` entry on the project's `out/` and export offline HTML.

The first code cell of every notebook is a parameters cell; its `CONFIG = ...` line is
rewritten to the absolute path of `finrep.toml` before execution (papermill-compatible).

**Returns**

- **list of pathlib.Path**: The HTML files written to `out/`.

**Raises**

- **StaleBuild**: See `check_built`: `out/` was not built from the current `finrep.toml`.

### wbs_anchor

```python
finrep.project.wbs_anchor(code: 'str') -> 'str'
```

Return the heading id of a WBS element's entry in `WBS_DICTIONARY.md`.

For example `5.1.7.1` -> `wbs-5-1-7-1`.

The dictionary writes it as a docsify `:id=` suffix, so the published site answers
`WBS_DICTIONARY?id=wbs-5-1-7-1`; the budget report links each row to it through the
`[nav] wbs_dictionary` URL template (`{code}` is replaced by this anchor).

### wbs_dictionary

```python
finrep.project.wbs_dictionary(config: 'str | Path') -> 'Path'
```

Write `out/WBS_DICTIONARY.md`: an indented tree and one section per element.

Plan step 7.

### StaleBuild

```python
class finrep.project.StaleBuild(...)
```

Raised by `render` when `out/` was not built from the current `finrep.toml`.
