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

from finrep.config import Project, parse_month, period_ord
from finrep.ledger import open_po_lines
from finrep.model import columns_533, sort_codes, time_phased, variances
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


def workforce(fact: pd.DataFrame, project: Project) -> pd.DataFrame:
    """Long workforce table by team and month: headcount, FTE-months and labor $.

    History and forecast.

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
    a = fact[fact["kind"].eq("actual") & (fact["period_ord"] <= project.as_of_ord)]
    f = fact[fact["kind"].eq("forecast") & (fact["period_ord"] > project.as_of_ord)]
    return pd.concat([a, f]).groupby("report_fy")["amount"].sum().round(2)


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
    months = pd.DataFrame(
        [(fy * 100 + fp, project.month_label(fy, fp)) for fy, fp in project.months()],
        columns=["period_ord", "month"],
    )

    def g(k):
        return fact[fact["kind"].eq(k)].groupby("period_ord")["amount"].sum()

    m = months.set_index("period_ord")
    asof = project.as_of_ord
    for name, eocs in (
        ("cum_labor", LABOR_EOCS),
        ("cum_hardware", HARDWARE_EOCS),
        ("cum_indirect", INDIRECT_EOCS),
        ("cum_travel", TRAVEL_EOCS),
        ("cum_other", OTHER_EOCS),
    ):
        sub = fact[
            fact["eoc"].isin(eocs)
            & (
                (fact["kind"].eq("actual") & (fact["period_ord"] <= asof))
                | (fact["kind"].eq("forecast") & (fact["period_ord"] > asof))
            )
        ]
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
    months = pd.DataFrame(
        [(fy * 100 + fp, project.month_label(fy, fp)) for fy, fp in project.months()],
        columns=["period_ord", "month"],
    )
    asof = project.as_of_ord
    f = fact[
        (fact["kind"].eq("actual") & (fact["period_ord"] <= asof))
        | (fact["kind"].eq("forecast") & (fact["period_ord"] > asof))
    ]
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


def _part_of(eoc: pd.Series) -> pd.Series:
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
    f = fact.assign(part=_part_of(fact["eoc"]))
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
    a["part"] = _part_of(a["eoc"])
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


def funding_by_month(project: Project) -> pd.DataFrame:
    """Return the funding available, by the month each ``funding.csv`` row becomes available.

    A row lands in its ``available_from`` month (``YYYY-MM``, an optional column) or, without
    one, in the first month of its reporting fiscal year. A row available before ``period_start``
    lands in the first month; one available after ``period_end`` is left out and counted.

    Returns
    -------
    pandas.DataFrame
        ``period_ord, month, funding, cum_funding`` for every month of the project. The frame's
        ``attrs["later"]`` is the funding that becomes available after ``period_end``.
    """
    months = project.months()
    ords = [fy * 100 + fp for fy, fp in months]
    first_of_fy: dict[int, int] = {}
    for (fy, fp), o in zip(months, ords):
        first_of_fy.setdefault(project.report_fy(fy, fp), o)
    out = pd.DataFrame(
        {"period_ord": ords, "month": [project.month_label(fy, fp) for fy, fp in months]}
    )
    landed = dict.fromkeys(ords, 0.0)
    later = 0.0
    f = project.table("funding")
    for _, r in f.iterrows():
        amount = float(pd.to_numeric(r["amount_available"], errors="coerce"))
        if amount != amount:
            continue
        when = str(r.get("available_from", "") or "").strip()
        if when:
            y, m = parse_month(when)
            o = period_ord(*project.cal_to_period(y, m))
        else:
            fy = int(r["fiscal_year"])
            o = first_of_fy.get(fy, ords[0] if fy < min(first_of_fy) else ords[-1] + 1)
        if o > ords[-1]:
            later += amount
        else:
            landed[max(o, ords[0])] += amount
    out["funding"] = [round(landed[o], 2) for o in ords]
    out["cum_funding"] = out["funding"].cumsum().round(2)
    out.attrs["later"] = round(later, 2)
    return out


def funding_runway(fact: pd.DataFrame, project: Project) -> tuple[pd.DataFrame, dict]:
    """Set cumulative cost against cumulative funding month by month, and find where it runs out.

    Two cost lines are compared with the funding of :func:`funding_by_month`: the report's own
    (actual through the as-of month, the forecast after it) and the **run rate**, the average
    total cost of the last ``[forecast] run_rate_months`` closed months (3 unless set) held every
    month after the as-of month. Open purchase orders are not cost and are not counted.

    Returns
    -------
    monthly : pandas.DataFrame
        ``period_ord, month, phase, funding, cum_funding, cum_cost, cum_run_rate, gap``;
        ``cum_run_rate`` is NaN before the as-of month, and ``gap`` is ``cum_cost − cum_funding``
        where positive, else 0.
    summary : dict
        ``funding`` (available within the project's months), ``funding_later`` (after
        ``period_end``), ``run_rate`` (USD per month) and ``run_rate_months``; for the forecast,
        ``short_month`` (the first month cumulative cost exceeds cumulative funding, or ``""``),
        ``short_ord``, ``funded_through`` (the month before it, or the last month of the
        project), ``max_gap`` and ``max_gap_month``; for the run rate, ``rr_short_month``,
        ``rr_short_ord`` and ``rr_funded_through``; ``months_left`` is the number of months after
        the as-of month before the forecast runs out (None when it never does).
    """
    asof = project.as_of_ord
    m = funding_by_month(project)
    later = m.attrs["later"]
    cost = fact[
        (fact["kind"].eq("actual") & (fact["period_ord"] <= asof))
        | (fact["kind"].eq("forecast") & (fact["period_ord"] > asof))
    ]
    monthly = cost.groupby("period_ord")["amount"].sum().reindex(m["period_ord"]).fillna(0.0)
    m["phase"] = ["history" if o <= asof else "forecast" for o in m["period_ord"]]
    m["cum_cost"] = monthly.cumsum().round(2).values
    closed = m[m["period_ord"] <= asof]
    n = min(project.run_rate_months, len(closed))
    rate = float(monthly.values[len(closed) - n : len(closed)].mean()) if n else 0.0
    spent = float(closed["cum_cost"].iloc[-1]) if len(closed) else 0.0
    ahead = (m["period_ord"] > asof).cumsum()
    m["cum_run_rate"] = (spent + rate * ahead).round(2)
    m.loc[m["period_ord"] < asof, "cum_run_rate"] = float("nan")
    m["gap"] = (m["cum_cost"] - m["cum_funding"]).clip(lower=0).round(2)
    last = m["month"].iloc[-1]

    def first_short(col):
        s = m[(m[col] - m["cum_funding"]) > 0.005]
        if not len(s):
            return "", 0, last
        i = s.index[0]
        return m.loc[i, "month"], int(m.loc[i, "period_ord"]), (m.loc[i - 1, "month"] if i else "")

    short, short_ord, through = first_short("cum_cost")
    rr_short, rr_ord, rr_through = first_short("cum_run_rate")
    worst = m.loc[m["gap"].idxmax()]
    summary = dict(
        funding=float(m["funding"].sum().round(2)),
        funding_later=later,
        run_rate=round(rate, 2),
        run_rate_months=n,
        short_month=short,
        short_ord=short_ord,
        funded_through=through,
        max_gap=float(worst["gap"]),
        max_gap_month=worst["month"] if worst["gap"] > 0 else "",
        rr_short_month=rr_short,
        rr_short_ord=rr_ord,
        rr_funded_through=rr_through,
        months_left=int(((m["period_ord"] > asof) & (m["period_ord"] < short_ord)).sum())
        if short_ord
        else None,
    )
    return m[
        [
            "period_ord",
            "month",
            "phase",
            "funding",
            "cum_funding",
            "cum_cost",
            "cum_run_rate",
            "gap",
        ]
    ], summary


def variance_by_month(fact: pd.DataFrame, project: Project) -> pd.DataFrame:
    """Cumulative variance against plan per work element (``report_in_t2`` depth) and month.

    The heat map F19's data. Cost is actual through the as-of month and the forecast after it, so
    the last month's variance is the variance at completion (9b − 9a).

    Returns
    -------
    pandas.DataFrame
        ``wbs, title, label, period_ord, month, phase, cum_plan, cum_cost, variance, budget,
        variance_pct`` in WBS code order, then month. ``variance`` is ``cum_plan − cum_cost``
        (negative = over plan, the sign of VAC); ``budget`` is the element's 9b and
        ``variance_pct`` the variance as a percentage of it, NaN for an element with no budget.
    """
    asof = project.as_of_ord
    months = pd.DataFrame(
        [(fy * 100 + fp, project.month_label(fy, fp)) for fy, fp in project.months()],
        columns=["period_ord", "month"],
    )
    cost = fact[
        (fact["kind"].eq("actual") & (fact["period_ord"] <= asof))
        | (fact["kind"].eq("forecast") & (fact["period_ord"] > asof))
    ]
    plan = fact[fact["kind"].eq("plan")]
    titles = dict(zip(fact["t2_wbs"], fact["t2_title"]))
    codes = sort_codes(set(cost["t2_wbs"]) | set(plan["t2_wbs"]))

    def cum(df):
        t = df.groupby(["t2_wbs", "period_ord"])["amount"].sum().unstack(fill_value=0.0)
        t = t.reindex(index=codes, columns=months["period_ord"], fill_value=0.0)
        return t.cumsum(axis=1)

    cum_plan, cum_cost = cum(plan), cum(cost)
    out = []
    for code in codes:
        d = months.assign(
            wbs=code,
            title=titles.get(code, ""),
            cum_plan=cum_plan.loc[code].values.round(2),
            cum_cost=cum_cost.loc[code].values.round(2),
        )
        d["budget"] = round(float(cum_plan.loc[code].iloc[-1]), 2)
        out.append(d)
    v = pd.concat(out, ignore_index=True)
    v["label"] = (v["wbs"] + " " + v["title"]).str.strip()
    v["phase"] = ["history" if o <= asof else "forecast" for o in v["period_ord"]]
    v["variance"] = (v["cum_plan"] - v["cum_cost"]).round(2)
    v["variance_pct"] = (100 * v["variance"] / v["budget"].where(v["budget"].abs() > 0.005)).round(
        2
    )
    return v[
        [
            "wbs",
            "title",
            "label",
            "period_ord",
            "month",
            "phase",
            "cum_plan",
            "cum_cost",
            "variance",
            "budget",
            "variance_pct",
        ]
    ]
