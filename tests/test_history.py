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
    assert written.read_bytes() == (EXAMPLE / "history" / "1971-12.csv").read_bytes()
    before = written.read_bytes()
    assert build(ex["toml"], quiet=True) == 0  # the same inputs write the same bytes
    assert written.read_bytes() == before
    trend = pd.read_csv(ex["out"] / "tables" / "history.csv")
    assert trend.report.tolist()[-2:] == ["Nov 1971", "Dec 1971"] and len(trend) == 6


def test_a_project_without_history_writes_none(tmp_path):
    toml = example_toml(tmp_path)
    toml.write_text("\n".join(x for x in toml.read_text().splitlines() if "history =" not in x))
    assert build(toml, quiet=True) == 0
    project = load_project(toml)
    assert H.history_dir(project) is None and not (tmp_path / "history").exists()
    hist = H.read(project, H.snapshot(read_fact_cost(project.out_dir), project))
    assert len(H.trend(hist, project)) == 1 and H.bridge(hist, project).empty
    assert H.wbs_change(hist, project).empty and H.read(project).empty


def test_a_failed_build_is_not_remembered(tmp_path):
    toml = example_toml(tmp_path, '\n[filter]\naccounts = ["JO-7120-01", "NO-SUCH"]\n')
    assert build(toml, quiet=True) == 2  # R11: a listed account has no data
    assert not list((tmp_path / "history").glob("*.csv"))


def test_read_takes_earlier_months_from_disk_and_this_month_from_the_build(ex, tmp_path):
    project = ex["project"]
    snap = H.snapshot(ex["fact"], project)
    folder = H.history_dir(project)
    # a stale file for the as-of month and a file from a later month are both left out
    stale = snap.assign(amount=1.0)
    stale.to_csv(folder / "1971-12.csv", index=False)
    snap.assign(as_of_ord=197207).to_csv(folder / "1972-01.csv", index=False)
    try:
        hist = H.read(project, snap)
        assert sorted(hist.as_of_ord.unique()) == [197201, 197202, 197203, 197204, 197205, 197206]
        assert hist[hist.as_of_ord.eq(197206)].amount.sum() == pytest.approx(snap.amount.sum())
        (folder / "bad.csv").write_text("a,b\n1,2\n")
        with pytest.raises(ValueError, match="not a finrep history snapshot"):
            H.read(project, snap)
    finally:
        (folder / "bad.csv").unlink(missing_ok=True)
        (folder / "1972-01.csv").unlink()
        H.write(project, snap)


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
    first = H.initial_projection(hist, project)
    trend = H.trend(hist, project)
    assert first.attrs["report"] == "Jul 1971" and first.attrs["as_of_ord"] == 197201
    assert first.attrs["eac"] == pytest.approx(trend.eac.iloc[0], abs=0.011)
    assert first.cum.iloc[-1] == pytest.approx(trend.eac.iloc[0], abs=0.011)  # ends at its 9a
    assert len(first) == len(project.months()) and first.cum.is_monotonic_increasing
    # through July 1971 it is what was spent then, which is what this report has for July too
    now = T.monthly_series(ex["fact"], project).set_index("month")
    at = first.set_index("month")
    assert at.loc["Jul 1971", "cum"] == pytest.approx(now.loc["Jul 1971", "cum_actual"], abs=0.05)
    assert at.loc["Jul 1971", "cum"] == pytest.approx(trend.actual.iloc[0], abs=0.011)
    # a history of one report has no initial projection: the first report is this one
    assert H.initial_projection(hist[hist.as_of_ord.eq(197206)], project).empty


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
        assert (work / "history" / name).read_bytes() == (EXAMPLE / "history" / name).read_bytes()


# ---------------------------------------------------------------- funding runway


