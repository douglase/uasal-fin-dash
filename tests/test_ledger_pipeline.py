# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""The generic ledger pipeline on the Carruthers example: identities, checks, regeneration."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from finrep import model
from finrep import pdmbom as B
from finrep import tables as T
from finrep.config import cal_to_fiscal, load_project, month_range, parse_month
from finrep.model import rollup
from finrep.project import build, read_fact_cost

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "carruthers"
CFG = EXAMPLE / "finrep.toml"


def example_toml(out: Path, extra: str = "") -> Path:
    """A copy of the example's finrep.toml in ``out`` (its out/ too), plus ``extra``.

    The copy still reads the example's files, but keeps its report history in ``out``, so a
    test build never rewrites the example's committed snapshots.
    """
    text = CFG.read_text().replace('out = "out"', f'out = "{out.as_posix()}"')
    for key in (
        "wbs",
        "object_codes",
        "accounts",
        "team_map",
        "rates",
        "labor_forecast",
        "nonlabor_forecast",
        "baseline",
        "changes",
        "funding",
        "milestones",
        "po_map",
        "waivers",
        "narratives",
        "liens",
    ):
        text = text.replace(f'{key} = "{key}.csv"', f'{key} = "{(EXAMPLE / key).as_posix()}.csv"')
    text = text.replace('history = "history"', f'history = "{(out / "history").as_posix()}"')
    text = text.replace(
        'labor = "labor_risk.csv"', f'labor = "{(EXAMPLE / "labor_risk.csv").as_posix()}"'
    )
    text = text.replace('"data/', f'"{EXAMPLE.as_posix()}/data/').replace(
        '"budget/', f'"{EXAMPLE.as_posix()}/budget/'
    )
    toml = out / "finrep.toml"
    toml.write_text(text + extra)
    return toml


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """Build the example once into a temporary out/ (the committed out/ is git-ignored)."""
    toml = example_toml(tmp_path_factory.mktemp("out"))
    rc = build(toml, quiet=True)
    return rc, toml.parent, load_project(toml)


def test_build_lists_waivable_failure_without_blocking(built):
    """Waivers are off by default: the deliberate R2 finding is a waivable FAIL, listed first.

    The exit code is 0.
    """
    rc, out, _ = built
    assert rc == 0
    chk = json.load(open(out / "checks.json"))
    by = {c["check_id"]: c for c in chk["checks"]}
    for rule in ("R1", "R3", "R4", "R10"):
        assert by[rule]["status"] == "PASS" and by[rule]["waivable"] is False
    r2 = by["R2:JO-7120-03:197206"]
    assert r2["status"] == "FAIL" and r2["waivable"] is True
    assert (
        not chk["meta"]["draft"]
        and not chk["meta"]["failed"]
        and not chk["meta"]["waivers_enabled"]
    )
    assert chk["meta"]["waivable_failures"] == ["R2:JO-7120-03:197206"]
    md = (out / "checks.md").read_text()
    assert md.index("## Findings") < md.index("| status |")  # listed at the top
    assert "FAIL (waivable; listed, build continues) `R2:JO-7120-03:197206`" in md


def test_waivers_enabled_apply_the_approved_waiver(built, tmp_path):
    _, out, project = built
    toml = out / "finrep.toml"
    rc = build(toml, quiet=True, waivers=True)
    assert rc == 0
    chk = json.load(open(out / "checks.json"))
    by = {c["check_id"]: c["status"] for c in chk["checks"]}
    assert by["R2:JO-7120-03:197206"] == "WAIVED" and chk["meta"]["waivers_enabled"]
    build(toml, quiet=True)  # restore the default outputs for later tests


def test_non_waivable_rules_cannot_be_waived():
    from finrep.checks import CheckResult, NON_WAIVABLE_RULES, apply_waivers, blocking_failures

    wv = pd.DataFrame(
        [
            {
                "check_id": "*",
                "reason": "x",
                "evidence": "",
                "proposed_by": "a",
                "proposed_on": "1",
                "approved_by": "b",
                "approved_on": "2",
            }
        ]
    )
    half = pd.DataFrame(
        [
            {
                "check_id": "*",
                "reason": "x",
                "evidence": "",
                "proposed_by": "a",
                "proposed_on": "1",
                "approved_by": "b",
                "approved_on": "",
            }
        ]
    )
    assert (
        apply_waivers([CheckResult("R2:y", "R2", "c", "FAIL", "s")], half, enabled=True)[0].status
        == "DRAFT"
    )
    res = [
        CheckResult("R4", "R4", "wbs", "FAIL", "bad"),
        CheckResult("R2:x", "R2", "control", "FAIL", "off by 1"),
    ]
    out = apply_waivers(res, wv, enabled=True)
    assert (
        out[0].status == "FAIL" and not out[0].waivable and "not waivable" in out[0].waiver["note"]
    )
    assert out[1].status == "WAIVED"
    assert [r.check_id for r in blocking_failures(out, True)] == ["R4"]
    res = [
        CheckResult("R4", "R4", "wbs", "FAIL", "bad"),
        CheckResult("R2:x", "R2", "control", "FAIL", "off by 1"),
    ]
    out = apply_waivers(res, wv, enabled=False)  # off: the waiver is ignored entirely
    assert [r.status for r in out] == ["FAIL", "FAIL"]
    assert [r.check_id for r in blocking_failures(out, False)] == ["R4"]
    assert NON_WAIVABLE_RULES == {
        "R1",
        "R3",
        "R4",
        "R7",
        "R10",
        "R11",
        "UA1",
    }  # UA1: UA Analytics as-of; R11: [filter] accounts


