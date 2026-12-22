# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Step-by-step diagnostics for ``finrep build -c ... --verbose`` (P67).

Each function returns plain text lines describing one step of :func:`finrep.project.build`: what
the
settings resolved to, what the adapter read, what the account filter kept and how the payroll
joined
``team_map``. The lines are safe to paste into a ticket or a chat: they carry counts, account
numbers, WBS codes and dollar totals by account, never a name, an Employee Id or a person's pay
(plan §9). Employee Ids are described by their *format* only ("8 digits, leading 0"), which is
usually enough to see why two files do not join.
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path
from typing import TextIO

import pandas as pd

from finrep.config import Project
from finrep.ledger import FRAMES, Ledger

#: How many items of a list (accounts, WBS codes, folders) a line shows before "... and N more".
SHOW = 12


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").fillna(0.0)


def _few(items, n: int = SHOW) -> str:
    items = [str(i) for i in items]
    return (
        ", ".join(items[:n]) + (f" ... and {len(items) - n} more" if len(items) > n else "")
        if items
        else "none"
    )


class Trace:
    """Print diagnostic steps with the time since the build started; silent when disabled.

    Parameters
    ----------
    enabled : bool
        False: :meth:`step` does nothing (the default build).
    stream : file-like, optional
        Where to write; standard error by default, so the normal summary on standard output is
        unchanged.
    """

    def __init__(self, enabled: bool, stream: TextIO | None = None):
        self.enabled, self.stream, self.t0 = enabled, stream, time.perf_counter()

    def step(self, title: str, lines) -> None:
        """Print ``title`` and the lines ``lines`` returns or holds.

        A callable ``lines`` is not called when disabled.
        """
        if not self.enabled:
            return
        out = self.stream or sys.stderr
        print(f"[debug {time.perf_counter() - self.t0:6.1f}s] {title}", file=out)
        for line in lines() if callable(lines) else lines:
            print(f"    {line}", file=out)
        out.flush()


def settings_lines(project: Project, config) -> list[str]:
    """List the settings file, the adapter and each ``[paths]``/``[budget]`` entry's rows."""
    lines = [
        f"settings: {Path(config).resolve()} · paths resolve against {project.root.resolve()}",
        f"adapter: {project.adapter} · as_of {project.as_of_label} · fiscal year starts month "
        f"{project.fy_start_month} · out {project.out_dir}",
        f"[filter] accounts: {_few(project.filter_accounts)}"
        if project.filter_accounts
        else "[filter] accounts: not set (every account)",
    ]
    for section in ("paths", "budget"):
        for key, rel in project.cfg.get(section, {}).items():
            path = project.path(key)
            if not path.exists():
                state = "MISSING"
            elif path.is_dir():
                subs = sorted(p.name for p in path.iterdir() if p.is_dir())
                state = f"folder, {len(subs)} sub-folder(s): {_few(subs)}" if subs else "folder"
            elif key in project.tables:
                state = f"{len(project.tables[key]):,} rows"
            else:
                state = "file"
            lines.append(f"[{section}] {key} = {rel!r} -> {path} ({state})")
    if "team_map" not in project.cfg.get("paths", {}):
        lines.append(
            "[paths] team_map is not set: every person's labor falls back to their account's "
            "default_wbs and shows as (unmapped)"
        )
    return lines


