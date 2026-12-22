# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Name the people whose payroll finrep could not place on the WBS (CHK04), to fix team_map.

The build counts these people (CHK04) and books their labor on their account's ``default_wbs``; it
never names them (plan §9). This tool lists each one with their Employee Id, the name the payroll
exports give for it, why the join missed, their accounts, months and payroll lines, and drafts the
``team_map.csv`` rows to complete. Like ``fill_staff_ids.py`` (P68), it reads names outside the
package and prints them to the terminal only; ``--out`` writes only where git ignores the file.
Per-person dollars are never shown (they would be one person's pay): only the total.

Usage
-----
python tools/unmapped_staff.py project/finrep.toml [names files ...] [--add] [--out
data/unmapped_staff.csv]

``--add`` appends the draft rows to the project's ``team_map.csv`` (``[paths] team_map``), so the
people are
there to fill in: ``team``, ``wbs``, ``labor_category``. The file's existing lines are left byte
for byte; only
people absent from it are added (none twice), and it must be a file git ignores, as
``staff_to_wbs.py`` writes it.
Until their ``wbs`` is filled the people stay unmapped (CHK04) and a rerun lists them as ``in
team_map without a wbs``.

Names files are payroll exports with ``Employee Name`` and ``Employee Id`` columns (the UA data
dump
.xlsx, any sheet, or the Payroll Expenditure Listing .csv) or a ``staff_ids.csv`` from
``fill_staff_ids.py`` (``name, person_id``). With none given, the tool uses
``<project>/data/staff_ids.csv``
if it exists and, for the UA Analytics adapter, the as-of month's reports in ``[paths]
ua_reports``.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fill_staff_ids import code, pairs  # noqa: E402
from staff_to_wbs import require_ignored  # noqa: E402

from finrep.config import REQUIRED_COLUMNS, load_project  # noqa: E402
from finrep.ledger import _id_shape, unmapped_people  # noqa: E402
from finrep.project import read_accounting  # noqa: E402

NO_NAME = "(no name found)"


def default_sources(project) -> list[Path]:
    """``data/staff_ids.csv`` and, for the UA Analytics adapter, the as-of month's report files."""
    found = [project.root / "data" / "staff_ids.csv"]
    if project.adapter == "ua_analytics" and project.has("ua_reports"):
        month = project.path("ua_reports") / str(project.cfg["project"]["as_of"])[:7]
        if month.is_dir():
            found += sorted(
                p for p in month.iterdir() if p.suffix.lower() in (".xlsx", ".xlsm", ".csv")
            )
    return [p for p in found if p.is_file()]


def names_by_id(sources: list[Path]) -> tuple[dict[str, set[str]], list[Path]]:
    """Map Employee Id -> names from payroll exports and ``staff_ids.csv`` files.

    Also returns the files that gave any names.
    """
    names: dict[str, set[str]] = defaultdict(set)
    used = []
    for p in sources:
        before = sum(len(v) for v in names.values())
        head = ""
        if p.suffix.lower() == ".csv":
            with open(p, encoding="utf-8-sig", errors="replace") as f:
                head = f.readline()
        if {"name", "person_id"} <= {c.strip() for c in head.split(",")}:
            for r in pd.read_csv(p, dtype=str, keep_default_na=False).itertuples():
                if r.person_id and r.name:
                    names[code(r.person_id)].add(r.name.strip())
        else:
            for n, i in pairs(p):
                names[code(i)].add(n.strip())
        if sum(len(v) for v in names.values()) > before:
            used.append(p)
    return names, used


def lookup(pid: str, names: dict[str, set[str]]) -> str:
    """Find the names for an id.

    Tries its exact spelling, then without spaces, a trailing .0 or leading zeros.
    """
    hit = names.get(pid)
    if not hit:
        want = _id_shape(pd.Series([pid])).iloc[0]
        hit = (
            set().union(
                *(v for k, v in names.items() if _id_shape(pd.Series([k])).iloc[0] == want)
            )
            if want
            else set()
        )
    return " / ".join(sorted(hit)) if hit else NO_NAME


def table(df: pd.DataFrame) -> str:
    """Left-aligned text columns, right-aligned numbers, two spaces between."""
    cells = df.astype(str)
    num = [pd.api.types.is_numeric_dtype(df[c]) or c in ("lines", "hours") for c in df.columns]
    width = [max(len(c), cells[c].str.len().max()) for c in df.columns]

    def fmt(vals):
        return "  ".join(
            v.rjust(w) if n else v.ljust(w) for v, w, n in zip(vals, width, num)
        ).rstrip()

    return "\n".join(
        [fmt(list(df.columns))] + [fmt(list(r)) for r in cells.itertuples(index=False)]
    )


def stub_rows(people: pd.DataFrame, project) -> pd.DataFrame:
    """Draft ``team_map`` rows (no names) for the people not in it at all.

    Each row holds the id, account, and start and end months.

    People whose id is only spelt differently in ``team_map`` get no row: their existing row needs
    its id fixed.
    """
    tm = project.table("team_map")
    cols = list(tm.columns) if len(tm.columns) else REQUIRED_COLUMNS["team_map"]
    month = lambda o: "{:04d}-{:02d}".format(*project.period_to_cal(o // 100, o % 100))  # noqa: E731
    rows = []
    for r in people[
        people["reason"].eq("not in team_map") & people["similar_team_map_id"].eq("")
    ].itertuples():
        row = dict.fromkeys(cols, "")
        row["person_id"] = r.person_id
        if "account" in row:
            row["account"] = r.accounts.split(", ")[0]
        if "start" in row:
            row["start"], row["end"] = month(r.first_period), month(r.last_period)
        if "note" in row:
            row["note"] = (
                f"added by unmapped_staff.py "
                f"{dt.date.today():%Y-%m-%d}: fill team, wbs, labor_category"
            )
        rows.append(row)
    return pd.DataFrame(rows, columns=cols)


def append_rows(path: Path, rows: pd.DataFrame) -> int:
    """Append ``rows`` to a CSV, keeping its existing lines byte for byte; return how many.

    A new file gets the header.
    """
    if not len(rows):
        return 0
    old = path.read_bytes() if path.exists() else b""
    nl = "\r\n" if b"\r\n" in old else "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", newline="", encoding="utf-8") as f:
        if old.strip() and not old.endswith((b"\n", b"\r")):
            f.write(nl)
        w = csv.writer(f, lineterminator=nl)
        if not old.strip():
            w.writerow(rows.columns)
        w.writerows(rows.astype(str).values.tolist())
    return len(rows)


def _parser() -> argparse.ArgumentParser:
    """Build the command line: ``finrep.toml``, optional names files, ``--add`` and ``--out``."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("config", help="the project's finrep.toml")
    ap.add_argument(
        "names",
        nargs="*",
        type=Path,
        help="payroll exports or staff_ids.csv files to take names from",
    )
    ap.add_argument(
        "--add",
        action="store_true",
        help="append the draft rows (no names) to the project's team_map.csv",
    )
    ap.add_argument(
        "--out", type=Path, help="also write the list, names included, to this git-ignored CSV"
    )
    return ap


def _require_team_map(project) -> None:
    """Exit unless ``--add`` has a git-ignored ``[paths] team_map`` to append to."""
    if not project.has("team_map"):
        sys.exit(
            "--add: finrep.toml has no [paths] team_map; set it (for example team_map = "
            '"data/team_map.csv")'
        )
    require_ignored(project.path("team_map"))


def _print_people(
    people: pd.DataFrame, project, sources: list[Path], head: str, paid: int
) -> pd.DataFrame:
    """Name the unmapped people and print them: the headline, the names' sources, the table.

    Returns the table printed, one row per person, with the ``name`` and ``months`` columns
    added and the ``reason`` extended with a similar ``team_map`` id.
    """
    names, used = names_by_id(sources)
    show = people.assign(
        name=[lookup(p, names) for p in people["person_id"]],
        months=[
            f"{project.month_label(a // 100, a % 100)} – {project.month_label(b // 100, b % 100)}"
            for a, b in zip(people["first_period"], people["last_period"])
        ],
        hours=people["hours"].map("{:,.1f}".format),
    )
    show["reason"] = [
        r + (f" (team_map has {s!r}: fix the id there)" if s else "")
        for r, s in zip(show["reason"], show["similar_team_map_id"])
    ]
    print(
        f"{head}: {len(people):,} of {paid:,} people in the payroll are not mapped (CHK04): "
        f"{int(people['lines'].sum()):,} payroll lines, "
        f"${people['amount'].sum():,.2f} in all, booked on their "
        "accounts' default_wbs."
    )
    print(
        "names from: "
        + (
            ", ".join(p.name for p in used)
            if used
            else f"none of the {len(sources)} file(s) read had names"
            if sources
            else "no names file (give payroll exports or staff_ids.csv)"
        )
        + "\n"
    )
    cols = ["person_id", "name", "reason", "accounts", "months", "lines", "hours"]
    print(table(show[cols]))
    return show


def _draft_rows(people: pd.DataFrame, project, add: bool) -> None:
    """Draft the ``team_map`` rows: append them with ``--add``, otherwise print them to finish."""
    stub = stub_rows(people, project)
    if len(stub) and add:
        n = append_rows(project.path("team_map"), stub)
        print(
            f"\nadded "
            f"{n} row(s), no names, to "
            f"{project.path('team_map')}: fill team, wbs and labor_category there "
            "(in Excel keep person_id as Text, or leading zeros are lost). Until then they stay "
            "unmapped (CHK04)."
        )
    elif len(stub):
        print(
            "\nRows to complete (team, wbs, labor_category, ...) and add to team_map.csv "
            "(or rerun with --add); team_map holds no names:"
        )
        print(stub.to_csv(index=False).rstrip())
    if people["reason"].eq("in team_map without a wbs").any():
        print("\nPeople in team_map without a wbs: fill the wbs on their existing rows.")


def _write_list(show: pd.DataFrame, people: pd.DataFrame, out: Path) -> None:
    """Write the list, names included, to the git-ignored CSV ``--out`` names."""
    out.parent.mkdir(parents=True, exist_ok=True)
    show[["person_id", "name", "reason", "accounts", "months", "lines"]].assign(
        hours=people["hours"]
    ).to_csv(out, index=False)
    print(f"\nwrote {out}")


def main(argv: list[str] | None = None) -> int:
    """Command line: name the people warning CHK04 counts and draft their ``team_map`` rows."""
    a = _parser().parse_args(argv)
    if a.out:
        require_ignored(a.out)

    project = load_project(a.config)
    if a.add:
        _require_team_map(project)
    ledger = read_accounting(project)
    people = unmapped_people(ledger.payroll, project.table("team_map"))
    paid = ledger.payroll["person_id"].astype(str).nunique() if len(ledger.payroll) else 0
    head = f"{project.short}, as of {project.as_of_label}"
    if not len(people):
        print(f"{head}: all {paid:,} people in the payroll are mapped in team_map (CHK04 passes).")
        return 0

    show = _print_people(people, project, a.names or default_sources(project), head, paid)
    _draft_rows(people, project, a.add)
    if a.out:
        _write_list(show, people, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