def test_r6_ties_to_pdmbomgen_when_installed(built):
    rc, out, _ = built
    chk = json.load(open(out / "checks.json"))
    r6 = next(c for c in chk["checks"] if c["check_id"] == "R6")
    pytest.importorskip("bomgen")
    assert r6["status"] == "PASS", r6["summary"]
    assert "RFQ-FILTER-001" in r6["summary"]  # the cost-only spec is excluded and named


def test_r1_identity_every_period(built):
    _, out, project = built
    fact = read_fact_cost(out)
    act = fact[fact.kind.eq("actual")]
    by_eoc = act.groupby(["period_ord", "eoc"])["amount"].sum().groupby(level=0).sum()
    by_wbs = act.groupby(["period_ord", "t2_wbs"])["amount"].sum().groupby(level=0).sum()
    total = act.groupby("period_ord")["amount"].sum()
    assert ((by_eoc - total).abs() < 0.005).all() and ((by_wbs - total).abs() < 0.005).all()


def test_r3_eac_identity_and_t1_t2_agree(built):
    _, out, project = built
    fact = read_fact_cost(out)
    t1, t2 = T.t1(fact, project), T.t2(fact, project)
    for t in (t1, t2):
        assert ((t["9a"] - (t["7c"] + t["8a"] + t["8b"] + t["8c"])).abs() < 0.005).all()
    for col in model.COLS_533:
        assert abs(t1.loc["TOTAL", col] - t2.loc["TOTAL", col]) < 0.005
    assert list(t1.columns) == model.COLS_533
    # NF 533M: 8a and 8b are the two months after the as-of, 8c the rest; 10 the unfilled orders
    f = fact[fact.kind.eq("forecast")]
    o8a, o8b = sorted(f.loc[f.period_ord > project.as_of_ord, "period_ord"].unique())[
        :2
    ]  # the example forecasts every month
    for col, rows in (
        ("8a", f.period_ord.eq(o8a)),
        ("8b", f.period_ord.eq(o8b)),
        ("8c", f.period_ord.gt(o8b)),
    ):
        assert abs(t1.loc["TOTAL", col] - f[rows].amount.sum()) < 0.01
    assert abs(t1.loc["TOTAL", "10"] - T.open_encumbrances(fact, project)) < 0.01


def test_report_in_t2_changes_rows_not_totals(built):
    _, out, project = built
    fact = read_fact_cost(out)
    wbs = project.table("wbs").copy()
    base = T.t2(rollup(fact, wbs), project)
    wbs.loc[wbs.level.astype(int) >= 4, "report_in_t2"] = (
        "N"  # coarser: everything rolls to level 3 or above
    )
    coarse = T.t2(rollup(fact, wbs), project)
    assert len(coarse) < len(base)
    assert abs(coarse.loc["TOTAL", "9a"] - base.loc["TOTAL", "9a"]) < 0.005


def test_small_cell_suppression_in_t4(built):
    _, out, project = built
    fact = read_fact_cost(out)
    t4 = T.t4(fact, project)
    assert t4.loc["Optics", "headcount (as-of month)"] == "<3"
    assert pd.isna(t4.loc["Optics", "labor $ (as-of month)"])
    # complementary suppression: at least two teams' dollars are hidden in the as-of month
    assert t4["labor $ (as-of month)"].isna().sum() >= 2


def test_hardware_bridge_rules(built):
    _, out, project = built
    hw = B.hardware_model(project)
    assert set(hw.spec) == {
        "RFQ-OPTICS-001",
        "RFQ-DETECTOR-001",
        "RFQ-MECH-001",
        "RFQ-POWER-001",
        "RFQ-THERMAL-001",
        "RFQ-FILTER-001",
    }
    assert (
        hw.set_index("spec").loc["RFQ-MECH-001", "maturity"] == "Quote"
    )  # Quote beats ROM beats WAG
    assert hw.set_index("spec").loc["RFQ-MECH-001", "best"] == 18500.0  # "$18,500" parsed
    assert not hw.set_index("spec").loc["RFQ-FILTER-001", "in_bom"]  # cost-only spec
    r6 = B.reconcile_r6(hw, None)
    assert r6["finrep_total"] == 237000.0 and r6["cost_only"] == ["RFQ-FILTER-001"]
    status = pd.read_csv(out / "hardware.csv").set_index("spec")
    det = status.loc["RFQ-DETECTOR-001"]
    assert (
        det.remaining == max(det.best - det.actual, det.encumbered) == 45000.0
    )  # never below open orders
    assert bool(det.over_best)  # CHK23: WAG is stale


