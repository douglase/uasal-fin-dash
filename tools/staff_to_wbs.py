# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Draft finrep's ``team_map.csv`` from the monthly staff allocation workbook (P68).

finrep's ``team_map`` is keyed by ``person_id``, the UA Employee Id the payroll report carries, and
finrep never reads names (plan §9). The allocation lists names, so ``staff_ids.csv`` (``name``,
``person_id``; drafted by ``tools/fill_staff_ids.py``) joins the two. The output carries no names.

A person on several WBS elements gets one row per element, with that element's FTE in ``alloc_pct``
(percent of a full-time person); finrep divides their labor across the rows in proportion (P69).

Usage
-----
python tools/staff_to_wbs.py StaffAllocation.xlsx data/staff_ids.csv data/team_map.csv --map
task_map.csv --wbs wbs.csv

``task_map.csv`` is the project's own table (kept with its data, next to ``finrep.toml``) that
turns the
allocation's task labels into a team and a chargeable WBS leaf: columns ``task_key`` (text found in
the
task label, e.g. ``Administration``), ``instrument`` (a prefix the label may start with, e.g.
``ESC``;
a label with no instrument prefix is split equally over every instrument listed for its key),
``team``
and ``wbs``. A label starting ``Non-`` is work outside the project and is left out. ``wbs.csv`` is
the
project's work breakdown structure, used to check that every mapped code is an active chargeable
leaf.

Then set ``team_map = "team_map.csv"`` under ``[paths]`` in the ``finrep.toml`` next to it.
``staff_ids.csv`` and the output must be git-ignored (``data/``): the script refuses any other
place.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from finrep.config import REQUIRED_COLUMNS  # noqa: E402
from finrep.validate import read_wbs_csv  # noqa: E402
from finrep.workbook import code_str  # noqa: E402

COLS = ["Tasks", "Assignee", "Allocation %", "Tasking POC"]
MAP_COLS = ["task_key", "instrument", "team", "wbs"]


def read_task_map(path: Path) -> pd.DataFrame:
    """Read the project's ``task_map.csv`` (:data:`MAP_COLS`), keys and instruments stripped.

    Exits on a bad file.
    """
    m = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [c for c in MAP_COLS if c not in m.columns]
    if missing:
        sys.exit(f"{path} needs columns {MAP_COLS}; missing {missing}")
    for c in MAP_COLS:
        m[c] = m[c].str.strip()
    m = m[m["task_key"].ne("")]
    dup = m.loc[m.duplicated(["task_key", "instrument"], keep=False)]
    if len(dup):
        sys.exit(
            f"{path}: the same task_key and instrument listed twice: "
            f"{sorted(set(dup['task_key']))}"
        )
    return m


def require_ignored(path: Path) -> None:
    """Exit unless git would ignore ``path`` (it holds Employee Ids, and the ids file names)."""
    path = path.resolve()
    probe = path.parent
    while not probe.exists():
        probe = probe.parent
    top = subprocess.run(
        ["git", "-C", str(probe), "rev-parse", "--show-toplevel"], capture_output=True, text=True
    )
    if top.returncode != 0:
        return  # not in a git checkout: nothing to commit it to
    ignored = subprocess.run(["git", "-C", top.stdout.strip(), "check-ignore", "-q", str(path)])
    if ignored.returncode != 0:
        sys.exit(
            f"refusing to use {path}: git would track it, and it holds Employee Ids or names; "
            "put it in data/ (git-ignored)"
        )


def parse(task: str, task_map: pd.DataFrame) -> list[tuple[str, str, str]]:
    """``[(team, instrument, wbs), ...]`` for a task label, from the project's ``task_map``.

    The first ``task_key`` found in the label (longest first) selects the rows; a label that starts
    with one of those rows' instruments keeps that row alone, otherwise every instrument's row
    applies
    and the allocation is split equally. ``[]`` for work outside the project (a label starting
    ``Non-``) and ``[("UNMAPPED", "", "")]`` for a label no key matches.
    """
    t = str(task).strip()
    if t.startswith("Non-"):
        return []
    keys = sorted(task_map["task_key"].unique(), key=len, reverse=True)
    key = next((k for k in keys if k in t), None)
    if key is None:
        return [("UNMAPPED", "", "")]
    rows = task_map[task_map["task_key"].eq(key)]
    mine = rows[[inst != "" and t.startswith(inst) for inst in rows["instrument"]]]
    rows = mine if len(mine) else rows
    return [(r.team, r.instrument, r.wbs) for r in rows.itertuples()]


