# Installation

## Requirements

- Python 3.10 or later (on 3.10 the `tomli` backport is installed automatically).
- `pandas` ≥ 2.0, `openpyxl` ≥ 3.1 and, for the reports, `altair`, `vl-convert-python`, `nbformat`, `nbclient`,
  `nbconvert` and `ipykernel` (all installed automatically).
- Optional: [pdmbomgen](https://github.com/douglase/pdmbomgen) with its `mc` extra, so check R6 reconciles against pdmbomgen's
  own roll-up and the report's hardware section carries a Monte Carlo cost-risk range on the remaining hardware.

## Install

From a clone, in a virtual environment:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[test]"
pip install "pdmbomgen[mc] @ git+https://github.com/douglase/pdmbomgen.git@main"
```

The `pdmbomgen` extra does the same in one step: `pip install -e ".[test,pdmbomgen]"`. The `report` extra is kept, empty,
so older instructions (`".[test,report]"`) still work. If `finrep report -c` says a package is missing, it prints the
command that installs it for the Python it ran under.

Check:

```bash
pytest -q
finrep check -c examples/carruthers/finrep.toml
```

## As a library, in a project's data repository

A project whose data lives in its own repository (see [Public code, private data](deployment.md)) installs finrep
from GitHub rather than from a clone, through that repository's `requirements.txt`:

```text
finrep @ git+https://github.com/douglase/uasal-fin-dash.git@main
```

The shipped reports come with the package, so `finrep build -c finrep.toml` and `finrep report -c finrep.toml` run from
the data repository's folder with no checkout of this repository. `meta.json` records the version and the commit pip installed.

## What gets installed

The `finrep` package, its three report notebooks (`finrep/notebooks/`) and the `finrep` command (`finrep --help`).
Nothing is written outside the virtual environment; builds write only to the project's `out/` directory.

## Windows

Everything is pure Python; use `.venv\Scripts\activate`. The CSV rules in [Editing the inputs](../howto/editing-inputs.md)
apply.