def test_plan_is_baseline_plus_authorized_changes_only(built):
    _, out, project = built
    fact = read_fact_cost(out)
    plan = fact[fact.kind.eq("plan")]
    base = pd.to_numeric(project.table("baseline")["amount"]).sum()
    ch = project.table("changes")
    ch["delta"] = pd.to_numeric(ch["delta"])
    auth = ch[ch.status.eq("authorized")]["delta"].sum()
    assert abs(plan.amount.sum() - (base + auth)) < 0.01
    assert "CR-02" not in set(plan.description)  # under consideration: listed, not planned


def test_calendar_helpers():
    assert cal_to_fiscal(1970, 7) == (1971, 1) and cal_to_fiscal(1971, 6) == (1971, 12)
    assert cal_to_fiscal(2026, 11, 10) == (2027, 2) and cal_to_fiscal(2026, 1, 1) == (2026, 1)
    assert parse_month("1972-02-15") == (1972, 2)
    assert month_range((1971, 11), (1972, 2)) == [(1971, 11), (1971, 12), (1972, 1), (1972, 2)]


def test_example_data_regenerates_byte_identically(tmp_path):
    """make_data.py is deterministic: the committed CSVs are exactly what it writes."""
    import shutil

    work = tmp_path / "carruthers"
    shutil.copytree(EXAMPLE, work, ignore=shutil.ignore_patterns("out", ".salt", "__pycache__"))
    subprocess.run([sys.executable, str(work / "make_data.py")], check=True, capture_output=True)
    for rel in (
        "data/actuals.csv",
        "data/payroll.csv",
        "data/encumbrances.csv",
        "data/control_totals.csv",
        "labor_forecast.csv",
        "baseline.csv",
    ):
        assert (work / rel).read_bytes() == (EXAMPLE / rel).read_bytes(), rel


def test_ua_cli_arguments_unchanged():
    """The UA Analytics entry points keep their signatures (compatibility guard)."""
    import inspect
    from finrep.build import build as ua_build
    from finrep.report import render as ua_render

    params = inspect.signature(ua_build).parameters
    assert list(params)[:5] == [
        "raw_dir",
        "out_dir",
        "fa_rate",
        "quiet",
        "waivers",
    ]  # the original positional order
    assert params["waivers"].default is False
    assert (
        list(params)[5:] == ["inputs"] and params["inputs"].default is None
    )  # added after, optional: a call without it is unchanged
    assert list(inspect.signature(ua_render).parameters) == ["out_dir", "kernel"]


def test_ua_workbook_pipeline_names_its_missing_project_inputs(monkeypatch, capsys, tmp_path):
    """The UA workbook pipeline's own inputs are kept with the project's data (P63).

    They are not in the public repository.
    """
    import errno
    from finrep import build as ua, cli

    missing = tmp_path / "inputs" / "seeds" / "accounts.csv"

    def no_inputs(*a, **k):
        raise FileNotFoundError(errno.ENOENT, "No such file or directory", str(missing))

    monkeypatch.setattr(ua, "build", no_inputs)
    assert cli.main(["build", str(tmp_path)]) == 2
    out = capsys.readouterr().out
    assert (
        f"{missing} is missing" in out and "copy them into this checkout's inputs/ folder" in out
    )


def test_f1_parts_sum_to_the_eac(built):
    _, out, project = built
    m = T.monthly_series(read_fact_cost(out), project)
    parts = m[["cum_labor", "cum_hardware", "cum_indirect", "cum_travel", "cum_other"]].sum(axis=1)
    assert ((parts - m["cum_eac"].fillna(m["cum_actual"])).abs() < 0.01).all()


def test_wbs_budget_rolls_up_to_the_t1_total(built):
    _, out, project = built
    fact = read_fact_cost(out)
    bt, t1 = T.wbs_budget(fact, project), T.t1(fact, project)
    root = bt[bt.wbs.eq("0")].iloc[0]
    for col, t1col in (("budget", "9b"), ("actual", "7c"), ("eac", "9a")):
        assert abs(root[col] - t1.loc["TOTAL", t1col]) < 0.01
    assert abs(root["vac"] - model.vac(t1)["TOTAL"]) < 0.01
    leaves = bt[bt.leaf]
    assert abs(leaves.eac.sum() - root.eac) < 0.01  # leaves partition the total
    top = T.top_wbs(bt, share=0.8, cap=8)
    assert 0 < len(top) <= 8 and bt[bt.wbs.isin(top)].eac.sum() >= 0.8 * root.eac
    cum = T.cum_by_wbs(fact, project)
    last = cum.sort_values("period_ord", kind="stable").groupby("wbs")["cum"].last()
    assert abs(last.sum() - root.eac) < 0.01  # F10's end points add up to the EAC


