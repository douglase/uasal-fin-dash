# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Checks with receipts for the generic (ledger) pipeline.

R1, R2, R3, R4, R6, R10, CHK16 and warnings.

The UA workbook pipeline has its own checks in :mod:`finrep.checks` (R2 control sheets, R8
replay, R9, W1-W3, X1). This module reuses its :class:`~finrep.checks.CheckResult` and
:func:`~finrep.checks.apply_waivers` so both pipelines write the same ``out/checks.md``.
"""

from __future__ import annotations

import pandas as pd

from finrep.checks import (
    CENT,
    NON_WAIVABLE_RULES,
    CheckResult,
    apply_waivers,
    blocking_failures,  # noqa: F401
    check_fact_wbs,
    findings_first,
    findings_lines,
)
from finrep.config import Project
from finrep.validate import check_wbs

__all__ = [
    "CheckResult",
    "NON_WAIVABLE_RULES",
    "apply_waivers",
    "blocking_failures",
    "findings_first",
    "check_r1",
    "check_r2",
    "check_r3",
    "check_r4",
    "check_r10",
    "check_r6",
    "check_f16",
    "warnings_to_results",
    "write_checks",
]


def check_r10(wbs: pd.DataFrame) -> CheckResult:
    """R10: WBS integrity (codes, parents, levels, chargeable leaves, enumerations)."""
    issues = check_wbs(wbs)
    n, leaves = len(wbs), int((wbs["chargeable"] == "Y").sum())
    if issues:
        return CheckResult(
            "R10",
            "R10",
            "WBS integrity",
            "FAIL",
            f"{len(issues)} issue(s)",
            pd.DataFrame([dict(rule=i.rule, code=i.code, message=i.message) for i in issues]),
        )
    return CheckResult(
        "R10",
        "R10",
        "WBS integrity",
        "PASS",
        f"{n} elements, {leaves} chargeable leaves, 0 issues",
    )


def check_r4(fact: pd.DataFrame, wbs: pd.DataFrame) -> CheckResult:
    """R4: every in-scope row has an element of cost and sits on a chargeable, active WBS leaf."""
    f = fact[fact["in_scope"].astype(bool)] if "in_scope" in fact.columns else fact
    issues = check_fact_wbs(f, wbs)
    no_eoc = f[f["eoc"].isna() | f["eoc"].eq("")]
    bad = len(issues) + (1 if len(no_eoc) else 0)
    tbl = pd.DataFrame([dict(rule=i.rule, code=i.code, message=i.message) for i in issues])
    if len(no_eoc):
        tbl = pd.concat(
            [
                tbl,
                pd.DataFrame(
                    [
                        dict(
                            rule="R4",
                            code="(eoc)",
                            message=f"{len(no_eoc)} rows without an "
                            f"element of cost, ${no_eoc['amount'].sum():,.2f}",
                        )
                    ]
                ),
            ]
        )
    return CheckResult(
        "R4",
        "R4",
        "Every row lands on a chargeable WBS leaf with an element of cost",
        "FAIL" if bad else "PASS",
        f"{len(f):,} rows checked, {bad} issue(s)",
        tbl if bad else None,
    )


def check_r1(fact: pd.DataFrame) -> CheckResult:
    """R1: Σ by WBS = Σ by element of cost = grand total, per period and cumulative (actuals)."""
    a = fact[fact["kind"].eq("actual")]
    by_w = a.groupby("period_ord")["amount"].sum()
    by_e = a.groupby(["period_ord", "eoc"])["amount"].sum().groupby(level=0).sum()
    by_x = a.groupby(["period_ord", "wbs"])["amount"].sum().groupby(level=0).sum()
    d = pd.DataFrame({"total": by_w, "by_eoc": by_e, "by_wbs": by_x}).fillna(0.0).round(2)
    ok = ((d["total"] - d["by_eoc"]).abs() < CENT).all() and (
        (d["total"] - d["by_wbs"]).abs() < CENT
    ).all()
    return CheckResult(
        "R1",
        "R1",
        "Σ by WBS = Σ by element of cost = total, every period",
        "PASS" if ok else "FAIL",
        f"cumulative actual ${a['amount'].sum():,.2f} by all three routes" if ok else "mismatch",
        d.reset_index() if not ok else None,
    )


def check_r2(fact: pd.DataFrame, control: pd.DataFrame, project: Project) -> list[CheckResult]:
    """R2: cumulative ledger expense per account and period equals the control total, to the cent.

    One result per (account, period) that differs; one PASS summary when none do.
    """
    if control is None or not len(control):
        return [
            CheckResult("R2", "R2", "Control totals", "INFO", "no control_totals file; R2 not run")
        ]
    a = fact[fact["kind"].eq("actual") & (fact["period_ord"] <= project.as_of_ord)]
    by = a.groupby(["account", "period_ord"])["amount"].sum()
    c = control.copy()
    c["period_ord"] = c["fiscal_year"].astype(int) * 100 + c["fiscal_period"].astype(int)
    c = c[c["period_ord"] <= project.as_of_ord].set_index(["account", "period_ord"])["cum_expense"]
    # cumulative detail through each control period, also when the account posted nothing in that
    # period
    detail = [
        round(
            float(by.loc[acct][by.loc[acct].index <= o].sum())
            if acct in by.index.get_level_values(0)
            else 0.0,
            2,
        )
        for acct, o in c.index
    ]
    d = pd.DataFrame({"control": c, "detail": pd.Series(detail, index=c.index, dtype=float)})
    d["delta"] = (d["control"] - d["detail"]).round(2)
    bad = d[d["delta"].abs() > CENT]
    out = []
    for (acct, o), r in bad.iterrows():
        out.append(
            CheckResult(
                f"R2:{acct}:{o}",
                "R2",
                f"Control total {acct} {project.month_label(o // 100, o % 100)}",
                "FAIL",
                f"control "
                f"${r['control']:,.2f} vs detail ${r['detail']:,.2f}: Δ ${r['delta']:,.2f}",
                d.loc[[(acct, o)]].reset_index(),
            )
        )
    n_ok = len(d) - len(bad)
    out.insert(
        0,
        CheckResult(
            "R2",
            "R2",
            "Ledger detail reproduces the control totals",
            "PASS" if not len(bad) else "WARN",
            f"{n_ok} of {len(d)} account-periods tie to the cent"
            + (f"; {len(bad)} differ (listed separately)" if len(bad) else ""),
            d.reset_index(),
        ),
    )
    return out


def check_r3(t1: pd.DataFrame) -> CheckResult:
    """R3: ``9a == 7c + 8a + 8b + 8c`` on every row of a 533 table."""
    d = (t1["9a"] - (t1["7c"] + t1["8a"] + t1["8b"] + t1["8c"])).abs()
    ok = (d < CENT).all()
    return CheckResult(
        "R3",
        "R3",
        "EAC identity 9a = 7c + 8a + 8b + 8c",
        "PASS" if ok else "FAIL",
        f"{len(t1)} rows, max |Δ| ${d.max():,.2f}",
    )


def check_r6(r6: dict) -> CheckResult:
    """R6: finrep's Σ Best over BOM specs equals bomgen's build-log total.

    Cost-only specs are excluded.
    """
    co = ", ".join(r6["cost_only"]) or "none"
    if r6["bomgen_total"] is None:
        return CheckResult(
            "R6",
            "R6",
            "pdmbomgen Best total",
            "INFO",
            f"Σ Best (specs in BOM) ${r6['finrep_total']:,.2f}; no bomgen build log to reconcile "
            f"against. Cost-only specs carried separately: {co}",
        )
    return CheckResult(
        "R6",
        "R6",
        "pdmbomgen Best total",
        r6["status"],
        f"finrep "
        f"${r6['finrep_total']:,.2f} vs bomgen ${r6['bomgen_total']:,.2f}: Δ ${r6['delta']:,.2f}. "
        f"Cost-only specs excluded: {co}",
    )


def check_f16(eac_by_fy: pd.Series, funding: pd.DataFrame) -> CheckResult:
    """CHK16: EAC by fiscal year vs funding available (cumulative); WARN on any shortfall."""
    f = (
        funding.set_index("fiscal_year")["amount_available"]
        if len(funding)
        else pd.Series(dtype=float)
    )
    d = pd.DataFrame({"eac": eac_by_fy, "funding": f}).fillna(0.0)
    d["cum_eac"], d["cum_funding"] = d["eac"].cumsum(), d["funding"].cumsum()
    d["shortfall"] = (d["cum_eac"] - d["cum_funding"]).clip(lower=0).round(2)
    short = d[d["shortfall"] > 0]
    status = "WARN" if len(short) else "PASS"
    summ = (
        "cumulative funding covers the EAC in every fiscal year"
        if not len(short)
        else "; ".join(
            f"FY{fy}: EAC exceeds cumulative funding by ${r['shortfall']:,.2f}"
            for fy, r in short.iterrows()
        )
    )
    return CheckResult(
        "CHK16",
        "CHK16",
        "Funding vs estimate at completion by fiscal year",
        status,
        summ,
        d.reset_index().rename(columns={"index": "fiscal_year"}),
    )


_WARN_TITLES = {
    "CHK01": "Object codes with no element of cost",
    "CHK02": "Accounts not in accounts.csv",
    "CHK04": "People charged but not in team_map (fell back to the account's default WBS)",
    "CHK11": "Labor forecast rows rated from the rates table (no trailing actuals)",
    "CHK13": "Labor forecast rows in closed periods (ignored; actuals win)",
    "CHK13_nonlabor": "Non-labor forecast rows in closed periods (ignored)",
    "CHK14": "Hardware specs with no cost (uncosted; never shown as $0)",
    "CHK15": "Hardware specs with no WBS",
    "CHK17": "Negative actuals (credits) by WBS",
    "CHK18": "Encumbrances on hardware WBS elements with no po_map spec",
    "CHK19": "Rows posted after the as-of month (dropped; reported next month)",
    "CHK23": "Hardware specs whose actual + open orders already exceed Best (stale WAG/ROM/Quote "
    "in costs.csv)",
}


def check_f28(left_out: pd.DataFrame) -> CheckResult:
    """CHK28: accounts in the accounting data but not in ``[filter] accounts``.

    They are left out of the build with their dollars.

    ``left_out`` comes from :func:`finrep.ledger.filter_accounts`.
    """
    title = "Accounts outside [filter] accounts (left out of this report)"
    if not len(left_out):
        return CheckResult(
            "CHK28", "CHK28", title, "PASS", "the accounting data holds no other account"
        )
    parts = [
        f"{r.account} ({r.rows:,} rows; actuals ${r.actuals:,.2f}, payroll ${r.payroll:,.2f})"
        for r in left_out.itertuples()
    ]
    return CheckResult(
        "CHK28",
        "CHK28",
        title,
        "WARN",
        f"{len(left_out)} other account(s) left out: " + "; ".join(parts),
        left_out,
    )


def check_f29(project) -> CheckResult:
    """CHK29: top-level keys of ``finrep.toml`` that finrep does not read.

    Their settings have no effect.

    A misspelt table (``[filters]``) or a key above the first table header would otherwise be
    ignored without a word; the summary suggests the closest known table.
    """
    import difflib

    from finrep.config import TABLES

    title = "Tables in finrep.toml that finrep does not read"
    unknown = project.unknown_tables
    if not unknown:
        return CheckResult(
            "CHK29", "CHK29", title, "PASS", "every top-level table is one finrep reads"
        )
    parts = []
    for k in unknown:
        near = difflib.get_close_matches(k, TABLES, n=1, cutoff=0.6)
        parts.append(
            f"{'[' + k + ']' if isinstance(project.cfg[k], dict) else k}"
            + (f" (did you mean [{near[0]}]?)" if near else "")
        )
    t = pd.DataFrame({"key": unknown})
    return CheckResult(
        "CHK29",
        "CHK29",
        title,
        "WARN",
        f"{len(unknown)} ignored: "
        + "; ".join(parts)
        + f"; finrep reads {', '.join('[' + k + ']' for k in TABLES)}",
        t,
    )


def check_f33(fact: pd.DataFrame, rule: pd.Series, as_of_ord: int) -> CheckResult:
    """CHK33: WBS elements with cost (actuals, open orders or forecast) but no budget (9b = 0).

    Money on an element that ``baseline.csv`` and ``changes.csv`` never budgeted is usually a row
    placed by a fallback: an account's ``default_wbs``, a purchase order's ``po_map`` spec, a
    ``costs.csv`` WBS or a forecast row. The table gives each element's dollars and how its rows
    were placed, with the accounts; ``finrep build -c ... --explain-wbs CODE`` lists them in
    detail.

    Parameters
    ----------
    fact : pandas.DataFrame
        The assembled ``fact_cost``.
    rule : pandas.Series
        :func:`finrep.diagnose.wbs_placement` of ``fact``.
    as_of_ord : int
        Actuals and encumbrances count through this period, forecasts after it (as in T1/T2).
    """
    title = "Cost on WBS elements with no budget (9b = 0)"
    f = fact.assign(_rule=rule)
    f = f[f["wbs"].astype(str).ne("")]
    plan = f[f["kind"].eq("plan")].groupby("wbs")["amount"].sum()
    cost = f[
        (f["kind"].isin(["actual", "encumbrance"]) & f["period_ord"].le(as_of_ord))
        | (f["kind"].eq("forecast") & f["period_ord"].gt(as_of_ord))
    ]
    cost = cost[~cost["wbs"].map(plan).fillna(0.0).abs().gt(0.005)]
    if not len(cost):
        return CheckResult(
            "CHK33", "CHK33", title, "PASS", "every WBS element with cost has a budget"
        )
    rows = []
    for w, g in cost.groupby("wbs"):
        how = g.groupby(["_rule", "account"])["amount"].sum().abs().sort_values(ascending=False)
        rows.append(
            {
                "wbs": w,
                "actual": round(g.loc[g["kind"].eq("actual"), "amount"].sum(), 2),
                "encumbrance": round(g.loc[g["kind"].eq("encumbrance"), "amount"].sum(), 2),
                "forecast": round(g.loc[g["kind"].eq("forecast"), "amount"].sum(), 2),
                "placed_by": "; ".join(f"{r} ({a or '-'})" for r, a in how.index[:3])
                + (f"; ... and {len(how) - 3} more" if len(how) > 3 else ""),
            }
        )
    t = pd.DataFrame(rows)
    tot = t[["actual", "encumbrance", "forecast"]].sum()
    return CheckResult(
        "CHK33",
        "CHK33",
        title,
        "WARN",
        f"{len(t)} element(s) with no budget carry ${tot['actual']:,.2f} actual, "
        f"${tot['encumbrance']:,.2f} encumbered and ${tot['forecast']:,.2f} forecast: "
        + ", ".join(t["wbs"].head(8))
        + (" ..." if len(t) > 8 else "")
        + "; see finrep build --explain-wbs CODE",
        t,
    )


def check_f32(
    project, rows: pd.DataFrame, receipt: pd.DataFrame, detailed: float | None
) -> CheckResult:
    """CHK32: the labor forecast is the run rate of the last closed months.

    Applies when ``[forecast] labor = "run_rate"``.

    Information, so the report says plainly that ``labor_forecast.csv`` was not used. The summary
    gives the months averaged, the monthly labor and fringe, the FTE, the months to the end and
    the total; the table has one row per averaged month.

    Parameters
    ----------
    project : Project
    rows : pandas.DataFrame
        The run-rate forecast rows (:func:`finrep.forecast.labor_run_rate`).
    receipt : pandas.DataFrame
        The averaged months (``month``, ``labor``, ``fringe``, ``fte``).
    detailed : float or None
        Total of the detailed forecast (``labor_forecast.csv``) for comparison; ``None`` when there
        is none.
    """
    title = "Labor forecast from the run rate (labor_forecast.csv not used)"
    n = len(receipt)
    lab, fr, fte = (receipt[c].sum() / n if n else 0.0 for c in ("labor", "fringe", "fte"))
    months = rows[["fiscal_year", "fiscal_period"]].drop_duplicates().shape[0] if len(rows) else 0
    span = f"{receipt['month'].iloc[0]}–{receipt['month'].iloc[-1]}" if n else "no closed months"
    summary = (
        f"average of {n} month(s) {span}: ${lab:,.0f}/month labor + ${fr:,.0f}/month fringe, "
        f"{fte:.2f} FTE; held for {months} month(s) to the end = "
        f"${rows['amount'].sum() if len(rows) else 0:,.0f} "
        "before indirect"
    )
    if detailed is not None:
        summary += f" (the detailed forecast would be ${detailed:,.0f})"
    return CheckResult("CHK32", "CHK32", title, "INFO", summary, receipt)


def check_r11(ledger, accounts: list[str]) -> CheckResult:
    """R11: every account in ``[filter] accounts`` has rows in the accounting data (non-waivable).

    An account listed but absent is a typing error or a missing download; the build stops.
    """
    t = pd.DataFrame({"account": accounts})
    for name in ("actuals", "payroll", "encumbrances", "control_totals"):
        df = getattr(ledger, name)
        n = (
            df["account"].astype(str).str.strip().value_counts()
            if "account" in df.columns
            else pd.Series(dtype=int)
        )
        t[name] = [int(n.get(a, 0)) for a in accounts]
    missing = t.loc[t.drop(columns="account").sum(axis=1).eq(0), "account"].tolist()
    title = "Every account in [filter] accounts has data"
    if missing:
        return CheckResult(
            "R11",
            "R11",
            title,
            "FAIL",
            f"no rows for {', '.join(missing)} in the accounting data "
            f"({len(missing)} of {len(accounts)} "
            "listed): check [filter] accounts in finrep.toml and the downloaded reports",
            t,
        )
    return CheckResult(
        "R11",
        "R11",
        title,
        "PASS",
        f"{len(accounts)} of {len(accounts)} account(s) have data: " + ", ".join(accounts),
        t,
    )


def warnings_to_results(warn: dict[str, pd.DataFrame]) -> list[CheckResult]:
    """Turn the adapter/forecast warning frames into ``WARN``/``PASS`` results for T8."""
    out = []
    for k, df in warn.items():
        n = 0 if df is None else len(df)
        out.append(
            CheckResult(
                k,
                k.split("_")[0],
                _WARN_TITLES.get(k, k),
                "WARN" if n else "PASS",
                f"{n} row(s)" if n else "none",
                df if n else None,
            )
        )
    return out


def md_table(df: pd.DataFrame) -> str:
    """Render a DataFrame as a GitHub-flavoured Markdown table (no extra dependency)."""
    cols = [str(c) for c in df.columns]

    def fmt(v):
        if v is None or (isinstance(v, float) and v != v):
            return ""
        return f"{v:,.2f}" if isinstance(v, float) else str(v)

    rows = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        rows.append(
            "| "
            + " | ".join(fmt(v).replace("|", "\\|").replace("\n", " ") for v in r.values)
            + " |"
        )
    return "\n".join(rows)


def _provenance(meta: dict) -> str:
    """Which code built ``out/`` from which data.

    Renders as `` · finrep <version> `<commit>` · data `<commit>```.
    """
    if "finrep_version" not in meta:  # an out/ built before these fields existed
        return ""
    data = f" · data `{meta['data_commit']}`" if meta.get("data_commit") else ""
    return f" · finrep {meta['finrep_version']} `{meta.get('git_commit', 'unknown')}`{data}"


def write_checks(results: list[CheckResult], meta: dict, out_dir, name: str = "checks") -> tuple:
    """Write ``checks.md`` (receipts) and ``checks.json`` (machine-readable) to ``out_dir``."""
    import json
    from pathlib import Path

    out_dir = Path(out_dir)
    enabled = bool(meta.get("waivers_enabled"))
    only = (
        f" · accounts {', '.join(meta['filter_accounts'])} only"
        if meta.get("filter_accounts")
        else ""
    )
    lines = [
        f"# Checks: {meta.get('project', '')} as of {meta.get('asof', '')}",
        "",
        f"_built {meta.get('built', '')} · "
        f"{'DRAFT (unapproved waiver)' if meta.get('draft') else 'release'} · "
        f"waivers {'enabled' if enabled else 'off'}{only}{_provenance(meta)}_",
        "",
    ]
    lines += findings_lines(results, enabled)
    lines += ["| status | check | rule | finding | summary |", "|---|---|---|---|---|"]
    for c in findings_first(results):
        st = c.status + (" (waivable)" if c.status == "FAIL" and c.waivable else "")
        lines.append(f"| {st} | `{c.check_id}` | {c.rule} | {c.title} | {c.summary} |")
    for c in results:
        if c.table is not None and len(c.table):
            lines += ["", f"## {c.check_id}: {c.title}", "", md_table(c.table.head(60))]
            if c.waiver:
                lines += ["", f"Waiver: {c.waiver}"]
    (out_dir / f"{name}.md").write_text("\n".join(lines) + "\n")
    js = {
        "meta": meta,
        "checks": [
            dict(
                check_id=c.check_id,
                rule=c.rule,
                title=c.title,
                status=c.status,
                summary=c.summary,
                waiver=c.waiver,
                waivable=c.waivable,
                table=(
                    c.table.head(60)
                    .astype(object)
                    .where(c.table.head(60).notna(), None)
                    .to_dict(orient="records")
                    if c.table is not None
                    else None
                ),
            )
            for c in results
        ],
    }
    (out_dir / f"{name}.json").write_text(json.dumps(js, indent=1, default=str))
    return out_dir / f"{name}.md", out_dir / f"{name}.json"
