"""Report tables T1-T8 as pure pandas builders (plan §2.1).

Every builder takes the assembled, rolled-up ``fact_cost`` and the :class:`~finrep.config.Project`
and returns a DataFrame, so the notebooks stay thin and the tables are unit-testable. NF 533
column letters are kept in the headers as a traceability aid (decision P1), and T1 and T2 carry the
form's
columns 7 to 10 with the form's definitions (decision P73; each column's trace is in
:mod:`finrep.model`).
:func:`nf533m` gives T2 with the form's printed headings, in whole dollars.

=====  ==================================================================  ==============
Table  Content                                                             NF 533 analog
=====  ==================================================================  ==============
T1     by element of cost: 7a 7b 7c 7d 8a 8b 8c 9a 9b 10 (10: unfilled     533M
       orders, management information only)
T2     the same by WBS at the ``report_in_t2`` depth                       533M detail
       (:func:`nf533m`: the same rows as the form, columns 6-10)           533M as printed
T3     time-phased ETC: 3 months, 3 quarters, fiscal years, balance        533Q analog
T4     workforce by team: headcount, FTE, $ (history + forecast),          H lines
       small-cell suppression applied before publication
T5     hardware by pdmbomgen spec: WBS, Best, maturity, actual,            material detail
       encumbered, remaining, need-by
T6     variances breaching the thresholds, blank narrative cells          Remarks
T7     reconciliation: baseline -> authorized changes -> budget -> EAC     §3.6.4 Fig. 2
T8     data-quality ledger (every check)                                   —
=====  ==================================================================  ==============
"""

from __future__ import annotations

import pandas as pd

from finrep.checks import CENT
from finrep.config import Project, cal_to_fiscal, parse_month, period_ord
from finrep.ledger import open_po_lines
from finrep.model import columns_533, eac_rows, sort_codes, time_phased, variances
from finrep.privacy import suppress

#: Fixed order of elements of cost in every table and the fixed palette slot of each (F2).
EOC_ORDER = [
    "LABOR_DIRECT",
    "FRINGE",
    "INDIRECT",
    "SUBCONTRACT",
    "MATERIALS",
    "EQUIPMENT",
    "TRAVEL",
    "OTHER_DIRECT",
]
#: Elements of cost summed into the five part curves of F1; together they cover every element, so
#: they add to the total.
LABOR_EOCS = ["LABOR_DIRECT", "FRINGE"]
HARDWARE_EOCS = ["SUBCONTRACT", "MATERIALS", "EQUIPMENT"]
INDIRECT_EOCS = ["INDIRECT"]
TRAVEL_EOCS = ["TRAVEL"]
OTHER_EOCS = ["OTHER_DIRECT"]
PARTS = [
    ("Labor", LABOR_EOCS),
    ("Hardware", HARDWARE_EOCS),
    ("Indirect", INDIRECT_EOCS),
    ("Travel", TRAVEL_EOCS),
    ("Other direct", OTHER_EOCS),
]
"""The five parts of the S-curve (F1) and of the expense summary.

Together they cover every element of cost.
"""
EOC_LABEL = {
    "LABOR_DIRECT": "Direct labor",
    "FRINGE": "Fringe (leave & benefits)",
    "INDIRECT": "Indirect (overhead, G&A)",
    "SUBCONTRACT": "Subcontracts",
    "MATERIALS": "Materials & supplies",
    "EQUIPMENT": "Equipment",
    "TRAVEL": "Travel",
    "OTHER_DIRECT": "Other direct",
}


def t1(fact: pd.DataFrame, project: Project) -> pd.DataFrame:
    """T1: NF 533M columns by element of cost, in :data:`EOC_ORDER`, with a ``TOTAL`` row."""
    t = columns_533(fact, project, "eoc")
    order = [e for e in EOC_ORDER if e in t.index] + [
        e for e in t.index if e not in EOC_ORDER and e != "TOTAL"
    ]
    return t.reindex(order + ["TOTAL"])


def open_encumbrances(fact: pd.DataFrame, project: Project) -> float:
    """Σ encumbrance transactions through the as-of month = open commitments (T1 footer, F7)."""
    e = fact[fact["kind"].eq("encumbrance") & (fact["period_ord"] <= project.as_of_ord)]
    return round(float(e["amount"].sum()), 2)


OPEN_PO_COLUMNS = [
    "account",
    "po_number",
    "vendor",
    "object_codes",
    "available",
    "fa_available",
    "liquidated",
    "last_transaction",
    "lines",
]