def _parser() -> argparse.ArgumentParser:
    """Build the command line: workbook, ``staff_ids.csv``, output, ``--map`` and ``--wbs``."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("allocation", type=Path, help="the staff allocation workbook (.xlsx)")
    ap.add_argument("staff_ids", type=Path, help="staff_ids.csv: name, person_id (git-ignored)")
    ap.add_argument("team_map", type=Path, help="the team_map.csv to write (git-ignored)")
    ap.add_argument(
        "--map",
        dest="task_map",
        type=Path,
        required=True,
        help="the project's task_map.csv (see the module notes)",
    )
    ap.add_argument(
        "--wbs", type=Path, required=True, help="the project's wbs.csv, to check the mapped codes"
    )
    return ap


def _read_allocation(src: Path) -> pd.DataFrame:
    """Read the allocation workbook: :data:`COLS` required, FTE as fractions of a person.

    Exits on missing columns or on percents entered as 50 rather than 0.5.
    """
    df = pd.read_excel(src)
    missing = [c for c in COLS if c not in df.columns]
    if missing:
        sys.exit(f"missing columns {missing}; got {list(df.columns)}")
    df["Assignee"] = df["Assignee"].astype(str).str.strip()
    df["Allocation %"] = pd.to_numeric(df["Allocation %"], errors="coerce").fillna(0.0)
    if (df["Allocation %"] > 2).any():
        sys.exit(
            "Allocation % above 2 found: enter fractions (0.5), not percents (50), or format the "
            "cells as %"
        )
    return df


def _task_rows(df: pd.DataFrame, task_map: pd.DataFrame) -> pd.DataFrame:
    """One row per person and mapped task: name, team, instrument, task, fte and wbs."""
    rows = []
    for r in df.to_dict("records"):
        hits = parse(r["Tasks"], task_map)
        for team, inst, wbs in hits:
            rows.append(
                dict(
                    name=r["Assignee"],
                    team=team,
                    instrument=inst,
                    task=r["Tasks"],
                    fte=round(r["Allocation %"] / len(hits), 4),
                    wbs=wbs,
                )
            )
    return pd.DataFrame(rows, columns=["name", "team", "instrument", "task", "fte", "wbs"])


def _print_summary(tm: pd.DataFrame, df: pd.DataFrame, wbs_path: Path) -> None:
    """Print the WBS codes used, FTE by team, over-allocated people and unmapped task labels."""
    seed = read_wbs_csv(wbs_path).set_index("wbs")
    ok = set(seed.index[(seed.chargeable == "Y") & (seed.active == "Y")])
    print("WBS codes used (check each title):")
    for code, g in tm.groupby("wbs", dropna=False):
        title = seed.title.get(code, "!! NOT IN WBS") if code else "!! UNMAPPED"
        flag = "" if code in ok else "   <-- not a chargeable leaf, fix WBS dict"
        print(f"  {code or '-':11s} {str(title)[:44]:44s} {g.fte.sum():6.2f} FTE{flag}")

    print("\nProject FTE by team (compare to the POC table):")
    print(tm.groupby("team").fte.sum().round(2).to_string(), "\n  TOTAL", round(tm.fte.sum(), 2))

    tot = df.groupby("Assignee")["Allocation %"].sum()
    print("\nOver-allocated (all projects > 1.0):", tot[tot > 1.0001].round(3).to_dict())
    print("Unmapped task labels:", sorted(tm.loc[tm.team == "UNMAPPED", "task"].unique()))


def _join_ids(tm: pd.DataFrame, ids_path: Path, task_map_path: Path) -> pd.DataFrame:
    """Join the Employee Ids from ``staff_ids.csv``; report and drop rows with no id or no WBS."""
    ids = pd.read_csv(ids_path, dtype=str, keep_default_na=False)
    if {"name", "person_id"} - set(ids.columns):
        sys.exit(f"{ids_path} needs columns name, person_id; got {list(ids.columns)}")
    ids["name"] = ids["name"].str.strip()
    ids["person_id"] = ids["person_id"].map(code_str)
    ids = ids[ids["person_id"].ne("")]
    for col, what in (
        ("name", "names listed twice"),
        ("person_id", "one Employee Id given to two names"),
    ):
        dup = ids.loc[ids[col].duplicated(keep=False)]
        if len(dup):
            sys.exit(f"{ids_path}: {what}: {sorted(dup['name'])}")
    tm = tm.merge(ids[["name", "person_id"]], on="name", how="left")
    no_id = tm.loc[tm["person_id"].isna()]
    if len(no_id):
        print(
            f"\nNo Employee Id in {ids_path} for {no_id.name.nunique()} people "
            f"({no_id.fte.sum():.2f} FTE); add them, or their labor stays (unmapped):"
        )
        for name, fte in no_id.groupby("name").fte.sum().round(2).items():
            print(f"  {name}  {fte:.2f} FTE")
    tm = tm.loc[tm["person_id"].notna()]
    no_wbs = tm.loc[tm["wbs"].eq("")]
    if len(no_wbs):
        print(
            f"\n{no_wbs.fte.sum():.2f} FTE on tasks with no WBS (see Unmapped task labels above) "
            f"is left out; "
            f"add the task to {task_map_path} to map it"
        )
    return tm.loc[tm["wbs"].ne("")]


def _write_team_map(tm: pd.DataFrame, src: Path, dst: Path) -> None:
    """Write one row per person and WBS element (no names); finrep splits labor by alloc_pct.

    Reports the people left out at zero allocation and those split across elements (P69).
    """
    by = tm.groupby(["person_id", "team", "wbs"], as_index=False).fte.sum()
    by = by.sort_values(["person_id", "fte", "wbs"], ascending=[True, False, True])
    by = by[by.fte > 0]
    zero = set(tm.person_id) - set(by.person_id)
    if zero:
        print(
            f"\n{len(zero)} people have no project allocation above 0 and are left out (their "
            f"labor stays (unmapped))"
        )
    split = by.loc[by.person_id.duplicated(keep=False)]
    if len(split):
        print(
            f"\n{split.person_id.nunique()} people are split across WBS elements "
            f"({len(split)} rows); finrep divides "
            "each one's labor in proportion to alloc_pct:"
        )
        for i, (_, g) in enumerate(split.groupby("person_id", sort=False), 1):
            print(f"  person {i}: " + ", ".join(f"{w} {f:.2f}" for w, f in zip(g.wbs, g.fte)))

    by["alloc_pct"] = (by.fte * 100).round(1)
    by["labor_category"], by["start"], by["end"] = "", "", ""
    by["note"] = "drafted from staff allocation " + src.name
    out = by[REQUIRED_COLUMNS["team_map"] + ["alloc_pct", "note"]]
    dst.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(dst, index=False)
    print(
        f"\nwrote {dst}: {len(out)} rows for {out.person_id.nunique()} people (no names). "
        f'In finrep.toml [paths]: team_map = "{dst.name}"'
    )


def main(argv: list[str]) -> int:
    """Command line: allocation workbook, ``staff_ids.csv``, ``task_map.csv`` -> team_map.csv."""
    a = _parser().parse_args(argv)
    src, ids_path, dst = a.allocation, a.staff_ids, a.team_map
    require_ignored(ids_path)
    require_ignored(dst)
    task_map = read_task_map(a.task_map)
    df = _read_allocation(src)
    tm = _task_rows(df, task_map)
    _print_summary(tm, df, a.wbs)
    tm = _join_ids(tm, ids_path, a.task_map)
    _write_team_map(tm, src, dst)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
