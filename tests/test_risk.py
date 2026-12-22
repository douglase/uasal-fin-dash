# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Monte Carlo cost risk (finrep.risk, P77) on pdmbomgen's engine.

Items, ties, curves, privacy roll-up, settings.
"""

import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bomgen import mc  # the engine (pdmbomgen[mc]); CI installs it, as pyproject's extra does
from finrep import risk as R
from finrep.config import load_project
from finrep.project import build, read_fact_cost
from finrep.tables import HARDWARE_EOCS, LABOR_EOCS

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "carruthers"


def copy_example(tmp: Path, risk: str | None = None, labor_risk: str | None = None) -> Path:
    """The example in ``tmp``.

    ``risk`` replaces its [risk] table, ``labor_risk`` its labor_risk.csv.
    """
    work = tmp / "proj"
    shutil.copytree(EXAMPLE, work, ignore=shutil.ignore_patterns("out", ".salt", "__pycache__"))
    toml = work / "finrep.toml"
    if risk is not None:
        text = toml.read_text()
        start = text.index("[risk]")
        end = text.index("\n[", start + 1)
        toml.write_text(text[:start] + risk.strip() + "\n" + text[end:])
    if labor_risk is not None:
        (work / "labor_risk.csv").write_text(labor_risk)
    return toml


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    toml = copy_example(tmp_path_factory.mktemp("risk"))
    assert build(toml, quiet=True) == 0
    p = load_project(toml)
    fact = read_fact_cost(p.out_dir)
    hw = pd.read_csv(p.out_dir / "hardware.csv", dtype=str, keep_default_na=False)
    return R.eac_risk(fact, p, hw), p, fact


# ---------------------------------------------------------------- the engine is pdmbomgen's


def test_engine_is_pdmbomgen(result):
    """The draws are bomgen.mc.simulate's for the same items, seed and trials.

    The uncertainty grammar is its parse_uncertainty.
    """
    r, *_ = result
    assert (
        R.parse_uncertainty("+40%/-15%", 1000.0)
        == mc.parse_uncertainty("+40%/-15%", 1000.0)
        == (150.0, 400.0)
    )
    with pytest.raises(ValueError):
        R.parse_uncertainty("", 1000.0)
    theirs = mc.simulate(
        [
            {"spec": k, "best": p, "sigma_minus": a, "sigma_plus": b}
            for k, p, a, b in zip(
                r.items["key"], r.items["point"], r.items["sigma_minus"], r.items["sigma_plus"]
            )
        ],
        n=r.settings["trials"],
        rho=r.settings["rho"],
        rng=r.settings["seed"],
    )
    assert np.array_equal(r.draws, theirs["spec_samples"])
    assert r.items["share"].sum() == pytest.approx(1.0, abs=1e-9)


# ---------------------------------------------------------------- the example


def test_point_values_tie_to_9a(result):
    r, _, _ = result
    assert r.fixed + r.items["point"].sum() == pytest.approx(r.eac_point, abs=0.01)
    assert np.allclose(r.cumulative()[:, -1], r.eac)  # each trial's curve ends at its EAC
    assert r.bands()["point"].iloc[-1] == pytest.approx(r.eac_point, abs=0.01)
    assert r.items["point"].gt(0).all() and len(r.draws) == 50_000


def test_parts_follow_f1(result):
    """The labor and hardware curves are F1's direct parts, actual then forecast.

    Indirect is in the total only.
    """
    r, p, fact = result
    asof = p.as_of_ord
    curve = fact[
        (fact.kind.eq("actual") & fact.period_ord.le(asof))
        | (fact.kind.eq("forecast") & fact.period_ord.gt(asof))
    ]
    for part, eocs in (("Labor", LABOR_EOCS), ("Hardware", HARDWARE_EOCS)):
        b = r.bands(part)
        assert b["point"].iloc[-1] == pytest.approx(
            curve[curve.eoc.isin(eocs)]["amount"].sum(), abs=0.05
        ), part
        assert (b["P84"] >= b["P16"]).all()
        before = b.iloc[: list(b["month"]).index(r.as_of_month) + 1]
        assert np.allclose(before["P16"], before["P84"]), (
            part
        )  # every trial is the same up to the as-of
    direct = r.items.loc[r.items.kind.eq("labor"), "direct"].sum()
    assert r.direct_profile[r.items.kind.eq("labor").to_numpy()].sum() == pytest.approx(
        direct, abs=0.05
    )
    assert r.profile.sum() == pytest.approx(r.items["point"].sum(), abs=0.05)


def test_spaghetti_uses_the_same_trials(result):
    r, *_ = result
    s = r.spaghetti(n=50)
    assert (
        s.groupby("curve")["trial"].unique().map(tuple).nunique() == 1
        and s["trial"].nunique() == 50
    )
    assert len(s) == 3 * 50 * len(r.months)


def test_labor_uncertainty_precedence(result):
    """A leaf takes its own labor_risk.csv row, else its nearest listed ancestor's.

    Without either it takes the default.
    """
    r, *_ = result
    lab = r.items[r.items.kind.eq("labor")].set_index("wbs")
    assert lab.loc["5.1.6.1", ["uncertainty", "source"]].tolist() == [
        "+50%/-15%",
        "labor_risk.csv 5.1.6",
    ]
    assert lab.loc["5.1.7.1", ["uncertainty", "source"]].tolist() == [
        "+30%/-10%",
        "labor_risk.csv 5.1",
    ]
    assert (
        lab.loc["4.2", "source"] == "labor_risk.csv 4.2" and lab.loc["1", "uncertainty"] == "10%"
    )
    assert lab.loc["4.1", ["uncertainty", "source"]].tolist() == [
        "20%",
        "[risk] labor_uncertainty (default)",
    ]
    row = lab.loc["5.1.6.1"]  # sigma in dollars, with the indirect
    assert row["sigma_plus"] == pytest.approx(0.50 * row["point"], abs=0.02)
    assert row["sigma_minus"] == pytest.approx(0.15 * row["point"], abs=0.02)


def test_hardware_uncertainty_from_costs_csv(result):
    r, *_ = result
    hw = r.items[r.items.kind.eq("hardware")].set_index("key")
    assert hw.loc["RFQ-DETECTOR-001", ["uncertainty", "source"]].tolist() == [
        "+75%/-40%",
        "costs.csv Uncertainty",
    ]
    assert hw.loc["RFQ-POWER-001", "sigma_plus"] == pytest.approx(
        2000 * hw.loc["RFQ-POWER-001", "point"] / hw.loc["RFQ-POWER-001", "direct"], abs=0.01
    )


def test_published_labor_groups_meet_the_privacy_floor(result):
    r, p, _ = result
    groups = R.published_labor_groups(r.items, p)
    lab = r.items.kind.eq("labor")
    for g in groups[lab].unique():
        people = set().union(*r.items.loc[lab & groups.eq(g), "person_keys"])
        assert len(people) >= 3 or g.startswith("Other labor ("), g
    assert set(groups[~lab]) == set(r.items.loc[~lab, "key"])
    t = r.groups(groups)
    assert t["point"].sum() == pytest.approx(r.items["point"].sum(), abs=0.05)
    assert t["share"].sum() == pytest.approx(1.0, abs=1e-6) and "person_keys" not in t.columns


def test_confidence_and_summary(result):
    r, *_ = result
    s = r.summary()
    assert (
        s.loc["estimate at completion", "P16"]
        < s.loc["estimate at completion", "P50"]
        < s.loc["estimate at completion", "P84"]
    )
    assert 0 < r.confidence(r.budget) < r.confidence(s.loc["estimate at completion", "P84"]) <= 1
    assert r.confidence(s.loc["estimate at completion", "P50"]) == pytest.approx(0.5, abs=0.01)


# ---------------------------------------------------------------- all uncertainties realized (P78)


def test_all_realized_is_a_deterministic_bound(result):
    """Each item at point + sigma_plus: the curve, the EAC, the summary and the groups agree."""
    r, p, _ = result
    up = (r.items["point"] + r.items["sigma_plus"]).sum()
    assert r.eac_realized == pytest.approx(r.fixed + up, abs=0.01)
    assert r.eac_realized > r.eac_point  # every upside is positive on the example
    total = r.realized("Total")
    assert total[-1] == pytest.approx(r.eac_realized, abs=0.01)
    for curve in ("Labor", "Hardware", "Total"):
        b = r.bands(curve)
        assert "realized" in b.columns
        assert (b["realized"] >= b["point"] - 0.01).all()  # never below the point estimate
        assert (b["realized"].diff().dropna() >= -0.01).all()  # cumulative, so monotone
        assert b["realized"].iloc[-1] == pytest.approx(r.realized(curve)[-1], abs=0.01)
    # before the as-of month every curve is what was spent: realized and point agree there
    b = r.bands("Total")
    i = r.months.index(r.as_of_month)
    assert (b["realized"].iloc[: i + 1] == b["point"].iloc[: i + 1]).all()
    s = r.summary()
    assert s.loc["estimate at completion", "realized"] == pytest.approx(r.eac_realized, abs=0.01)
    assert s.loc["held at point value", "realized"] == pytest.approx(r.fixed, abs=0.01)
    assert s.loc["labor ETC (uncertain)", "realized"] + s.loc[
        "hardware ETC (uncertain)", "realized"
    ] == pytest.approx(up, abs=0.01)
    g = r.groups(R.published_labor_groups(r.items, p))
    assert g["realized"].sum() == pytest.approx(up, abs=0.01)
    assert (g["realized"] >= g["point"]).all()
    # it is a bound, not a percentile: it sits in the upper tail of the trials
    assert r.confidence(r.eac_realized) > r.confidence(s.loc["estimate at completion", "P84"])


# ---------------------------------------------------------------- settings


def test_risk_settings_do_not_touch_the_build(tmp_path):
    """[risk] is read when the report runs, so changing it does not stop or stale the build.

    Not even a wrong value does.
    """
    a = load_project(copy_example(tmp_path / "a"))
    b = load_project(
        copy_example(
            tmp_path / "b", risk='[risk]\nlabor = "labor_risk.csv"\nrho = 0.5\ntrials = 2000'
        )
    )
    assert a.build_settings_sha256 == b.build_settings_sha256 and R.settings(b)["rho"] == 0.5
    bad = copy_example(tmp_path / "c", risk="[risk]\nrho = 1.2")
    assert build(bad, quiet=True) == 0
    with pytest.raises(ValueError, match="risk.rho: .*use a number from 0"):
        R.eac_risk(read_fact_cost(bad.parent / "out"), load_project(bad))


def test_defaults_without_labor_risk(tmp_path):
    p = load_project(copy_example(tmp_path, risk="[risk]\ntrials = 2000"))
    assert (
        R.read_labor_risk(p)[0].empty
        and R.settings(p)["labor_uncertainty"] == "20%"
        and R.risk_issues(p) == []
    )


@pytest.mark.parametrize(
    "risk, labor_risk, field, words",
    [
        ("[risk]\nrho = 1.2", None, "risk.rho", "use a number from 0"),
        ("[risk]\ntrials = 10", None, "risk.trials", "at least 1000"),
        (
            '[risk]\nlabor_uncertainty = "5000"',
            None,
            "risk.labor_uncertainty",
            "must be a percentage",
        ),
        ('[risk]\nlabor = "nope.csv"', None, "risk.labor", "file not found"),
        (
            '[risk]\nlabor = "labor_risk.csv"',
            "wbs,uncertainty\n7.7,20%\n",
            "risk.labor",
            "not in wbs.csv",
        ),
        (
            '[risk]\nlabor = "labor_risk.csv"',
            "wbs,uncertainty\n5.1,5000\n",
            "risk.labor",
            "dollar uncertainty",
        ),
        (
            '[risk]\nlabor = "labor_risk.csv"',
            "wbs,uncertainty\n4.1,TBD\n",
            "risk.labor",
            "unrecognized uncertainty",
        ),
        (
            '[risk]\nlabor = "labor_risk.csv"',
            "wbs,uncertainty\n4.1,10%\n4.1,20%\n",
            "risk.labor",
            "more than once",
        ),
        (
            '[risk]\nlabor = "labor_risk.csv"',
            "wbs,sigma\n4.1,10%\n",
            "risk.labor",
            "missing columns",
        ),
    ],
)
def test_risk_settings_are_checked(tmp_path, risk, labor_risk, field, words):
    issues = R.risk_issues(load_project(copy_example(tmp_path, risk=risk, labor_risk=labor_risk)))
    assert any(f == field and words in m for f, m in issues), issues


def test_dollar_uncertainty_on_a_leaf(tmp_path):
    """A dollar uncertainty on a leaf is that element's labor sigma before indirect."""
    toml = copy_example(tmp_path, labor_risk="wbs,uncertainty\n4.1,1000\n")
    assert build(toml, quiet=True) == 0
    p = load_project(toml)
    r = R.eac_risk(read_fact_cost(p.out_dir), p)
    row = r.items.set_index("wbs").loc["4.1"]
    assert row["sigma_minus"] == pytest.approx(1000 * row["point"] / row["direct"], abs=0.01)
    assert set(r.items.loc[r.items.kind.eq("hardware"), "source"]) == {
        "[risk] hardware_uncertainty (default)"
    }  # no hw table