def open_purchase_orders(po: pd.DataFrame | None, project: Project) -> pd.DataFrame:
    """Open purchase orders at the as-of: one row per order.

    The PO report gives an order one line per object code, and its F&A encumbrance lines under the
    same PO number with the vendor ``ICR Encumbrance PO <number>``; they are one order here, the
    F&A part shown apart. Lines with no PO number (``-``, such as F&A on a labor pre-encumbrance,
    ``ICR Encumbrance LLPE <document>``) are one row per document.

    Parameters
    ----------
    po : pandas.DataFrame or None
        :attr:`finrep.ledger.Ledger.purchase_orders`.
    project : Project
        ``as_of_ord``, and ``indirect`` for the F&A object codes.

    Returns
    -------
    pandas.DataFrame
        :data:`OPEN_PO_COLUMNS`, largest ``available`` first: the lines of
        :func:`finrep.ledger.open_po_lines` (open, through the as-of, from the latest balances
        brought forward on) summed per order. ``vendor`` is that of the order's largest line that
        is
        not F&A; ``object_codes`` lists every object code; ``fa_available`` is the part of
        ``available`` on the ``[[indirect]]`` object codes. Empty when ``po`` is None.
    """
    if po is None or not len(po):
        return pd.DataFrame(columns=OPEN_PO_COLUMNS)
    p = open_po_lines(po, project.as_of_ord).copy()
    if not len(p):
        return pd.DataFrame(columns=OPEN_PO_COLUMNS)
    fa_codes = {str(i.get("object_code", "")) for i in (getattr(project, "indirect", None) or [])}
    p["available"] = p["available"].astype(float)
    p["_fa"] = p["object_code"].astype(str).isin(fa_codes)
    p["_order"] = p["po_number"].where(
        ~p["po_number"].astype(str).str.strip().isin(["", "-"]), "\x00" + p["vendor"]
    )
    p["_rank"] = (~p["_fa"]).astype(int) * 1e15 + p["available"].abs()
    vendor = (
        p.sort_values("_rank", ascending=False, kind="stable")
        .groupby(["account", "_order"])["vendor"]
        .first()
    )
    g = p.groupby(["account", "_order"])
    t = pd.DataFrame(
        {
            "po_number": g["po_number"].first(),
            "vendor": vendor,
            "object_codes": g["object_code"].agg(lambda c: ", ".join(sorted(set(map(str, c))))),
            "available": g["available"].sum(),
            "fa_available": p["available"]
            .where(p["_fa"], 0.0)
            .groupby([p["account"], p["_order"]])
            .sum(),
            "liquidated": g["liquidated"].sum(),
            "last_transaction": g["transaction_date"].max(),
            "lines": g.size(),
        }
    ).reset_index()
    t[["available", "fa_available", "liquidated"]] = (
        t[["available", "fa_available", "liquidated"]].astype(float).round(2)
    )
    return t.sort_values(["available", "po_number"], ascending=[False, True], kind="stable")[
        OPEN_PO_COLUMNS
    ].reset_index(drop=True)


#: NF 533M (SEP 11) column headings as printed on the form: block group, sub-group, column letter.
NF533M_COLUMNS = [
    ("7. COST INCURRED/HOURS WORKED", "DURING MONTH", "ACTUAL a."),
    ("7. COST INCURRED/HOURS WORKED", "DURING MONTH", "PLANNED b."),
    ("7. COST INCURRED/HOURS WORKED", "CUM. TO DATE", "ACTUAL c."),
    ("7. COST INCURRED/HOURS WORKED", "CUM. TO DATE", "PLANNED d."),
    ("8. ESTIMATED COST/HOURS TO COMPLETE", "DETAIL", "a."),
    ("8. ESTIMATED COST/HOURS TO COMPLETE", "DETAIL", "b."),
    ("8. ESTIMATED COST/HOURS TO COMPLETE", "BALANCE OF CONTRACT", "c."),
    ("9. ESTIMATED FINAL COST/HOURS", "CONTRACTOR ESTIMATE", "a."),
    ("9. ESTIMATED FINAL COST/HOURS", "CONTRACT VALUE", "b."),
    ("10. UNFILLED ORDERS OUTSTANDING", "", ""),
]


def nf533m(fact: pd.DataFrame, project: Project, by: str = "t2_wbs") -> tuple[pd.DataFrame, dict]:
    """T2 laid out as NASA Form 533M (SEP 11), columns 6 to 10, in whole dollars.

    The same figures as :func:`finrep.model.columns_533` (T2), with the form's three-level column
    headings and its whole-dollar amounts.

    Parameters
    ----------
    fact : pandas.DataFrame
    project : Project
    by : str, optional
        Reporting category column (default ``t2_wbs``, the ``report_in_t2`` depth).

    Returns
    -------
    table : pandas.DataFrame
        Index ``6. REPORTING CATEGORY`` (``<wbs> <title>``, then ``TOTAL``); three-level columns
        :data:`NF533M_COLUMNS`; whole dollars, each row's 9a and the ``TOTAL`` row summed from the
        rounded figures (so they may differ from T1 by a few dollars).
    periods : dict
        ``{"8a": label, "8b": label}``: the months columns 8a and 8b cover.
    """
    from finrep.model import _next_period

    t = (
        columns_533(fact, project, by).drop(index="TOTAL").round(0) + 0.0
    )  # whole dollars; + 0.0 clears -0
    t["9a"] = (
        t["7c"] + t["8a"] + t["8b"] + t["8c"]
    )  # on the rounded figures, so the row adds up as printed
    t = t.reindex(sort_codes(t.index))
    titles = dict(zip(fact[by], fact[by.replace("_wbs", "_title")])) if by.endswith("_wbs") else {}
    t.index = [f"{c} {titles.get(c, '')}".strip() for c in t.index]
    t.loc["TOTAL"] = t.sum()
    t.columns = pd.MultiIndex.from_tuples(NF533M_COLUMNS)
    t.index.name = "6. REPORTING CATEGORY"
    p8a = _next_period(*project.as_of)
    return t, {"8a": project.month_label(*p8a), "8b": project.month_label(*_next_period(*p8a))}


def t2(fact: pd.DataFrame, project: Project) -> pd.DataFrame:
    """T2: NF 533M columns by WBS at the ``report_in_t2`` depth, in WBS code order, with titles."""
    t = columns_533(fact, project, "t2_wbs")
    titles = dict(zip(fact["t2_wbs"], fact["t2_title"]))
    t = t.reindex(sort_codes(t.index))
    t.insert(0, "title", [titles.get(c, "") if c != "TOTAL" else "" for c in t.index])
    t.index.name = "wbs"
    return t


