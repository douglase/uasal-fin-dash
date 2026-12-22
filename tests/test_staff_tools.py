# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""tools/fill_staff_ids.py and tools/staff_to_wbs.py (P68).

The chain is staff allocation -> staff_ids.csv -> team_map.csv.

Every name and Employee Id here is invented.
"""

from __future__ import annotations

import csv
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import Workbook

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import fill_staff_ids as FS  # noqa: E402
import staff_to_wbs as SW  # noqa: E402

from finrep.config import REQUIRED_COLUMNS  # noqa: E402

ALLOC = [
    ("ESC Administration", "Alpha Tester", 0.5),
    ("WCC Administration", "Alpha Tester", 0.25),
    ("Systems ( WCC & ESC )", "Bob Bravo", 1.0),
    ("ESC Opto-Mech", "Carol Q. Charlie", 0.8),
    ("Non-Project: other", "Carol Q. Charlie", 0.4),
    ("Science", "Dana Delta", None),
    ("Mystery task", "Ed Echo Jr.", 0.2),
    ("Pointing", "Fay Foxtrot", 0.6),
]


TASK_MAP = [
    ("Administration", "ESC", "PMO", "5.1.1.1"),
    ("Administration", "WCC", "PMO", "5.2.1.1"),
    ("Systems", "ESC", "Systems Engineering", "5.1.1.2"),
    ("Systems", "WCC", "Systems Engineering", "5.2.1.2"),
    ("Pointing", "ESC", "Pointing", "5.1.5"),
    ("Pointing", "WCC", "Pointing", "5.2.5"),
    ("Opto-Mech", "ESC", "ESC Opto-Mech", "5.1.7.1"),
    ("Opto-Mech", "WCC", "WCC Opto-Mech", "5.2.7.1"),
    ("Science", "ESC", "Science", "4.1"),
    ("Science", "WCC", "Science", "4.1"),
]


def write_project(folder: Path) -> tuple[Path, Path]:
    """Write the project's task_map.csv and a wbs.csv of the mapped codes as chargeable leaves."""
    folder.mkdir(parents=True, exist_ok=True)
    task_map = folder / "task_map.csv"
    pd.DataFrame(TASK_MAP, columns=["task_key", "instrument", "team", "wbs"]).to_csv(
        task_map, index=False
    )
    codes = sorted({w for *_, w in TASK_MAP}, key=lambda c: [int(x) for x in c.split(".")])
    rows = [
        dict(
            wbs="0",
            parent="",
            level=1,
            title="Project",
            element_type="summary",
            chargeable="N",
            report_in_t2="Y",
            active="Y",
            status="confirmed",
        )
    ]
    seen = set()
    for code in codes:
        parts = code.split(".")
        for n in range(1, len(parts) + 1):
            c = ".".join(parts[:n])
            if c in seen:
                continue
            seen.add(c)
            leaf = c == code
            rows.append(
                dict(
                    wbs=c,
                    parent=".".join(parts[: n - 1]) if n > 1 else "0",
                    level=n + 1,
                    title=f"Element {c}",
                    element_type="work_package" if leaf else "summary",
                    chargeable="Y" if leaf else "N",
                    report_in_t2="Y",
                    active="Y",
                    status="confirmed",
                )
            )
    wbs = folder / "wbs.csv"
    pd.DataFrame(rows).to_csv(wbs, index=False)
    return task_map, wbs


def write_alloc(path: Path, rows=ALLOC) -> Path:
    pd.DataFrame(
        [dict(Tasks=t, Assignee=n, **{"Allocation %": a, "Tasking POC": "x"}) for t, n, a in rows]
    ).to_excel(path, index=False)
    return path


def write_payroll(folder: Path) -> list[Path]:
    """A dump-like workbook (title rows, a repeated header, another sheet) and a listing CSV."""
    wb = Workbook()
    ws = wb.active
    ws.title = "ITD Payroll Data"
    head = ["Fiscal Year", "Employee Id", "Employee Name", "Expenditure Amount"]
    ws.append(["Invented Data Dump"])
    ws.append([])
    ws.append(head)
    ws.append([2027, "01234567", "Tester,Alpha", 1.0])
    ws.append([2027, 12345678.0, "Bravo,Robert J", 1.0])
    ws.append([])
    ws.append(head)
    ws.append([2027, "22222222", "Charlie,Carol Q", 1.0])
    ws.append([2027, "33333333", "Delta,Dana", 1.0])
    ws.append([2027, "44444444", "Delta,Dana", 1.0])
    wb.create_sheet("PO Data").append(["PO Number", "Vendor"])
    wb.save(folder / "dump.xlsx")
    with open(folder / "listing.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Payroll Expenditure Listing"])
        w.writerow(["Employee Id", "Employee Name", "Amount"])
        w.writerow(["55555555", "Echo Jr.,Edward", "1"])
    return [folder / "dump.xlsx", folder / "listing.csv"]