def ledger_lines(ledger: Ledger) -> list[str]:
    """Rows, accounts, fiscal periods and dollars of each frame the adapter returned."""
    lines = []
    for name in FRAMES + ("purchase_orders",):
        df = getattr(ledger, name)
        if df is None:
            lines.append(f"{name}: none")
            continue
        if not len(df):
            lines.append(f"{name}: 0 rows")
            continue
        acct = sorted(set(df["account"].astype(str))) if "account" in df.columns else []
        per = ""
        if {"fiscal_year", "fiscal_period"} <= set(df.columns):
            p = _num(df["fiscal_year"]).astype(int) * 100 + _num(df["fiscal_period"]).astype(int)
            per = (
                f" · FY{p.min() // 100} P{p.min() % 100:02d} "
                f"to FY{p.max() // 100} P{p.max() % 100:02d}"
            )
        amt = next((c for c in ("amount", "available") if c in df.columns), None)
        dollars = f" · ${_num(df[amt]).sum():,.2f}" if amt else ""
        lines.append(
            f"{name}: {len(df):,} rows · {len(acct)} account(s): {_few(acct)}{per}{dollars}"
        )
        if name == "payroll" and "person_id" in df.columns:
            lines.append(
                "payroll: "
                f"{df['person_id'].astype(str).str.strip().replace('', pd.NA).nunique():,} "
                "distinct Employee Ids"
            )
    for name, info in ledger.files.items():
        if isinstance(info, dict) and "file" in info:
            label = (
                f"file {info['file']}" if name.startswith("ua:") else f"{name} from {info['file']}"
            )
            lines.append(f"{label} ({info.get('rows', '?')} rows)")
    return lines


def filter_lines(left_out: pd.DataFrame, ledger: Ledger) -> list[str]:
    """Describe what ``[filter] accounts`` left out, and the rows each frame kept."""
    kept = " · ".join(f"{n} {len(getattr(ledger, n)):,}" for n in FRAMES)
    lines = [f"kept rows: {kept}"]
    if len(left_out):
        for r in left_out.to_dict("records"):
            lines.append(
                f"left out account {r['account']}: {r['rows']:,} rows · "
                f"payroll ${r.get('payroll', 0):,.2f} · "
                f"actuals ${r.get('actuals', 0):,.2f}"
            )
    else:
        lines.append("left out: nothing (every row is on a listed account)")
    return lines


def id_shape(v: str) -> str:
    """Describe an id's format without showing it.

    For example ``"8 digits, leading 0"`` or ``"has letters or spaces"``.
    """
    s = str(v)
    if s == "":
        return "blank"
    if s != s.strip():
        return "has spaces around it"
    if re.fullmatch(r"\d+\.0+", s):
        return "number ending .0 (read as a decimal)"
    if re.fullmatch(r"\d+", s):
        return f"{len(s)} digits" + (", leading 0" if s.startswith("0") else "")
    if re.search(r"[A-Za-z ,]", s):
        return "has letters or spaces (a name?)"
    return "other characters"


def _shapes(ids: pd.Series) -> str:
    c = ids.map(id_shape).value_counts()
    return "; ".join(f"{k}: {v}" for k, v in c.items())