def t3(fact: pd.DataFrame, project: Project) -> pd.DataFrame:
    """T3: time-phased ETC by element of cost (NF 533Q analog)."""
    t = time_phased(fact, project, "eoc")
    order = [e for e in EOC_ORDER if e in t.index] + [
        e for e in t.index if e not in EOC_ORDER and e != "TOTAL"
    ]
    return t.reindex(order + ["TOTAL"])


#: Hours of one full-time year (P15); a day of a pay period is this / 365.25 of a full-time year.
FULL_TIME_YEAR_HOURS = 2080


def earned_fte(sal: pd.DataFrame, project: Project) -> pd.DataFrame:
    """Average FTE per team and calendar month worked, from salary lines with an earn date (P90).

    A line earned in a pay period of :attr:`Project.pay_period_days` days ending on its
    ``earn_date`` puts ``hours / (2080 x days / 365.25)`` FTE on each day of the period; a month's
    FTE is the sum over its days divided by the days of the month that are covered, which stops at
    the latest earn date on file (the as-of month's last pay period may end before the month).
    Biweekly pay posts three times in some months; counting by the month worked keeps a steady
    full-time person at 1.0 in every month.

    Parameters
    ----------
    sal : pandas.DataFrame
        ``fact_cost`` salary rows (``LABOR_DIRECT``) of kind ``actual`` with ``earn_date`` set,
        and ``team`` and ``hours``.
    project : Project
        Supplies the pay period length and the fiscal calendar.

    Returns
    -------
    pandas.DataFrame
        ``team, period_ord, month, fte`` (no rows when ``sal`` is empty).
    """
    cols = ["team", "period_ord", "month", "fte"]
    if not len(sal):
        return pd.DataFrame(columns=cols)
    days = project.pay_period_days
    end = pd.to_datetime(sal["earn_date"])
    per_day = pd.to_numeric(sal["hours"], errors="coerce").fillna(0.0) / (
        FULL_TIME_YEAR_HOURS * days / 365.25
    )
    rep = sal.index.repeat(days)
    offs = pd.to_timedelta(list(range(days)) * len(sal), unit="D")
    d = pd.DataFrame(
        {
            "team": sal.loc[rep, "team"].to_numpy(),
            "day": end.loc[rep].to_numpy() - offs.to_numpy(),
            "fte": per_day.loc[rep].to_numpy(),
        }
    )
    last = end.max()
    d = d[d["day"] <= last]
    d["y"], d["m"] = d["day"].dt.year, d["day"].dt.month
    g = d.groupby(["team", "y", "m"], as_index=False)["fte"].sum()
    month_days = pd.to_datetime(dict(year=g["y"], month=g["m"], day=1)).dt.days_in_month
    covered = [
        min(n, last.day) if (y, m) == (last.year, last.month) else n
        for y, m, n in zip(g["y"], g["m"], month_days)
    ]
    g["fte"] = g["fte"] / covered
    fp = [cal_to_fiscal(int(y), int(m), project.fy_start_month) for y, m in zip(g["y"], g["m"])]
    g["period_ord"] = [period_ord(*f) for f in fp]
    g["month"] = pd.to_datetime(dict(year=g["y"], month=g["m"], day=1)).dt.strftime("%b %Y")
    return g[cols]


def workforce(fact: pd.DataFrame, project: Project) -> pd.DataFrame:
    """Long workforce table by team and month: headcount, FTE and labor $.

    History and forecast. Headcount and labor $ are by the month the payroll posted. FTE is by
    the month worked when the payroll lines carry an earn date (:func:`earned_fte`, P90), so a
    month with three biweekly pay dates is not counted as 1.5 months of effort; lines without
    one, and the forecast, count ``fte`` in the month they are in.

    Returns
    -------
    pandas.DataFrame
        ``team, period_ord, month, kind, headcount, fte, labor_usd, published_usd`` where
        ``published_usd`` is ``labor_usd`` with primary **and** complementary small-cell
        suppression (:func:`finrep.privacy.suppress`) at ``min_cell_headcount``; ``headcount``
        under the floor is reported as ``<n``.
    """
    lab = fact[
        fact["person_key"].ne("")
        & fact["kind"].isin(["actual", "forecast"])
        & fact["eoc"].isin(["LABOR_DIRECT", "FRINGE"])
    ].copy()
    lab["team"] = lab["team"].replace("", "(unmapped)")
    sal = lab[lab["eoc"].eq("LABOR_DIRECT")]
    hc = (
        sal.groupby(["team", "period_ord", "month", "kind"])
        .agg(headcount=("person_key", "nunique"), fte=("fte", "sum"))
        .reset_index()
    )
    dated = (
        sal["kind"].eq("actual") & sal["earn_date"].astype(str).ne("")
        if "earn_date" in sal.columns
        else pd.Series(False, index=sal.index)
    )
    if dated.any():
        posted = (
            sal[~dated & sal["kind"].eq("actual")].groupby(["team", "period_ord"])["fte"].sum()
        )
        earned = earned_fte(sal[dated], project).set_index(["team", "period_ord"])["fte"]
        act = hc["kind"].eq("actual")
        keys = list(zip(hc.loc[act, "team"], hc.loc[act, "period_ord"]))
        hc.loc[act, "fte"] = [earned.get(k, 0.0) + posted.get(k, 0.0) for k in keys]
    usd = lab.groupby(["team", "period_ord"])["amount"].sum()
    hc["labor_usd"] = [
        round(usd.get((t, p), 0.0), 2) for t, p in zip(hc["team"], hc["period_ord"])
    ]
    hc["fte"] = hc["fte"].round(2)
    hc = hc.sort_values(["period_ord", "team"]).reset_index(drop=True)
    mc = int(project.thresholds["min_cell_headcount"])
    hide = suppress(hc, "headcount", "labor_usd", by="period_ord", min_cell=mc)
    hc["published_usd"] = hc["labor_usd"].where(~hide)
    hc["headcount_published"] = hc["headcount"].map(lambda n: str(n) if n >= mc else f"<{mc}")
    return hc


