# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""The reserve, and the liens and threats against it (decision P85).

The terms are NASA's. The NASA Project Planning and Control Handbook (NASA/SP-2016-3424, section
3.3.2.2, the outputs of the Resource Management function) defines them, with UFE (unallocated
future expenses) NASA's name for the reserve a project holds:

    UFE, Liens, and Threats Trends: A comparison of available UFE versus the risk list, often
    described in terms of threats, liens, and sometimes, encumbrances. A threat is a risk that
    might be realized and needs to be watched. A lien is a threat that is likely to be realized
    or has been realized and may require additional funding or use of UFE. A lien identifies a
    specific task, a justification, and a cost and schedule impact. Encumbrance is the process by
    which a hold against UFE is made. The money has not necessarily been moved yet to the account
    that created the need, but the hold has been placed. Encumbrance is a monetary amount
    associated with a lien. Trend data is useful on these measures.

finrep follows that definition column for column. ``liens.csv`` is the list: each row is a
``lien`` or a ``threat`` with a work element, a ``task``, a ``justification``, a ``cost`` and a
schedule impact (``schedule_days``); a lien may carry an ``encumbered`` amount, the hold placed
against the reserve. ``[reserve] amount`` is the available reserve. :func:`status` makes the
comparison, the history (:mod:`finrep.history`) keeps it per report for the trend, and check
CHK34 warns when the holds exceed the reserve or leave less than ``[reserve] guideline_pct`` of the
cost to go.

Liens and threats never enter the estimate at completion (9a): that comes from the forecast files
and the hardware budget, and a lien that is realized is entered there and closed here.
"""

from __future__ import annotations

import pandas as pd

from finrep.checks import CENT, CheckResult
from finrep.config import Project, parse_month, period_ord

#: Columns of :func:`open_items`.
COLUMNS = ["id", "kind", "wbs", "task", "justification", "cost", "schedule_days", "encumbered"]


def _month_ord(project: Project, value: str) -> int:
    return period_ord(*project.cal_to_period(*parse_month(value)))


def open_items(project: Project) -> pd.DataFrame:
    """Return the liens and threats open at the as-of month, liens first, largest first.

    A row is open from its ``opened`` month until the month before ``closed`` (blank: still open).

    Returns
    -------
    pandas.DataFrame
        :data:`COLUMNS`, with ``cost``, ``schedule_days`` and ``encumbered`` numeric (0 when
        blank), plus ``opened`` and ``note`` as entered.
    """
    t = project.table("liens").copy()
    for col in ("schedule_days", "encumbered", "closed", "note"):
        if col not in t.columns:
            t[col] = ""
    for col in ("cost", "schedule_days", "encumbered"):
        t[col] = pd.to_numeric(t[col], errors="coerce").fillna(0.0)
    asof = project.as_of_ord
    opened = t["opened"].map(lambda v: _month_ord(project, v))
    closed = t["closed"].str.strip().map(lambda v: _month_ord(project, v) if v else asof + 1)
    t = t[(opened <= asof) & (closed > asof)]
    t = t.sort_values(["kind", "cost"], ascending=[True, False], kind="stable")
    return t[[*COLUMNS, "opened", "note"]].reset_index(drop=True)


def status(project: Project, eac: float, actual: float) -> dict:
    """Compare the available reserve with the open liens and threats.

    Parameters
    ----------
    project : Project
    eac, actual : float
        The estimate at completion (9a) and the cumulative actual (7c).

    Returns
    -------
    dict
        ``reserve`` (``[reserve] amount``), ``liens`` and ``threats`` (the cost of the open
        ones), ``encumbered`` (the holds placed for liens), ``unencumbered`` (reserve −
        encumbered), ``cost_to_go`` (9a − 7c), ``unencumbered_pct`` (of the cost to go; NaN when
        nothing is left to spend), ``guideline_pct``, and ``eac_with_liens`` (9a + liens: what the
        project costs if every open lien is realized in full).
    """
    items = open_items(project)
    lien = items["kind"].eq("lien")
    r = project.reserve
    held = float(items.loc[lien, "encumbered"].sum())
    to_go = float(eac - actual)
    free = r["amount"] - held
    return dict(
        reserve=r["amount"],
        liens=float(items.loc[lien, "cost"].sum()),
        encumbered=held,
        threats=float(items.loc[~lien, "cost"].sum()),
        unencumbered=round(free, 2),
        cost_to_go=round(to_go, 2),
        unencumbered_pct=round(100 * free / to_go, 1) if to_go > CENT else float("nan"),
        guideline_pct=r["guideline_pct"],
        eac_with_liens=round(float(eac) + float(items.loc[lien, "cost"].sum()), 2),
    )


def findings(s: dict) -> list[str]:
    """Return what :func:`status` gives cause to act on, one sentence each (empty: nothing)."""
    out = []
    if s["encumbered"] > s["reserve"] + CENT:
        out.append(
            f"the holds placed for liens (${s['encumbered']:,.0f}) exceed the reserve "
            f"(${s['reserve']:,.0f})"
        )
    elif s["liens"] > s["reserve"] + CENT:
        out.append(
            f"the open liens (${s['liens']:,.0f}) exceed the reserve (${s['reserve']:,.0f})"
        )
    if s["reserve"] > 0 and s["unencumbered_pct"] < s["guideline_pct"]:
        out.append(
            f"the unencumbered reserve (${s['unencumbered']:,.0f}) is "
            f"{s['unencumbered_pct']:.0f}% of the cost to go, under the "
            f"{s['guideline_pct']:.0f}% guideline"
        )
    return out


def check(project: Project, s: dict) -> CheckResult:
    """CHK34: the reserve against its liens; WARN on any of :func:`findings`."""
    found = findings(s)
    items = open_items(project)
    summary = "; ".join(found) or (
        f"reserve ${s['reserve']:,.0f}; open liens ${s['liens']:,.0f} "
        f"(${s['encumbered']:,.0f} encumbered); threats ${s['threats']:,.0f}"
    )
    return CheckResult(
        "CHK34",
        "CHK34",
        "Reserve against open liens and threats",
        "WARN" if found else "INFO",
        summary,
        items[["id", "kind", "wbs", "task", "cost", "schedule_days", "encumbered"]],
    )


def sentence(s: dict, budget: float) -> str:
    """Return :func:`status` in words for the cost report: the reserve, the holds, what is left."""
    share = (
        ""
        if s["unencumbered_pct"] != s["unencumbered_pct"]
        else f", {s['unencumbered_pct']:.0f}% of the ${s['cost_to_go']:,.0f} still to go "
        f"(guideline: {s['guideline_pct']:.0f}%)"
    )
    return (
        f"Reserve ${s['reserve']:,.0f}, of which ${s['encumbered']:,.0f} is encumbered for liens, "
        f"leaving **${s['unencumbered']:,.0f} unencumbered**{share}. If every open lien is "
        f"realized in full, the project costs ${s['eac_with_liens']:,.0f} against a budget of "
        f"${budget:,.0f}."
    )