def team_map_lines(project: Project, ledger: Ledger) -> list[str]:
    """Explain how the payroll's Employee Ids join ``team_map``.

    Lists matches, misses, and why ids may not match.
    """
    pay = ledger.payroll
    if not len(pay) or "person_id" not in pay.columns:
        return ["payroll: no rows, nothing to join"]
    pid = pay["person_id"].astype(str)
    people = pd.Series(sorted(set(pid)))
    dollars = _num(pay["amount"]) if "amount" in pay.columns else pd.Series(0.0, index=pay.index)
    lines = [f"payroll: {len(people):,} people · id format: {_shapes(people)}"]
    tm = project.table("team_map")
    if not len(tm):
        lines.append(
            "team_map: not configured or empty, so all "
            f"{len(people):,} people "
            f"(${dollars.sum():,.2f}) fall back to their account's default_wbs"
        )
        return lines
    tid = tm["person_id"].astype(str)
    lines.append(
        f"team_map: {len(tm):,} rows · {tid.nunique():,} distinct person_id · "
        f"id format: {_shapes(tid.drop_duplicates())}"
    )
    rows = tid.value_counts()
    if (rows > 1).any():
        k = int((rows > 1).sum())
        lines.append(
            f"team_map: {k:,} {'person' if k == 1 else 'people'} split across "
            f"{int(rows[rows > 1].sum()):,} rows; "
            "their labor is divided by alloc_pct (P69)"
        )
    known = set(tid)
    hit = people.isin(known)
    miss_dollars = dollars[~pid.isin(known)].sum()
    lines.append(
        f"join: {int(hit.sum()):,} of {len(people):,} payroll people found in team_map; "
        f"{int((~hit).sum()):,} not found (${miss_dollars:,.2f}, shown as (unmapped), check CHK04)"
    )
    unused = len(known - set(people))
    if unused:
        lines.append(
            f"team_map: {unused:,} person_id(s) never appear in this payroll "
            "(other projects, not yet paid, or an id that does not match)"
        )
    if (~hit).any():
        norm = lambda s: s.str.strip().str.replace(r"\.0+$", "", regex=True).str.lstrip("0")  # noqa: E731
        near = norm(people[~hit]).isin(set(norm(tid)))
        if near.any():
            lines.append(
                f"hint: "
                f"{int(near.sum()):,} of the missing would match if spaces, a trailing .0 or "
                f"leading "
                "zeros were ignored; fix the id format in team_map (keep the column as Text in "
                "Excel)"
            )
    wbs = project.table("wbs")
    ok = set(
        wbs.loc[wbs["chargeable"].str.strip().eq("Y") & wbs["active"].str.strip().eq("Y"), "wbs"]
    )
    codes = set(tm["wbs"]) - {""}
    bad = sorted(codes - ok)
    lines.append(
        f"team_map wbs: {len(codes)} code(s) used; "
        + (
            f"NOT an active chargeable leaf in wbs.csv (R4 will stop the build): {_few(bad)}"
            if bad
            else "all are active chargeable leaves"
        )
    )
    blank = int(tm["wbs"].eq("").sum())
    if blank:
        lines.append(
            f"team_map wbs: {blank:,} row(s) with no wbs; those people fall back to default_wbs"
        )
    return lines


def fact_lines(fact: pd.DataFrame) -> list[str]:
    """Actual rows by source, and payroll headcount and FTE by team (no dollars per team)."""
    a = fact[fact["kind"].eq("actual")]
    lines = [
        f"{src}: {len(g):,} rows · ${g['amount'].sum():,.2f}" for src, g in a.groupby("source")
    ]
    lab = a[a["person_key"].astype(str).ne("")]
    if len(lab):
        g = lab.groupby("team").agg(people=("person_key", "nunique"), fte=("fte", "sum"))
        for team, r in g.iterrows():
            n = int(r["people"])
            lines.append(
                f"labor team "
                f"{team!s}: {n} {'person' if n == 1 else 'people'} · {r['fte']:.2f} FTE-months"
            )
        by_wbs = lab.groupby("wbs")["person_key"].nunique()
        lines.append(f"labor wbs (people): {_few(f'{w} ({n})' for w, n in by_wbs.items())}")
    return lines


def _ord(df: pd.DataFrame) -> pd.Series:
    return pd.to_numeric(df["fiscal_year"], errors="coerce") * 100 + pd.to_numeric(
        df["fiscal_period"], errors="coerce"
    )


def _where(r) -> str:
    sheet = f":{r['src_sheet']}" if str(r.get("src_sheet", "") or "") else ""
    return f"{r.get('src_file', '')}{sheet} row {r.get('src_row', '')}"


