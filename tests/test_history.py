# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""The report history, the funding runway and the variance heat map, on the Carruthers example."""

import json
import shutil
import subprocess
import sys

import pandas as pd
import pytest

from finrep import history as H
from finrep import tables as T
from finrep.config import ConfigError, load_project
from finrep.project import build, read_fact_cost

from .test_ledger_pipeline import EXAMPLE, example_toml


def assert_same_snapshot(written, committed):
    """The two snapshot files agree: to the byte, but for the cost-risk rows.

    Those come from a Monte Carlo, whose draws may differ in the last digits between versions of
    numpy, and are absent where the engine is not installed; they must agree within 1%.
    """
    a, b = pd.read_csv(written), pd.read_csv(committed)
    exact = lambda d: d[d.table.ne("risk")].to_csv(index=False)  # noqa: E731
    assert exact(a) == exact(b), written.name
    ra, rb = a[a.table.eq("risk")], b[b.table.eq("risk")]
    if len(ra) and len(rb):
        assert ra.key.tolist() == rb.key.tolist()
        assert (ra.amount.values / rb.amount.values - 1).__abs__().max() < 0.01


EARLIER = ["1971-07.csv", "1971-08.csv", "1971-09.csv", "1971-10.csv", "1971-11.csv"]


@pytest.fixture(scope="module")
def ex(tmp_path_factory):
    """The example built into a temporary out/, its history seeded with the earlier reports."""
    out = tmp_path_factory.mktemp("hist")
    shutil.copytree(EXAMPLE / "history", out / "history")
    (out / "history" / "1971-12.csv").unlink()  # the build writes it
    toml = example_toml(out)
    assert build(toml, quiet=True) == 0
    project = load_project(toml)
    fact = read_fact_cost(project.out_dir)
    return dict(project=project, fact=fact, out=out, toml=toml)


# ---------------------------------------------------------------- snapshots


def test_snapshot_adds_up_to_the_estimate_at_completion(ex):
    snap = H.snapshot(ex["fact"], ex["project"])
    t1 = T.t1(ex["fact"], ex["project"]).loc["TOTAL"]
    total = snap[snap.table.eq("total")].set_index("key")["amount"]
    assert total["eac"] == pytest.approx(t1["9a"], abs=0.005)
    assert total["budget"] == pytest.approx(t1["9b"], abs=0.005)
    assert total["actual"] == pytest.approx(t1["7c"], abs=0.005)
    assert total["funding"] == 1150000.0
    months = snap[snap.table.eq("month")]
    assert months.amount.sum() == pytest.approx(t1["9a"], abs=0.05)
    assert snap[snap.kind.eq("9a")].amount.sum() == pytest.approx(t1["9a"], abs=0.05)
    asof = ex["project"].as_of_ord
    assert set(months[months.period_ord <= asof].kind) == {"actual"}
    assert set(months[months.period_ord > asof].kind) == {"forecast"}
    assert set(months.key) <= {name for name, _ in T.PARTS}  # parts of cost: no people, no teams


def test_build_writes_the_months_snapshot_and_the_committed_one_matches(ex):
    written = ex["out"] / "history" / "1971-12.csv"
    assert_same_snapshot(written, EXAMPLE / "history" / "1971-12.csv")
    before = written.read_bytes()
    assert build(ex["toml"], quiet=True) == 0  # the same inputs write the same bytes
    assert written.read_bytes() == before


def test_a_project_without_history_writes_none(tmp_path):
    toml = example_toml(tmp_path)
    toml.write_text("\n".join(x for x in toml.read_text().splitlines() if "history =" not in x))
    assert build(toml, quiet=True) == 0
    project = load_project(toml)
    assert H.history_dir(project) is None and not (tmp_path / "history").exists()
    hist = H.read(project, H.snapshot(read_fact_cost(project.out_dir), project))
    trend = H.trend(hist, project)
    assert len(trend) == 1 and H.bridge(hist, project).empty
    assert H.wbs_change(hist, project).empty and H.read(project).empty
    assert H.initial_projection(hist, project) is None
    assert H.notes(trend) == dict(
        tile=("EAC since the last report", "n/a", "no earlier report in the history"),
        bridge="",
        initial="",
    )


