# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""A person split across several team_map rows (decision P69).

Labor is divided by alloc_pct, to the cent.
"""

from __future__ import annotations

import json

import pandas as pd
import pytest

from finrep.config import ConfigError, load_project, team_map_shares
from finrep.ledger import split_labor
from finrep.project import build
from tests.test_ua_analytics import make_project

TM = "person_id,team,wbs,labor_category,start,end,alloc_pct\n"


def _tm(rows):
    return pd.DataFrame(
        rows, columns=["person_id", "team", "wbs", "labor_category", "alloc_pct"]
    ).astype(str)


def test_shares_one_row_is_whole_several_are_normalized():
    shares, issues = team_map_shares(
        _tm(
            [
                ("A", "T", "1", "", "30"),  # one row: share 1
                ("B", "T", "1.1", "", "0.4"),
                ("B", "U", "2.1", "", "0.4"),
                ("C", "T", "1.1", "", "75"),
                ("C", "U", "2.1", "", "25"),
            ]
        )
    )
    assert not issues
    assert list(shares["share"]) == [1.0, 0.5, 0.5, 0.75, 0.25]


def test_shares_need_alloc_pct_on_every_row_of_a_split_person():
    _, issues = team_map_shares(
        _tm([("B", "T", "1.1", "", "50"), ("B", "U", "2.1", "", ""), ("A", "T", "1", "", "")])
    )
    assert [i.rule for i in issues] == ["R7"]
    assert (
        "1 person(s) have several rows but no positive alloc_pct on file row(s) 3"
        in issues[0].message
    )
    assert "B" not in issues[0].message.replace("But", "")


def test_split_labor_is_exact_to_the_cent():
    lab = pd.DataFrame(
        dict(
            person_id=["B", "B", "A", "Z"],
            amount=[100.01, -0.05, 50.0, 7.0],
            hours=[173.3, 0.0, 10.0, 1.0],
            fte=[1.0, 0.0, 0.0577, 0.0058],
            account="1",
        )
    )
    shares, _ = team_map_shares(
        _tm(
            [
                ("A", "TA", "1", "x", ""),
                ("B", "T1", "1.1", "y", "1"),
                ("B", "T2", "1.2", "y", "1"),
                ("B", "T3", "1.3", "y", "1"),
            ]
        )
    )
    out = split_labor(lab, shares)
    assert len(out) == 3 + 3 + 1 + 1
    b = out[out.person_id.eq("B")]
    assert list(b["wbs"]) == ["1.1", "1.2", "1.3", "1.1", "1.2", "1.3"]
    assert (
        list(b["amount"][:3]) == [33.33, 33.34, 33.34]
        and round(b["amount"][:3].sum(), 2) == 100.01
    )
    assert round(b["amount"][3:].sum(), 2) == -0.05
    assert b["fte"][:3].round(4).tolist() == [0.3333] * 3
    assert tuple(out.loc[out.person_id.eq("A"), ["team", "wbs", "amount"]].iloc[0]) == (
        "TA",
        "1",
        50.0,
    )
    assert tuple(out.loc[out.person_id.eq("Z"), ["team", "wbs"]].iloc[0]) == (
        "",
        "",
    )  # unmapped: CHK04 follows
    assert round(out["amount"].sum(), 2) == round(lab["amount"].sum(), 2)


def test_load_project_refuses_a_split_without_shares(tmp_path):
    toml = make_project(tmp_path / "p", {"2026-10": 4}, "2026-10")
    (toml.parent / "team_map.csv").write_text(TM + "900001,PMO,1,,,,\n900001,Science,4.1,,,,\n")
    with pytest.raises(
        ConfigError,
        match=r"\[R7\] team_map: 1 person\(s\) have several rows but no positive alloc_pct",
    ):
        load_project(toml)


def test_split_person_end_to_end(tmp_path):
    """Two people split 50/50 and 75/25: their labor lands on each element.

    Totals and R1/R2/R9 are unchanged.
    """
    toml = make_project(tmp_path / "p", {"2026-09": 3, "2026-10": 4}, "2026-10")
    (toml.parent / "team_map.csv").write_text(
        TM + "900001,PMO,1,,,,50\n900001,Science,4.1,,,,50\n"
        "900002,PMO,1,,,,75\n900002,Science,4.1,,,,25\n900003,PMO,1,,,,\n"
    )
    assert build(toml, quiet=True) == 0
    out = toml.parent / "out"
    fact = pd.read_csv(out / "fact_cost.csv", dtype={"person_key": str}, keep_default_na=False)
    lab = fact[fact.kind.eq("actual") & fact.person_key.ne("")]
    by_person = lab.groupby(["person_key", "wbs"])["amount"].sum().unstack(fill_value=0.0)
    assert len(by_person) == 3 and set(by_person.columns) == {"1", "4.1"}
    shares = (by_person["4.1"] / by_person.sum(axis=1)).round(2).sort_values().tolist()
    assert shares == [0.0, 0.25, 0.5]
    assert lab.groupby("team")["person_key"].nunique().to_dict() == {"PMO": 3, "Science": 2}
    chk = {c["check_id"]: c for c in json.load(open(out / "checks.json"))["checks"]}
    assert chk["R1"]["status"] == "PASS" and chk["CHK04"]["status"] == "PASS"
    assert chk["R9"]["status"] == "PASS" and chk["R2"]["status"] in ("PASS", "INFO")
