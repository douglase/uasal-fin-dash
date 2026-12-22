# License notes

_finrep's own license, the license of every dependency and vendored file, where the bundled data comes from, and
the automated scan that keeps a later contribution from bringing in code under other terms. Decision P89._

## This project's license

MIT; the full text is in [LICENSE](https://github.com/douglase/uasal-fin-dash/blob/main/LICENSE). The copyright line is `Copyright (c) 2026 E Douglas,
University of Arizona and contributors`. Every Python, shell and workflow file, and `pyproject.toml`, opens with:

```
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
```

A test (`tests/test_scancode_allowlist.py`) fails when a tracked source file lacks the two lines. Three kinds of
file carry no header: the generated notebooks (JSON), the Markdown and CSV files, and everything under
`template-data-repo/`, which becomes the content of a project's own repository once copied out.

## Dependencies

None of these is copied into the repository; `pip` installs them. All are permissive and compatible with MIT.

| Package | License | Role | How verified |
|---|---|---|---|
| [pandas](https://pypi.org/project/pandas/) | BSD-3-Clause | runtime | license text in the installed distribution |
| [numpy](https://pypi.org/project/numpy/) | BSD-3-Clause (with 0BSD, MIT, Zlib and CC0-1.0 components) | runtime, through pandas; imported directly | `License-Expression` metadata |
| [openpyxl](https://pypi.org/project/openpyxl/) and its dependency et_xmlfile | MIT | runtime (reads workbooks) | metadata and license file |
| [tomli](https://pypi.org/project/tomli/) | MIT | runtime on Python 3.10 only | `License-Expression` metadata |
| [altair](https://pypi.org/project/altair/) | BSD-3-Clause | runtime (charts) | `License-Expression` metadata |
| [vl-convert-python](https://pypi.org/project/vl-convert-python/) | BSD-3-Clause | runtime (builds the offline chart bundle) | metadata and license file |
| [nbformat](https://pypi.org/project/nbformat/), [nbclient](https://pypi.org/project/nbclient/), [nbconvert](https://pypi.org/project/nbconvert/), [ipykernel](https://pypi.org/project/ipykernel/) | BSD-3-Clause | runtime (executes and exports the report notebooks) | license text in each installed distribution |
| [pdmbomgen](https://github.com/douglase/pdmbomgen) | MIT, same copyright holder | optional (`[pdmbomgen]` extra: hardware roll-up and Monte Carlo engine) | its `LICENSE` |
| [pytest](https://pypi.org/project/pytest/), [pytest-cov](https://pypi.org/project/pytest-cov/), [PyYAML](https://pypi.org/project/PyYAML/) | MIT | tests only | metadata |
| [ruff](https://pypi.org/project/ruff/) | MIT | development only (format and lint) | `License-Expression` metadata |

Those packages bring their own dependencies (Jupyter's stack, jinja2, jsonschema, python-dateutil and others). The
ones inspected are BSD, MIT, Apache-2.0 or PSF-2.0; they were not all audited one by one.

## Original code

No code was copied or adapted from another project, a documentation page or a forum answer. The chart conventions
in `finrep/figures.py` follow a written method (one axis, fixed color slots); the palette is a list of color
values, not code. The project was largely written with Claude Code, under the direction of the copyright holder.

## Vendored files

`docs/vendor/` is the only vendored directory. It holds the client-side documentation site:

| Files | Project | Version | License | Notice |
|---|---|---|---|---|
| `docsify.min.js`, `search.min.js`, `vue.css` | [docsify](https://github.com/docsifyjs/docsify) | 4.13.1 | MIT | `docs/vendor/LICENSE-docsify.txt` |
| `prism-bash.min.js`, `prism-python.min.js`, `prism-toml.min.js`, `prism-yaml.min.js` | [Prism](https://github.com/PrismJS/prism) | 1.29.0 | MIT | `docs/vendor/LICENSE-prism.txt` |

The six script files were compared byte for byte with the npm release tarballs of those versions and are
identical. `vue.css` differs from the release in one place: the Google Fonts `@import` was removed, so the site
makes no outside request. The minified files carry no notice of their own, so the two license texts, taken from
the same tarballs, sit beside them. The installed package does not include `docs/`. docsify's bundle inlines its
own MIT dependencies (marked, tinydate) as built upstream.

No fonts or images are bundled. The one figure, `docs/development/img/feature-ranking.svg`, was drawn for this
project.

## What a generated report carries

A report is one HTML file that works with no network. To draw its charts it contains a script bundle that
`vl-convert` builds from Vega, Vega-Lite and Vega-Embed (BSD-3-Clause, University of Washington Interactive Data
Lab) and the D3 modules they use (ISC, Mike Bostock). The bundle has no notices of its own, so
`finrep.figures.vega_bundle_html` writes one into every report (`finrep/chart_bundle_notice.txt`), naming those
libraries, their licenses and where the texts are. The page styling that `nbconvert` adds carries its own notices. None of this is in the repository:
it is produced when a report is built.

## Example and reference data

| Data | Origin | Terms |
|---|---|---|
| `examples/carruthers/data/`, `labor_forecast.csv`, `baseline.csv`, `history/` | written by `make_data.py` and `make_history.py` in the same folder: every dollar, person and transaction is invented | this project's, MIT |
| the other tables in `examples/carruthers/` | written for the example; the instrument, institutions and Apollo 16 dates are historical facts | this project's, MIT |
| `examples/carruthers/budget/` | pdmbomgen's Carruthers mockup (commit in `UPSTREAM_COMMIT.txt`), with three columns added | MIT, same copyright holder |
| `tests/ua_synth.py` and every test fixture | synthetic: invented accounts, people and vendors | this project's, MIT |
| `inputs/seeds/ua_object_codes_source.csv`, and the `object_codes.csv` files built from it | the University of Arizona's object-code listing (the `source` column names the workbook), with this project's element-of-cost mapping added | see the open item below |
| the quotation in `finrep/reserve.py` and `docs/guide/reserve.md` | NASA Project Planning and Control Handbook, NASA/SP-2016-3424 | a work of the US Government: not subject to copyright in the United States |
| NF 533 column headings, and the practices cited from NASA and GAO documents | NASA Form 533M, NPR 9501.2E, GAO guides | US Government works; cited, with short quotations |

No real accounting data, account number, person or project figure is in the repository (decisions P63 and P79).

**Open item: the object-code listing.** The listing is a university's chart of object codes: short factual
labels, published for its own departments. Nobody has confirmed in writing that it may be redistributed under
MIT. The mapping to elements of cost is this project's own work. Until the copyright holder confirms with the
university, treat the listing as included by courtesy of its source, not as MIT-licensed data.

## Enforced license scanning

Every pull request and every push to `main` runs a pinned
[scancode-toolkit](https://github.com/aboutcode-org/scancode-toolkit) scan over the tree
(`.github/workflows/scancode.yml`). `scripts/check_scancode_allowlist.py` then reads the report and fails the
build on any detected license that is not in its `ALLOWED` table, which today holds one entry, MIT. The full
report is kept with the workflow run for 30 days.

To accept another license, for a new vendored file say, add its key to `ALLOWED` with the reason, and add the
file to the tables above. To run the scan before pushing:

```bash
pip install scancode-toolkit==32.5.0 cffi pluggy==1.6.0     # in its own virtual environment: it is large
scancode --license --copyright --info --ignore '*/docs/development/license.md' \
  --ignore '*/scripts/check_scancode_allowlist.py' --ignore '*/tests/test_scancode_allowlist.py' \
  --ignore '*/finrep/chart_bundle_notice.txt' --ignore '*/template-data-repo/*' \
  --json-pp /tmp/scancode.json .
python scripts/check_scancode_allowlist.py /tmp/scancode.json
```

Run it on a clean checkout: a built `examples/carruthers/out/` holds reports whose bundled libraries the scan
would report. Two things to know when changing the setup:

- This page, the checker, its test and `finrep/chart_bundle_notice.txt` (the notice written into reports) name
  other licenses in prose, so the scan leaves them out. Left in, the scanner would read those names as if the
  files were under those terms.
- An `--ignore` pattern must start with `*/`. The scanner matches patterns against paths that begin with the
  scanned folder's name, so a pattern written from the repository root silently matches nothing.
- The scanner reads the workflow file too. A comment there that spells out a license identifier is reported as
  that license.

Dependabot (`.github/dependabot.yml`) opens pull requests each week for new versions of the GitHub Actions and of
the Python dependencies in `pyproject.toml`. The Actions are pinned to release tags, never to a branch.