def test_funding_lands_in_the_first_month_of_its_fiscal_year(ex):
    m = T.funding_by_month(ex["project"])
    landed = m[m.funding > 0].set_index("month")["funding"].to_dict()
    assert landed == {"Jul 1970": 500000.0, "Jul 1971": 610000.0, "Jul 1972": 40000.0}
    assert m.cum_funding.iloc[-1] == 1150000.0 and m.attrs["later"] == 0.0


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
    m = T.funding_by_month(project)
    landed = m[m.funding > 0].set_index("month")["funding"].to_dict()
    assert landed == {"Jul 1970": 500000.0, "Oct 1971": 610000.0}
    assert m.attrs["later"] == 12000.0
    runway, s = T.funding_runway(ex["fact"], project)
    # cost passed the first increment in July 1971, three months before the second arrived
    assert s["short_month"] == "Jul 1971" and s["funded_through"] == "Jun 1971"
    assert s["funding"] == 1110000.0 and s["funding_later"] == 12000.0
    assert runway.loc[runway.month.eq("Sep 1971"), "gap"].iloc[0] > 0
    assert runway.loc[runway.month.eq("Oct 1971"), "gap"].iloc[0] == 0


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
    # the example is short in fiscal year 1972 (check F16); by month, from April 1972
    assert (s["short_month"], s["funded_through"], s["months_left"]) == ("Apr 1972", "Mar 1972", 3)
    assert (s["rr_short_month"], s["rr_funded_through"]) == ("Mar 1972", "Feb 1972")
    assert s["max_gap_month"] == "Jun 1972" and s["max_gap"] == runway.gap.max() > 50000
    first = runway[runway.gap > 0].iloc[0]
    assert first.month == "Apr 1972" and first.period_ord == s["short_ord"]
    built = pd.read_csv(ex["out"] / "tables" / "runway.csv")
    assert built.gap.tolist() == runway.gap.tolist()


def test_runway_of_a_funded_project(ex, tmp_path):
    toml = funding_project(tmp_path, "1971,all of it,2000000,,\n")
    _, s = T.funding_runway(ex["fact"], load_project(toml))
    assert s["short_month"] == "" and s["rr_short_month"] == "" and s["months_left"] is None
    assert s["funded_through"] == "Sep 1972" and s["max_gap"] == 0 and s["max_gap_month"] == ""


def test_runway_without_funding(ex, tmp_path):
    toml = funding_project(tmp_path, "")
    runway, s = T.funding_runway(ex["fact"], load_project(toml))
    assert s["funding"] == 0 and s["short_month"] == "Jul 1970" and s["funded_through"] == ""
    assert (runway.gap == runway.cum_cost).all()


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
    built = pd.read_csv(ex["out"] / "tables" / "variance_by_month.csv", dtype={"wbs": str})
    assert built.variance.tolist() == v.variance.tolist()


def test_variance_of_an_element_without_a_budget_has_no_percentage(ex):
    fact = ex["fact"]
    v = T.variance_by_month(fact[~(fact.kind.eq("plan") & fact.t2_wbs.eq("5.1.7"))], ex["project"])
    row = v[v.wbs.eq("5.1.7")]
    assert (row.budget == 0).all() and row.variance_pct.isna().all() and (row.variance <= 0).all()


# ---------------------------------------------------------------- figures


def test_history_runway_and_heat_map_figures(ex):
    from finrep import figures as G

    from .test_figures import spec

    project, fact = ex["project"], ex["fact"]
    hist = H.read(project, H.snapshot(fact, project))
    first = H.initial_projection(hist, project)
    monthly = T.monthly_series(fact, project)
    plain = json.dumps(spec(G.f1_scurve(monthly, project)))
    drawn = json.dumps(spec(G.f1_scurve(monthly, project, initial=first)))
    assert "Initial projection (Jul 1971 report)" in drawn and "Initial projection" not in plain
    assert f"Initial ${first.attrs['eac']:,.0f}" in drawn  # its end label
    assert json.dumps(spec(G.f1_scurve(monthly, project, initial=first.iloc[:0]))) == plain
    rule = json.dumps(
        spec(
            G.f14_eac_distribution(
                [1.0e6, 1.2e6, 1.3e6], 1.2e6, 1.1e6, initial=("Jul 1971", 1.1e6)
            )
        )
    )
    assert "initial projection (Jul 1971 report) $1,100,000: 33% of trials at or below" in rule
    d = spec(G.f16_eac_trend(H.trend(hist, project)))
    assert len(d["layer"]) == 3
    steps = H.bridge(hist, project, small=100.0)
    d = spec(G.f17_eac_bridge(steps))
    bars = next(iter(d["datasets"].values()))
    assert {r["direction"] for r in bars} <= {"increase", "decrease", "estimate"}
    runway, s = T.funding_runway(fact, project)
    assert len(spec(G.f18_funding_runway(runway, s, project))["layer"]) == 5  # with the ring
    funded = dict(s, short_ord=0)
    assert len(spec(G.f18_funding_runway(runway, funded, project))["layer"]) == 3
    v = T.variance_by_month(fact, project)
    assert len(spec(G.f19_variance_heatmap(v, project))["layer"]) == 2
    v.loc[v.wbs.eq("5.1.7"), "variance_pct"] = float("nan")  # an element with no budget: grey
    assert len(spec(G.f19_variance_heatmap(v, project))["layer"]) == 3
