# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
from pathlib import Path

import pandas as pd
import pytest

from finrep.validate import WBS_COLUMNS, check_wbs, norm_code, read_wbs_csv

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_WBS = ROOT / "examples" / "carruthers" / "wbs.csv"
COMMITTED_WBS = [
    EXAMPLE_WBS,
    ROOT / "template-data-repo" / "wbs.csv",
]  # a project's own WBS lives with its data


@pytest.fixture
def seed():
    return read_wbs_csv(EXAMPLE_WBS)


def test_seed_counts(seed):
    assert (len(seed), (seed.chargeable == "Y").sum(), (seed.status == "confirm").sum()) == (
        40,
        22,
        0,
    )


@pytest.mark.parametrize("path", COMMITTED_WBS, ids=lambda p: p.parent.name)
def test_committed_wbs_passes(path):
    issues = check_wbs(read_wbs_csv(path))
    assert not issues, "\n".join(map(str, issues))


@pytest.mark.parametrize("path", COMMITTED_WBS, ids=lambda p: p.parent.name)
def test_committed_wbs_has_no_leading_zeros(path):
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    assert not raw.wbs.str.contains(r"(?:^|\.)0\d").any()


@pytest.mark.parametrize(
    "raw,want",
    [
        ("05.01.07.01", "5.1.7.1"),
        ("5.01", "5.1"),
        (4.0, "4"),
        ("L05.01", "5.1"),
        ("0", "0"),
        (" 5.1.10 ", "5.1.10"),
    ],
)
def test_norm_code(raw, want):
    assert norm_code(raw) == want


def _row(code, parent, level, etype, charge, active):
    r = dict.fromkeys(WBS_COLUMNS, "")
    r.update(
        wbs=code,
        parent=parent,
        level=str(level),
        title=code,
        element_type=etype,
        chargeable=charge,
        report_in_t2="Y",
        active=active,
        status="proposed",
    )
    return r


def _mini():
    return pd.DataFrame(
        [
            _row("0", "", 1, "summary", "N", "Y"),
            _row("1", "0", 2, "control_account", "Y", "Y"),
            _row("5", "0", 2, "summary", "N", "Y"),
            _row("5.1", "5", 3, "work_package", "Y", "Y"),
        ],
        dtype=str,
    )


def test_mini_passes():
    assert check_wbs(_mini()) == []


def test_leading_zero_rejected():
    d = _mini()
    d.loc[d.wbs == "1", "wbs"] = "01"
    assert "R10.1" in {i.rule for i in check_wbs(d)}


def test_excel_ambiguous_rejected():
    d = pd.concat(
        [_mini(), pd.DataFrame([_row("5.10", "5", 3, "work_package", "Y", "Y")])],
        ignore_index=True,
    )
    assert "R10.1" in {i.rule for i in check_wbs(d)}


# ---------------- openpyxl tests (run locally) ----------------
def test_workbook_tabs(tmp_path, seed):
    openpyxl = pytest.importorskip("openpyxl")
    from finrep.wbs_workbook import write_wbs_tabs

    wb = openpyxl.Workbook()
    write_wbs_tabs(wb, seed)
    p = tmp_path / "c.xlsx"
    wb.save(p)
    wb2 = openpyxl.load_workbook(p)
    ws = wb2["wbs"]
    assert ws.freeze_panes == "A2"
    assert ws["A3"].value == "1" and ws["A3"].number_format == "@"
    assert '"Y,N"' in {dv.formula1 for dv in ws.data_validations.dataValidation}
    assert wb2["_lists"].sheet_state == "hidden"
    assert wb2["_lists"].max_row == 1 + 22
    assert "CHARGEABLE_WBS" in wb2.defined_names
    assert wb2["wbs_tree"].protection.sheet


