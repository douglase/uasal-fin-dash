# Testing

After [installation](../guide/installation.md), run `pytest -q`.

## What the suite covers

| File | Covers |
|---|---|
| `tests/test_monthly_workbook.py` | the University of Arizona workbook adapter on synthetic workbooks: sheet classification, windows, inception-to-date replay, payroll = general ledger, privacy at read time |
| `tests/test_wbs.py` | WBS normalization and every R10 sub-rule (one failing fixture each) |
| `tests/test_seeds.py`, `test_periods.py`, `test_snapshots.py`, `test_privacy.py` | the shared pieces: the UA object-code seed (every Travel-group code maps to `TRAVEL`), fiscal periods, snapshots; complementary suppression cannot be undone by subtraction |
| `tests/test_ledger_pipeline.py` | the generic pipeline on the Carruthers example: the build lists the one waivable finding and exits 0 with waivers off, and waives it with waivers on; non-waivable rules cannot be waived; R1 by three routes every period; R3 on T1 and T2; T1 has NF 533M's columns 7a to 10, with 8a and 8b the next two months and 10 the open encumbrances; T1 and T2 totals agree; `report_in_t2` changes rows not totals; suppression in T4; pdmbomgen rules (Best precedence, money parsing, cost-only spec, remaining never below open orders, CHK23); plan = baseline + authorized changes only; the F1 parts sum to the EAC; calendar helpers; `make_data.py` regenerates the committed files byte for byte; the UA entry points keep their signatures |
| `tests/test_build_site.py` | `scripts/build_site.sh` keeps its output paths valid from any working directory |
| `tests/test_ua_io_fixes.py` | the UA workbook readers' robustness fixes: control sheets with text columns, `Supervisor Name` never read, CHK20 not applicable without a second `Account Number` column |
| `tests/test_ua_analytics.py` | the UA Analytics adapter on synthetic month-end exports (`tests/ua_synth.py`): encodings and delimiters, title rows, footers and totals rows, classification by headers, cross-file duplicates in either order, as-of and UA1, BAL1 to the cent, R9, UA2, CHK25–CHK27, FA1/CHK24, provenance, the `[project] adapter` R7 issues, R2 on periods without postings, and the whole build on one and two months (R1, R2, R4, R10, UA1, BAL1 pass) |

Tests that need pdmbomgen (R6 PASS) skip when it is not installed.

## Fixtures

Synthetic and sanitized only. The Carruthers example doubles as the integration fixture; its generator is deterministic, so a
change in the scenario shows up as a test failure until the committed files are regenerated. The UA Analytics tests write
their month folders into `tmp_path` with `tests/ua_synth.py` (invented accounts from 1000001, invented people and vendors), so
no report file is committed.

## Checking the rendered HTML by hand

The notebook is executed by `finrep report -c` in the GitHub Pages workflow's site build, not in the Tests workflow. To
check the HTML offline the way the verification log did, open it in a browser with the network disabled, or run a
headless browser that blocks non-file requests and count the `svg.marks` elements and console errors (the example
renders 8 charts, the budget report 2, and the expense summary none, with 0 errors and 0 requests).