def t4(fact: pd.DataFrame, project: Project) -> pd.DataFrame:
    """T4: workforce by team in the as-of month and cumulative, publication-safe (suppressed $)."""
    w = workforce(fact, project)
    asof = w[w["period_ord"].eq(project.as_of_ord)].set_index("team")
    hist = w[(w["period_ord"] <= project.as_of_ord)]
    cum = hist.groupby("team").agg(
        cum_fte=("fte", "sum"), cum_usd=("labor_usd", "sum"), cum_people=("headcount", "max")
    )
    fcst = (
        w[w["period_ord"] > project.as_of_ord]
        .groupby("team")
        .agg(etc_fte=("fte", "sum"), etc_usd=("labor_usd", "sum"))
    )
    t = pd.DataFrame(
        {
            "headcount (as-of month)": asof["headcount_published"],
            "FTE-months (as-of month)": asof["fte"],
            "labor $ (as-of month)": asof["published_usd"],
        }
    )
    t = t.join(cum, how="outer").join(fcst, how="outer")
    mc = int(project.thresholds["min_cell_headcount"])
    hide_cum = suppress(cum.reset_index(), "cum_people", "cum_usd", min_cell=mc).values
    t.loc[cum.index[hide_cum], "cum_usd"] = None
    t = t.rename(
        columns={
            "cum_fte": "cumulative FTE-months",
            "cum_usd": "cumulative labor $",
            "cum_people": "people ever charged",
            "etc_fte": "ETC FTE-months",
            "etc_usd": "ETC labor $",
        }
    )
    t["people ever charged"] = t["people ever charged"].map(
        lambda n: str(int(n)) if n == n and n >= mc else f"<{mc}"
    )
    t.index.name = "team"
    for c in t.columns:
        if t[c].dtype.kind == "f":
            t[c] = t[c].round(2)
    return t.sort_index()


def t5(hw_status: pd.DataFrame) -> pd.DataFrame:
    """T5: hardware by pdmbomgen spec.

    Columns: WBS, Best, maturity, actual, encumbered, remaining, need-by, in BOM.
    """
    cols = [
        "spec",
        "wbs",
        "eoc",
        "maturity",
        "best",
        "actual",
        "encumbered",
        "remaining",
        "need_by",
        "in_bom",
        "uncertainty",
        "vendor",
        "note",
    ]
    t = hw_status[cols].copy().set_index("spec")
    t.loc["TOTAL", ["best", "actual", "encumbered", "remaining"]] = t[
        ["best", "actual", "encumbered", "remaining"]
    ].sum()
    return t


def t6(t2_table: pd.DataFrame, project: Project) -> pd.DataFrame:
    """T6: T2 rows breaching the variance thresholds, with WBS titles and narrative cells.

    The ``cause``, ``impact`` and ``corrective_action`` columns are filled from the project's
    ``narratives.csv`` (keyed by ``wbs`` and ``variance`` in {``month``, ``cumulative``,
    ``at completion``}); a breach with no narrative row stays blank, which is the signal that the
    project manager still owes an explanation (NPR 9501.2 §3.6.1).
    """
    v = variances(t2_table.drop(columns=["title"]), project)
    v.insert(1, "title", v["row"].map(t2_table["title"]))
    v = v.rename(columns={"row": "wbs"})
    n = project.table("narratives")
    if len(n):
        key = n.set_index(["wbs", "variance"])
        for col in ("cause", "impact", "corrective_action"):
            v[col] = [key[col].get((w, k), "") for w, k in zip(v["wbs"], v["variance"])]
    return v