def test_a_failed_build_is_not_remembered(tmp_path):
    toml = example_toml(tmp_path, '\n[filter]\naccounts = ["JO-7120-01", "NO-SUCH"]\n')
    assert build(toml, quiet=True) == 2  # R11: a listed account has no data
    assert not list((tmp_path / "history").glob("*.csv"))


def test_read_takes_earlier_months_from_disk_and_this_month_from_the_build(ex, tmp_path):
    shutil.copytree(ex["out"] / "history", tmp_path / "history")
    project = load_project(example_toml(tmp_path))
    snap = H.snapshot(ex["fact"], project)
    folder = H.history_dir(project)
    # a stale file for the as-of month and a file from a later month are both left out
    snap.assign(amount=1.0).to_csv(folder / "1971-12.csv", index=False)
    snap.assign(as_of_ord=197207).to_csv(folder / "1972-01.csv", index=False)
    hist = H.read(project, snap)
    assert sorted(hist.as_of_ord.unique()) == [197201, 197202, 197203, 197204, 197205, 197206]
    assert hist[hist.as_of_ord.eq(197206)].amount.sum() == pytest.approx(snap.amount.sum())
    (folder / "bad.csv").write_text("a,b\n1,2\n")
    with pytest.raises(ValueError, match="not a finrep history snapshot"):
        H.read(project, snap)


def test_trend_and_bridge(ex):
    project = ex["project"]
    hist = H.read(project, H.snapshot(ex["fact"], project))
    trend = H.trend(hist, project)
    assert trend.report.tolist() == [
        "Jul 1971",
        "Aug 1971",
        "Sep 1971",
        "Oct 1971",
        "Nov 1971",
        "Dec 1971",
    ]
    assert trend.budget.nunique() == 1  # no change was authorized between these reports
    assert trend.eac.is_monotonic_increasing  # the example's story: the estimate creeps up
    assert (trend.vac.iloc[0] > 0) and (trend.vac.iloc[-1] < 0)  # and crosses the budget
    move = trend.eac.iloc[-1] - trend.eac.iloc[-2]
    assert trend.eac_change.iloc[-1] == pytest.approx(move, abs=0.005)

    steps = H.bridge(hist, project)
    assert steps.label.iloc[0] == "Estimate, Nov 1971 report"
    assert steps.label.iloc[-1] == "Estimate, Dec 1971 report"
    assert steps.delta.sum() == pytest.approx(move, abs=0.011)  # the split is exact
    assert steps.end.iloc[-2] == pytest.approx(trend.eac.iloc[-1], abs=0.011)
    inner = steps.iloc[1:-1]
    assert set(inner.cause) <= set(H.CAUSES) and (inner.delta.abs() >= 0.005).all()
    assert (inner.start.values[1:] == inner.end.values[:-1]).all()  # each step starts at the last
    assert any("spent in Dec 1971" in x for x in inner.label)

    pooled = H.bridge(hist, project, small=1000.0)
    assert pooled.delta.sum() == pytest.approx(move, abs=0.011)
    assert "Smaller changes" in pooled.label.tolist() and len(pooled) < len(steps)
    assert (pooled[pooled.cause.isin(H.CAUSES)].delta.abs() >= 1000).all()

    wc = H.wbs_change(hist, project)
    assert wc.wbs.iloc[-1] == "TOTAL"
    assert wc.change.iloc[-1] == pytest.approx(move, abs=0.05)
    assert wc.change.iloc[:-1].sum() == pytest.approx(move, abs=0.05)


def test_initial_projection_is_the_first_reports_curve(ex):
    project = ex["project"]
    hist = H.read(project, H.snapshot(ex["fact"], project))
    report, curve = H.initial_projection(hist, project)
    trend = H.trend(hist, project)
    assert report == "Jul 1971"
    assert curve.cum.iloc[-1] == pytest.approx(trend.eac.iloc[0], abs=0.011)  # ends at its 9a
    assert len(curve) == len(project.months()) and curve.cum.is_monotonic_increasing
    # through July 1971 it is what was spent then, which is what this report has for July too
    now = T.monthly_series(ex["fact"], project).set_index("month")
    at = curve.set_index("month")
    assert at.loc["Jul 1971", "cum"] == pytest.approx(now.loc["Jul 1971", "cum_actual"], abs=0.05)
    assert at.loc["Jul 1971", "cum"] == pytest.approx(trend.actual.iloc[0], abs=0.011)
    # a history of one report has no initial projection: the first report is this one
    assert H.initial_projection(hist[hist.as_of_ord.eq(197206)], project) is None