def duplicate_lines(ledger: Ledger, limit: int = 10) -> list[str]:
    """Rows identical to another row of the same frame in every column but their source row.

    The UA Analytics adapter has already dropped copies across exports (D4, CHK25) and copies from
    reports pasted one after another into one sheet (P71, CHK31); what is left here is kept, as
    separate transactions. These lines count them with their
    dollars and, for the general ledger, list the documents involved so they can be looked up.
    """
    lines = []
    for name in ("actuals", "encumbrances", "payroll", "purchase_orders"):
        df = getattr(ledger, name)
        if df is None or not len(df):
            continue
        content = [
            c
            for c in df.columns
            if not c.startswith("src_") and c not in ("period_label", "flag_label")
        ]
        extra = df.duplicated(content, keep="first")
        money = "available" if name == "purchase_orders" else "amount"
        if not extra.any():
            lines.append(f"{name}: no row repeats another exactly")
            continue
        lines.append(
            f"{name}: {int(extra.sum()):,} row(s) repeat another row exactly, "
            f"${_num(df.loc[extra, money]).sum():,.2f} "
            "(kept as separate transactions)"
        )
        if name in ("actuals", "encumbrances", "purchase_orders"):
            doc = "po_number" if name == "purchase_orders" else "doc_number"
            rep = df[df.duplicated(content, keep=False)]
            g = rep.groupby(content, dropna=False)
            shown = 0
            for _, grp in sorted(g, key=lambda kv: -abs(_num(kv[1][money]).sum())):
                r = grp.iloc[0]
                lines.append(
                    f"  {doc} {r.get(doc, '')} · account {r['account']} · "
                    f"object {r.get('object_code', '')} · "
                    f"FY{r['fiscal_year']} P{r['fiscal_period']} · "
                    f"${_num(grp[money]).iloc[0]:,.2f} × {len(grp)}: "
                    + "; ".join(_where(x) for x in grp.to_dict("records")[:4])
                )
                shown += 1
                if shown >= limit:
                    lines.append(f"  ... {g.ngroups - limit} more")
                    break
    return lines


def _po_readings(p: pd.DataFrame, ledger: Ledger, as_of_ord: int) -> list[str]:
    """Open-PO totals with exact copies dropped, with and without rows that have no fiscal period.

    A row with no period at a fiscal year's start is taken to be a balance brought forward: the
    order's
    net from the year before, which is already in that year's own rows. The totals are set beside
    the
    balances file's ``Encumbrances and Pre-Encumbrances`` per account at the as-of
    (pre-encumbrances
    are in that figure and not in the PO report) and the GL's EX and IE lines through the as-of.
    """
    content = [
        c
        for c in p.columns
        if not c.startswith("src_") and c not in ("period_label", "flag_label", "_o")
    ]
    copy = p.duplicated(content, keep="first")
    o = p[p["status"].eq("open")]
    u = o[~copy.loc[o.index]]
    no_period = pd.to_numeric(u["fiscal_period"], errors="coerce").isna()
    fy = pd.to_numeric(u["fiscal_year"], errors="coerce")
    bf_years = set(fy[no_period].dropna().astype(int))
    since_bf = no_period | fy.isin(bf_years)  # the brought-forward rows and the rows of their year
    lines = [
        f"PO report: "
        f"{int(copy.sum()):,} rows are exact copies of another row (all columns but the source "
        f"row), "
        f"${p.loc[copy, 'available'].sum():,.2f}; open orders without them:",
        f"  A. all rows once each: ${u['available'].sum():,.2f}",
        f"  B. without the {int(no_period.sum()):,} rows that have no fiscal period "
        f"(FY{', FY'.join(map(str, sorted(bf_years))) or ' none'}; "
        f"${u.loc[no_period, 'available'].sum():,.2f}, taken as balances brought forward): "
        f"${u.loc[~no_period, 'available'].sum():,.2f}",
        f"  C. the rows without a fiscal period plus the later rows of the same fiscal year only "
        f"(finrep's open-PO list and PO1, P71): ${u.loc[since_bf, 'available'].sum():,.2f}"
        if bf_years
        else "  C. no rows without a fiscal period",
    ]
    accts = sorted(set(p["account"]))
    ct = ledger.control_totals
    bal = pd.Series(dtype=float)
    if ct is not None and len(ct) and "open_encumbrance" in ct.columns:
        c = ct[(_ord(ct) == as_of_ord) & ct["account"].astype(str).isin(accts)]
        bal = _num(c["open_encumbrance"]).groupby(c["account"].astype(str)).sum()
    gl = _gl_readings(ledger.encumbrances, as_of_ord, accts)
    if len(gl):
        lines.append(
            f"GL encumbrance lines (EX and IE) through the as-of: "
            f"{gl['copies'].sum():,} rows are exact copies "
            f"(${gl['copies_usd'].sum():,.2f}); "
            f"{gl['no_period'].sum():,} rows have no fiscal period "
            f"(${gl['no_period_usd'].sum():,.2f})"
        )
    lines.append(
        "per account: PO A · PO B · PO C | GL as read · GL without copies · GL also without "
        "no-period rows | "
        "balances file (Encumbrances and Pre-Encumbrances)"
    )
    for a in accts + (["ALL"] if len(accts) > 1 else []):
        m = u if a == "ALL" else u[u["account"] == a]
        np_, sb = no_period.loc[m.index], since_bf.loc[m.index]
        g = gl.sum() if a == "ALL" else (gl.loc[a] if a in gl.index else None)
        b = bal.sum() if a == "ALL" else bal.get(a, float("nan"))
        gl_txt = f"${g['raw']:,.2f} · ${g['A']:,.2f} · ${g['B']:,.2f}" if g is not None else "none"
        lines.append(
            f"  {a}: ${m['available'].sum():,.2f} · ${m.loc[~np_, 'available'].sum():,.2f} · "
            f"${m.loc[sb, 'available'].sum():,.2f} | {gl_txt} | ${b:,.2f}"
        )
    return lines


