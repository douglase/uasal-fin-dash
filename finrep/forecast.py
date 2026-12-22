# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Estimate-to-complete and plan rows (plan §6.1, §6.3, §3.11; milestones M5-M6).

Everything here returns ``fact_cost``-shaped rows so that the single long table stays the
only source for every report view (decision P2):

* ``kind='forecast'`` rows: labor (``labor_fcst``), non-labor (``nonlabor_fcst``), hardware
  from pdmbomgen (``hw_fcst``, see :mod:`finrep.pdmbom`) and indirect (``indirect_fcst``).
* ``kind='plan'`` rows: the frozen baseline (``baseline``) and *authorized* changes
  (``change``). ``planned = baseline + authorized changes``, never the forecast
  (NPR 9501.2 §3.5.1(7)).

Forecast rows at or before the as-of period are dropped with warning CHK13: actuals win.
"""

from __future__ import annotations

import pandas as pd

from finrep.config import Project, parse_month, period_ord

FORECAST_COLS = [
    "fiscal_year",
    "fiscal_period",
    "account",
    "object_code",
    "eoc",
    "wbs",
    "team",
    "person_key",
    "labor_category",
    "source",
    "kind",
    "amount",
    "fte",
    "hours",
    "spec",
    "description",
]


def _period_cols(df: pd.DataFrame, project: Project, col: str = "period") -> pd.DataFrame:
    ym = df[col].map(parse_month)
    fp = [project.cal_to_period(y, m) for y, m in ym]
    df["fiscal_year"] = [f[0] for f in fp]
    df["fiscal_period"] = [f[1] for f in fp]
    return df


def trailing_rates(fact: pd.DataFrame, as_of_ord: int, months: int = 3) -> pd.DataFrame:
    """Return the loaded $/FTE-month per person over the last ``months`` closed periods.

    This is ``labor_rate_method = trailing_3mo``.

    Parameters
    ----------
    fact : pandas.DataFrame
        Actuals with ``person_key``, ``salary_or_ere``, ``amount``, ``fte``, ``period_ord``.
    as_of_ord : int
    months : int, optional

    Returns
    -------
    pandas.DataFrame
        Index ``person_key``; columns ``salary_rate`` (salary $ per FTE-month) and ``fringe_rate``
        (ERE $ / salary $). People with zero charged FTE in the window are omitted.
    """
    lab = fact[(fact["kind"] == "actual") & fact["person_key"].ne("") & fact["person_key"].notna()]
    ords = sorted(lab["period_ord"].unique())
    window = [o for o in ords if o <= as_of_ord][-months:]
    w = lab[lab["period_ord"].isin(window)]
    sal = (
        w[w["salary_or_ere"].eq("SALARY")]
        .groupby("person_key")
        .agg(usd=("amount", "sum"), fte=("fte", "sum"))
    )
    ere = w[w["salary_or_ere"].eq("ERE")].groupby("person_key")["amount"].sum()
    sal = sal[sal["fte"] > 0]
    out = pd.DataFrame({"salary_rate": (sal["usd"] / sal["fte"]).round(2)})
    out["fringe_rate"] = (ere.reindex(out.index).fillna(0.0) / sal["usd"]).round(4)
    return out


def labor_etc(
    project: Project, fact_actuals: pd.DataFrame, salt_fn=None
) -> tuple[pd.DataFrame, dict]:
    """Labor ETC: ``cost = fte x monthly rate`` per ``labor_forecast`` row after the as-of month.

    Named people use their trailing three-month actual rate when they have one (warning CHK11
    lists those that fell back to the ``rates`` table); to-be-hired IDs (``TBH-*``) always use
    ``rates`` by ``labor_category`` and fiscal year. Fringe is added as separate ``FRINGE``
    rows at the matching fringe rate.

    Parameters
    ----------
    project : Project
    fact_actuals : pandas.DataFrame
        ``fact_cost`` actuals (for trailing rates).
    salt_fn : callable, optional
        ``person_id -> person_key`` (the ledger adapter's hash); identity when omitted.

    Returns
    -------
    rows : pandas.DataFrame
        Forecast rows (``source='labor_fcst'``) with ``fte`` on salary rows.
    warnings : dict
        ``CHK11`` (rate fallback) and ``CHK13`` (forecast rows in closed periods, ignored).
    """
    lf = project.table("labor_forecast").copy()
    warn: dict[str, pd.DataFrame] = {}
    if not len(lf):
        return pd.DataFrame(columns=FORECAST_COLS), warn
    lf = _period_cols(lf, project)
    lf["period_ord"] = lf["fiscal_year"] * 100 + lf["fiscal_period"]
    lf["fte"] = pd.to_numeric(lf["fte"]).astype(float)
    closed = lf["period_ord"] <= project.as_of_ord
    warn["CHK13"] = lf.loc[closed, ["person_id", "period", "fte"]]
    lf = lf[~closed & (lf["fte"] > 0)].copy()
    rates = project.table("rates").copy()
    rates["fiscal_year"] = rates["fiscal_year"].astype(int)
    rates["monthly_loaded_rate"] = pd.to_numeric(rates["monthly_loaded_rate"]).astype(float)
    rates["fringe_rate"] = pd.to_numeric(rates["fringe_rate"]).astype(float)
    ridx = rates.set_index(["labor_category", "fiscal_year"])
    key = (lambda pid: pid) if salt_fn is None else salt_fn
    lf["person_key"] = lf["person_id"].map(key)
    trail = trailing_rates(fact_actuals, project.as_of_ord)
    acct = project.table("accounts")
    labor_account = acct.iloc[0]["account"] if len(acct) else ""
    tm = project.table("team_map")
    acct_by_person = {}
    if len(tm) and "account" in tm.columns:
        acct_by_person = dict(zip(tm["person_id"], tm["account"]))

    rows, fallback = [], []
    for _, r in lf.iterrows():
        pk = r["person_key"]
        if pk in trail.index and not str(r["person_id"]).upper().startswith("TBH"):
            rate, fr = trail.loc[pk, "salary_rate"], trail.loc[pk, "fringe_rate"]
        else:
            k = (r["labor_category"], int(r["fiscal_year"]))
            if k not in ridx.index:
                k2 = (r["labor_category"], int(ridx.reset_index()["fiscal_year"].max()))
                if k2 not in ridx.index:
                    raise KeyError(f"no rate for {r['labor_category']} FY{r['fiscal_year']}")
                k = k2
            rate, fr = float(ridx.loc[k, "monthly_loaded_rate"]), float(ridx.loc[k, "fringe_rate"])
            fallback.append(
                dict(
                    person_id=r["person_id"],
                    labor_category=r["labor_category"],
                    period=r["period"],
                )
            )
        sal = round(rate * r["fte"], 2)
        base = dict(
            fiscal_year=int(r["fiscal_year"]),
            fiscal_period=int(r["fiscal_period"]),
            account=acct_by_person.get(r["person_id"], labor_account),
            wbs=r["wbs"],
            team=r["team"],
            person_key=pk,
            labor_category=r["labor_category"],
            source="labor_fcst",
            kind="forecast",
            spec="",
            description=r.get("note", ""),
        )
        rows.append(
            base
            | dict(
                object_code="",
                eoc="LABOR_DIRECT",
                amount=sal,
                fte=float(r["fte"]),
                hours=round(float(r["fte"]) * 2080 / 12, 2),
            )
        )
        rows.append(
            base
            | dict(object_code="", eoc="FRINGE", amount=round(sal * fr, 2), fte=0.0, hours=0.0)
        )
    warn["CHK11"] = pd.DataFrame(fallback)
    return pd.DataFrame(rows, columns=FORECAST_COLS), warn


def run_rate_window(project: Project) -> list[tuple[int, int]]:
    """Return the closed months the run rate averages.

    The last ``[forecast] run_rate_months`` project months up to the as-of month.
    """
    closed = [p for p in project.months() if period_ord(*p) <= project.as_of_ord]
    return closed[-project.run_rate_months :]


def labor_run_rate(
    project: Project, fact_actuals: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Labor ETC as the run rate: the last closed months' average labor, monthly to ``period_end``.

    Used instead of :func:`labor_etc` when ``[forecast] labor = "run_rate"``;
    ``labor_forecast.csv``
    and ``rates.csv`` are then not used for the forecast (check CHK32 gives the detailed total for
    comparison when they rate). Every payroll line in the window (salary and ERE, each
    on the account, WBS, team and labor category it was booked to, split people included) is
    summed and divided by the number of months in the window, so a month with no charges counts as
    zero, and someone paid in only part of the window carries on at that share; that average is
    repeated in each month after the as-of through ``period_end``. FTE and
    hours are averaged the same way, so the workforce forecast (T4) holds too. Indirect cost is
    applied afterwards by :func:`indirect_etc`, as for the detailed forecast.

    Parameters
    ----------
    project : Project
        ``[forecast] run_rate_months`` (default 3), ``as_of`` and ``period_end``.
    fact_actuals : pandas.DataFrame
        ``fact_cost`` actuals; labor is the rows with a ``person_key``.

    Returns
    -------
    rows : pandas.DataFrame
        Forecast rows (``source='labor_fcst'``), one per person, account, WBS, element of cost
        and month to come, with the run rate's ``amount``, ``fte`` and ``hours``.
    window : pandas.DataFrame
        The averaged months: ``month``, ``labor`` (``LABOR_DIRECT``), ``fringe`` (``FRINGE``
        and any other element of cost on payroll lines), ``fte``: the receipt for check CHK32.
    """
    window = run_rate_window(project)
    ords = [period_ord(*p) for p in window]
    lab = fact_actuals[
        fact_actuals["kind"].eq("actual")
        & fact_actuals["person_key"].fillna("").ne("")
        & fact_actuals["period_ord"].isin(ords)
    ]
    by_month = (
        lab.assign(_lab=lab["eoc"].eq("LABOR_DIRECT"))
        .groupby(["period_ord", "_lab"])["amount"]
        .sum()
    )
    receipt = pd.DataFrame(
        {
            "month": [project.month_label(*p) for p in window],
            "labor": [round(float(by_month.get((o, True), 0.0)), 2) for o in ords],
            "fringe": [round(float(by_month.get((o, False), 0.0)), 2) for o in ords],
            "fte": [round(float(lab.loc[lab["period_ord"].eq(o), "fte"].sum()), 2) for o in ords],
        }
    )
    future = [p for p in project.months() if period_ord(*p) > project.as_of_ord]
    if not len(lab) or not future or not ords:
        return pd.DataFrame(columns=FORECAST_COLS), receipt
    keys = ["account", "wbs", "team", "person_key", "labor_category", "eoc"]
    avg = lab.groupby(keys, as_index=False, dropna=False)[["amount", "fte", "hours"]].sum()
    n = len(ords)
    avg["amount"], avg["fte"], avg["hours"] = (
        (avg["amount"] / n).round(2),
        (avg["fte"] / n).round(4),
        (avg["hours"] / n).round(2),
    )
    avg = avg[avg["amount"].ne(0) | avg["fte"].ne(0)]
    note = f"run rate: average of {receipt['month'].iloc[0]}–{receipt['month'].iloc[-1]}"
    rows = [
        dict(r, fiscal_year=fy, fiscal_period=fp)
        for fy, fp in future
        for r in avg.to_dict("records")
    ]
    out = pd.DataFrame(rows)
    out["object_code"], out["source"], out["kind"], out["spec"], out["description"] = (
        "",
        "labor_fcst",
        "forecast",
        "",
        note,
    )
    return out.reindex(columns=FORECAST_COLS), receipt


def nonlabor_etc(project: Project) -> tuple[pd.DataFrame, dict]:
    """Non-labor ETC rows as entered in ``nonlabor_forecast`` (travel, services, materials...)."""
    nl = project.table("nonlabor_forecast").copy()
    warn: dict[str, pd.DataFrame] = {}
    if not len(nl):
        return pd.DataFrame(columns=FORECAST_COLS), warn
    nl = _period_cols(nl, project)
    nl["period_ord"] = nl["fiscal_year"] * 100 + nl["fiscal_period"]
    nl["amount"] = pd.to_numeric(nl["amount"]).astype(float).round(2)
    closed = nl["period_ord"] <= project.as_of_ord
    warn["CHK13_nonlabor"] = nl.loc[closed, ["wbs", "eoc", "period", "amount"]]
    nl = nl[~closed]
    acct = project.table("accounts")
    out = pd.DataFrame(
        dict(
            fiscal_year=nl["fiscal_year"],
            fiscal_period=nl["fiscal_period"],
            account=acct.iloc[0]["account"] if len(acct) else "",
            object_code="",
            eoc=nl["eoc"],
            wbs=nl["wbs"],
            team="",
            person_key="",
            labor_category="",
            source="nonlabor_fcst",
            kind="forecast",
            amount=nl["amount"],
            fte=0.0,
            hours=0.0,
            spec="",
            description=nl.get("note", ""),
        )
    )
    return out.reindex(columns=FORECAST_COLS), warn


def indirect_etc(project: Project, direct: pd.DataFrame) -> pd.DataFrame:
    """Apply each ``[[indirect]]`` rate to the forecast rows in its base, per WBS and period.

    Parameters
    ----------
    project : Project
        ``[[indirect]]`` entries: ``object_code, name, rate, base`` (list of EOCs).
    direct : pandas.DataFrame
        Forecast rows (labor, non-labor, hardware) to apply the rates to.

    Returns
    -------
    pandas.DataFrame
        ``INDIRECT`` forecast rows (``source='indirect_fcst'``), one per (rate, WBS, period).
    """
    rows = []
    if not len(direct):
        return pd.DataFrame(columns=FORECAST_COLS)
    for ind in project.indirect:
        base = direct[direct["eoc"].isin(ind["base"])]
        g = base.groupby(["fiscal_year", "fiscal_period", "account", "wbs"], as_index=False)[
            "amount"
        ].sum()
        for _, r in g.iterrows():
            rows.append(
                dict(
                    fiscal_year=int(r["fiscal_year"]),
                    fiscal_period=int(r["fiscal_period"]),
                    account=r["account"],
                    object_code=str(ind["object_code"]),
                    eoc="INDIRECT",
                    wbs=r["wbs"],
                    team="",
                    person_key="",
                    labor_category="",
                    source="indirect_fcst",
                    kind="forecast",
                    amount=round(float(r["amount"]) * float(ind["rate"]), 2),
                    fte=0.0,
                    hours=0.0,
                    spec="",
                    description=f"{ind['name']} {ind['rate']:.0%}",
                )
            )
    return pd.DataFrame(rows, columns=FORECAST_COLS)


def plan_rows(project: Project) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Baseline plus *authorized* changes as ``kind='plan'`` rows, and the full changes log.

    Returns
    -------
    plan : pandas.DataFrame
        ``source='baseline'`` rows from ``baseline.csv`` and ``source='change'`` rows for
        changes with ``status == 'authorized'``.
    changes : pandas.DataFrame
        Every change row with ``fiscal_year``/``fiscal_period`` and a numeric ``delta``
        (for T7: negotiated and under-consideration changes are listed, not planned).
    """
    bl = project.table("baseline").copy()
    acct = project.table("accounts")
    a0 = acct.iloc[0]["account"] if len(acct) else ""
    parts = []
    if len(bl):
        bl = _period_cols(bl, project)
        bl["amount"] = pd.to_numeric(bl["amount"]).astype(float).round(2)
        parts.append(
            pd.DataFrame(
                dict(
                    fiscal_year=bl["fiscal_year"],
                    fiscal_period=bl["fiscal_period"],
                    account=a0,
                    object_code="",
                    eoc=bl["eoc"],
                    wbs=bl["wbs"],
                    team="",
                    person_key="",
                    labor_category="",
                    source="baseline",
                    kind="plan",
                    amount=bl["amount"],
                    fte=0.0,
                    hours=0.0,
                    spec="",
                    description="baseline",
                )
            )
        )
    ch = project.table("changes").copy()
    if len(ch):
        ch = _period_cols(ch, project)
        ch["delta"] = pd.to_numeric(ch["delta"]).astype(float).round(2)
        auth = ch[ch["status"].eq("authorized")]
        parts.append(
            pd.DataFrame(
                dict(
                    fiscal_year=auth["fiscal_year"],
                    fiscal_period=auth["fiscal_period"],
                    account=a0,
                    object_code="",
                    eoc=auth["eoc"],
                    wbs=auth["wbs"],
                    team="",
                    person_key="",
                    labor_category="",
                    source="change",
                    kind="plan",
                    amount=auth["delta"],
                    fte=0.0,
                    hours=0.0,
                    spec="",
                    description=auth["change_id"],
                )
            )
        )
    plan = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=FORECAST_COLS)
    return plan.reindex(columns=FORECAST_COLS), ch


def funding_by_fy(project: Project) -> pd.DataFrame:
    """``funding.csv`` with numeric ``amount_available`` summed per fiscal year."""
    f = project.table("funding").copy()
    if not len(f):
        return pd.DataFrame(columns=["fiscal_year", "amount_available"])
    f["fiscal_year"] = f["fiscal_year"].astype(int)
    f["amount_available"] = pd.to_numeric(f["amount_available"]).astype(float)
    return f.groupby("fiscal_year", as_index=False)["amount_available"].sum()