def test_notes_put_the_movement_in_words(ex):
    project = ex["project"]
    hist = H.read(project, H.snapshot(ex["fact"], project))
    trend = H.trend(hist, project)
    n = H.notes(trend, H.initial_projection(hist, project))
    assert n["tile"] == (
        "EAC since the Nov 1971 report",
        "+$1,485",
        "was $1,200,940 · 6 reports in the history",
    )
    assert "since the **Nov 1971** report, +$1,485, by cause" in n["bridge"]
    assert "the Jul 1971 report" in n["initial"] and "$1,103,328" in n["initial"]
    assert n["initial"].endswith("The estimate is now $99,098 above it.")
    assert H.notes(trend)["initial"] == ""
    assert (T.signed_usd(-310.4), T.signed_usd(1485.2)) == ("−$310", "+$1,485")


def test_snapshot_keeps_the_cost_risk_distribution(ex):
    """With the hardware status, a snapshot keeps 9a at each quantile; the first one is F14's."""
    pytest.importorskip("bomgen")
    project = ex["project"]
    hw = pd.read_csv(project.out_dir / "hardware.csv", dtype=str, keep_default_na=False)
    hw[["best", "remaining"]] = hw[["best", "remaining"]].apply(pd.to_numeric, errors="coerce")
    snap = H.snapshot(ex["fact"], project, hw)
    risk = snap[snap.table.eq("risk")]
    assert risk.key.tolist() == [f"{q:.2f}" for q in H.QUANTILES] and len(risk) == 21
    assert risk.amount.is_monotonic_increasing and (risk.amount == risk.amount.round()).all()
    eac = snap[snap.table.eq("total") & snap.key.eq("eac")].amount.iloc[0]
    assert risk.amount.iloc[0] < eac < risk.amount.iloc[-1]
    assert H.snapshot(ex["fact"], project)[lambda d: d.table.eq("risk")].empty  # no hw, no rows
    first = H.initial_distribution(H.read(project, snap))
    assert first.p.tolist() == list(H.QUANTILES) and first.eac.is_monotonic_increasing
    july = H.trend(H.read(project, snap), project).eac.iloc[0]
    assert first.eac.iloc[0] < july < first.eac.iloc[-1]  # July's estimate, inside July's spread
    assert H.initial_distribution(snap) is None  # one report: no first report to compare with
    no_risk = H.read(project, snap)[lambda d: d.table.ne("risk")]
    assert H.initial_distribution(no_risk) is None


def test_bridge_spans_a_skipped_month(ex):
    """With November's report missing, December is compared with October, two closed months."""
    project = ex["project"]
    hist = H.read(project, H.snapshot(ex["fact"], project))
    hist = hist[hist.as_of_ord.ne(197205)]
    steps = H.bridge(hist, project)
    eac = H.trend(hist, project).eac
    assert steps.label.iloc[0] == "Estimate, Oct 1971 report"
    assert any("spent in Nov 1971 to Dec 1971" in x for x in steps.label)
    assert steps.delta.sum() == pytest.approx(eac.iloc[-1] - eac.iloc[-2], abs=0.011)


def test_example_history_regenerates_byte_identically(tmp_path):
    """make_history.py is deterministic: the committed snapshots are exactly what it writes."""
    work = tmp_path / "carruthers"
    shutil.copytree(EXAMPLE, work, ignore=shutil.ignore_patterns("out", ".salt", "__pycache__"))
    for name in EARLIER:
        (work / "history" / name).unlink()
    subprocess.run(
        [sys.executable, str(work / "make_history.py")], check=True, capture_output=True
    )
    for name in EARLIER:
        assert_same_snapshot(work / "history" / name, EXAMPLE / "history" / name)


# ---------------------------------------------------------------- funding runway


def test_funding_lands_in_the_first_month_of_its_fiscal_year(ex):
    m, later = T.funding_by_month(ex["project"])
    landed = m[m.funding > 0].set_index("month")["funding"].to_dict()
    assert landed == {"Jul 1970": 500000.0, "Jul 1971": 610000.0, "Jul 1972": 40000.0}
    assert m.cum_funding.iloc[-1] == 1150000.0 and later == 0.0


