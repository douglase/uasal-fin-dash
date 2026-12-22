# Contributing

`finrep` follows the [astropy development workflow](https://docs.astropy.org/en/latest/development/index.html) where it
fits a small project: documented public API, numpydoc docstrings, tests for every behavior, a changelog entry per change,
and narrative docs for every subpackage.

## Conventions

- **Style** is [PEP 8](https://peps.python.org/pep-0008/) at 99 columns, checked and formatted by
  [ruff](https://docs.astral.sh/ruff/) with the settings in `pyproject.toml` (`ruff format .` then `ruff check .`;
  CI runs both). Names follow PEP 8: `snake_case` functions and variables, `CapWords` classes, `UPPER_CASE` constants.
- **Docstrings** are [numpydoc](https://numpydoc.readthedocs.io/en/latest/format.html): a one-line summary, an extended
  description, then `Parameters`, `Returns`, `Raises`, `Notes`, `References`, `Examples` as needed. Module docstrings explain the
  module's role and its rules. `tools/build_api_docs.py` renders them into the [API reference](../api/); regenerating it is
  one of the [checks before a pull request](#checks-before-a-pull-request).
  Summaries are one line in the imperative mood ("Return ...", not "Returns ..."). Narrative documentation under
  `docs/` follows the [Google developer documentation style guide](https://developers.google.com/style): second person,
  present tense, active voice, sentence-case headings, one idea per sentence.
- **Examples** in docstrings are runnable (`>>>`); keep them short and true.
- **Public names** have no leading underscore and appear in the API pages; helpers do.
- **Tests** live in `tests/`, one file per module or behavior, and use the committed example and fixtures. Never add a test that
  needs real financial data.
- **The University of Arizona (UA) adapter is frozen behavior.** Changes to `finrep.workbook`, `finrep.actuals`,
  `finrep.build`, and `finrep.checks` need a receipt in the project's verification log (kept with its data, not in this
  repository) and must keep `tests/test_monthly_workbook.py` green.
- **Decisions are logged.** A design decision goes in the [decision log](decisions.md) (`P<n>` rows) with the date and
  who decided.
- **No project data in this repository.** It is public. Account numbers, dollar figures from real ledgers, waivers and
  receipts on real files belong in the project's data repository ([Public code, private data](../guide/deployment.md));
  tests and examples use invented values.
- **Licensing.** The project is MIT. A new source file starts with the two SPDX lines (a test checks), and nothing is
  copied in from elsewhere without recording its origin and license in [License notes](license.md). A pull request
  runs a license scan that fails on any license outside its allowlist.
- **Changelog.** Every user-visible change adds a line to `CHANGES.md` under the unreleased version, in the astropy sections:
  *New Features*, *API Changes*, *Bug Fixes*, *Other Changes and Additions*.

## Workflow

1. Open an issue describing the change.
2. Branch from the mainline branch (named in [Documentation](docs.md#publishing)) as `username/short-description`.
3. Make the change with tests and docs; run the [checks before a pull request](#checks-before-a-pull-request).
4. Open a pull request. The Tests workflow runs the suite on Linux (Python 3.11 and 3.13) and fails if the generated
   notebook or API pages are out of date with their generators. The site is published separately; see
   [Documentation](docs.md#publishing).
5. Squash and merge once reviewed.

## Checks before a pull request

```bash
pip install -e ".[dev,pdmbomgen]"
ruff format . && ruff check .                      # PEP 8 and numpydoc; CI runs both
pytest -q --cov=finrep --cov-fail-under=90          # CI keeps coverage at 90% or more
python3 tools/make_notebooks.py && git diff --stat finrep/notebooks/
python3 tools/build_api_docs.py
bash scripts/build_site.sh _site        # the whole published site, locally
```

Keep functions short enough to read in one screen: a function that grows past about 60 lines is
usually several steps, each worth a name and a docstring.

## Versioning

Semantic versions in `pyproject.toml`; a git tag per release (`v0.2.0`). The changelog's unreleased section becomes the
release notes.

## Code of conduct

Be kind; assume good faith; keep financial data out of the repository.