@pytest.mark.parametrize(
    "name, key",
    [
        ("Doe,Jane Q", ("jane", "doe")),
        ("Jane Doe", ("jane", "doe")),
        ("Jane Q. Doe", ("jane", "doe")),
        ("Doe Jr.,Jane", ("jane", "doe")),
        ("Jane Doe III", ("jane", "doe")),
        ("Smith-Jones,Ann", ("ann", "smithjones")),
    ],
)
def test_name_key(name, key):
    assert FS.key(name) == key


def test_fill_staff_ids(tmp_path, capsys):
    alloc = write_alloc(tmp_path / "alloc.xlsx")
    src = write_payroll(tmp_path)
    dst = tmp_path / "staff_ids.csv"
    pd.DataFrame(dict(name=["Fay Foxtrot"], person_id=["06666666"])).to_csv(
        dst, index=False
    )  # typed by hand
    assert FS.main([str(alloc), str(dst), *map(str, src)]) == 0
    got = pd.read_csv(dst, dtype=str, keep_default_na=False).set_index("name")
    assert got.loc["Alpha Tester", "person_id"] == "01234567"  # leading zero kept
    assert got.loc["Carol Q. Charlie", "person_id"] == "22222222"
    assert tuple(got.loc["Ed Echo Jr."]) == (
        "55555555",
        "initial (check)",
    )  # Ed/Edward, suffix dropped
    assert tuple(got.loc["Dana Delta"]) == ("", "several ids")
    assert tuple(got.loc["Bob Bravo"]) == ("", "no match in payroll")  # Bob/Robert: by hand
    assert tuple(got.loc["Fay Foxtrot"]) == ("06666666", "kept")
    assert "dump.xlsx: 5 name/id pairs" in capsys.readouterr().out


def test_staff_to_wbs(tmp_path, capsys):
    alloc = write_alloc(tmp_path / "alloc.xlsx")
    ids = tmp_path / "staff_ids.csv"
    pd.DataFrame(
        dict(
            name=["Alpha Tester", "Bob Bravo", "Carol Q. Charlie", "Dana Delta", "Ed Echo Jr."],
            person_id=["01234567", "12345678", "22222222", "33333333", ""],
        )
    ).to_csv(ids, index=False)
    dst = tmp_path / "team_map.csv"
    task_map, wbs = write_project(tmp_path / "project")
    assert (
        SW.main([str(alloc), str(ids), str(dst), "--map", str(task_map), "--wbs", str(wbs)]) == 0
    )
    out = capsys.readouterr().out
    tm = pd.read_csv(dst, dtype=str, keep_default_na=False)
    assert list(tm.columns[:6]) == REQUIRED_COLUMNS["team_map"]
    assert "name" not in tm.columns and not tm.isin(["Alpha Tester", "Bob Bravo"]).any().any()
    rows = {
        k: g[["team", "wbs", "alloc_pct"]].apply(tuple, axis=1).tolist()
        for k, g in tm.groupby("person_id")
    }
    assert rows["01234567"] == [
        ("PMO", "5.1.1.1", "50.0"),
        ("PMO", "5.2.1.1", "25.0"),
    ]  # one row per element
    assert rows["12345678"] == [
        ("Systems Engineering", "5.1.1.2", "50.0"),
        ("Systems Engineering", "5.2.1.2", "50.0"),
    ]
    assert rows["22222222"] == [("ESC Opto-Mech", "5.1.7.1", "80.0")]  # Non-Project left out
    assert "33333333" not in rows  # blank allocation is 0
    assert "1 people have no project allocation above 0" in out
    assert "No Employee Id" in out and "Ed Echo Jr." in out and "Fay Foxtrot" in out
    assert "2 people are split across WBS elements (4 rows); finrep divides" in out
    from finrep.config import team_map_shares

    shares, issues = team_map_shares(tm)
    assert not issues and shares.groupby("person_id")["share"].sum().round(9).eq(1.0).all()
    assert "01234567" not in out  # no id on the console