def test_no_uncertain_items(tmp_path):
    """A project with nothing left to forecast simulates nothing.

    The EAC is fixed and every table is empty but well formed.
    """
    toml = copy_example(tmp_path)
    for name in ("labor_forecast.csv", "nonlabor_forecast.csv"):
        f = toml.parent / name
        f.write_text(f.read_text().splitlines()[0] + "\n")
    costs = toml.parent / "budget" / "costs.csv"  # every procurement closed: no hardware remainder
    c = pd.read_csv(costs, dtype=str, keep_default_na=False)
    c["Note"] = "[closed] " + c["Note"]
    c.to_csv(costs, index=False)
    assert build(toml, quiet=True) == 0
    p = load_project(toml)
    r = R.eac_risk(read_fact_cost(p.out_dir), p)
    assert (
        len(r.items) == 0
        and r.draws.shape == (r.settings["trials"], 0)
        and r.fixed == pytest.approx(r.eac_point)
    )
    assert np.allclose(r.eac, r.eac_point) and r.confidence(r.eac_point) == 1.0
    g = r.groups(R.published_labor_groups(r.items, p))
    assert (
        list(g.columns)
        == ["group", "kind", "items", "point", "P16", "P50", "P70", "P84", "realized", "share"]
        and len(g) == 0
    )
    assert len(r.spaghetti(n=3)) == 3 * 3 * len(r.months)