def t7(
    fact: pd.DataFrame, changes: pd.DataFrame, project: Project
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """T7: reconciliation of changes.

    Baseline -> authorized changes -> current budget -> EAC -> VAC.

    Returns
    -------
    recon : pandas.DataFrame
        Two columns (``item``, ``amount``) in reading order.
    changes : pandas.DataFrame
        Change requests summarized by ``change_id`` and ``status`` with their totals.
    """
    plan = fact[fact["kind"].eq("plan")]
    base = float(plan[plan["source"].eq("baseline")]["amount"].sum())
    auth = float(plan[plan["source"].eq("change")]["amount"].sum())
    budget = base + auth
    act = float(
        fact[fact["kind"].eq("actual") & (fact["period_ord"] <= project.as_of_ord)]["amount"].sum()
    )
    etc = float(
        fact[fact["kind"].eq("forecast") & (fact["period_ord"] > project.as_of_ord)][
            "amount"
        ].sum()
    )
    eac = act + etc
    rows = [
        (
            "Baseline plan (frozen " + str(project.cfg["project"].get("baseline_date", "")) + ")",
            base,
        ),
        ("Authorized changes", auth),
        ("Current budget (planned at completion)", budget),
        ("Cumulative actual cost (7c)", act),
        ("Estimate to complete (8a+8b+8c)", etc),
        ("Estimate at completion (9a)", eac),
        ("Variance at completion (budget − EAC)", budget - eac),
    ]
    recon = pd.DataFrame(rows, columns=["item", "amount"]).round(2)
    ch = pd.DataFrame(columns=["change_id", "status", "date", "description", "amount"])
    if len(changes):
        ch = changes.groupby(["change_id", "status", "date"], as_index=False).agg(
            description=("description", "first"), amount=("delta", "sum")
        )
        ch["amount"] = ch["amount"].round(2)
    return recon, ch


def t8(checks: list[dict]) -> pd.DataFrame:
    """T8: the data-quality ledger from ``checks.json``."""
    return pd.DataFrame(
        [
            {
                "status": c["status"],
                "check": c["check_id"],
                "rule": c["rule"],
                "finding": c["title"],
                "summary": c["summary"],
            }
            for c in checks
        ]
    )


def eac_by_fy(fact: pd.DataFrame, project: Project) -> pd.Series:
    """Actuals through the as-of month plus forecast beyond it, per reporting fiscal year."""
    return eac_rows(fact, project.as_of_ord).groupby("report_fy")["amount"].sum().round(2)


def monthly_series(fact: pd.DataFrame, project: Project) -> pd.DataFrame:
    """Per-month actual, forecast and plan totals with cumulative columns (F1 and F2 inputs).

    Returns
    -------
    pandas.DataFrame
        ``period_ord, month, actual, forecast, plan, cum_actual, cum_plan, cum_eac, cum_labor,
        cum_hardware, cum_indirect, cum_travel, cum_other`` where ``cum_eac`` continues the actual
        curve with the forecast after the as-of month, and the five ``cum_*`` part columns
        (:data:`LABOR_EOCS`,
        :data:`HARDWARE_EOCS`, :data:`INDIRECT_EOCS`, :data:`TRAVEL_EOCS`, :data:`OTHER_EOCS`) are
        the same
        actual-then-forecast cumulation per group of elements; they partition every element of
        cost, so
        they sum to ``cum_eac``.
    """
    months = project.month_frame()

    def g(k):
        return fact[fact["kind"].eq(k)].groupby("period_ord")["amount"].sum()

    m = months.set_index("period_ord")
    cost = eac_rows(fact, project.as_of_ord)
    for name, eocs in (
        ("cum_labor", LABOR_EOCS),
        ("cum_hardware", HARDWARE_EOCS),
        ("cum_indirect", INDIRECT_EOCS),
        ("cum_travel", TRAVEL_EOCS),
        ("cum_other", OTHER_EOCS),
    ):
        sub = cost[cost["eoc"].isin(eocs)]
        m[name] = sub.groupby("period_ord")["amount"].sum().reindex(m.index).fillna(0.0).cumsum()
    m["actual"] = g("actual").reindex(m.index).fillna(0.0)
    m["forecast"] = g("forecast").reindex(m.index).fillna(0.0)
    m["plan"] = g("plan").reindex(m.index).fillna(0.0)
    m.loc[m.index > project.as_of_ord, "actual"] = float("nan")
    m.loc[m.index <= project.as_of_ord, "forecast"] = float("nan")
    m["cum_actual"] = m["actual"].cumsum()
    m["cum_plan"] = m["plan"].cumsum()
    eac = m["actual"].fillna(0.0) + m["forecast"].fillna(0.0)
    m["cum_eac"] = eac.cumsum()
    m.loc[m.index <= project.as_of_ord, "cum_eac"] = float("nan")
    last_actual = m.loc[m.index <= project.as_of_ord, "cum_actual"].iloc[-1]
    m.loc[project.as_of_ord, "cum_eac"] = last_actual  # join the two curves at the as-of month
    return m.reset_index().round(2)


def wbs_budget(fact: pd.DataFrame, project: Project) -> pd.DataFrame:
    """Return the budget by WBS: every element of ``wbs.csv``, leaf costs rolled up to ancestors.

    Parameters
    ----------
    fact : pandas.DataFrame
        Assembled ``fact_cost`` (actuals, forecasts, plans).
    project : Project

    Returns
    -------
    pandas.DataFrame
        One row per WBS element in code order: ``wbs, level, title, active, chargeable, budget``
        (baseline + authorized changes), ``actual`` (7c), ``etc`` (8a + 8b + 8c), ``eac`` (9a),
        ``vac``, ``share`` (of the project EAC) and ``leaf`` (bool). Summary rows are sums of their
        descendants, so every level adds to the project total (rule R1 by construction).
    """
    from finrep.model import ancestors, sort_codes

    wbs = project.table("wbs")
    asof = project.as_of_ord
    act = (
        fact[fact["kind"].eq("actual") & (fact["period_ord"] <= asof)]
        .groupby("wbs")["amount"]
        .sum()
    )
    fct = (
        fact[fact["kind"].eq("forecast") & (fact["period_ord"] > asof)]
        .groupby("wbs")["amount"]
        .sum()
    )
    pln = fact[fact["kind"].eq("plan")].groupby("wbs")["amount"].sum()
    anc = ancestors(wbs)
    children = {c: 0 for c in wbs["wbs"]}
    for code, chain in anc.items():
        for a in chain:
            children[a] = children.get(a, 0) + 1
    rows = []
    for code in sort_codes(wbs["wbs"]):
        w = wbs.set_index("wbs").loc[code]
        members = [code] + [c for c, chain in anc.items() if code in chain]
        a, f, p = (
            act.reindex(members).sum(),
            fct.reindex(members).sum(),
            pln.reindex(members).sum(),
        )
        rows.append(
            dict(
                wbs=code,
                level=int(w["level"]),
                title=w["title"],
                active=w["active"],
                chargeable=w["chargeable"],
                budget=round(p, 2),
                actual=round(a, 2),
                etc=round(f, 2),
                eac=round(a + f, 2),
                vac=round(p - a - f, 2),
                leaf=children[code] == 0,
            )
        )
    t = pd.DataFrame(rows)
    total = (
        float(t.loc[t["wbs"].eq("0"), "eac"].iloc[0])
        if (t["wbs"] == "0").any()
        else float(t[t["leaf"]]["eac"].sum())
    )
    t["share"] = (t["eac"] / total).round(4) if total else 0.0
    return t


def top_wbs(budget: pd.DataFrame, share: float = 0.8, cap: int = 8) -> list[str]:
    """Leaf WBS codes that together make up at least ``share`` of the EAC, largest first.

    At most ``cap`` codes.
    """
    leaves = budget[budget["leaf"] & (budget["eac"] > 0)].sort_values("eac", ascending=False)
    total = float(leaves["eac"].sum())
    keep, cum = [], 0.0
    for _, r in leaves.iterrows():
        keep.append(r["wbs"])
        cum += float(r["eac"])
        if cum >= share * total or len(keep) >= cap:
            break
    return keep


def cum_by_wbs(fact: pd.DataFrame, project: Project) -> pd.DataFrame:
    """Cumulative cost per leaf WBS element and month.

    Actual through the as-of month, forecast after it.

    Returns
    -------
    pandas.DataFrame
        ``wbs, title, period_ord, month, phase, cum`` with the as-of month repeated in the
        ``forecast`` phase so the two halves join.
    """
    months = project.month_frame()
    asof = project.as_of_ord
    f = eac_rows(fact, asof)
    titles = dict(zip(project.table("wbs")["wbs"], project.table("wbs")["title"]))
    out = []
    for code, g in f.groupby("wbs"):
        s = (
            g.groupby("period_ord")["amount"]
            .sum()
            .reindex(months["period_ord"])
            .fillna(0.0)
            .cumsum()
        )
        d = months.assign(wbs=code, title=titles.get(code, ""), cum=s.values.round(2))
        d["phase"] = ["history" if o <= asof else "forecast" for o in d["period_ord"]]
        join = d[d["period_ord"].eq(asof)].assign(phase="forecast")
        out.append(pd.concat([d, join]))
    return pd.concat(out, ignore_index=True)


def part_of(eoc: pd.Series) -> pd.Series:
    """Map an ``eoc`` column onto the :data:`PARTS` labels."""
    lookup = {e: name for name, eocs in PARTS for e in eocs}
    return eoc.map(lookup).fillna("Other direct")


def parts_month(fact: pd.DataFrame, project: Project) -> pd.DataFrame:
    """Return the S-curve's values as a table: NF 533 columns per part of cost for the as-of month.

    Returns
    -------
    pandas.DataFrame
        Indexed by part (:data:`PARTS` order, then ``TOTAL``) with ``7a`` (this month's actual),
        ``7b`` (this month's plan), ``7c`` (cumulative actual: where each F1 curve stands at the
        as-of month), ``7d`` (cumulative plan), ``8a``-``8c``, ``9a`` (EAC: where each curve ends),
        ``9b`` (budget) and ``10``, as :func:`finrep.model.columns_533`. The ``TOTAL`` row equals
        T1's.
    """
    f = fact.assign(part=part_of(fact["eoc"]))
    t = columns_533(f, project, "part")
    return t.reindex([n for n, _ in PARTS if n in t.index] + ["TOTAL"]).fillna(0.0)


def pay_period_label(start, end) -> str:
    """``Nov 13 – Nov 26, 1971`` for a ``(first_day, last_day)`` pair."""
    return f"{start.strftime('%b %-d')} – {end.strftime('%b %-d, %Y')}"


def _dated_actuals(fact: pd.DataFrame, project: Project) -> pd.DataFrame:
    a = fact[fact["kind"].eq("actual") & (fact["period_ord"] <= project.as_of_ord)].copy()
    a["date"] = pd.to_datetime(a["post_date"].replace("", pd.NA), errors="coerce")
    return a


def parts_by_pay_period(fact: pd.DataFrame, project: Project, periods=None) -> pd.DataFrame:
    """Actual cost per part of cost in each of the last pay periods, by transaction date.

    A line belongs to the pay period that contains its ``post_date`` (for payroll, the pay date);
    lines without a date are counted in an ``undated`` column so the table still reconciles to
    the ledger. Pay periods straddle months, so these columns are *meant* to differ from
    :func:`parts_month`: that is the comparison a reader makes against a payroll system that
    reports by pay period.

    Returns
    -------
    pandas.DataFrame
        Indexed by part (then ``TOTAL``), one column per period labelled by
        :func:`pay_period_label`, then ``all periods`` (their sum) and ``undated in window``
        (lines inside the window's months that carry no date).
    """
    periods = project.pay_periods() if periods is None else periods
    a = _dated_actuals(fact, project)
    a["part"] = part_of(a["eoc"])
    cols = {}
    for start, end in periods:
        m = a["date"].between(pd.Timestamp(start), pd.Timestamp(end))
        cols[pay_period_label(start, end)] = a[m].groupby("part")["amount"].sum()
    out = pd.DataFrame(cols).reindex([n for n, _ in PARTS]).fillna(0.0)
    out["all periods"] = out.sum(axis=1)
    if periods:
        lo, hi = pd.Timestamp(periods[0][0]), pd.Timestamp(periods[-1][1])
        lo_ord = project.cal_to_period(lo.year, lo.month)
        hi_ord = project.cal_to_period(hi.year, hi.month)
        win = a[
            a["period_ord"].between(lo_ord[0] * 100 + lo_ord[1], hi_ord[0] * 100 + hi_ord[1])
            & a["date"].isna()
        ]
        out["undated in window"] = (
            win.groupby("part")["amount"].sum().reindex(out.index).fillna(0.0)
        )
    out.loc["TOTAL"] = out.sum()
    return out.round(2)


def top_expenses(
    fact: pd.DataFrame,
    project: Project,
    start=None,
    end=None,
    n: int = 5,
    period_ord: int | None = None,
) -> pd.DataFrame:
    """Return the ``n`` largest expense lines in a window, with payroll rolled up per team.

    Non-labor lines are listed as posted (date, vendor, description, element of cost, work
    element). Payroll is never listed per person: salary and fringe are summed per team over
    the window and compete as one line each, ``Payroll: <team> (k people)``; a team under the
    privacy floor (``[thresholds] min_cell_headcount``) is merged into ``Payroll: other teams``.

    Parameters
    ----------
    start, end : datetime.date, optional
        Transaction-date window (a pay period). Lines without a date are excluded.
    period_ord : int, optional
        Instead of a date window, an accounting month (``fiscal_year * 100 + fiscal_period``).
    """
    a = _dated_actuals(fact, project)
    if period_ord is not None:
        a = a[a["period_ord"].eq(period_ord)]
    else:
        a = a[a["date"].between(pd.Timestamp(start), pd.Timestamp(end))]
    lab = a[a["person_key"].ne("")]
    non = a[a["person_key"].eq("")]
    floor = int(project.cfg.get("thresholds", {}).get("min_cell_headcount", 3))
    teams = lab.groupby("team").agg(
        amount=("amount", "sum"),
        people=("person_key", "nunique"),
        wbs=("wbs", lambda s: s.mode().iloc[0] if len(s) else ""),
    )
    small = teams[teams["people"] < floor]
    teams = teams[teams["people"] >= floor]
    rows = [
        dict(
            date=lab[lab["team"].eq(t)]["date"].max(),
            item=f"Payroll: {t} ({r.people} people)",
            eoc="Direct labor + fringe",
            wbs=r.wbs,
            amount=r.amount,
        )
        for t, r in teams.iterrows()
    ]
    if len(small):
        rows.append(
            dict(
                date=lab[lab["team"].isin(small.index)]["date"].max(),
                item=f"Payroll: other teams ({len(small)} teams under the privacy floor)",
                eoc="Direct labor + fringe",
                wbs="",
                amount=float(small["amount"].sum()),
            )
        )
    for _, r in non.iterrows():
        who = " · ".join(x for x in (str(r["vendor"]), str(r["description"])) if x)
        rows.append(
            dict(
                date=r["date"],
                item=who or str(r.get("object_name", "")),
                eoc=r["eoc"],
                wbs=r["wbs"],
                amount=r["amount"],
            )
        )
    out = pd.DataFrame(rows, columns=["date", "item", "eoc", "wbs", "amount"])
    out = out.sort_values("amount", ascending=False).head(n).reset_index(drop=True)
    out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d").fillna("")
    out["eoc"] = out["eoc"].map(lambda e: EOC_LABEL.get(e, e))
    return out


def signed_usd(value: float) -> str:
    """Format a change in whole dollars with its sign: ``+$1,485`` or ``−$310``."""
    return f"{'+' if value > 0 else '−'}${abs(value):,.0f}"


def funding_by_month(project: Project) -> tuple[pd.DataFrame, float]:
    """Return the funding available, by the month each ``funding.csv`` row becomes available.

    A row lands in its ``available_from`` month (``YYYY-MM``, an optional column) or, without
    one, in the first month of its reporting fiscal year. A row available before ``period_start``
    lands in the first month.

    Returns
    -------
    monthly : pandas.DataFrame
        ``period_ord, month, funding, cum_funding`` for every month of the project.
    later : float
        The funding that becomes available only after ``period_end``, left out of ``monthly``.
    """
    out = project.month_frame()
    ords = out["period_ord"]
    first_of_fy = ords.groupby([project.report_fy(o // 100, o % 100) for o in ords]).min()
    f = project.table("funding")
    amount = pd.to_numeric(f["amount_available"], errors="coerce").fillna(0.0)
    # without a month: the fiscal year's first month, or before the first / after the last one
    fy = f["fiscal_year"].astype(int)
    when = fy.map(first_of_fy).fillna((fy > first_of_fy.index.max()) * (ords.max() + 1))
    for row, value in f.get("available_from", pd.Series(dtype=str)).str.strip().items():
        if value:
            when[row] = period_ord(*project.cal_to_period(*parse_month(value)))
    landed = amount.groupby(when.clip(lower=ords.min()).astype(int)).sum()
    out["funding"] = landed.reindex(ords).fillna(0.0).round(2).values
    out["cum_funding"] = out["funding"].cumsum().round(2)
    return out, round(float(amount[when > ords.max()].sum()), 2)


RUNWAY_COLUMNS = [
    "period_ord",
    "month",
    "funding",
    "cum_funding",
    "cum_cost",
    "cum_run_rate",
    "gap",
]


def funding_runway(fact: pd.DataFrame, project: Project) -> tuple[pd.DataFrame, dict]:
    """Set cumulative cost against cumulative funding month by month, and find where it runs out.

    Two cost lines are compared with the funding of :func:`funding_by_month`: the report's own
    (actual through the as-of month, the forecast after it) and the **run rate**, the average
    total cost of the last ``[forecast] run_rate_months`` closed months (3 unless set) held every
    month after the as-of month. Open purchase orders are not cost and are not counted.

    Returns
    -------
    monthly : pandas.DataFrame
        :data:`RUNWAY_COLUMNS`. ``cum_run_rate`` is NaN before the as-of month, and ``gap`` is
        ``cum_cost − cum_funding`` where positive, else 0.
    summary : dict
        ``short_month``: the first month cumulative cost exceeds cumulative funding (``""`` when
        it never does); ``funded_through``: the month before it, else the project's last month;
        ``rr_short_month``: the same first month at the run rate; ``run_rate`` (USD a month) and
        ``run_rate_months``; ``funding_later``: funding available only after ``period_end``.
    """
    asof = project.as_of_ord
    m, later = funding_by_month(project)
    monthly = eac_rows(fact, asof).groupby("period_ord")["amount"].sum()
    monthly = monthly.reindex(m["period_ord"]).fillna(0.0)
    m["cum_cost"] = monthly.cumsum().round(2).values
    closed = int((m["period_ord"] <= asof).sum())
    n = min(project.run_rate_months, closed)
    rate = float(monthly.iloc[closed - n : closed].mean()) if n else 0.0
    spent = float(m["cum_cost"].iloc[closed - 1]) if closed else 0.0
    m["cum_run_rate"] = (spent + rate * (m["period_ord"] > asof).cumsum()).round(2)
    m.loc[m["period_ord"] < asof, "cum_run_rate"] = float("nan")
    m["gap"] = (m["cum_cost"] - m["cum_funding"]).clip(lower=0).round(2)

    def first_short(col):
        """Return the positions of the first month ``col`` exceeds the funding, or None."""
        short = (m[col] - m["cum_funding"]) > CENT
        return int(short.to_numpy().argmax()) if short.any() else None

    i, rr = first_short("cum_cost"), first_short("cum_run_rate")
    return m[RUNWAY_COLUMNS], dict(
        short_month="" if i is None else m["month"].iloc[i],
        funded_through=m["month"].iloc[-1] if i is None else (m["month"].iloc[i - 1] if i else ""),
        rr_short_month="" if rr is None else m["month"].iloc[rr],
        run_rate=round(rate, 2),
        run_rate_months=n,
        funding_later=later,
    )


def runway_notes(runway: pd.DataFrame, summary: dict) -> dict:
    """Return the runway in words, for the cost report: its tile, decision line and paragraph.

    Returns
    -------
    dict
        ``tile``: the *Funded through* tile's ``(value, note)``; ``decision``: the line for
        *Decisions requested*, ``""`` when the forecast stays within the funding; ``text``: the
        paragraph under F18.
    """
    short, rr = summary["short_month"], summary["rr_short_month"]
    through = summary["funded_through"]
    worst = runway.loc[runway["gap"].idxmax()]
    text = (
        f"At the forecast, cumulative cost passes the funding available in **{short}**."
        if short
        else f"At the forecast, the funding covers the cost through {through}, the last month."
    )
    text += (
        f" At the run rate (${summary['run_rate']:,.0f} a month, the average of the last "
        f"{summary['run_rate_months']} closed months), "
        + (f"it passes the funding in **{rr}**." if rr else "it stays within the funding.")
        + " Each `funding.csv` row counts from its `available_from` month, or from the first"
        " month of its fiscal year. Open purchase orders are not cost and are not counted."
    )
    if summary["funding_later"]:
        text += f" ${summary['funding_later']:,.0f} of funding arrives only after the last month."
    return dict(
        tile=(
            through or "not funded",
            (f"cost passes funding in {short}" if short else "the forecast stays within funding")
            + (f" · {rr} at the run rate" if rr else ""),
        ),
        decision=f"**Funding runway:** cumulative cost passes the funding available in "
        f"**{short}**; the largest gap is ${worst['gap']:,.0f} in {worst['month']} "
        "(section E, chart F18)."
        if short
        else "",
        text=text,
    )


VARIANCE_COLUMNS = ["wbs", "label", "period_ord", "month", "phase"]
VARIANCE_COLUMNS += ["cum_plan", "cum_cost", "variance", "budget", "variance_pct"]


def variance_by_month(fact: pd.DataFrame, project: Project) -> pd.DataFrame:
    """Cumulative variance against plan per work element (``report_in_t2`` depth) and month.

    The heat map F19's data. Cost is actual through the as-of month and the forecast after it, so
    the last month's variance is the variance at completion (9b − 9a).

    Returns
    -------
    pandas.DataFrame
        :data:`VARIANCE_COLUMNS`, in WBS code order, then month. ``label`` is the code and its
        title; ``variance`` is ``cum_plan − cum_cost`` (negative = over plan, the sign of VAC);
        ``budget`` is the element's 9b and ``variance_pct`` the variance as a percentage of it,
        NaN for an element with no budget.
    """
    asof = project.as_of_ord
    months = project.month_frame()
    cost, plan = eac_rows(fact, asof), fact[fact["kind"].eq("plan")]
    titles = dict(zip(fact["t2_wbs"], fact["t2_title"]))
    codes = sort_codes(set(cost["t2_wbs"]) | set(plan["t2_wbs"]))

    def cum(df, name):
        t = df.groupby(["t2_wbs", "period_ord"])["amount"].sum().unstack(fill_value=0.0)
        t = t.reindex(index=codes, columns=months["period_ord"], fill_value=0.0).cumsum(axis=1)
        return t.rename_axis(index="wbs").stack().round(2).rename(name)

    v = pd.concat([cum(plan, "cum_plan"), cum(cost, "cum_cost")], axis=1).reset_index()
    v = v.merge(months, on="period_ord")
    v["label"] = [f"{c} {titles.get(c, '')}".strip() for c in v["wbs"]]
    v["phase"] = ["history" if o <= asof else "forecast" for o in v["period_ord"]]
    v["variance"] = (v["cum_plan"] - v["cum_cost"]).round(2)
    v["budget"] = v.groupby("wbs", sort=False)["cum_plan"].transform("last")
    v["variance_pct"] = (100 * v["variance"] / v["budget"].where(v["budget"].abs() > CENT)).round(
        2
    )
    return v[VARIANCE_COLUMNS]