def test_expense_summary_tables(built):
    import datetime as dt

    _, out, project = built
    fact = read_fact_cost(out)
    pm, t1 = T.parts_month(fact, project), T.t1(fact, project)
    for col in model.COLS_533:
        assert abs(pm.loc["TOTAL", col] - t1.loc["TOTAL", col]) < 0.01
        assert (
            abs(pm.drop(index="TOTAL")[col].sum() - pm.loc["TOTAL", col]) < 0.01
        )  # the parts partition the total
    periods = project.pay_periods()
    assert len(periods) == 4 and all((e - s).days == 13 for s, e in periods)
    assert dt.date(1971, 12, 17) < periods[-1][1] <= dt.date(1971, 12, 31)
    pp = T.parts_by_pay_period(fact, project, periods)
    a = fact[fact.kind.eq("actual") & (fact.period_ord <= project.as_of_ord)]
    d = pd.to_datetime(a.post_date.replace("", pd.NA), errors="coerce")
    window = a[d.between(pd.Timestamp(periods[0][0]), pd.Timestamp(periods[-1][1]))]
    assert abs(pp.loc["TOTAL", "all periods"] - window.amount.sum()) < 0.01
    top = T.top_expenses(fact, project, period_ord=project.as_of_ord)
    assert len(top) == 5 and top.amount.is_monotonic_decreasing
    assert not any(
        k in " ".join(top.item) for k in fact.person_key.unique() if k
    )  # never a person
    assert top.item.str.startswith("Payroll:").any()


def test_f4_draws_a_single_team(built):
    """With no team_map every person is in one team: F4 still draws.

    This is the UA Analytics adapter's first runs.
    """
    pytest.importorskip("altair")
    from finrep import figures as G

    _, out, project = built
    wf = T.workforce(read_fact_cost(out), project)
    months = [project.month_label(fy, fp) for fy, fp in project.months()]
    one = wf[wf["team"].eq(wf["team"].iloc[0])]
    assert one["team"].nunique() == 1 and wf["team"].nunique() > 1
    for w in (one, wf):
        assert G.f4_teams(w, project, months).to_dict()["layer"]


def test_f11_draws_t2_as_bars(built):
    """CHK11: one bar per T2 element with cost or budget.

    Spent and to-go stacked, EAC labels, budget ticks.
    """
    pytest.importorskip("altair")
    from finrep import figures as G

    _, out, project = built
    t2 = T.t2(read_fact_cost(out), project)
    spec = G.f11_wbs_cost(t2).to_dict()
    assert [layer["mark"]["type"] for layer in spec["layer"]] == ["bar", "tick", "text"]
    n = len(t2.drop(index="TOTAL"))
    assert (
        spec["layer"][0]["encoding"]["y"]["sort"]
        == (
            t2.drop(index="TOTAL").reset_index()["wbs"]
            + " "
            + t2.drop(index="TOTAL")["title"].values
        )
        .str.slice(0, 48)
        .tolist()
    )
    nobudget = t2.assign(**{"9b": 0.0})
    assert G.f11_wbs_cost(nobudget).to_dict()["layer"] and n > 1


def test_nf533m_layout(built):
    """T2 as NF 533M: the form's columns, whole dollars, 9a = 7c + 8a + 8b + 8c on every row.

    8a + 8b + 8c holds as printed, 8b is the month after 8a, the estimate to complete is the same
    as T1's, and column 10 holds the open encumbrances.
    """
    _, out, project = built
    fact = read_fact_cost(out)
    t, per = T.nf533m(fact, project)
    assert (
        list(t.columns) == T.NF533M_COLUMNS
        and t.index.name == "6. REPORTING CATEGORY"
        and t.index[-1] == "TOTAL"
    )
    v = t.droplevel([0, 1], axis=1).set_axis(
        ["7a", "7b", "7c", "7d", "8a", "8b", "8c", "9a", "9b", "10"], axis=1
    )
    assert (v == v.round(0)).all().all()
    assert (v["9a"] == v["7c"] + v["8a"] + v["8b"] + v["8c"]).all()
    assert (v.loc["TOTAL"] == v.drop(index="TOTAL").sum()).all()
    t1 = T.t1(fact, project).loc["TOTAL"]
    assert abs(v.loc["TOTAL", ["8a", "8b", "8c"]].sum() - t1[["8a", "8b", "8c"]].sum()) <= len(v)
    assert abs(v.loc["TOTAL", "10"] - T.open_encumbrances(fact, project)) <= len(v)
    assert per == {"8a": "Jan 1972", "8b": "Feb 1972"}