def test_staff_to_wbs_stops_on_bad_input(tmp_path):
    ids = tmp_path / "staff_ids.csv"
    pd.DataFrame(dict(name=["Alpha Tester", "Bob Bravo"], person_id=["1", "1"])).to_csv(
        ids, index=False
    )
    task_map, wbs = write_project(tmp_path / "project")
    extra = ["--map", str(task_map), "--wbs", str(wbs)]
    with pytest.raises(SystemExit, match="one Employee Id given to two names"):
        SW.main(
            [str(write_alloc(tmp_path / "a.xlsx")), str(ids), str(tmp_path / "tm.csv"), *extra]
        )
    with pytest.raises(SystemExit, match="not percents"):
        SW.main(
            [
                str(write_alloc(tmp_path / "b.xlsx", [("Science", "Alpha Tester", 50)])),
                str(ids),
                str(tmp_path / "tm.csv"),
                *extra,
            ]
        )
    bad = tmp_path / "bad_map.csv"
    bad.write_text("task_key,team\nScience,Science\n")
    with pytest.raises(SystemExit, match="needs columns"):
        SW.main(
            [
                str(write_alloc(tmp_path / "c.xlsx")),
                str(ids),
                str(tmp_path / "tm.csv"),
                "--map",
                str(bad),
                "--wbs",
                str(wbs),
            ]
        )