def test_init_inputs_builds(tmp_path):
    """The control workbook from UA's public object codes and a project's own seeds.

    Here the seeds are the example's.
    """
    pytest.importorskip("openpyxl")
    import shutil
    from openpyxl import load_workbook
    from finrep.init_inputs import main

    seeds = tmp_path / "seeds"
    seeds.mkdir()
    shutil.copy(ROOT / "inputs" / "seeds" / "object_codes.csv", seeds)
    shutil.copy(EXAMPLE_WBS, seeds)
    shutil.copy(ROOT / "examples" / "carruthers" / "accounts.csv", seeds)
    (seeds / "splits.csv").write_text(
        "split_id,wbs,pct,note\nS-50,5.1.1.1,50,invented\nS-50,5.1.1.2,50,\n"
    )
    wb = load_workbook(main(tmp_path / "x.xlsx", seeds=seeds))
    assert {"wbs", "wbs_tree", "_lists", "accounts", "splits", "team_map"} <= set(wb.sheetnames)
    assert wb["wbs"]["A3"].value == "1"
    tm = wb["team_map"]
    col = [c.value for c in tm[1]].index("wbs") + 1
    from openpyxl.utils import get_column_letter

    L = get_column_letter(col)
    assert any(
        dv.formula1 == "CHARGEABLE_WBS" and f"{L}2" in str(dv.sqref)
        for dv in tm.data_validations.dataValidation
    )


# ---------------- WBS prompt step 1 remainder: one failing fixture per rule ----------------


@pytest.mark.parametrize(
    "mutate, rule",
    [
        (lambda d: d.assign(parent=d.parent.where(d.wbs != "5.1", "9")), "R10.2"),  # orphan parent
        (lambda d: d.assign(level=d.level.where(d.wbs != "5.1", "4")), "R10.2"),  # level skip
        (
            lambda d: d.assign(chargeable=d.chargeable.where(d.wbs != "5", "Y")),
            "R10.3",
        ),  # charged summary
        (
            lambda d: d.assign(
                active=d.active.where(d.wbs != "5.1", "N"),
                chargeable=d.chargeable.where(d.wbs != "5.1", "N"),
            ),
            "R10.4",
        ),  # summary w/o active child
        (
            lambda d: d.assign(active=d.active.where(d.wbs != "5", "N")),
            "R10.5",
        ),  # inactive parent, active child
        (
            lambda d: d.assign(element_type=d.element_type.where(d.wbs != "1", "leaf")),
            "R10.6",
        ),  # bad enum
    ],
)
def test_each_rule_has_a_failing_fixture(mutate, rule):
    assert rule in {i.rule for i in check_wbs(mutate(_mini()))}


def test_check_fact_wbs_unknown_and_nonchargeable():
    from finrep.checks import check_fact_wbs

    fact = pd.DataFrame({"wbs": ["5.1", "5.1", "5", "7.7"]})
    issues = {(i.rule, i.code) for i in check_fact_wbs(fact, _mini())}
    assert issues == {("R10", "5"), ("R4", "7.7")}


def test_check_fact_wbs_accepts_zero_padded_codes():
    from finrep.checks import check_fact_wbs

    assert check_fact_wbs(pd.DataFrame({"wbs": ["05.01"]}), _mini()) == []


@pytest.mark.parametrize(
    "mutate, rule, says",
    [
        (lambda d: d.drop(columns=["basis"]), "R10.0", "missing columns"),
        (lambda d: pd.concat([d, d.tail(1)], ignore_index=True), "R10.1", "duplicate code"),
        (lambda d: d[d.wbs != "0"], "R10.1", "exactly one root"),
        (lambda d: d.assign(status=d.status.where(d.wbs != "1", "maybe")), "R10.6", "status="),
        (lambda d: d.assign(active=d.active.where(d.wbs != "1", "yes")), "R10.6", "active="),
        (lambda d: d.assign(level=d.level.where(d.wbs != "1", "two")), "R10.6", "level="),
        (lambda d: d.assign(parent=d.parent.where(d.wbs != "0", "1")), "R10.2", "root must have"),
        (lambda d: d.assign(parent=d.parent.where(d.wbs != "5.1", "1")), "R10.2", "code prefix"),
    ],
)
def test_each_message_names_its_cause(mutate, rule, says):
    issues = check_wbs(mutate(_mini()))
    assert any(i.rule == rule and says in i.message for i in issues), [str(i) for i in issues]


def test_issue_str_and_code_helpers():
    from finrep.validate import Issue, code_key, excel_ambiguous, try_norm

    assert str(Issue("R10.1", "5.1", "dup")) == "[R10.1] 5.1: dup"
    assert try_norm("05.01") == "5.1" and try_norm("not a code") == "not a code"
    assert excel_ambiguous("5.10") and not excel_ambiguous("5.1.10")
    assert sorted(["5.10", "5.2", "0", "10"], key=code_key) == ["0", "5.2", "5.10", "10"]
    assert norm_code(4.0) == "4" and norm_code(float("nan")) == "" and norm_code(None) == ""
    with pytest.raises(ValueError, match="not a WBS code"):
        norm_code("5.x")