def test_report_names_a_missing_package(monkeypatch, capsys):
    """A Python without the report packages gets the install command, not a traceback (P59)."""
    from finrep import cli, project

    def missing(*a, **k):
        raise ModuleNotFoundError("No module named 'nbformat'", name="nbformat")

    monkeypatch.setattr(project, "render", missing)
    assert cli.main(["report", "-c", str(CFG)]) == 2
    out = capsys.readouterr().out
    assert "finrep report needs nbformat" in out and f"{sys.executable} -m pip install -e ." in out


# ---------------------------------------------------------------- [filter] accounts


def test_no_filter_adds_no_check(built):
    _, out, _ = built
    chk = json.load(open(out / "checks.json"))
    assert (
        not {"CHK28", "R11"} & {c["rule"] for c in chk["checks"]}
        and chk["meta"]["filter_accounts"] == []
    )


def test_filter_keeps_only_the_listed_accounts(tmp_path):
    keep = ["JO-7120-01", "JO-7120-02"]
    toml = example_toml(tmp_path, '\n[filter]\naccounts = ["JO-7120-01", "JO-7120-02"]\n')
    assert build(toml, quiet=True) == 0
    chk = json.load(open(tmp_path / "checks.json"))
    by = {c["check_id"]: c for c in chk["checks"]}
    for cid in ("R1", "R4", "R11"):
        assert by[cid]["status"] == "PASS", (cid, by[cid]["summary"])
    assert by["CHK28"]["status"] == "WARN" and by["CHK28"]["summary"].startswith(
        "2 other account(s) left out: JO-7120-03 ("
    )
    assert not [
        c for c in chk["checks"] if c["rule"] == "R2" and "JO-7120-03" in c["check_id"]
    ]  # its R2 finding went too
    fact = read_fact_cost(tmp_path)
    assert set(fact.loc[fact["kind"].eq("actual"), "account"]) <= set(keep)
    raw = {
        k: pd.read_csv(EXAMPLE / "data" / f"{k}.csv", dtype={"account": str})
        for k in ("actuals", "payroll")
    }
    md = (tmp_path / "checks.md").read_text()
    assert "accounts JO-7120-01, JO-7120-02 only" in md and chk["meta"]["filter_accounts"] == keep
    for acct in ("JO-7120-03", "JO-7120-09"):  # the dollars left out are the extracts' own
        a, pay = (
            raw[k].loc[raw[k]["account"].eq(acct), "amount"].sum() for k in ("actuals", "payroll")
        )
        row = next(
            line for line in md.splitlines() if line.startswith(f"| {acct} | ")
        )  # its row of the CHK28 table
        assert f"| {a:,.2f} | {pay:,.2f} |" in row


def test_filter_account_without_data_stops_the_build(tmp_path):
    toml = example_toml(tmp_path, '\n[filter]\naccounts = ["JO-7120-01", "JO-7120-99"]\n')
    assert build(toml, quiet=True) == 2
    r11 = {c["check_id"]: c for c in json.load(open(tmp_path / "checks.json"))["checks"]}["R11"]
    assert r11["status"] == "FAIL" and r11["waivable"] is False
    assert r11["summary"].startswith(
        "no rows for JO-7120-99 in the accounting data (1 of 2 listed)"
    )


def test_report_refuses_a_build_from_other_settings(tmp_path, capsys):
    """Adding [filter] after a build: report stops and asks for a rebuild (P64).

    It does not render the old all-accounts out/.
    """
    from finrep import cli
    from finrep.project import StaleBuild, check_built, render

    toml = example_toml(tmp_path)
    with pytest.raises(StaleBuild, match=r"nothing built in .*: run `finrep build -c "):
        render(toml)
    assert build(toml, quiet=True) == 0
    check_built(load_project(toml), toml)  # fresh build: no complaint
    toml.write_text(
        toml.read_text().replace('budget = "../../notebooks/', 'budget = "/elsewhere/')
    )  # rendering only
    check_built(load_project(toml), toml)
    toml.write_text(toml.read_text() + '\n[filter]\naccounts = ["JO-7120-01"]\n')
    assert cli.main(["report", "-c", str(toml)]) == 2
    assert (
        "[filter] accounts is now JO-7120-01 but " in (msg := capsys.readouterr().out)
        and "was built for every account: run `finrep build -c " in msg
    )
    assert build(toml, quiet=True) == 0
    check_built(load_project(toml), toml)
    toml.write_text(toml.read_text().replace("[filter]", "[thresholds.x]\n[filter]"))
    with pytest.raises(StaleBuild, match=r"finrep.toml has changed since .* was built \("):
        check_built(load_project(toml), toml)