def _gl_readings(enc: pd.DataFrame | None, as_of_ord: int, accts: list[str]) -> pd.DataFrame:
    """Total GL encumbrance dollars per account under three readings.

    As read, without exact copies, and also without no-period rows.
    """
    if enc is None or not len(enc):
        return pd.DataFrame()
    e = enc[
        (_ord(enc).isna() | (_ord(enc) <= as_of_ord)) & enc["account"].astype(str).isin(accts)
    ].copy()
    e["amount"] = _num(e["amount"])
    content = [c for c in e.columns if not c.startswith("src_") and c != "period_label"]
    copy = e.duplicated(content, keep="first")
    nop = pd.to_numeric(e["fiscal_period"], errors="coerce").isna()
    acct = e["account"].astype(str)
    return pd.DataFrame(
        {
            "raw": e["amount"].groupby(acct).sum(),
            "A": e.loc[~copy, "amount"].groupby(acct[~copy]).sum(),
            "B": e.loc[~copy & ~nop, "amount"].groupby(acct[~copy & ~nop]).sum(),
            "copies": copy.groupby(acct).sum(),
            "copies_usd": e.loc[copy, "amount"].groupby(acct[copy]).sum(),
            "no_period": (nop & ~copy).groupby(acct).sum(),
            "no_period_usd": e.loc[nop & ~copy, "amount"].groupby(acct[nop & ~copy]).sum(),
        }
    ).fillna(0)


