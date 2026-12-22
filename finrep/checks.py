# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Validation with receipts (plan §7; GAO-20-283G electronic testing and tracing).

Every check returns a CheckResult carrying its numbers, so out/checks.md is the receipt.
Status: PASS | INFO | WARN | FAIL (| WAIVED | DRAFT when waivers are enabled).

Two kinds of rule. **Non-waivable** rules (NON_WAIVABLE_RULES: R1, R3, R4, R7, R10, and UA1, the
UA Analytics as-of, because a wrong as-of corrupts every table) prove the
report's own arithmetic and structure; a failure means the numbers are wrong, so it always stops
the build (exit code 2) and no waiver can cover it. Every other rule is **waivable**: it compares
the data with an outside reference (a control sheet, pdmbomgen's total, a replay) and a failure
is a finding for the project to act on. Waivable failures are listed at the top of the report and
of checks.md; by default they do not stop the build.

The waiver mechanism is optional and OFF by default. With it enabled (`[checks] waivers = true`
in finrep.toml, or `finrep build --waivers`), a waivable FAIL must be covered by a matching row
of waivers.csv to let the build finish: an approved waiver -> WAIVED, an unapproved one -> DRAFT
(printed on every report page), none -> the build stops. Waivers never change numbers.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field

import pandas as pd

from finrep.actuals import UNRESOLVED, Assembly, parse_fa_lines
from finrep.validate import Issue, check_wbs

CENT = 0.005
USED_CONTROL_COLS = (
    "Budget",
    "Total Expense and Transfers Out",
    "Encumbrances and Pre-Encumbrances",
)


#: Rules whose failure means the report itself is wrong: never waivable, always stop the build.
#: UA1 (:mod:`finrep.ua_analytics`): a wrong as-of corrupts every table.
NON_WAIVABLE_RULES = frozenset({"R1", "R3", "R4", "R7", "R10", "R11", "UA1"})


@dataclass
class CheckResult:
    """One check's outcome with its numbers (the receipt).

    Attributes
    ----------
    check_id : str
        Unique id, ``rule`` plus a scope, e.g. ``"R2:JO-7120-03:197206"``.
    rule : str
        The rule family (``R2``, ``CHK16``, ...).
    title, summary : str
        What the check proves and what it found, in words with numbers.
    status : str
        ``PASS``, ``INFO``, ``WARN``, ``FAIL``, or ``WAIVED`` / ``DRAFT`` once a waiver applied.
    table : pandas.DataFrame, optional
        The rows behind the finding.
    waiver : dict
        The waivers.csv row that covered a failure, if any.
    waivable : bool
        False for :data:`NON_WAIVABLE_RULES`; set by :func:`apply_waivers`.
    """

    check_id: str  # e.g. "R2:daea4990" (rule:scope)
    rule: str
    title: str
    status: str
    summary: str
    table: pd.DataFrame | None = None
    evidence: str = ""
    waiver: dict = field(default_factory=dict)
    waivable: bool = True


def _r(x):
    return round(float(x), 2)


# ---------------- R2: control totals ----------------


def check_control_totals_row(asm: Assembly) -> list[CheckResult]:
    """R2a: each control sheet's 'Account Totals' row = Σ account rows, per column."""
    out = []
    for s in asm.snapshots:
        if s.control is None or s.control_totals is None:
            continue
        num = [
            c
            for c in s.control.columns
            if c not in ("account", "account_name", "src_row") and "percent" not in c.lower()
        ]  # ratios do not add across rows
        t = pd.DataFrame(
            {
                "sum_of_rows": s.control[num].sum().round(2),
                "totals_row": s.control_totals[num].astype(float).round(2),
            }
        )
        t["diff"] = (t["totals_row"] - t["sum_of_rows"]).round(2)
        bad = t[t["diff"].abs() > CENT]
        used_bad = [c for c in bad.index if c in USED_CONTROL_COLS]
        status = "FAIL" if used_bad else ("WARN" if len(bad) else "PASS")
        summ = (
            "totals row = Σ rows in every column"
            if not len(bad)
            else f"totals row ≠ Σ rows in {len(bad)} column(s): "
            + "; ".join(f"{c} Δ {bad.loc[c, 'diff']:,.2f}" for c in bad.index)
            + ("" if used_bad else " (column not used by finrep)")
        )
        out.append(
            CheckResult(
                f"R2a:{s.sha256[:8]}",
                "R2",
                f"Control sheet totals row — {s.label}",
                status,
                summ,
                t.reset_index(names="column"),
            )
        )
    return out


def _detail_itd(asm: Assembly, s, upto_extract: bool = True) -> pd.Series:
    """ITD actuals by account at snapshot s's extraction time, from the best detail available."""
    pay = s.payroll["itd"]
    lab = pay.groupby("account")["amount"].sum()
    itd_snaps = [t for t in asm.snapshots if "itd" in t.gl and t.asof_ord >= s.asof_ord]
    parts = [lab]
    if itd_snaps:
        L = min(itd_snaps, key=lambda t: t.asof_ord)
        g = L.gl["itd"]
        g = g[(g["balance_type"] == "AC") & (g["consolidation"] != "PERS")]
        if upto_extract and s.extract_date is not None:
            g = g[g["post_date"] <= s.extract_date]
        parts.append(g.groupby("account")["amount"].sum())
    wins = [t.gl["window"] for t in asm.snapshots if "window" in t.gl and t.asof_ord <= s.asof_ord]
    if wins:
        w = pd.concat(wins)
        w = w[
            (w["balance_type"] == "AC")
            & (w["consolidation"] != "PERS")
            & ~w["account"].isin(asm.itd_accounts)
        ]
        if s.extract_date is not None:
            w = w[w["post_date"] <= s.extract_date]
        parts.append(w.groupby("account")["amount"].sum())
    return pd.concat(parts, axis=1).fillna(0.0).sum(axis=1)


def check_control_vs_detail(asm: Assembly) -> list[CheckResult]:
    """R2b/R8: each snapshot's control 'Total Expense' = ITD detail at its extraction time.

    For a snapshot without its own ITD GL sheet, the detail is the LATER ITD sheet replayed to
    this snapshot's extract date (R8: consistency between consecutive snapshots). Accounts
    with derived pre-window history (CHK22) are shown separately: they match by construction.
    """
    out = []
    derived_accts = (
        set(asm.derived.loc[asm.derived["accepted"], "account"]) if len(asm.derived) else set()
    )
    for s in asm.snapshots:
        if s.control is None:
            continue
        det = _detail_itd(asm, s)
        t = s.control.set_index("account")[["Total Expense and Transfers Out"]].rename(
            columns={"Total Expense and Transfers Out": "control"}
        )
        t["detail"] = det.reindex(t.index).fillna(0.0).round(2)
        t["diff"] = (t["detail"] - t["control"]).round(2)
        t["basis"] = [
            "derived pre-window F&A (CHK22)"
            if a in derived_accts
            else ("own ITD sheet" if "itd" in s.gl else "later ITD sheet replayed to extract date")
            for a in t.index
        ]
        test = t[~t.index.isin(derived_accts)]
        ok = (test["diff"].abs() <= CENT).all()
        rule = "R2" if "itd" in s.gl else "R8"
        stale = _stale_diagnosis(asm, s, t) if not ok else ""
        summ = (
            f"ITD detail reproduces UA's control Total Expense to the cent for "
            f"{', '.join(test.index)} "
            f"(extract {s.extract_date.date() if s.extract_date is not None else '?'})"
            if ok
            else f"detail ≠ control by {test['diff'].sum():,.2f} in total. {stale}"
        )
        out.append(
            CheckResult(
                f"{rule}:{s.sha256[:8]}",
                rule,
                f"Control vs detail — {s.label}",
                "PASS" if ok else "FAIL",
                summ,
                t.reset_index(),
            )
        )
    return out


def _stale_diagnosis(asm: Assembly, s, t: pd.DataFrame) -> str:
    """Tell whether the control copies an earlier report's or is frozen at an earlier period."""
    for e in asm.snapshots:
        if e is s or e.control is None or e.asof_ord >= s.asof_ord:
            continue
        a = e.control.set_index("account")["Total Expense and Transfers Out"].round(2)
        b = t["control"].round(2)
        if a.index.equals(b.index) and (a - b).abs().max() <= CENT:
            return (
                f"STALE CONTROL: identical to the control in the "
                f"FY{e.asof_fy} P{e.asof_fp:02d} report "
                f"({e.sha256[:8]}); the sheet was not refreshed. Ask the preparer to re-issue it."
            )
    lab = s.payroll["itd"]
    itd = [u for u in asm.snapshots if "itd" in u.gl and u.asof_ord >= s.asof_ord]
    if not itd:
        return ""
    g = itd[0].gl["itd"]
    g = g[(g["balance_type"] == "AC") & (g["consolidation"] != "PERS")]
    d = pd.concat(
        [
            lab[["account", "fiscal_year", "fiscal_period", "amount"]],
            g[["account", "fiscal_year", "fiscal_period", "amount"]],
        ]
    )
    d["po"] = d["fiscal_year"] * 100 + d["fiscal_period"]
    cum = d.groupby(["account", "po"])["amount"].sum().groupby(level=0).cumsum().round(2)
    hits = []
    for a in asm.itd_accounts:
        c = round(float(t.loc[a, "control"]), 2) if a in t.index else None
        m = [po for (acct, po), v in cum.items() if acct == a and abs(v - c) <= CENT]
        hits.append((a, m))
    if hits and all(m for _, m in hits):
        pos = sorted({po for _, m in hits for po in m})
        return (
            f"STALE CONTROL: for "
            f"{', '.join(a for a, _ in hits)} the control equals cumulative detail "
            f"through "
            f"FY{pos[0] // 100} P{pos[0] % 100:02d} exactly, i.e. the sheet was not refreshed for "
            f"FY{s.asof_fy} P{s.asof_fp:02d}. Ask the preparer for a refreshed ITD Account "
            f"Summary."
        )
    return ""


# ---------------- windows and streams ----------------


def check_windows(asm: Assembly) -> list[CheckResult]:
    """Check the monthly windows: disjoint, contiguous, and consistent with the ITD sheets."""
    out = []
    # disjoint windows (no identical row in two reports)
    for kind in ("gl", "payroll"):
        frames = [(s, getattr(s, kind).get("window")) for s in asm.snapshots]
        frames = [(s, f) for s, f in frames if f is not None]
        keycols = None
        keys = []
        for s, f in frames:
            keycols = keycols or [c for c in f.columns if c not in ("src_sheet", "src_row")]
            keys.append(set(f[keycols].astype(str).agg("|".join, axis=1)))
        overlap = sum(
            len(keys[i] & keys[j]) for i in range(len(keys)) for j in range(i + 1, len(keys))
        )
        rng = "; ".join(
            f"{s.path.name[:9]}: posted {f['post_date'].min().date()}.."
            f"{f['post_date'].max().date()}"
            for s, f in frames
        )
        out.append(
            CheckResult(
                f"W1:{kind}",
                "W1",
                f"Monthly {kind} sheets are disjoint posting windows",
                "PASS" if overlap == 0 else "FAIL",
                f"{overlap} identical rows shared between reports ({rng})",
            )
        )
    # superseded window rows must be contained in the ITD sheet, row by row
    sup = asm.superseded
    sup = sup[sup["balance_type"] == "AC"] if len(sup) else sup
    if len(sup):
        itd_s = [s for s in asm.snapshots if "itd" in s.gl][-1]
        g = itd_s.gl["itd"]
        g = g[
            (g["balance_type"] == "AC")
            & (g["consolidation"] != "PERS")
            & g["account"].isin(sup["account"])
        ]
        lo = sup["post_date"].min()
        g = g[(g["post_date"] >= lo) & (g["post_date"] <= itd_s.extract_date)]
        key = ["account", "post_date", "object_code", "fiscal_year", "fiscal_period", "amount"]
        a = sup.groupby(key).size().rename("window")
        b = g.groupby(key).size().rename("itd")
        d = pd.concat([a, b], axis=1).fillna(0).astype(int)
        only_win = d[d["window"] > d["itd"]]
        only_itd = d[d["itd"] > d["window"]]
        t = pd.DataFrame(
            {
                "window_rows": sup.groupby("account")["amount"].sum().round(2),
                "itd_rows_same_range": g.groupby("account")["amount"].sum().round(2),
            }
        )
        t["diff"] = (t["window_rows"] - t["itd_rows_same_range"]).round(2)
        out.append(
            CheckResult(
                "W2:window-in-itd",
                "W2",
                "Every window row replaced by the ITD sheet is in it",
                "PASS" if not len(only_win) else "FAIL",
                f"{len(sup)} window AC rows (posted {lo.date()}..{itd_s.extract_date.date()}): "
                f"{int((only_win['window'] - only_win['itd']).sum())} not found in the ITD sheet",
                t.reset_index(names="account"),
            )
        )
        extra = only_itd.reset_index()
        if len(extra):
            src = g.merge(extra[key], on=key)[key + ["object_name", "src_sheet", "src_row"]]
        out.append(
            CheckResult(
                "W3:itd-not-in-window",
                "W3",
                "ITD rows missing from the monthly window sheets",
                "WARN" if len(extra) else "PASS",
                (
                    f"{int((only_itd['itd'] - only_itd['window']).sum())} ITD row(s), Σ "
                    f"{float((extra['amount'] * (extra['itd'] - extra['window'])).sum()):,.2f}, "
                    f"are absent "
                    "from the monthly sheets: the monthly sheet is incomplete; finrep uses the "
                    "ITD sheet, "
                    "so totals are unaffected. Tell the preparer."
                )
                if len(extra)
                else "monthly windows contain every ITD row in their range",
                src if len(extra) else None,
            )
        )
    return out


def check_r9(asm: Assembly) -> list[CheckResult]:
    """R9: GL PERS lines = payroll expenditure, per report window and account."""
    out = []
    for s in asm.snapshots:
        if "window" not in s.gl or "window" not in s.payroll:
            continue
        g = s.gl["window"]
        g = g[(g["consolidation"] == "PERS") & (g["balance_type"] == "AC")]
        t = pd.DataFrame(
            {
                "gl_pers": g.groupby("account")["amount"].sum().round(2),
                "payroll": s.payroll["window"].groupby("account")["amount"].sum().round(2),
            }
        ).fillna(0)
        t["diff"] = (t["gl_pers"] - t["payroll"]).round(2)
        ok = (t["diff"].abs() <= CENT).all()
        out.append(
            CheckResult(
                f"R9:{s.sha256[:8]}",
                "R9",
                f"Labor stream = GL PERS — {s.label}",
                "PASS" if ok else "WARN",
                f"{len(t)} accounts; Σ payroll {t['payroll'].sum():,.2f}; "
                f"max |Δ| {t['diff'].abs().max():,.2f}",
                t.reset_index(names="account"),
            )
        )
    return out


def check_f20(asm: Assembly) -> list[CheckResult]:
    """CHK20: the payroll sheets' two ``Account Number`` columns (E and AA) agree (Q8 guard).

    Only rows from sheets that carry the second column are compared. When no payroll sheet has
    it the check is INFO "not applicable": a missing column is not a mismatch.
    """
    bad = n = absent = 0
    for s in asm.snapshots:
        with_aa = {
            i.name for i in s.infos if i.role == "payroll" and "Account Number#2" in i.headers
        }
        for f in s.payroll.values():
            has = f["src_sheet"].isin(with_aa)
            absent += int((~has).sum())
            g = f[has]
            n += len(g)
            bad += int((g["account_aa"].astype(str) != g["account"].astype(str)).sum())
    title = "Payroll Account Number columns E = AA (Q8 guard)"
    if not n:
        return [
            CheckResult(
                "CHK20",
                "CHK20",
                title,
                "INFO",
                "not applicable: no payroll sheet has a second "
                f"Account Number column ({absent:,} rows)",
            )
        ]
    note = (
        f"; {absent:,} rows from sheets without the second column not compared" if absent else ""
    )
    return [
        CheckResult(
            "CHK20",
            "CHK20",
            title,
            "PASS" if bad == 0 else "WARN",
            f"{bad} of {n:,} payroll rows differ{note}",
        )
    ]


# ---------------- F&A (P14, A1-A5) ----------------


def check_fa(asm: Assembly, object_codes: pd.DataFrame, fa_rate: float) -> list[CheckResult]:
    """Check the F&A lines (object 7950): rate, base and the excluded-base warning."""
    fa = parse_fa_lines(
        asm.nonlabor[
            asm.nonlabor.get("source_kind", pd.Series(index=asm.nonlabor.index)).ne("ua_derived")
        ]
    )
    parsed = fa["rate_pct"].notna()
    calc = (fa["base_amount"].abs() * fa_rate).round(2)
    line_ok = (fa.loc[parsed, "amount"].abs() - calc[parsed]).abs() <= 0.011
    rates = fa.loc[parsed, "rate_pct"].round(3).value_counts().to_dict()
    res = [
        CheckResult(
            "FA1",
            "FA1",
            "F&A lines recompute at the stated rate",
            "PASS" if line_ok.all() and set(rates) <= {round(fa_rate * 100, 3)} else "WARN",
            f"{parsed.sum()} of "
            f"{len(fa)} F&A lines parsed; |amount| = round({fa_rate} × |base|) on "
            f"{line_ok.sum()} of {parsed.sum()} (reversals carry a negative amount); "
            f"rates seen {rates}; "
            f"unparsed lines Σ {fa.loc[~parsed, 'amount'].sum():,.2f}",
        )
    ]
    oc = object_codes.set_index("object_code")
    base_flag = fa["base_object"].map(oc["fa_base"]).astype(str)
    excl = fa[parsed & base_flag.ne("True")]
    t = (
        excl.groupby("base_object")
        .agg(lines=("amount", "size"), base=("base_amount", "sum"), fa=("amount", "sum"))
        .round(2)
        .reset_index()
    )
    if len(t):
        t["object_name"] = t["base_object"].map(oc["object_name"])
        t["seed_fa_base"] = t["base_object"].map(oc["fa_base"])
        t["capital_class"] = t["base_object"].map(oc["capital_class"]).fillna("")
    res.append(
        CheckResult(
            "CHK24",
            "CHK24",
            "F&A charged on bases the seed excludes (A1-A3)",
            "WARN" if len(t) else "PASS",
            (
                f"UA charged "
                f"{t['fa'].sum():,.2f} of F&A on {len(t)} base object code(s) that P14/P25 "
                "exclude from the base. Either the UAccess account's F&A exclusions differ from "
                "the "
                "agreement, or the assumption is wrong: ask UA Sponsored Projects."
            )
            if len(t)
            else "no F&A on excluded bases",
            t,
        )
    )
    return res


# ---------------- encumbrances / PO ledger (P15, P21) ----------------


def check_encumbrances(asm: Assembly, verified: set[str] | None = None) -> list[CheckResult]:
    """Compare control encumbrances with the GL EX+IE detail.

    Only snapshots whose control passed R2/R8 are compared (a stale control sheet makes the
    comparison meaningless).
    """
    out = []
    for s in asm.snapshots:
        if (
            s.control is None
            or "itd" not in s.gl
            and not any("itd" in t.gl for t in asm.snapshots)
        ):
            continue
        if verified is not None and s.sha256[:8] not in verified:
            out.append(
                CheckResult(
                    f"ENC:{s.sha256[:8]}",
                    "ENC",
                    f"Encumbrances: control vs GL EX+IE — {s.label}",
                    "INFO",
                    "not compared: this snapshot's control sheet failed R2/R8 (stale)",
                )
            )
            continue
        L = [t for t in asm.snapshots if "itd" in t.gl and t.asof_ord >= s.asof_ord]
        if not L:
            continue
        g = L[0].gl["itd"]
        g = g[g["balance_type"].isin(["EX", "IE"]) & (g["post_date"] <= s.extract_date)]
        e = g.groupby(["account", "balance_type"])["enc_amount"].sum().unstack(fill_value=0.0)
        t = (
            s.control.set_index("account")[["Encumbrances and Pre-Encumbrances"]]
            .rename(columns={"Encumbrances and Pre-Encumbrances": "control"})
            .loc[lambda d: d.index.isin(asm.itd_accounts)]
        )
        t = t.join(e).fillna(0.0)
        t["detail_EX_IE"] = t[[c for c in ("EX", "IE") if c in t]].sum(axis=1)
        t["not_in_detail"] = (t["control"] - t["detail_EX_IE"]).round(2)
        out.append(
            CheckResult(
                f"ENC:{s.sha256[:8]}",
                "ENC",
                f"Encumbrances: control vs GL EX+IE — {s.label}",
                "INFO",
                "UA's 'Encumbrances and Pre-Encumbrances' exceeds GL EX+IE detail by "
                f"{t['not_in_detail'].sum():,.2f}: pre-encumbrances have no detail sheet, so T1 "
                "shows detail encumbrances and this reconciling item.",
                t.round(2).reset_index(),
            )
        )
    for s in asm.snapshots:
        if s.po_ledger is None:
            continue
        po = s.po_ledger.groupby("account")[["available", "liquidated"]].sum().round(2)
        out.append(
            CheckResult(
                f"PO:{s.sha256[:8]}",
                "PO",
                f"PO ledger (Sept-style) — {s.label}",
                "INFO",
                "September-style PO ledger kept as management detail only (P15): its "
                "'Available Balance' does not tie to GL EX.",
                po.reset_index(),
            )
        )
    return out


# ---------------- R1 / R4 / R10 on fact_cost ----------------


def check_fact(fc: pd.DataFrame, wbs: pd.DataFrame) -> list[CheckResult]:
    """Check the finished ``fact_cost`` table: R1 (views agree), R4 and R10 (WBS placement)."""
    act = fc[fc["kind"] == "actual"]
    tot = _r(act["amount"].sum())
    by_wbs, by_eoc = (
        _r(act.groupby("wbs")["amount"].sum().sum()),
        _r(act.groupby("eoc", dropna=False)["amount"].sum().sum()),
    )
    per = act.groupby(["period_ord", "wbs"])["amount"].sum().groupby(level=0).sum().round(2)
    per_e = (
        act.groupby(["period_ord", "eoc"], dropna=False)["amount"]
        .sum()
        .groupby(level=0)
        .sum()
        .round(2)
    )
    r1 = (
        abs(by_wbs - tot) <= CENT
        and abs(by_eoc - tot) <= CENT
        and ((per - per_e).abs() <= CENT).all()
    )
    res = [
        CheckResult(
            "R1",
            "R1",
            "Σ by WBS = Σ by EOC = total (per period and cum)",
            "PASS" if r1 else "FAIL",
            f"total {tot:,.2f}; by WBS {by_wbs:,.2f}; by EOC {by_eoc:,.2f}; {len(per)} periods",
        )
    ]
    scope = act[act["in_scope"]]
    no_eoc = scope[scope["eoc"].isna() | scope["eoc"].eq(UNRESOLVED)]
    issues = check_fact_wbs(scope, wbs)
    status = "PASS" if not len(no_eoc) and not issues else "FAIL"
    res.append(
        CheckResult(
            "R4",
            "R4",
            "Every in-scope actual has an EOC and a chargeable leaf WBS",
            status,
            f"{len(no_eoc)} rows without EOC (Σ {no_eoc['amount'].sum():,.2f}); "
            f"{len(issues)} WBS issue(s)"
            + (": " + "; ".join(map(str, issues[:5])) if issues else ""),
        )
    )
    wi = check_wbs(wbs)
    res.append(
        CheckResult(
            "R10",
            "R10",
            "WBS integrity (check_wbs) + every fact row on a chargeable active leaf",
            "PASS" if not wi and not issues else "FAIL",
            f"{len(wbs)} elements, {int((wbs['chargeable'] == 'Y').sum())} chargeable; "
            f"{len(wi)} structure issue(s); {len(issues)} fact issue(s)",
        )
    )
    return res


def check_fact_wbs(fact: pd.DataFrame, wbs: pd.DataFrame) -> list[Issue]:
    """R10: every fact row lands on a chargeable, active WBS element.

    An unknown code is R4; a known code that is not chargeable or not active is R10.
    """
    from finrep.validate import try_norm

    w = wbs.set_index("wbs")
    issues = []
    codes = fact["wbs"].map(try_norm)
    for code, n in codes.value_counts().items():
        if code not in w.index:
            issues.append(Issue("R4", str(code), f"{n} row(s) on a WBS code that does not exist"))
        elif w.loc[code, "chargeable"] != "Y" or w.loc[code, "active"] != "Y":
            issues.append(
                Issue("R10", str(code), f"{n} row(s) on a non-chargeable or inactive element")
            )
    return issues


# ---------------- waivers ----------------


def apply_waivers(
    results: list[CheckResult], waivers: pd.DataFrame | None, enabled: bool = False
) -> list[CheckResult]:
    """Mark each result waivable or not and, when waivers are enabled, apply ``waivers.csv``.

    Parameters
    ----------
    results : list of CheckResult
    waivers : pandas.DataFrame or None
        The waivers table (``check_id`` may hold shell wildcards). Ignored unless ``enabled``.
    enabled : bool, optional
        The project's ``[checks] waivers`` setting (default False: waivers are not applied; a
        waivable FAIL stays FAIL and is listed, not blocking).

    Returns
    -------
    list of CheckResult
        The same objects: ``waivable`` set on every result; a waivable FAIL covered by a waiver
        becomes ``WAIVED`` when both ``approved_by`` and ``approved_on`` are filled, else
        ``DRAFT``. A waiver row matching a
        non-waivable rule is recorded in ``waiver`` with a note and changes nothing.
    """
    for r in results:
        r.waivable = r.rule not in NON_WAIVABLE_RULES
    if not enabled or waivers is None or not len(waivers):
        return results
    for r in results:
        if r.status != "FAIL":
            continue
        for _, w in waivers.iterrows():
            if fnmatch.fnmatch(r.check_id, str(w["check_id"])):
                row = {k: ("" if pd.isna(v) else str(v)) for k, v in w.items()}
                if not r.waivable:
                    r.waiver = {"note": f"waiver ignored: rule {r.rule} is not waivable"} | row
                    break
                approved = all(
                    str(w.get(k, "") or "").strip() not in ("", "nan")
                    for k in ("approved_by", "approved_on")
                )
                r.status = "WAIVED" if approved else "DRAFT"
                r.waiver = row
                break
    return results


def blocking_failures(
    results: list[CheckResult], waivers_enabled: bool = False
) -> list[CheckResult]:
    """Return the failures that stop a build.

    Every non-waivable FAIL, plus waivable FAILs when waivers are enabled.

    With waivers off (the default) a waivable FAIL is a listed finding, not a blocker; with waivers
    on, an uncovered waivable FAIL blocks until a waiver row documents the decision.
    """
    return [r for r in results if r.status == "FAIL" and (not r.waivable or waivers_enabled)]


def findings_first(results: list[CheckResult]) -> list[CheckResult]:
    """Order results for a report.

    Non-waivable FAIL, waivable FAIL, DRAFT, WAIVED, WARN, then the rest.
    """
    rank = {"FAIL": 0, "DRAFT": 2, "WAIVED": 3, "WARN": 4}

    def key(r):
        k = rank.get(r.status, 5)
        return (k + (1 if r.status == "FAIL" and r.waivable else 0), r.check_id)

    return sorted(results, key=key)


def findings_lines(results: list[CheckResult], waivers_enabled: bool) -> list[str]:
    """Markdown lines for the 'findings' block at the top of checks.md."""
    fails = [r for r in results if r.status in ("FAIL", "DRAFT")]
    if not fails:
        waived = sum(1 for r in results if r.status == "WAIVED")
        return [
            ("No failing checks" + (f"; {waived} waived" if waived else "") + ".")
            if waivers_enabled
            else "No failing checks (waivers are off).",
            "",
        ]
    lines = ["## Findings", ""]
    for r in findings_first(fails):
        if r.status == "FAIL" and not r.waivable:
            tag = "**FAIL, not waivable: the build is stopped**"
        elif r.status == "FAIL":
            tag = (
                "FAIL (waivable; listed, build continues)"
                if not waivers_enabled
                else "FAIL (waivable; needs a waiver row)"
            )
        else:
            tag = "DRAFT (waiver awaiting approval)"
        lines.append(f"- {tag} `{r.check_id}` {r.title}: {r.summary}")
    return lines + [""]


# ---------------- X1: UA's own pivots (cross-check, P8) ----------------


def check_pivots(asm: Assembly) -> list[CheckResult]:
    """X1: UA's 'Actuals by Obj Code' pivot grand totals = finrep's read of the same window GL."""
    from finrep.workbook import read_pivot_grand_totals

    out = []
    for s in asm.snapshots:
        piv = read_pivot_grand_totals(s.path)
        if not piv or "window" not in s.gl:
            continue
        sheet, tot = next(iter(piv.items()))
        g = s.gl["window"]
        g = g[(g["balance_type"] == "AC") & ~g["src_sheet"].str.upper().str.startswith("SOBO")]
        ours = g.groupby("account")["amount"].sum().round(2)
        t = pd.DataFrame(
            {
                "ua_pivot": pd.Series({k: v for k, v in tot.items() if k != "Grand Total"}),
                "finrep": ours,
            }
        )
        t["diff"] = (t["finrep"] - t["ua_pivot"]).round(2)
        ok = (t["diff"].abs() <= CENT).all() and abs(
            t["finrep"].sum() - tot.get("Grand Total", 0)
        ) <= CENT
        out.append(
            CheckResult(
                f"X1:{s.sha256[:8]}",
                "X1",
                f"UA pivot '{sheet}' = finrep window GL — {s.label}",
                "PASS" if ok else "FAIL",
                f"UA grand total "
                f"{tot.get('Grand Total', 0):,.2f} vs finrep {t['finrep'].sum():,.2f}",
                t.reset_index(names="account"),
            )
        )
    return out