def test_f29_names_a_misspelt_table(tmp_path, built):
    """[filters] (a typo) is not read: CHK29 says so and suggests [filter].

    A project without one gets no CHK29.
    """
    assert "CHK29" not in {
        c["check_id"] for c in json.load(open(built[1] / "checks.json"))["checks"]
    }
    toml = example_toml(tmp_path, '\n[filters]\naccounts = ["JO-7120-01"]\n')
    assert load_project(toml).unknown_tables == ["filters"]
    assert build(toml, quiet=True) == 0
    f29 = {c["check_id"]: c for c in json.load(open(tmp_path / "checks.json"))["checks"]}["CHK29"]
    assert f29["status"] == "WARN" and f29["summary"].startswith(
        "1 ignored: [filters] (did you mean [filter]?); "
    )


@pytest.mark.parametrize("value", ["[]", '"JO-7120-01"', '[""]', "[true]"])
def test_filter_needs_a_list_of_accounts(tmp_path, value):
    from finrep.config import ConfigError

    with pytest.raises(
        ConfigError, match=r"\[R7\] filter.accounts: \[filter\] accounts must list at least one"
    ):
        load_project(example_toml(tmp_path, f"\n[filter]\naccounts = {value}\n"))


def test_filter_with_three_accounts(tmp_path):
    """Three accounts listed: all three are in the report with data; the fourth is left out."""
    three = ["JO-7120-01", "JO-7120-02", "JO-7120-09"]
    toml = example_toml(
        tmp_path, '\n[filter]\naccounts = ["JO-7120-01", "JO-7120-02", "JO-7120-09"]\n'
    )
    assert load_project(toml).filter_accounts == three
    assert build(toml, quiet=True) == 0
    chk = json.load(open(tmp_path / "checks.json"))
    by = {c["check_id"]: c for c in chk["checks"]}
    assert by["R11"]["status"] == "PASS" and by["R11"][
        "summary"
    ] == "3 of 3 account(s) have data: " + ", ".join(three)
    assert [r["account"] for r in by["R11"]["table"]] == three
    assert by["CHK28"]["status"] == "WARN" and [r["account"] for r in by["CHK28"]["table"]] == [
        "JO-7120-03"
    ]
    fact = read_fact_cost(tmp_path)
    assert set(fact.loc[fact["kind"].eq("actual"), "account"]) == set(
        three
    )  # each of the three has actuals
    assert chk["meta"]["filter_accounts"] == three


# ---------------------------------------------------------------- where a WBS element's money
# comes from (CHK33, --explain-wbs)


def unplaced_example(tmp_path: Path) -> tuple[Path, float]:
    """The example with the wbs column blanked on JO-7120-01's object code 9100 rows.

    They fall to the account's default_wbs 5.1.1.1, which has no budget. Returns the toml and
    those rows' dollars.
    """
    work = tmp_path / "proj"
    shutil.copytree(EXAMPLE, work, ignore=shutil.ignore_patterns("out", ".salt", "__pycache__"))
    f = work / "data" / "actuals.csv"
    a = pd.read_csv(f, dtype=str, keep_default_na=False)
    m = a["account"].eq("JO-7120-01") & a["object_code"].eq("9100")
    a.loc[m, "wbs"] = ""
    a.to_csv(f, index=False)
    ords = pd.to_numeric(a["fiscal_year"]) * 100 + pd.to_numeric(a["fiscal_period"])
    closed = m & ords.le(load_project(CFG).as_of_ord)  # later rows are dropped (CHK19)
    return work / "finrep.toml", round(pd.to_numeric(a.loc[closed, "amount"]).sum(), 2)


def test_f33_passes_when_every_cost_has_a_budget(built):
    f33 = {c["check_id"]: c for c in json.loads((built[1] / "checks.json").read_text())["checks"]}[
        "CHK33"
    ]
    assert f33["status"] == "PASS"


def test_f33_names_unbudgeted_cost_and_how_it_got_there(tmp_path):
    toml, moved = unplaced_example(tmp_path)
    assert build(toml, quiet=True) == 0
    out = toml.parent / "out"
    f33 = {c["check_id"]: c for c in json.loads((out / "checks.json").read_text())["checks"]}[
        "CHK33"
    ]
    assert f33["status"] == "WARN" and f33["summary"].startswith(
        f"1 element(s) with no budget carry ${moved:,.2f} actual"
    )
    assert f33["table"] == [
        {
            "wbs": "5.1.1.1",
            "actual": moved,
            "encumbrance": 0.0,
            "forecast": 0.0,
            "placed_by": "the account's default_wbs in accounts.csv (JO-7120-01)",
        }
    ]
    assert (
        "wbs_rule" not in pd.read_csv(out / "fact_cost.csv", nrows=1).columns
    )  # fact_cost.csv is unchanged