def purchase_order_lines(ledger: Ledger, as_of_ord: int, limit: int = 20) -> list[str]:
    """List purchase orders with more than one PO-report row, and what each reading totals.

    finrep adds ``Available Balance of Encumbrance`` over an order's rows (open lines through the
    as-of). If a report row carries the order's balance after an amendment rather than the change,
    the
    sum counts the order more than once; then the latest row (or the largest) is the order's
    balance.
    The three totals are printed next to the general ledger's encumbrances on the same document
    numbers, and the orders where the readings differ most are listed row by row.
    """
    po = ledger.purchase_orders
    if po is None or not len(po):
        return ["no PO report with an Encumbrance Flag: nothing to check"]
    p = po[_ord(po).isna() | (_ord(po) <= as_of_ord)].copy()
    p["available"] = _num(p["available"])
    p["_o"] = _ord(p).fillna(0)
    key = ["account", "po_number"]
    p = p.sort_values(key + ["_o", "transaction_date", "src_row"], kind="stable")
    g = p.groupby(key, sort=False)
    per = pd.DataFrame(
        {
            "rows": g.size(),
            "periods": g["_o"].nunique(),
            "sum": g["available"].sum(),
            "latest": g["available"].last(),
            "largest": g["available"].max(),
            "open": g["status"].agg(lambda s: (s == "open").any()),
            "vendor": g["vendor"].first(),
        }
    )
    rep = per[per["rows"] > 1]
    lines = [
        f"PO report through the as-of: "
        f"{len(p):,} rows, {len(per):,} orders; {len(rep):,} orders have more than "
        f"one row ({int(rep['rows'].sum()):,} rows)"
    ]
    o = per[per["open"]]
    lines.append(f"open orders, Σ available if rows are amounts to add: ${o['sum'].sum():,.2f}")
    lines.append(
        f"open orders, Σ available if each order's LATEST row is its balance: "
        f"${o['latest'].sum():,.2f}"
    )
    lines.append(
        "open orders, Σ available if each order's LARGEST row is its balance: "
        f"${o['largest'].sum():,.2f}"
    )
    lines += _po_readings(p, ledger, as_of_ord)
    enc = ledger.encumbrances
    if enc is not None and len(enc) and "doc_number" in enc.columns:
        e = enc[_ord(enc).isna() | (_ord(enc) <= as_of_ord)]
        gl = (
            _num(e["amount"])
            .groupby([e["account"].astype(str), e["doc_number"].astype(str)])
            .sum()
        )
        if (
            "frs_po_number" in p.columns
        ):  # the GL may carry the FRS PO number instead of the PO number
            frs = (
                p.drop_duplicates(["account", "po_number"])
                .set_index(["account", "po_number"])["frs_po_number"]
                .astype(str)
            )
            via = {
                (a, f): (a, n)
                for (a, n), f in frs.items()
                if f and (a, f) in gl.index and (a, n) not in gl.index
            }
            if via:
                lines.append(
                    f"{len(via):,} order(s) matched to the GL by FRS PO Number rather than PO "
                    f"Number"
                )
                gl = pd.concat([gl, pd.Series({v: gl[k] for k, v in via.items()})])
                gl = gl.groupby(level=[0, 1]).sum()
        both = per.index.intersection(gl.index)
        lines.append(
            f"general ledger encumbrances (EX and IE, issues less reliefs) on the "
            f"{len(both):,} order numbers "
            f"found in both: ${gl.loc[both].sum():,.2f}; the PO report on the same orders: summed "
            f"${per.loc[both, 'sum'].sum():,.2f}, latest ${per.loc[both, 'latest'].sum():,.2f}, "
            f"largest ${per.loc[both, 'largest'].sum():,.2f}"
        )
        per["gl"] = gl.reindex(per.index)
        rep = per[per["rows"] > 1]
    if not len(rep):
        return lines
    rep = rep.assign(gap=(rep["sum"] - rep["latest"]).abs()).sort_values("gap", ascending=False)
    lines.append(
        "orders with more than one row, largest gap between summed and latest first "
        f"(top {min(limit, len(rep))}):"
    )
    for (acct, num), r in rep.head(limit).iterrows():
        gl_txt = f" · GL ${r['gl']:,.2f}" if "gl" in r and pd.notna(r["gl"]) else ""
        lines.append(
            f"  PO {num} · account {acct} · {str(r['vendor'])[:30]} · {int(r['rows'])} rows over "
            f"{int(r['periods'])} period(s) · summed "
            f"${r['sum']:,.2f} · latest ${r['latest']:,.2f} · "
            f"largest ${r['largest']:,.2f}{gl_txt}"
        )
        rows = p[(p["account"] == acct) & (p["po_number"] == num)]
        for x in rows.head(8).to_dict("records"):
            per_txt = (
                f"P{x['fiscal_period']}" if str(x["fiscal_period"]).strip() else "(no period)"
            )
            lines.append(
                f"      FY{x['fiscal_year']} {per_txt} · {x['transaction_date']} · object "
                f"{x['object_code']} · "
                f"{x['status']} · available ${x['available']:,.2f} · liquidated "
                f"${_num(pd.Series([x['liquidated']])).iloc[0]:,.2f} · {_where(x)}"
            )
        if len(rows) > 8:
            lines.append(f"      ... {len(rows) - 8} more rows")
    if len(rep) > limit:
        lines.append(f"  ... {len(rep) - limit} more orders with more than one row")
    return lines


