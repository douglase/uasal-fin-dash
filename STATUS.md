# Session status (resume note)
_Updated 2026-12-17. Start the next session with this file and
`.claude/handoffs/2026-12-17-public-release-and-cost-risk.md`._

**This repository is finrep's code, apart from any project's data (P61–P63, P79).** `main` holds finrep as one clean
commit: PEP 8 at 99 columns, numpydoc docstrings, ruff and a 90% coverage floor in CI (the suite is at 95%), the
three ledger reports as package data, and `template-data-repo/` for a GitLab data repository shaped like pdmbomgen's
`template-budget-repo`. The repository is still private on GitHub; tests and the Pages deploy are green.

**Project material is not here and must not be added.** A project's plan, verification log, account numbers and
inputs live in its own private data repository (`docs/guide/deployment.md`).

**Cost-risk tab (P77–P78).** `finrep/risk.py` on pdmbomgen's `bomgen.mc`; F12–F15 and the tables, plus the
all-uncertainties-realized curve (each item at point + its stated upside σ+, dashed and darker than the trials).
Ed confirmed on 2026-12-17 that the upside is the value meant.

**Next:** create the first data repository from `template-data-repo/` and add `FINREP_SALT`; run the `ua_analytics`
adapter on an abridged month, then a full month; decide whether this repository goes public; tag `0.2.0` once the
risk tab is signed off.

**Run offline:**
```
git clone https://github.com/douglase/uasal-fin-dash && cd uasal-fin-dash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[test,report]" "pdmbomgen[mc] @ git+https://github.com/douglase/pdmbomgen.git@main"
ruff format --check . && ruff check . && pytest -q          # 290 passed, 1 xfailed
finrep build -c examples/carruthers/finrep.toml && finrep report -c examples/carruthers/finrep.toml
bash scripts/build_site.sh _site && python3 -m http.server -d _site 8000
```