def test_explain_wbs_lists_rows_by_account_and_rule(tmp_path, capsys):
    from finrep import cli

    toml, moved = unplaced_example(tmp_path)
    assert (
        cli.main(
            ["build", "-c", str(toml), "--quiet", "--explain-wbs", "5.1.1", "--explain-wbs", "5.2"]
        )
        == 0
    )
    err = capsys.readouterr().err
    assert "why money is on WBS 5.1.1 (as of Dec 1971)" in err
    assert (
        "accounts.csv sends unplaced rows of these accounts here (default_wbs): JO-7120-01 -> "
        "5.1.1.1" in err
    )
    assert (
        f"5.1.1.1 · account JO-7120-01 · the account's default_wbs in accounts.csv: 126 rows · "
        f"${moved:,.2f} · "
        "object codes 9100"
    ) in err
    assert (
        "the person's team_map.csv row: 30 rows · dollars not shown (under 3 people) · 1 person"
        in err
    )  # privacy floor
    assert "5.1.1.4 · account - · baseline.csv wbs column: 93 rows" in err
    assert (
        "WBS 5.2 is not in wbs.csv" in err
        and "no actual, order, forecast or budget row on 5.2 or below it" in err
    )


def test_wbs_placement_rules():
    """Each source row says how it got its WBS; rows with none say why."""
    from finrep.diagnose import wbs_placement

    fact = pd.DataFrame(
        {
            "source": ["ledger_actual", "hw_fcst", "nonlabor_fcst", "ledger_actual"],
            "spec": ["", "DET-1", "", "OPT-2"],
            "wbs": ["5.1", "5.1.2", "4.1", ""],
        }
    )
    placed = pd.Series(
        ["the row's own wbs column", None, None, "po_map.csv order -> costs.csv spec WBS"]
    )
    rule = wbs_placement(fact, placed.iloc[[0, 3]].set_axis([0, 3]).reindex(range(4)))
    assert rule.tolist() == [
        "the row's own wbs column",
        "costs.csv WBS of the hardware spec (spec DET-1)",
        "nonlabor_forecast.csv wbs column",
        (
            "po_map.csv order -> costs.csv spec WBS (spec OPT-2) -> no WBS: account not in "
            "accounts.csv "
            "or no default_wbs"
        ),
    ]


# ---------------------------------------------------------------- [forecast] labor = "run_rate"

RUN_RATE = '\n[forecast]\nlabor = "run_rate"\n'


@pytest.fixture(scope="module")
def run_rate(tmp_path_factory):
    """The example built with the labor run rate in place of labor_forecast.csv."""
    toml = example_toml(tmp_path_factory.mktemp("rr"), RUN_RATE)
    assert build(toml, quiet=True) == 0
    return toml.parent, load_project(toml)


def test_run_rate_is_the_average_of_the_last_three_months(run_rate):
    """Each month after the as-of to period_end carries the last three closed months' average."""
    from finrep.config import period_ord

    out, p = run_rate
    fact = read_fact_cost(out)
    window = [period_ord(*m) for m in p.months() if period_ord(*m) <= p.as_of_ord][-3:]
    future = [m for m in p.months() if period_ord(*m) > p.as_of_ord]
    lab = fact[fact["kind"].eq("actual") & fact["person_key"].fillna("").ne("")]
    avg = lab[lab["period_ord"].isin(window)].groupby("eoc")["amount"].sum() / 3
    fc = fact[fact["source"].eq("labor_fcst")]
    per_month = fc.groupby(["fiscal_year", "fiscal_period", "eoc"])["amount"].sum().unstack()
    assert sorted(map(tuple, per_month.index)) == future  # every month to the end, none before
    for eoc in ("LABOR_DIRECT", "FRINGE"):
        assert per_month[eoc].round(0).nunique() == 1 and per_month[eoc].iloc[0] == pytest.approx(
            avg[eoc], abs=1.0
        ), eoc
    fte = lab[lab["period_ord"].isin(window)]["fte"].sum() / 3
    assert fc.groupby(["fiscal_year", "fiscal_period"])["fte"].sum().iloc[0] == pytest.approx(
        fte, abs=0.01
    )
    assert (
        set(fc["wbs"]) <= set(lab["wbs"])
        and fc["description"].str.startswith("run rate: average of ").all()
    )
    ind = fact[fact["source"].eq("indirect_fcst")]  # indirect is applied as before
    assert len(ind) and ind["amount"].sum() > 0