def emit(title: str, lines: list[str], stream: TextIO | None = None) -> None:
    """Print ``title`` and indented ``lines`` to stderr (``finrep build --explain-wbs``)."""
    out = stream or sys.stderr
    print(title, file=out)
    for line in lines:
        print(f"    {line}", file=out)
    out.flush()


#: How forecast and plan rows got their WBS, by ``source`` (actual rows carry
#: :data:`finrep.ledger.WBS_RULES`).
SOURCE_RULES = {
    "labor_fcst": "labor_forecast.csv wbs column",
    "nonlabor_fcst": "nonlabor_forecast.csv wbs column",
    "hw_fcst": "costs.csv WBS of the hardware spec",
    "indirect_fcst": "[[indirect]] rate on this WBS's forecast",
    "baseline": "baseline.csv wbs column",
    "change": "changes.csv wbs column (authorized)",
}


def wbs_placement(fact: pd.DataFrame, placed: pd.Series | None) -> pd.Series:
    """How each ``fact_cost`` row got its WBS, as text.

    Parameters
    ----------
    fact : pandas.DataFrame
        The assembled ``fact_cost`` (actual rows first, in :func:`finrep.ledger.build_fact_actuals`
        order).
    placed : pandas.Series or None
        ``wbs_rule`` of the actual and encumbrance rows (index ``0..n-1``), from ``explain=True``.

    Returns
    -------
    pandas.Series
        One rule per row of ``fact``; a row with no WBS says so, with the reason.
    """
    rule = fact["source"].map(SOURCE_RULES).fillna("")
    if placed is not None and len(placed):
        rule = placed.reindex(fact.index).where(lambda s: s.notna() & s.ne(""), rule).fillna("")
    hw = fact["source"].eq("hw_fcst") | rule.str.startswith("po_map")
    rule = rule.where(~hw | fact["spec"].eq(""), rule + " (spec " + fact["spec"].astype(str) + ")")
    no_wbs = fact["wbs"].astype(str).eq("")
    return rule.where(~no_wbs, rule + " -> no WBS: account not in accounts.csv or no default_wbs")


