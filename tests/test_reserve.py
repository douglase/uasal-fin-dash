# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""The reserve against its liens and threats (finrep.reserve), on the Carruthers example."""

import json

import pandas as pd
import pytest

from finrep import history as H
from finrep import reserve as V
from finrep import tables as T
from finrep.config import ConfigError, load_project
from finrep.project import build, read_fact_cost

from .test_ledger_pipeline import EXAMPLE, example_toml

HEADER = "id,kind,wbs,task,justification,cost,schedule_days,encumbered,opened,closed,note\n"


@pytest.fixture(scope="module")
def ex(tmp_path_factory):
    toml = example_toml(tmp_path_factory.mktemp("reserve"))
    assert build(toml, quiet=True) == 0
    project = load_project(toml)
    fact = read_fact_cost(project.out_dir)
    tot = T.t1(fact, project).loc["TOTAL"]
    return dict(project=project, fact=fact, tot=tot, toml=toml)


def liens_project(tmp_path, rows: str, reserve: str = "") -> object:
    (tmp_path / "liens.csv").write_text(HEADER + rows)
    toml = example_toml(tmp_path)
    text = toml.read_text().replace(
        f'liens = "{(EXAMPLE / "liens").as_posix()}.csv"', 'liens = "liens.csv"'
    )
    if reserve:
        text = text.replace("amount = 45000", reserve)
    toml.write_text(text)
    return load_project(toml)


def test_open_items_are_those_open_at_the_as_of_month(ex):
    items = V.open_items(ex["project"])
    # L-01 and L-02 closed in November 1971; liens come first, the largest first
    assert items.id.tolist() == ["L-03", "L-04", "T-01", "T-02", "T-03"]
    assert items.kind.tolist() == ["lien", "lien", "threat", "threat", "threat"]
    assert items.encumbered.tolist() == [12000.0, 0.0, 0.0, 0.0, 0.0]
    lien = items[items.kind.eq("lien")]  # the handbook's lien: a task, a justification, a cost
    assert lien.task.ne("").all() and lien.justification.ne("").all() and (lien.cost > 0).all()


def test_status_compares_the_reserve_with_the_liens(ex):
    tot = ex["tot"]
    s = V.status(ex["project"], tot["9a"], tot["7c"])
    assert (s["reserve"], s["liens"], s["encumbered"], s["threats"]) == (
        45000,
        16000,
        12000,
        32000,
    )
    assert s["unencumbered"] == 33000 and s["guideline_pct"] == 25
    assert s["cost_to_go"] == pytest.approx(tot["9a"] - tot["7c"], abs=0.01)
    assert s["unencumbered_pct"] == pytest.approx(100 * 33000 / s["cost_to_go"], abs=0.05)
    assert s["eac_with_liens"] == pytest.approx(tot["9a"] + 16000, abs=0.01)
    assert V.findings(s) == [
        "the unencumbered reserve ($33,000) is 13% of the cost to go, under the 25% guideline"
    ]
    assert V.sentence(s, tot["9b"]).startswith(
        "Reserve $45,000, of which $12,000 is encumbered for liens, "
        "leaving **$33,000 unencumbered**"
    )


def test_chk34_is_in_the_build_and_liens_stay_out_of_the_estimate(ex):
    chk = json.load(open(ex["project"].out_dir / "checks.json"))["checks"]
    c = next(c for c in chk if c["check_id"] == "CHK34")
    assert c["status"] == "WARN" and "under the 25% guideline" in c["summary"]
    # the estimate at completion is the forecast's: no lien or threat is in it
    assert ex["tot"]["9a"] == pytest.approx(1202425.40, abs=0.01)


@pytest.mark.parametrize(
    "reserve, says",
    [
        ("amount = 10000", "the holds placed for liens ($12,000) exceed the reserve ($10,000)"),
        ("amount = 14000", "the open liens ($16,000) exceed the reserve ($14,000)"),
        ("amount = 500000", ""),
    ],
)
def test_findings_by_size_of_reserve(ex, tmp_path, reserve, says):
    project = liens_project(
        tmp_path, (EXAMPLE / "liens.csv").read_text().split("\n", 1)[1], reserve
    )
    s = V.status(project, ex["tot"]["9a"], ex["tot"]["7c"])
    found = V.findings(s)
    assert (found[0] if found else "") == says
    assert V.check(project, s).status == ("WARN" if says else "INFO")


def test_a_project_without_liens_or_reserve_has_no_check(tmp_path):
    toml = example_toml(tmp_path)
    keep = [x for x in toml.read_text().splitlines() if not x.startswith(("liens =", "amount ="))]
    toml.write_text("\n".join(keep))
    assert build(toml, quiet=True) == 0
    project = load_project(toml)
    chk = json.load(open(project.out_dir / "checks.json"))["checks"]
    assert not [c for c in chk if c["rule"] == "CHK34"]
    s = V.status(project, 100.0, 100.0)  # nothing left to spend: no percentage
    assert s["reserve"] == 0 and V.open_items(project).empty and V.findings(s) == []
    assert pd.isna(s["unencumbered_pct"]) and "% of the" not in V.sentence(s, 100.0)


@pytest.mark.parametrize(
    "row, says",
    [
        ("L-1,hold,5.1.8,t,j,10,,,1971-08,,", "kind is not one of"),
        ("L-1,lien,5.9.9,t,j,10,,,1971-08,,", "wbs is not a code of wbs.csv"),
        ("L-1,lien,5.1.8,t,j,lots,,,1971-08,,", "cost is not a number of at least 0"),
        ("L-1,lien,5.1.8,t,j,10,,,August,,", "opened is not YYYY-MM"),
        ("L-1,lien,5.1.8,t,j,10,,,1971-08,soon,", "closed is not YYYY-MM"),
        ("L-1,lien,5.1.8,,j,10,,,1971-08,,", "a lien needs a task and a justification"),
        ("L-1,lien,5.1.8,t,j,10,,20,1971-08,,", "encumbered exceeds cost"),
        ("T-1,threat,5.1.8,t,,10,,5,1971-08,,", "only a lien can be encumbered"),
        ("L-1,lien,5.1.8,t,j,10,,,1971-08,,\nL-1,lien,5.1.8,t,j,10,,,1971-08,,", "id missing or"),
    ],
)
def test_liens_file_is_checked(tmp_path, row, says):
    with pytest.raises(ConfigError, match=r"\[R7\] liens: " + says):
        liens_project(tmp_path, row + "\n")


def test_history_keeps_the_reserve_and_the_figures_draw(ex):
    from finrep import figures as G

    from .test_figures import spec

    project, tot = ex["project"], ex["tot"]
    committed = pd.concat(pd.read_csv(p) for p in sorted((EXAMPLE / "history").glob("*.csv")))
    trend = H.trend(committed, project)
    # the example's story: liens open in August, are realized and closed in November
    assert trend.liens.tolist() == [0, 30000, 38500, 38500, 12000, 16000]
    assert trend.unencumbered.tolist() == [45000, 15000, 6500, 6500, 33000, 33000]
    assert trend.threats.iloc[-1] == 32000 and trend.reserve.nunique() == 1
    s = V.status(project, tot["9a"], tot["7c"])
    bars = json.dumps(spec(G.f20_reserve(s)))
    assert "$45,000" in bars and "$16,000" in bars and "Lien, not encumbered" in bars
    assert "Reserve, unencumbered" in json.dumps(spec(G.f21_reserve_trend(trend)))
    old = trend.assign(reserve=float("nan"))  # snapshots from before the reserve: left out
    assert spec(G.f21_reserve_trend(old))