def funding_project(tmp_path, rows: str):
    (tmp_path / "funding.csv").write_text(
        "fiscal_year,source,amount_available,available_from,note\n" + rows
    )
    toml = example_toml(tmp_path)
    text = toml.read_text().replace(
        f'funding = "{(EXAMPLE / "funding").as_posix()}.csv"', 'funding = "funding.csv"'
    )
    toml.write_text(text)
    return toml


def test_available_from_moves_an_increment_to_its_month(ex, tmp_path):
    toml = funding_project(
        tmp_path,
        "1971,early,100000,1969-01,before the project: lands in its first month\n"
        "1971,first,400000,,the fiscal year's first month\n"
        "1972,late,610000,1971-10,arrives in October\n"
        "1974,next,5000,,a year after the project ends\n"
        "1972,beyond,7000,1973-02,after the last month\n",
    )
    project = load_project(toml)
    m, later = T.funding_by_month(project)
    landed = m[m.funding > 0].set_index("month")["funding"].to_dict()
    assert landed == {"Jul 1970": 500000.0, "Oct 1971": 610000.0} and later == 12000.0
    runway, s = T.funding_runway(ex["fact"], project)
    # cost passed the first increment in July 1971, three months before the second arrived
    assert s["short_month"] == "Jul 1971" and s["funded_through"] == "Jun 1971"
    assert s["funding_later"] == 12000.0
    assert runway.loc[runway.month.eq("Sep 1971"), "gap"].iloc[0] > 0
    assert runway.loc[runway.month.eq("Oct 1971"), "gap"].iloc[0] == 0
    assert T.runway_notes(runway, s)["text"].endswith(
        "$12,000 of funding arrives only after the last month."
    )


@pytest.mark.parametrize("bad", ["October", "1971-13", "71/10"])
def test_available_from_must_be_a_month(tmp_path, bad):
    toml = funding_project(tmp_path, f"1972,late,610000,{bad},\n")
    with pytest.raises(ConfigError, match=r"\[R7\] funding: available_from is not YYYY-MM"):
        load_project(toml)


def test_runway_finds_where_the_funding_runs_out(ex):
    project, fact = ex["project"], ex["fact"]
    runway, s = T.funding_runway(fact, project)
    t1 = T.t1(fact, project).loc["TOTAL"]
    assert runway.cum_cost.iloc[-1] == pytest.approx(t1["9a"], abs=0.05)
    at = runway.set_index("month")
    assert at.loc[project.as_of_label, "cum_cost"] == pytest.approx(t1["7c"], abs=0.05)
    assert at.loc[project.as_of_label, "cum_run_rate"] == at.loc[project.as_of_label, "cum_cost"]
    assert pd.isna(at.loc["Nov 1971", "cum_run_rate"])
    # the run rate is the average cost of the last three closed months, held every month after
    last3 = fact[fact.kind.eq("actual") & fact.period_ord.between(197204, 197206)].amount.sum()
    assert s["run_rate"] == pytest.approx(last3 / 3, abs=0.01) and s["run_rate_months"] == 3
    step = at.loc["Feb 1972", "cum_run_rate"] - at.loc["Jan 1972", "cum_run_rate"]
    assert step == pytest.approx(s["run_rate"], abs=0.02)
    # the example is short in fiscal year 1972 (check CHK16); by month, from April 1972
    assert (s["short_month"], s["funded_through"]) == ("Apr 1972", "Mar 1972")
    assert s["rr_short_month"] == "Mar 1972"
    assert runway[runway.gap > 0].month.iloc[0] == "Apr 1972"
    n = T.runway_notes(runway, s)
    assert n["tile"] == ("Mar 1972", "cost passes funding in Apr 1972 · Mar 1972 at the run rate")
    assert (
        n["decision"].startswith("**Funding runway:**") and "$56,282 in Jun 1972" in n["decision"]
    )
    assert "passes the funding available in **Apr 1972**" in n["text"]


def test_runway_of_a_funded_project(ex, tmp_path):
    toml = funding_project(tmp_path, "1971,all of it,2000000,,\n")
    runway, s = T.funding_runway(ex["fact"], load_project(toml))
    assert s["short_month"] == "" and s["rr_short_month"] == ""
    assert s["funded_through"] == "Sep 1972" and runway.gap.max() == 0
    n = T.runway_notes(runway, s)
    assert n["decision"] == "" and n["tile"] == ("Sep 1972", "the forecast stays within funding")
    assert "it stays within the funding" in n["text"]