def test_refuses_a_path_git_would_track(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("data/\n")
    alloc = write_alloc(tmp_path / "alloc.xlsx")
    with pytest.raises(SystemExit, match="git would track it"):
        FS.main(
            [
                str(alloc),
                str(tmp_path / "inputs" / "staff_ids.csv"),
                *map(str, write_payroll(tmp_path)),
            ]
        )
    assert (
        FS.main(
            [str(alloc), str(tmp_path / "data" / "staff_ids.csv"), str(tmp_path / "dump.xlsx")]
        )
        == 0
    )


# ---------------------------------------------------------------- tools/unmapped_staff.py (P74)

import shutil  # noqa: E402

import unmapped_staff as US  # noqa: E402

from finrep.config import load_project  # noqa: E402
from finrep.ledger import build_fact_actuals, unmapped_people  # noqa: E402
from finrep.project import read_accounting  # noqa: E402

EXAMPLE = TOOLS.parent / "examples" / "carruthers"


def example_with_gaps(tmp_path: Path) -> Path:
    """The Carruthers example with P04 left out of team_map, P05's wbs blank, P06's id mistyped.

    The mistyped id is 'P06 ' (trailing space).
    """
    work = tmp_path / "carruthers"
    shutil.copytree(EXAMPLE, work, ignore=shutil.ignore_patterns("out", ".salt", "__pycache__"))
    tm = pd.read_csv(work / "team_map.csv", dtype=str, keep_default_na=False)
    tm = tm[tm.person_id.ne("P04")]
    tm.loc[tm.person_id.eq("P05"), "wbs"] = ""
    tm.loc[tm.person_id.eq("P06"), "person_id"] = "P06 "
    tm.to_csv(work / "team_map.csv", index=False)
    return work


def test_unmapped_people_are_the_ones_f04_counts(tmp_path):
    work = example_with_gaps(tmp_path)
    project = load_project(work / "finrep.toml")
    ledger = read_accounting(project)
    people = unmapped_people(ledger.payroll, project.table("team_map"))
    assert list(people.person_id) == ["P06", "P04", "P05"]  # largest first
    assert dict(zip(people.person_id, people.reason)) == {
        "P04": "not in team_map",
        "P05": "in team_map without a wbs",
        "P06": "not in team_map",
    }
    assert dict(zip(people.person_id, people.similar_team_map_id)) == {
        "P04": "",
        "P05": "",
        "P06": "P06 ",
    }
    _, warn = build_fact_actuals(project, ledger, salt_file=tmp_path / ".salt")
    assert int(warn["CHK04"]["people"].sum()) == len(people)
    pay = ledger.payroll
    for r in people.itertuples():
        mine = pay[pay.person_id.eq(r.person_id)]
        assert r.lines == len(mine) and abs(r.amount - mine.amount.sum()) < 0.005
    assert unmapped_people(pay.iloc[:0], project.table("team_map")).empty
    assert (
        len(unmapped_people(pay, project.table("team_map").iloc[:0])) == pay.person_id.nunique()
    )  # no team_map


def test_unmapped_staff_prints_names_and_drafts_team_map_rows(tmp_path, capsys):
    work = example_with_gaps(tmp_path)
    names = tmp_path / "staff_ids.csv"
    pd.DataFrame({"name": ["Ada Invented"], "person_id": ["P04"], "match": ["name"]}).to_csv(
        names, index=False
    )
    wb = Workbook()
    ws = wb.active
    ws.append(["Invented payroll export"])
    ws.append(["Employee Id", "Employee Name", "Amount"])
    ws.append(["P05", "Invented,Bo", 1.0])
    wb.save(tmp_path / "payroll.xlsx")
    assert US.main([str(work / "finrep.toml"), str(names), str(tmp_path / "payroll.xlsx")]) == 0
    out = capsys.readouterr().out
    assert "3 of 15 people in the payroll are not mapped (CHK04)" in out
    row = {line.split()[0]: line for line in out.splitlines() if line[:3] in ("P04", "P05", "P06")}
    assert (
        "Ada Invented" in row["P04"] and "Invented,Bo" in row["P05"] and US.NO_NAME in row["P06"]
    )
    assert "team_map has 'P06 '" in row["P06"] and "in team_map without a wbs" in row["P05"]
    stub = out.split("team_map holds no names:\n")[1].split("\n\n")[0].splitlines()
    assert stub[0].startswith("person_id,account,team") and len(stub) == 2
    assert stub[1].startswith('P04,JO-7120-01,,,,,,,1970-07,1972-01,"added by unmapped_staff.py')
    assert "$" not in "".join(row.values())  # no one's pay


def test_unmapped_staff_all_mapped_and_refuses_tracked_out(tmp_path, capsys):
    work = tmp_path / "carruthers"
    shutil.copytree(EXAMPLE, work, ignore=shutil.ignore_patterns("out", ".salt", "__pycache__"))
    assert US.main([str(work / "finrep.toml")]) == 0
    assert "all 15 people in the payroll are mapped" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        US.main([str(work / "finrep.toml"), "--out", str(TOOLS / "unmapped.csv")])


def test_unmapped_staff_add_appends_rows_to_team_map(tmp_path, capsys):
    """--add: the people absent from team_map get a row to fill in.

    Existing lines are untouched and none is added twice.
    """
    work = example_with_gaps(tmp_path)
    before = (work / "team_map.csv").read_bytes()
    names = tmp_path / "staff_ids.csv"
    pd.DataFrame({"name": ["Ada Invented"], "person_id": ["P04"]}).to_csv(names, index=False)
    assert US.main([str(work / "finrep.toml"), str(names), "--add"]) == 0
    assert "added 1 row(s), no names" in capsys.readouterr().out
    after = (work / "team_map.csv").read_bytes()
    assert after.startswith(before) and b"Ada" not in after
    tm = pd.read_csv(work / "team_map.csv", dtype=str, keep_default_na=False)
    new = tm[tm.person_id.eq("P04")].iloc[0]
    assert (new.account, new.wbs, new.team, new.start, new.end) == (
        "JO-7120-01",
        "",
        "",
        "1970-07",
        "1972-01",
    )
    assert not tm.person_id.eq("P06").any()  # its mistyped row is fixed, not doubled
    project = load_project(work / "finrep.toml")  # still a valid team_map
    people = unmapped_people(read_accounting(project).payroll, project.table("team_map"))
    assert dict(zip(people.person_id, people.reason))["P04"] == "in team_map without a wbs"
    assert US.main([str(work / "finrep.toml"), str(names), "--add"]) == 0  # nothing new to add
    out = capsys.readouterr().out
    assert (
        "added" not in out
        and "Ada Invented" in out
        and (work / "team_map.csv").read_bytes() == after
    )


def test_unmapped_staff_add_refuses_a_tracked_team_map(capsys):
    """The example's team_map.csv is committed: --add must not write Employee Ids into it."""
    path = EXAMPLE / "team_map.csv"
    before = path.read_bytes()
    with pytest.raises(SystemExit, match="git would track it"):
        US.main([str(EXAMPLE / "finrep.toml"), "--add"])
    assert path.read_bytes() == before
