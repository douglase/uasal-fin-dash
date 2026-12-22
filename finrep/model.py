# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""The ``fact_cost`` model: assembly, WBS roll-up and the NF 533 column arithmetic.

Every table in the report is a ``groupby`` over the one long table assembled here, so the
identities the NPR requires hold by construction (rule R1: Σ by WBS = Σ by element of cost =
total; rule R3: EAC = 7c + 8a + 8b + 8c on every row).

The columns are NASA Form 533M's (SEP 11 edition; instructions on the form's reverse, NPR 9501.2E
Appendix B), with the form's definitions (decision P73):

====  ===================================================================================
7a    cost incurred during month, actual
7b    cost incurred during month, planned (time-phased baseline + authorized changes)
7c    cost incurred cumulative to date, actual
7d    cost incurred cumulative to date, planned
8a    estimated cost to complete, next month
8b    estimated cost to complete, the month after 8a (the form's default period)
8c    estimated cost to complete, balance of contract (after 8a and 8b)
9a    estimated final cost, contractor estimate = 7c + 8a + 8b + 8c
9b    estimated final cost, contract value: the budget, Σ plan rows (baseline + changes)
10    unfilled orders outstanding: open encumbrances through the as-of, never cost
====  ===================================================================================

Variance at completion is not a form column. Where finrep shows it (the at-a-glance tile, F8, T6),
it is :func:`vac` = 9b − 9a: the 9a/9b difference the form asks the contractor to explain in its
narrative remarks, with the earned-value sign (negative = projected overrun; ANSI/EIA-748).
"""

from __future__ import annotations

import pandas as pd

from finrep.config import Project, period_ord
from finrep.validate import code_key

#: NF 533M columns 7 to 10, in the form's order.
COLS_533 = ["7a", "7b", "7c", "7d", "8a", "8b", "8c", "9a", "9b", "10"]


def vac(t: pd.DataFrame) -> pd.Series:
    """Variance at completion, ``9b - 9a``, for a :func:`columns_533` table.

    Negative = projected overrun.
    """
    return t["9b"] - t["9a"]


def assemble(
    actuals: pd.DataFrame, project: Project, *forecast_and_plan: pd.DataFrame
) -> pd.DataFrame:
    """Concatenate actuals, forecast and plan rows into one ``fact_cost`` with calendar columns.

    Parameters
    ----------
    actuals : pandas.DataFrame
        From :func:`finrep.ledger.build_fact_actuals` (already carries calendar columns).
    project : Project
    *forecast_and_plan : pandas.DataFrame
        Any number of forecast/plan frames (:mod:`finrep.forecast`, :mod:`finrep.pdmbom`).

    Returns
    -------
    pandas.DataFrame
        One row per source line, ``kind`` in {``actual``, ``encumbrance``, ``forecast``, ``plan``},
        with ``period_ord``, ``cal_year``, ``cal_month``, ``report_fy`` and ``month`` labels.
    """
    frames = [actuals] + [f for f in forecast_and_plan if f is not None and len(f)]
    fc = pd.concat(frames, ignore_index=True, sort=False)
    fc["fiscal_year"] = fc["fiscal_year"].astype(int)
    fc["fiscal_period"] = fc["fiscal_period"].astype(int)
    fc["period_ord"] = fc["fiscal_year"] * 100 + fc["fiscal_period"]
    cal = [project.period_to_cal(fy, fp) for fy, fp in zip(fc["fiscal_year"], fc["fiscal_period"])]
    fc["cal_year"] = [c[0] for c in cal]
    fc["cal_month"] = [c[1] for c in cal]
    fc["report_fy"] = [
        project.report_fy(fy, fp) for fy, fp in zip(fc["fiscal_year"], fc["fiscal_period"])
    ]
    fc["month"] = pd.to_datetime(
        dict(year=fc["cal_year"], month=fc["cal_month"], day=1)
    ).dt.strftime("%b %Y")
    for c in (
        "team",
        "person_key",
        "spec",
        "wbs",
        "eoc",
        "account",
        "description",
        "labor_category",
    ):
        if c in fc.columns:
            fc[c] = fc[c].fillna("").astype(str)
    fc["amount"] = fc["amount"].astype(float).round(2)
    return fc


def eac_rows(fact: pd.DataFrame, as_of_ord: int) -> pd.DataFrame:
    """Return the rows that add to the estimate at completion.

    Actuals through the as-of period and forecast after it.
    """
    return fact[
        (fact["kind"].eq("actual") & (fact["period_ord"] <= as_of_ord))
        | (fact["kind"].eq("forecast") & (fact["period_ord"] > as_of_ord))
    ]


def ancestors(wbs: pd.DataFrame) -> dict[str, list[str]]:
    """Map each WBS code to its ancestor chain, root first.

    For example ``'5.1.7.1' -> ['0','5','5.1','5.1.7']``.
    """
    parent = dict(zip(wbs["wbs"], wbs["parent"]))
    out = {}
    for code in wbs["wbs"]:
        chain, c = [], parent.get(code, "")
        while c:
            chain.append(c)
            c = parent.get(c, "")
        out[code] = chain[::-1]
    return out


def rollup(fact: pd.DataFrame, wbs: pd.DataFrame, to: str = "report_in_t2") -> pd.DataFrame:
    """Attach WBS roll-up columns to ``fact``.

    Parameters
    ----------
    fact : pandas.DataFrame
        Rows with a ``wbs`` column (leaf codes).
    wbs : pandas.DataFrame
        The WBS dictionary.
    to : str, optional
        A ``Y``/``N`` WBS column; each leaf maps to its nearest ancestor-or-self with ``Y``
        (NPR 9501.2 §2.5.4 selective depth). Default ``report_in_t2``.

    Returns
    -------
    pandas.DataFrame
        ``fact`` plus ``t2_wbs``, ``t2_title``, ``nasa_l2``, ``l2``, ``l3``, ``l4`` (ancestor codes
        at Levels 2-4, or the row's own code when shallower) and ``wbs_title``.

    Notes
    -----
    Changing the ``report_in_t2`` flags changes the number of T2 rows but never the total:
    every leaf maps to exactly one reported row.
    """
    anc = ancestors(wbs)
    flag = dict(zip(wbs["wbs"], wbs[to]))
    title = dict(zip(wbs["wbs"], wbs["title"]))
    l2 = dict(zip(wbs["wbs"], wbs["nasa_l2"]))

    def reported(code):
        for c in [code] + anc.get(code, [])[::-1]:
            if flag.get(c) == "Y":
                return c
        return code

    def level(code, n):
        chain = anc.get(code, []) + [code]
        return chain[n - 1] if len(chain) >= n else code

    f = fact.copy()
    codes = f["wbs"].astype(str)
    f["t2_wbs"] = codes.map(reported)
    f["t2_title"] = f["t2_wbs"].map(title).fillna("")
    f["wbs_title"] = codes.map(title).fillna("")
    f["nasa_l2"] = codes.map(l2).fillna("")
    f["l2"] = codes.map(lambda c: level(c, 2))
    f["l3"] = codes.map(lambda c: level(c, 3))
    f["l4"] = codes.map(lambda c: level(c, 4))
    return f


def sort_codes(codes) -> list[str]:
    """Sort WBS codes numerically by segment (``5.1.10`` after ``5.1.9``), ``TOTAL`` last."""
    return sorted(codes, key=lambda c: (c == "TOTAL", code_key(c) if c != "TOTAL" else ()))


def _next_period(fy: int, fp: int) -> tuple[int, int]:
    return (fy + 1, 1) if fp >= 12 else (fy, fp + 1)


def columns_533(fact: pd.DataFrame, project: Project, by: str | list[str]) -> pd.DataFrame:
    """Compute the NF 533M columns per group.

    Parameters
    ----------
    fact : pandas.DataFrame
        Assembled ``fact_cost`` (actuals, forecasts, plans; encumbrances are ignored here).
    project : Project
        Supplies the as-of period and reporting fiscal year.
    by : str or list of str
        Grouping column(s), e.g. ``'eoc'`` or ``'t2_wbs'``.

    Returns
    -------
    pandas.DataFrame
        Indexed by ``by`` with columns :data:`COLS_533` (NF 533M 7a to 10, as in the module
        docstring): ``9b`` is Σ plan rows over the whole period, ``10`` the encumbrance
        transactions through the as-of (issued less relieved). A ``TOTAL`` row is appended.

    Notes
    -----
    Rule R3 (``9a == 7c + 8a + 8b + 8c``) holds exactly because ``9a`` is computed as that sum.
    """
    by = [by] if isinstance(by, str) else list(by)
    asof = project.as_of_ord
    p8a = _next_period(*project.as_of)
    o8a, o8b = period_ord(*p8a), period_ord(*_next_period(*p8a))
    act = fact[fact["kind"].eq("actual")]
    pln = fact[fact["kind"].eq("plan")]
    fct = fact[fact["kind"].eq("forecast") & (fact["period_ord"] > asof)]
    enc = fact[fact["kind"].eq("encumbrance") & (fact["period_ord"] <= asof)]

    def g(df):
        return df.groupby(by)["amount"].sum()

    out = pd.DataFrame(
        {
            "7a": g(act[act["period_ord"].eq(asof)]),
            "7b": g(pln[pln["period_ord"].eq(asof)]),
            "7c": g(act[act["period_ord"] <= asof]),
            "7d": g(pln[pln["period_ord"] <= asof]),
            "8a": g(fct[fct["period_ord"].eq(o8a)]),
            "8b": g(fct[fct["period_ord"].eq(o8b)]),
            "8c": g(fct[fct["period_ord"] > o8b]),
            "9b": g(pln),
            "10": g(enc),
        }
    ).fillna(0.0)
    out["9a"] = out["7c"] + out["8a"] + out["8b"] + out["8c"]
    out = out[COLS_533].round(2)
    if len(by) == 1:
        out.loc["TOTAL"] = out.sum()
    else:
        out.loc[tuple(["TOTAL"] + [""] * (len(by) - 1)), :] = out.sum()
    return out.round(2)


def time_phased(fact: pd.DataFrame, project: Project, by: str = "eoc") -> pd.DataFrame:
    """NF 533Q analog (T3): ETC by month for three months, then quarters, then fiscal years.

    Returns
    -------
    pandas.DataFrame
        Indexed by ``by``; columns are month labels (3), quarter labels (up to 3), fiscal-year
        labels for remaining years, ``balance`` (anything later) and ``total ETC``; ``TOTAL`` row.
    """
    asof = project.as_of_ord
    fct = fact[fact["kind"].eq("forecast") & (fact["period_ord"] > asof)].copy()
    periods = sorted(set(p for p in project.months() if period_ord(*p) > asof))
    buckets: list[tuple[str, set[int]]] = []
    i = 0
    for _ in range(3):
        if i < len(periods):
            p = periods[i]
            buckets.append((project.month_label(*p), {period_ord(*p)}))
            i += 1
    for _ in range(3):
        if i < len(periods):
            chunk = periods[i : i + 3]
            label = f"{project.month_label(*chunk[0])[:3]}–{project.month_label(*chunk[-1])}"
            buckets.append((label, {period_ord(*p) for p in chunk}))
            i += 3
    rest = periods[i:]
    fys = sorted({project.report_fy(*p) for p in rest})
    for fy in fys:
        buckets.append((f"FY{fy}", {period_ord(*p) for p in rest if project.report_fy(*p) == fy}))
    cols = {}
    covered = set()
    for label, ords in buckets:
        cols[label] = fct[fct["period_ord"].isin(ords)].groupby(by)["amount"].sum()
        covered |= ords
    cols["balance"] = fct[~fct["period_ord"].isin(covered)].groupby(by)["amount"].sum()
    out = pd.DataFrame(cols).fillna(0.0)
    out["total ETC"] = out.sum(axis=1)
    out.loc["TOTAL"] = out.sum()
    return out.round(2)


def variances(t: pd.DataFrame, project: Project) -> pd.DataFrame:
    """Rows of a :func:`columns_533` table whose variances breach the thresholds (T6).

    Three variances are tested: month (``7b - 7a``), cumulative (``7d - 7c``) and at completion
    (``9b - 9a``, :func:`vac`). A breach needs ``|variance| >= var_usd`` **and** ``|variance| /
    plan >= var_pct``
    when ``require_both`` is set (default), else either.

    Returns
    -------
    pandas.DataFrame
        One row per breached (group, variance type) with blank ``cause``, ``impact`` and
        ``corrective_action`` narrative columns (NPR 9501.2 §3.6.1).
    """
    th = project.thresholds
    rows = []
    for key, r in t.drop(index="TOTAL", errors="ignore").iterrows():
        for name, var, plan in (
            ("month", r["7b"] - r["7a"], r["7b"]),
            ("cumulative", r["7d"] - r["7c"], r["7d"]),
            ("at completion", r["9b"] - r["9a"], r["9b"]),
        ):
            pct = abs(var) / plan * 100 if plan else (100.0 if var else 0.0)
            usd_hit, pct_hit = abs(var) >= float(th["var_usd"]), pct >= float(th["var_pct"])
            hit = (usd_hit and pct_hit) if th.get("require_both", True) else (usd_hit or pct_hit)
            if hit:
                rows.append(
                    dict(
                        row=key,
                        variance=name,
                        plan=round(plan, 2),
                        variance_usd=round(var, 2),
                        variance_pct=round(pct, 1),
                        cause="",
                        impact="",
                        corrective_action="",
                    )
                )
    return pd.DataFrame(
        rows,
        columns=[
            "row",
            "variance",
            "plan",
            "variance_usd",
            "variance_pct",
            "cause",
            "impact",
            "corrective_action",
        ],
    )