def test_run_rate_is_reported_as_f32(run_rate, built):
    out, p = run_rate
    chk = json.loads((out / "checks.json").read_text())
    f32 = {c["check_id"]: c for c in chk["checks"]}["CHK32"]
    total = read_fact_cost(out).query("source == 'labor_fcst'")["amount"].sum()
    assert f32["status"] == "INFO" and f32["summary"].startswith("average of 3 month(s) ")
    assert f"= ${total:,.0f} before indirect (the detailed forecast would be $" in f32["summary"]
    assert [r["month"] for r in f32["table"]] == [
        p.month_label(*m) for m in p.months() if m <= p.as_of
    ][-3:]
    assert chk["meta"]["labor_forecast"] == "run_rate"
    default = json.loads(
        (built[1] / "checks.json").read_text()
    )  # the default build: no CHK32, no key
    assert (
        "CHK32" not in {c["check_id"] for c in default["checks"]}
        and "labor_forecast" not in default["meta"]
    )


def test_run_rate_does_not_read_labor_forecast(tmp_path):
    """A labor_forecast.csv the detailed forecast cannot rate is not used.

    The build runs and CHK32 has no comparison.
    """
    bad = tmp_path / "labor_forecast.csv"
    bad.write_text(
        "person_id,team,wbs,labor_category,period,fte,note\nTBH-X,Management,4.1,NoSuchCategory,1973-01,1.0,\n"
    )
    toml = example_toml(tmp_path, RUN_RATE)
    toml.write_text(
        toml.read_text().replace(f"{(EXAMPLE / 'labor_forecast').as_posix()}.csv", bad.as_posix())
    )
    assert build(toml, quiet=True) == 0
    f32 = {c["check_id"]: c for c in json.loads((tmp_path / "checks.json").read_text())["checks"]}[
        "CHK32"
    ]
    assert f32["status"] == "INFO" and "detailed forecast" not in f32["summary"]
    toml.write_text(toml.read_text().replace(RUN_RATE, ""))
    with pytest.raises(
        KeyError, match="no rate for NoSuchCategory"
    ):  # the detailed forecast would stop
        build(toml, quiet=True)


def test_run_rate_months(tmp_path):
    from finrep.forecast import run_rate_window

    p = load_project(example_toml(tmp_path, RUN_RATE + "run_rate_months = 6\n"))
    assert p.labor_forecast_method == "run_rate" and p.run_rate_months == 6
    w = run_rate_window(p)
    assert len(w) == 6 and w[-1] == p.as_of


@pytest.mark.parametrize(
    "extra, field",
    [
        ('labor = "average"', "forecast.labor"),
        ('labor = "run_rate"\nrun_rate_months = 0', "forecast.run_rate_months"),
        ('labor = "run_rate"\nrun_rate_months = 2.5', "forecast.run_rate_months"),
    ],
)
def test_forecast_settings_are_checked(tmp_path, extra, field):
    from finrep.config import ConfigError

    with pytest.raises(ConfigError, match=rf"\[R7\] {field}: "):
        load_project(example_toml(tmp_path, f"\n[forecast]\n{extra}\n"))


# ---------------------------------------------------------------- shipped notebooks and provenance


@pytest.mark.parametrize(
    "entry, says",
    [
        ('"../../notebooks/ledger_cost_report.ipynb"', 'write report = "ledger_cost_report"'),
        ('"ledger_cost"', "a report shipped with finrep is named one of"),
    ],
)
def test_notebook_entries_must_exist(tmp_path, entry, says):
    from finrep.config import ConfigError

    toml = example_toml(tmp_path)
    toml.write_text(toml.read_text().replace('report = "ledger_cost_report"', f"report = {entry}"))
    with pytest.raises(ConfigError, match="notebooks.report"):
        load_project(toml)
    assert says in "; ".join(i.message for i in load_project(toml, strict=False).issues)


def test_shipped_notebooks_resolve_inside_the_package():
    from finrep.config import NOTEBOOK_DIR

    nbs = load_project(CFG).notebooks
    assert nbs == {
        k: NOTEBOOK_DIR / f"{v}.ipynb"
        for k, v in {
            "report": "ledger_cost_report",
            "budget": "ledger_budget_report",
            "expenses": "ledger_expense_summary",
            "risk": "ledger_risk_report",
        }.items()
    }
    assert all(p.is_file() for p in nbs.values())


def test_data_commit_names_the_project_repository(tmp_path):
    from finrep.project import data_commit

    def git(*a):
        return subprocess.run(
            ["git", "-C", str(tmp_path), *a], capture_output=True, text=True, check=True
        ).stdout.strip()

    assert data_commit(tmp_path) == ""  # not a repository
    git("init", "-q")
    (tmp_path / "finrep.toml").write_text("[project]\n")
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "data")
    sha = git("rev-parse", "--short", "HEAD")
    assert data_commit(tmp_path) == sha
    (tmp_path / "finrep.toml").write_text("[project]\nname = 'x'\n")
    assert data_commit(tmp_path) == f"{sha} + uncommitted changes"