def test_runway_without_funding(ex, tmp_path):
    toml = funding_project(tmp_path, "")
    runway, s = T.funding_runway(ex["fact"], load_project(toml))
    assert s["short_month"] == "Jul 1970" and s["funded_through"] == ""
    assert (runway.gap == runway.cum_cost).all()
    assert T.runway_notes(runway, s)["tile"][0] == "not funded"


# ---------------------------------------------------------------- variance by month


def test_variance_by_month_ties_to_t2(ex):
    project, fact = ex["project"], ex["fact"]
    v = T.variance_by_month(fact, project)
    t2 = T.t2(fact, project).drop(index="TOTAL")
    assert v.wbs.drop_duplicates().tolist() == t2.index.tolist()  # T2's rows, in T2's order
    assert len(v) == len(t2) * len(project.months())
    now = v[v.period_ord.eq(project.as_of_ord)].set_index("wbs")
    assert (now.variance - (t2["7d"] - t2["7c"])).abs().max() < 0.011  # cumulative variance
    end = v[v.period_ord.eq(v.period_ord.max())].set_index("wbs")
    assert (end.variance - (t2["9b"] - t2["9a"])).abs().max() < 0.011  # variance at completion
    assert (end.budget - t2["9b"]).abs().max() < 0.011
    assert set(v[v.period_ord <= project.as_of_ord].phase) == {"history"}
    optics = end.loc["5.1.7"]
    assert optics.variance < 0 and optics.variance_pct == pytest.approx(-17.33, abs=0.01)


def test_variance_of_an_element_without_a_budget_has_no_percentage(ex):
    fact = ex["fact"]
    v = T.variance_by_month(fact[~(fact.kind.eq("plan") & fact.t2_wbs.eq("5.1.7"))], ex["project"])
    row = v[v.wbs.eq("5.1.7")]
    assert (row.budget == 0).all() and row.variance_pct.isna().all() and (row.variance <= 0).all()


# ---------------------------------------------------------------- figures


def test_history_runway_and_heat_map_figures(ex):
    from finrep import figures as G

    from .test_figures import spec

    def text(chart):
        return json.dumps(spec(chart), ensure_ascii=False)

    project, fact = ex["project"], ex["fact"]
    hist = H.read(project, H.snapshot(fact, project))
    first = H.initial_projection(hist, project)
    monthly = T.monthly_series(fact, project)
    plain = text(G.f1_scurve(monthly, project))
    assert "Initial (Jul 1971) $1,103,328" in text(G.f1_scurve(monthly, project, initial=first))
    assert "Initial (" not in plain
    rule = text(
        G.f14_eac_distribution([1.0e6, 1.2e6, 1.3e6], 1.2e6, 1.1e6, initial=("Jul 1971", 1.1e6))
    )
    assert "initial projection (Jul 1971 report) $1,100,000: 33% of trials at or below" in rule
    assert "as projected in" not in rule
    curve = pd.DataFrame({"eac": [0.9e6, 1.1e6, 1.2e6], "p": [0.05, 0.5, 0.95]})
    assert "as projected in the Jul 1971 report" in text(
        G.f14_eac_distribution(
            [1.0e6, 1.2e6], 1.2e6, 1.1e6, initial=("Jul 1971", 1.1e6), initial_curve=curve
        )
    )
    assert "$1,202,425" in text(G.f16_eac_trend(H.trend(hist, project)))  # the last EAC, labelled
    bridge = text(G.f17_eac_bridge(H.bridge(hist, project, small=100.0)))
    assert "+$2,600" in bridge and "−$1,809" in bridge and "Smaller changes" in bridge
    runway, s = T.funding_runway(fact, project)
    assert "funding runs out: Apr 1972" in text(G.f18_funding_runway(runway, s, project))
    funded = dict(s, short_month="")
    assert "funding runs out" not in text(G.f18_funding_runway(runway, funded, project))
    v = T.variance_by_month(fact, project)
    assert "5.1.7 Optical Assembly" in text(G.f19_variance_heatmap(v, project))
    v.loc[v.wbs.eq("5.1.7"), "variance_pct"] = float("nan")  # an element with no budget: grey
    assert G.MUTED in text(G.f19_variance_heatmap(v, project))
