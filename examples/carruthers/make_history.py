#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Write the report history of the Carruthers example: ``history/1971-07.csv`` .. ``1971-11.csv``.

A real project gets one snapshot from each month's ``finrep build`` (``[paths] history``). The
example has only its December 1971 inputs, so this script rebuilds what the five reports before it
would have said. For each earlier month it builds a temporary copy of the example with that month
as the as-of month and the forecast a project manager would have held then:

* labor after the as-of month at the planned FTE (``make_data.PLAN``), as the committed
  ``labor_forecast.csv`` has it from January 1972 on;
* travel, lab stock and other direct cost through December 1971 as the baseline planned them,
  then the committed ``nonlabor_forecast.csv``;
* hardware from the committed ``budget/costs.csv``, against the purchase orders open that month.

So the history tells the example's story: the estimate creeps up while the detector team runs
above plan, and steps up when each change order lands. Deterministic; the December snapshot is
written by ``finrep build -c finrep.toml`` itself. Run from anywhere:

    python3 examples/carruthers/make_history.py
"""

from __future__ import annotations

import csv
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import make_data as M  # noqa: E402

from finrep.project import build  # noqa: E402

REPORTS = [(1971, m) for m in range(7, 12)]
COPIED = [f.name for f in HERE.glob("*.csv")] + ["finrep.toml"]


def _read(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _write(path: Path, rows: list[dict], fields: list[str]) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def _labor_rows(team: dict, as_of: tuple[int, int]) -> list[dict]:
    """Planned FTE per person for the months after ``as_of`` through December 1971."""
    rows = []
    for ym in [m for m in M.MONTHS_ACTUAL if as_of < m <= M.AS_OF]:
        phase = M.phase_of(ym)
        for pid in sorted(M.PLAN):
            start, end = (tuple(map(int, team[pid][k].split("-"))) for k in ("start", "end"))
            fte = M.PLAN[pid][M.PHASE_IDX[phase]]
            if not start <= ym <= end or fte <= 0:
                continue
            rows.append(
                dict(
                    person_id=pid,
                    team=team[pid]["team"],
                    wbs=M.PHASE_WBS.get(pid, {}).get(phase, team[pid]["wbs"]),
                    labor_category=team[pid]["labor_category"],
                    period=f"{ym[0]}-{ym[1]:02d}",
                    fte=f"{fte:.2f}",
                    note=phase,
                )
            )
    return rows


def _nonlabor_rows(nonlabor: list[dict], baseline: list[dict], as_of: tuple[int, int]) -> list:
    """Baseline rows, after ``as_of`` through December 1971, of what the forecast file carries."""
    kinds = {(r["wbs"], r["eoc"]) for r in nonlabor}
    lo, hi = f"{as_of[0]}-{as_of[1]:02d}", f"{M.AS_OF[0]}-{M.AS_OF[1]:02d}"
    return [
        dict(r, basis="baseline", note="")
        for r in baseline
        if (r["wbs"], r["eoc"]) in kinds and lo < r["period"] <= hi
    ]


def main() -> None:
    """Build the example as of each earlier month and keep that month's snapshot."""
    team = {r["person_id"]: r for r in _read(HERE / "team_map.csv")}
    labor, nonlabor = _read(HERE / "labor_forecast.csv"), _read(HERE / "nonlabor_forecast.csv")
    baseline = _read(HERE / "baseline.csv")
    (HERE / "history").mkdir(exist_ok=True)
    for as_of in REPORTS:
        month = f"{as_of[0]}-{as_of[1]:02d}"
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "carruthers"
            work.mkdir()
            for name in COPIED:
                shutil.copy(HERE / name, work / name)
            for folder in ("data", "budget"):
                shutil.copytree(HERE / folder, work / folder)
            toml = work / "finrep.toml"
            toml.write_text(toml.read_text().replace('as_of = "1971-12"', f'as_of = "{month}"'))
            _write(work / "labor_forecast.csv", _labor_rows(team, as_of) + labor, list(labor[0]))
            _write(
                work / "nonlabor_forecast.csv",
                _nonlabor_rows(nonlabor, baseline, as_of) + nonlabor,
                list(nonlabor[0]),
            )
            if build(toml, quiet=True):
                raise SystemExit(f"the build as of {month} failed: see {work / 'out/checks.md'}")
            shutil.copy(work / "history" / f"{month}.csv", HERE / "history" / f"{month}.csv")
        print(f"wrote history/{month}.csv")


if __name__ == "__main__":
    main()