def wbs_lines(
    code: str, project: Project, fact: pd.DataFrame, rule: pd.Series, limit: int = 15
) -> list[str]:
    """Explain why money is on WBS ``code``.

    Every actual, open order, forecast and budget row on it or below it is listed.

    For ``finrep build -c ... --explain-wbs CODE``. Rows are grouped by WBS leaf, kind, account
    and how they were placed (:func:`wbs_placement`), with their rows and dollars, the object codes
    of accounting rows, the purchase orders of ``po_map`` rows and the people (a count) of labor
    rows. No name or Employee Id is shown, and a labor group of fewer people than
    ``[thresholds] min_cell_headcount`` (3) shows no dollars of its own (they are in the total
    line).

    Parameters
    ----------
    code : str
        A WBS code as in ``wbs.csv`` (``5.2``); rows on its descendants count too, as in T1/T2.
    project : Project
    fact : pandas.DataFrame
        The assembled ``fact_cost`` with roll-up columns.
    rule : pandas.Series
        :func:`wbs_placement` of ``fact``.
    limit : int, optional
        Groups shown per kind before "... and N more".
    """
    code = str(code).strip()
    wbs = project.table("wbs")
    w = fact["wbs"].astype(str)
    under = w.eq(code) | w.str.startswith(code + ".")
    lines = []
    row = wbs[wbs["wbs"].eq(code)]
    if len(row):
        r = row.iloc[0]
        kids = sorted(c for c in wbs["wbs"] if c.startswith(code + "."))
        lines.append(
            f"WBS {code} {r['title']!r}: parent {r['parent'] or '-'} · "
            f"chargeable {r['chargeable']} · "
            f"active {r['active']} · {len(kids)} element(s) below it: {_few(kids)}"
        )
    else:
        near = sorted(
            {c for c in w[w.ne("")] if c.replace(".", "") == code.replace(".", "")} - {code}
        )
        lines.append(
            f"WBS {code} is not in wbs.csv"
            + (f"; rows carry similar code(s) {_few(near)}" if near else "")
        )
    if "t2_wbs" in fact.columns:
        t2 = fact["t2_wbs"].astype(str).eq(code) & ~under
        if t2.any():
            lines.append(
                f"T2 also shows under "
                f"{code}: {_few(sorted(set(w[t2])))} (report_in_t2 rolls them up to it)"
            )
            under = under | t2
    f = fact[under].assign(_rule=rule[under])
    if not len(f):
        lines.append(f"no actual, order, forecast or budget row on {code} or below it")
        return lines
    asof = project.as_of_ord
    acc = project.table("accounts")
    dflt = acc[acc["default_wbs"].astype(str).str.match(rf"^{re.escape(code)}(\.|$)")]
    if len(dflt):
        lines.append(
            "accounts.csv sends unplaced rows of these accounts here (default_wbs): "
            + _few(f"{a} -> {d}" for a, d in zip(dflt["account"], dflt["default_wbs"]))
        )
    only = project.filter_accounts
    floor = int(project.thresholds["min_cell_headcount"])
    plan = f[f["kind"].eq("plan")]["amount"].sum()
    lines.append(
        f"budget (9b) on {code} and below: ${plan:,.2f}"
        + (
            "  <- no budget: every dollar below is unbudgeted (check CHK33)"
            if abs(plan) < 0.005
            else ""
        )
    )
    blocks = [
        ("actual to the as-of (7c)", f["kind"].eq("actual") & f["period_ord"].le(asof)),
        ("encumbrances to the as-of (10)", f["kind"].eq("encumbrance") & f["period_ord"].le(asof)),
        ("forecast after the as-of (8a-8c)", f["kind"].eq("forecast") & f["period_ord"].gt(asof)),
        ("budget (9b)", f["kind"].eq("plan")),
    ]
    for title, m in blocks:
        g = f[m]
        if not len(g):
            continue
        lines.append(f"{title}: {len(g):,} rows · ${g['amount'].sum():,.2f}")
        keys = ["wbs", "account", "_rule"]
        agg = (
            g.groupby(keys, dropna=False)
            .agg(rows=("amount", "size"), amount=("amount", "sum"))
            .reset_index()
        )
        agg = agg.reindex(agg["amount"].abs().sort_values(ascending=False).index)
        for _, a in agg.head(limit).iterrows():
            part = g[
                (g["wbs"] == a["wbs"])
                & (g["account"] == a["account"])
                & (g["_rule"] == a["_rule"])
            ]
            acct = (a["account"] or "-") if title != "budget (9b)" else "-"
            if only and acct not in only and acct != "-":
                acct += " (not in [filter] accounts)"
            extra = []
            people = part["person_key"].astype(str).replace("", pd.NA).dropna().nunique()
            dollars = f"${a['amount']:,.2f}"
            if people:
                extra.append(f"{people} {'person' if people == 1 else 'people'}")
                if people < floor:
                    dollars = f"dollars not shown (under {floor} people)"
            elif title.startswith(("actual", "encumbrances")):
                oc = part.groupby("object_code")["amount"].sum().abs().sort_values(ascending=False)
                extra.append("object codes " + _few(list(oc.index), 6))
                docs = sorted(set(part["doc_number"].astype(str)) - {""})
                if docs and "po_map" in a["_rule"]:
                    extra.append("orders " + _few(docs, 6))
            if title.startswith("forecast"):
                desc = sorted(set(part["description"].astype(str)) - {""})
                if desc and not people:
                    extra.append("e.g. " + _few(desc, 3))
            lines.append(
                f"  {a['wbs'] or '(none)'} · account {acct} · {a['_rule']}: "
                f"{int(a['rows']):,} row{'' if a['rows'] == 1 else 's'} · "
                f"{dollars}" + (f" · {'; '.join(extra)}" if extra else "")
            )
        if len(agg) > limit:
            lines.append(f"  ... and {len(agg) - limit} more group(s)")
    return lines
