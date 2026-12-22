# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Every chart builder on the example project: each returns an Altair chart that serializes."""

import json

import pandas as pd
import pytest

from finrep import figures as G
from finrep import risk as R
from finrep import tables as T
from finrep.config import load_project
from finrep.project import build, read_fact_cost

from .test_ledger_pipeline import example_toml

alt = pytest.importorskip("altair")


@pytest.fixture(scope="module")
def ex(tmp_path_factory):
    """The example built once; the frames the report notebooks hand to the chart builders."""
    toml = example_toml(tmp_path_factory.mktemp("figs"))
    assert build(toml, quiet=True) == 0
    project = load_project(toml)
    out = project.out_dir
    fact = read_fact_cost(out)
    hw = pd.read_csv(
        out / "hardware.csv",
        dtype={"wbs": str, "spec": str, "need_by": str, "uncertainty": str, "vendor": str},
        keep_default_na=False,
        na_values={"best": [""], "remaining": [""]},
    )
    months = [project.month_label(fy, fp) for fy, fp in project.months()]
    return dict(project=project, out=out, fact=fact, hw=hw, months=months)


def spec(chart) -> dict:
    """The Vega-Lite spec of a chart, as the HTML embeds it (a dict, JSON-serializable)."""
    d = chart.to_dict()
    json.dumps(d)
    assert d["$schema"].startswith("https://vega.github.io/schema/vega-lite/")
    return d


def test_html_helpers():
    bundle = G.vega_bundle_html()
    # the report carries the chart libraries, so it names them and their licenses
    notice = bundle.split("-->")[0]
    assert bundle.startswith("<!--") and "{" not in notice
    assert all(
        name in notice for name in ("Vega-Lite", "Vega-Embed", "D3", "vl-convert", "License")
    )
    assert "<script" in bundle and "vega" in bundle.lower()
    chart = alt.Chart(pd.DataFrame({"x": [1], "y": [2]})).mark_point().encode(x="x", y="y")
    html = G.embed_html(chart, "f0")
    assert 'id="v_f0"' in html and 'vegaEmbed("#v_f0"' in html


def test_f1_scurve_and_f2(ex):
    monthly = T.monthly_series(ex["fact"], ex["project"])
    t1 = T.t1(ex["fact"], ex["project"])
    d = spec(G.f1_scurve(monthly, ex["project"], budget=float(t1.loc["TOTAL", "9b"]), title="F1"))
    assert d.get("title") == "F1" or "F1" in json.dumps(d.get("title"))
    spec(G.f2_monthly_eoc(ex["fact"], ex["project"]))
    spec(G.f2_monthly_eoc(ex["fact"], ex["project"], title="own title"))


def test_workforce_figures(ex):
    wf = T.workforce(ex["fact"], ex["project"])
    spec(G.f4_teams(wf, ex["project"], ex["months"]))
    spec(G.f3_overall(wf, ex["project"], ex["months"]))
    long = G._team_long(wf, ex["project"].as_of_ord)
    assert {"phase"} <= set(long.columns)


def test_hardware_funding_encumbrance(ex):
    t5 = T.t5(ex["hw"])
    spec(G.f5_hardware(t5))
    fund = pd.read_csv(ex["out"] / "tables" / "eac_by_fy.csv")
    spec(G.f6_funding(fund))
    spec(G.f7_encumbrances(ex["fact"], ex["project"], ex["months"]))


def test_wbs_figures(ex):
    t2 = T.t2(ex["fact"], ex["project"])
    spec(G.f8_variance_drivers(t2))
    spec(G.f8_variance_drivers(t2, top=3))
    spec(G.f11_wbs_cost(t2))
    bt = T.wbs_budget(ex["fact"], ex["project"])
    top = T.top_wbs(bt, share=0.8, cap=8)
    cum = T.cum_by_wbs(ex["fact"], ex["project"])
    spec(G.f9_top_wbs(cum, top, ex["project"], ex["months"]))
    spec(G.f10_spaghetti(cum, ex["project"], ex["months"]))


def test_risk_figures(ex):
    pytest.importorskip("bomgen.mc")
    r = R.eac_risk(ex["fact"], ex["project"], ex["hw"])
    spag = r.spaghetti()
    bands = {c: r.bands(c) for c in R.CURVES}
    spec(
        G.f12_risk_spaghetti(
            spag[spag.curve.ne("Total")],
            {c: bands[c] for c in ("Labor", "Hardware")},
            r.months,
            r.as_of_month,
            title="two curves",
        )
    )
    spec(
        G.f12_risk_spaghetti(
            spag[spag.curve.eq("Total")], {"Total": bands["Total"]}, r.months, r.as_of_month
        )
    )
    spec(G.f14_eac_distribution(r.eac, r.eac_point, r.budget, r.funding, realized=r.eac_realized))
    spec(G.f14_eac_distribution(r.eac, r.eac_point, r.budget))
    # the all-realized curve is drawn from the bands' column, slightly darker than the trials
    d = spec(
        G.f12_risk_spaghetti(
            spag[spag.curve.eq("Total")], {"Total": bands["Total"]}, r.months, r.as_of_month
        )
    )
    text = json.dumps(d)
    assert "all realized $" in text and G.REALIZED_COLOR["Total"] in text
    assert G.REALIZED_COLOR["Total"] != G.RISK_COLOR["Total"]
    groups = r.groups(R.published_labor_groups(r.items, ex["project"]))
    assert len(groups)
    spec(G.f15_risk_ranges(groups))


def test_month_axis_and_theme():
    ax = G.month_axis(["Oct 25", "Nov 25"], title="Month")
    assert ax.to_dict()["sort"] == ["Oct 25", "Nov 25"]
    chart = G.theme(alt.Chart(pd.DataFrame({"x": [1]})).mark_point().encode(x="x"))
    spec(chart)
