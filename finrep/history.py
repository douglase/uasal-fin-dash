# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""The report history: what each month's report said, kept so the next one can compare.

A build overwrites ``out/``, so nothing in it remembers last month's estimate at completion. With
``[paths] history`` set, ``finrep build -c`` also writes one small snapshot per report month,
``<history>/<YYYY-MM>.csv``, into the project (the data repository), where it is committed like
any other input (decision P81). A report reads the snapshots of earlier months from there and
makes the current month's from ``out/``, so a rebuild of the current month never compares a
report with itself.

A snapshot holds only aggregates the reports already publish: the project totals, the NF 533
columns 9a and 9b per work element at the ``report_in_t2`` depth, and the monthly cost by part
of cost (the five curves of F1), actual through the as-of month and forecast after it. It has no
person key, no team and no timestamp: building the same inputs twice writes the same bytes.

From two snapshots, :func:`bridge` splits the change in the estimate at completion (9a) exactly
into three causes per part of cost:

* **closed months**: what was spent in the months closed since the earlier report, less what that
  report forecast for those months;
* **remaining forecast**: the forecast for the months still ahead, less the earlier report's
  forecast for the same months;
* **earlier months restated**: changes to months the earlier report had already closed (transfers
  and corrections posted since).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from finrep import reserve
from finrep.checks import CENT
from finrep.config import Project
from finrep.model import columns_533, eac_rows, sort_codes
from finrep.tables import PARTS, part_of, signed_usd

#: Columns of a snapshot file. ``period_ord`` is 0 on rows that are not monthly.
COLUMNS = ["as_of_ord", "table", "key", "period_ord", "kind", "amount"]
#: ``key`` values of the ``total`` rows: budget (9b), estimate at completion (9a), cumulative
#: actual (7c), unfilled orders (10) and the funding available over the whole project.
TOTALS = ("budget", "eac", "actual", "open", "funding")
#: Further ``total`` keys: the reserve and the open liens and threats
#: (:func:`finrep.reserve.status`).
RESERVE = ("reserve", "liens", "encumbered", "threats")
#: The shares of trials at which a snapshot keeps the cost-risk distribution of 9a (``risk`` rows).
QUANTILES = (0.01, *[round(0.05 * i, 2) for i in range(1, 20)], 0.99)
#: The three causes :func:`bridge` splits a change in the estimate at completion into.
CAUSES = ("closed months", "remaining forecast", "earlier months restated")


def history_dir(project: Project) -> Path | None:
    """Return the folder ``[paths] history`` names, or None when the project keeps no history."""
    return project.path("history") if project.has("history") else None


def _label(project: Project, as_of_ord: int) -> str:
    return project.month_label(as_of_ord // 100, as_of_ord % 100)


def _file_name(project: Project, as_of_ord: int) -> str:
    y, m = project.period_to_cal(as_of_ord // 100, as_of_ord % 100)
    return f"{y:04d}-{m:02d}.csv"


def _months(hist: pd.DataFrame, as_of_ord: int) -> pd.DataFrame:
    """Return one report's ``month`` rows as ``key, period_ord, amount``."""
    m = hist[hist["table"].eq("month") & hist["as_of_ord"].eq(as_of_ord)]
    return m.groupby(["key", "period_ord"])["amount"].sum().rename("amount").reset_index()


def _risk_rows(fact: pd.DataFrame, project: Project, hw: pd.DataFrame) -> list[tuple]:
    """Return the ``risk`` rows: 9a at each of :data:`QUANTILES`, in whole dollars.

    Empty when the Monte Carlo engine (pdmbomgen) is not installed or ``[risk]`` is not valid:
    the cost-risk report says so itself, and the build goes on without the rows.
    """
    from finrep import risk

    try:
        eac = risk.eac_risk(fact, project, hw).eac
    except (ImportError, ValueError):
        return []
    values = pd.Series(eac).quantile(list(QUANTILES)).round(0)
    return [("risk", f"{q:.2f}", 0, "", float(v)) for q, v in values.items()]


def snapshot(fact: pd.DataFrame, project: Project, hw: pd.DataFrame | None = None) -> pd.DataFrame:
    """Return this report's snapshot: totals, 9a and 9b per work element, monthly cost by part.

    Parameters
    ----------
    fact : pandas.DataFrame
        The assembled ``fact_cost`` (with the roll-up columns).
    project : Project
    hw : pandas.DataFrame, optional
        The hardware status (``out/hardware.csv``). With it, the snapshot also keeps the
        cost-risk distribution of the estimate at completion, as ``risk`` rows.

    Returns
    -------
    pandas.DataFrame
        :data:`COLUMNS`. ``table`` is ``total`` (``key`` in :data:`TOTALS` and :data:`RESERVE`),
        ``risk`` (``key`` a share of trials from :data:`QUANTILES`, the amount 9a there), ``wbs``
        (``key`` a ``report_in_t2`` code, ``kind`` ``9a`` or ``9b``) or ``month`` (``key`` a
        part of cost, ``kind`` ``actual`` through the as-of month and ``forecast`` after it).
        The ``month`` rows add to the estimate at completion, and so do the ``9a`` rows.
    """
    asof = project.as_of_ord
    rows = []
    t2 = columns_533(fact, project, "t2_wbs")
    tot = t2.loc["TOTAL"]
    funding = pd.to_numeric(project.table("funding")["amount_available"], errors="coerce").sum()
    for key, value in zip(TOTALS, (tot["9b"], tot["9a"], tot["7c"], tot["10"], funding)):
        rows.append(("total", key, 0, "", float(value)))
    held = reserve.status(project, tot["9a"], tot["7c"])
    rows += [("total", key, 0, "", held[key]) for key in RESERVE]
    if hw is not None:
        rows += _risk_rows(fact, project, hw)
    for code in sort_codes(t2.index.drop("TOTAL")):
        for col in ("9a", "9b"):
            rows.append(("wbs", code, 0, col, float(t2.loc[code, col])))
    f = eac_rows(fact, asof)
    by = f.assign(part=part_of(f["eoc"])).groupby(["part", "period_ord"])["amount"].sum()
    for part, _ in PARTS:
        if part not in by.index.get_level_values(0):
            continue
        for period, amount in by[part].sort_index().items():
            kind = "actual" if period <= asof else "forecast"
            rows.append(("month", part, int(period), kind, float(amount)))
    snap = pd.DataFrame(rows, columns=COLUMNS[1:])
    snap.insert(0, "as_of_ord", asof)
    snap["amount"] = snap["amount"].round(2) + 0.0  # + 0.0 clears -0
    return snap


def write(project: Project, snap: pd.DataFrame) -> None:
    """Write ``snap`` as ``<history>/<YYYY-MM>.csv``; do nothing for a project without history."""
    folder = history_dir(project)
    if folder is not None:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / _file_name(project, int(snap["as_of_ord"].iloc[0]))
        snap.to_csv(path, index=False, float_format="%.2f", lineterminator="\n")


def read(project: Project, current: pd.DataFrame | None = None) -> pd.DataFrame:
    """Return every snapshot of a month before the as-of month, then ``current``.

    Parameters
    ----------
    project : Project
    current : pandas.DataFrame, optional
        This report's :func:`snapshot`. The file of the as-of month is never read in its place,
        and files of later months (left by a build of a later month) are ignored.

    Returns
    -------
    pandas.DataFrame
        :data:`COLUMNS`, the snapshots one after another in report order.
    """
    frames = []
    folder = history_dir(project)
    if folder is not None and folder.is_dir():
        for path in sorted(folder.glob("*.csv")):
            df = pd.read_csv(path, dtype={"key": str, "kind": str}, keep_default_na=False)
            if list(df.columns) != COLUMNS or not len(df):
                raise ValueError(f"{path} is not a finrep history snapshot (columns {COLUMNS})")
            if int(df["as_of_ord"].iloc[0]) < project.as_of_ord:
                frames.append(df)
    if current is not None:
        frames.append(current)
    if not frames:
        return pd.DataFrame(columns=COLUMNS)
    hist = pd.concat(frames, ignore_index=True)
    hist["amount"] = hist["amount"].astype(float)
    return hist.sort_values("as_of_ord", kind="stable", ignore_index=True)


def trend(hist: pd.DataFrame, project: Project) -> pd.DataFrame:
    """Return the headline numbers of every report in ``hist``, one row per report month.

    Returns
    -------
    pandas.DataFrame
        ``as_of_ord, report`` (``Mon YYYY``), the :data:`TOTALS` and :data:`RESERVE` columns
        (NaN where a snapshot has none), ``vac`` (budget − eac), ``eac_change`` (against the
        report before; NaN on the first) and ``unencumbered`` (reserve − encumbered).
    """
    t = hist[hist["table"].eq("total")].pivot(index="as_of_ord", columns="key", values="amount")
    t = t.reindex(columns=[*TOTALS, *RESERVE]).sort_index().reset_index()
    t.columns.name = None
    t.insert(1, "report", [_label(project, int(o)) for o in t["as_of_ord"]])
    t["vac"] = (t["budget"] - t["eac"]).round(2)
    t["eac_change"] = t["eac"].diff().round(2)
    t["unencumbered"] = (t["reserve"] - t["encumbered"]).round(2)
    return t


def initial_projection(hist: pd.DataFrame, project: Project) -> tuple[str, pd.DataFrame] | None:
    """Return the cumulative cost curve of the first report in the history.

    What that report held for every month of the project: its actuals through its own as-of
    month, then its forecast. Drawn on F1 beside the current curve, it shows how far the project
    has moved from where it first expected to go.

    Returns
    -------
    tuple or None
        ``(report, curve)``: the first report's month (``Mon YYYY``) and ``period_ord, month,
        cum`` for every month of the project; the last ``cum`` is that report's 9a. None when
        the history holds fewer than two reports: the first one is then this report.
    """
    reports = sorted(hist["as_of_ord"].unique())
    if len(reports) < 2:
        return None
    first = int(reports[0])
    by = _months(hist, first).groupby("period_ord")["amount"].sum()
    curve = project.month_frame()
    curve["cum"] = by.reindex(curve["period_ord"]).fillna(0.0).cumsum().round(2).values
    return _label(project, first), curve


def initial_distribution(hist: pd.DataFrame) -> pd.DataFrame | None:
    """Return the cost-risk distribution of 9a that the first report in the history kept.

    Returns
    -------
    pandas.DataFrame or None
        ``eac, p``: the estimate at completion at each share of trials in :data:`QUANTILES`, as
        that report's Monte Carlo drew it. None with fewer than two reports, or when the first
        one kept no distribution (the engine was not installed when it was built).
    """
    reports = sorted(hist["as_of_ord"].unique())
    rows = hist[hist["table"].eq("risk") & hist["as_of_ord"].eq(reports[0])] if reports else hist
    if len(reports) < 2 or not len(rows):
        return None
    return pd.DataFrame({"eac": rows["amount"].values, "p": rows["key"].astype(float).values})


def bridge(hist: pd.DataFrame, project: Project, small: float = 0.0) -> pd.DataFrame:
    """Split the change in the estimate at completion since the report before, by cause and part.

    Parameters
    ----------
    hist : pandas.DataFrame
        :func:`read` output.
    project : Project
    small : float, optional
        Steps smaller than this many dollars are pooled into one ``Smaller changes`` step, so a
        chart is not crowded with cents. 0 (the default) keeps every step.

    Returns
    -------
    pandas.DataFrame
        ``label, cause, delta, start, end``: a first row for the earlier report's
        estimate, one row per non-zero cause and part (:data:`CAUSES` order, then
        :data:`finrep.tables.PARTS` order, then the pooled step) running from ``start`` to
        ``end``, and a last row for this report's estimate. The deltas add to the difference of
        the two estimates exactly.
        Empty when ``hist`` holds fewer than two reports.
    """
    cols = ["label", "cause", "delta", "start", "end"]
    reports = sorted(hist["as_of_ord"].unique())
    if len(reports) < 2:
        return pd.DataFrame(columns=cols)
    prev, cur = int(reports[-2]), int(reports[-1])
    both = _months(hist, prev).merge(
        _months(hist, cur), on=["key", "period_ord"], how="outer", suffixes=("_prev", "_cur")
    )
    both = both.fillna({"amount_prev": 0.0, "amount_cur": 0.0})
    both["delta"] = both["amount_cur"] - both["amount_prev"]
    both["cause"] = CAUSES[1]
    both.loc[both["period_ord"] <= cur, "cause"] = CAUSES[0]
    both.loc[both["period_ord"] <= prev, "cause"] = CAUSES[2]
    by = both.groupby(["cause", "key"])["delta"].sum().round(2)
    eac = hist[hist["table"].eq("total") & hist["key"].eq("eac")].set_index("as_of_ord")["amount"]
    closed = [o for o in sorted(both["period_ord"].unique()) if prev < o <= cur]
    span = _label(project, closed[0]) if closed else ""
    if len(closed) > 1:
        span += " to " + _label(project, closed[-1])
    wording = {
        CAUSES[0]: f"spent in {span}, against its forecast",
        CAUSES[1]: "forecast for the months ahead",
        CAUSES[2]: f"months through {_label(project, prev)}, restated",
    }
    moves = [
        (f"{part}: {wording[cause]}", cause, float(by.get((cause, part), 0.0)))
        for cause in CAUSES
        for part, _ in PARTS
    ]
    pooled = round(sum(d for *_, d in moves if CENT <= abs(d) < small), 2)
    moves = [m for m in moves if abs(m[2]) >= max(small, CENT)]
    if abs(pooled) >= CENT:
        moves.append(("Smaller changes", "smaller changes", pooled))
    at = float(eac[prev])
    rows = [(f"Estimate, {_label(project, prev)} report", "", 0.0, at, at)]
    for label, cause, delta in moves:
        rows.append((label, cause, delta, at, round(at + delta, 2)))
        at = round(at + delta, 2)
    rows.append(
        (f"Estimate, {_label(project, cur)} report", "", 0.0, float(eac[cur]), float(eac[cur]))
    )
    return pd.DataFrame(rows, columns=cols)


def wbs_change(hist: pd.DataFrame, project: Project) -> pd.DataFrame:
    """Return each work element's estimate at completion in the last two reports, and the change.

    Returns
    -------
    pandas.DataFrame
        ``wbs, title, eac_before, eac, change, budget`` in WBS code order, then a ``TOTAL`` row.
        An element absent from one report counts as zero there. Empty with fewer than two reports.
    """
    cols = ["wbs", "title", "eac_before", "eac", "change", "budget"]
    reports = sorted(hist["as_of_ord"].unique())
    if len(reports) < 2:
        return pd.DataFrame(columns=cols)
    w = hist[hist["table"].eq("wbs") & hist["as_of_ord"].isin(reports[-2:])]
    eac = w[w["kind"].eq("9a")].pivot(index="key", columns="as_of_ord", values="amount")
    eac = eac.reindex(columns=reports[-2:]).fillna(0.0)
    budget = w[w["kind"].eq("9b") & w["as_of_ord"].eq(reports[-1])].set_index("key")["amount"]
    titles = dict(zip(project.table("wbs")["wbs"], project.table("wbs")["title"]))
    out = pd.DataFrame(
        {
            "wbs": sort_codes(eac.index),
            "eac_before": eac.loc[sort_codes(eac.index), reports[-2]].values,
            "eac": eac.loc[sort_codes(eac.index), reports[-1]].values,
        }
    )
    out["title"] = out["wbs"].map(titles).fillna("")
    out["change"] = (out["eac"] - out["eac_before"]).round(2)
    out["budget"] = out["wbs"].map(budget).fillna(0.0)
    total = {"wbs": "TOTAL", "title": ""} | {
        c: round(out[c].sum(), 2) for c in ("eac_before", "eac", "change", "budget")
    }
    return pd.concat([out, pd.DataFrame([total])], ignore_index=True)[cols]


def notes(trend: pd.DataFrame, initial: tuple[str, pd.DataFrame] | None = None) -> dict:
    """Return the estimate's movement in words, for the cost report.

    Parameters
    ----------
    trend : pandas.DataFrame
        :func:`trend` output.
    initial : tuple, optional
        :func:`initial_projection` output.

    Returns
    -------
    dict
        ``tile``: the ``(label, value, note)`` of the *EAC since the last report* tile;
        ``bridge``: the sentence introducing F17, ``""`` with fewer than two reports;
        ``initial``: the sentence under F1 about the initial projection, ``""`` without one.
    """
    out = dict(
        tile=("EAC since the last report", "n/a", "no earlier report in the history"),
        bridge="",
        initial="",
    )
    if len(trend) > 1:
        before, now = trend.iloc[-2], trend.iloc[-1]
        move = signed_usd(now["eac_change"])
        out["tile"] = (
            f"EAC since the {before['report']} report",
            move,
            f"was ${before['eac']:,.0f} · {len(trend)} reports in the history",
        )
        out["bridge"] = (
            f"F17 splits the change since the **{before['report']}** report, {move}, by cause: "
            "what was spent in the months closed since then against what that report forecast "
            "for them, and what changed in the forecast for the months still ahead. The first "
            "means the month went differently than expected; the second means the plan changed."
        )
    if initial is not None:
        report, curve = initial
        gap = trend["eac"].iloc[-1] - curve["cum"].iloc[-1]
        out["initial"] = (
            f"The dotted line is the **initial projection**: the cumulative cost the {report} "
            "report, the first in the history, held for every month, ending at its estimate at "
            f"completion of ${curve['cum'].iloc[-1]:,.0f}. The estimate is now ${abs(gap):,.0f} "
            f"{'above' if gap > 0 else 'below'} it."
        )
    return out
