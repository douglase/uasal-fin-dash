# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Assemble `fact_cost` actuals from monthly-report snapshots (plan §4, §5.2-5.5; P40-P46).

Sources, in order of authority (receipts: the project's verification log, kept with its data):
1. ITD sheets (payroll ITD, GL "No EE") are complete by fiscal period -> partition
   replacement across snapshots (finrep.snapshots; P12) is valid for them.
2. Monthly sheets are POSTING WINDOWS: disjoint between reports, so they are UNIONED, never
   partition-replaced. Window rows for an account already covered by a later-or-same ITD GL
   sheet are superseded (the replay check R8 proves the ITD sheet contains them).
3. Accounts with no ITD GL sheet anywhere (admin-support accounts, SOBO sheets only) have no
   detail before their first window. Their pre-window non-labor history is DERIVED from a
   verified control total only if it matches F&A at `fa_rate` on pre-window payroll (CHK22);
   otherwise it is emitted as UNRESOLVED and R4 fails.
GL rows with Consolidation Code PERS are labor summary lines: labor comes from the payroll
stream (R9 proves GL PERS = payroll per window and account).
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from finrep import periods
from finrep.snapshots import assemble_from_snapshots
from finrep.workbook import (
    SheetInfo,
    asof_from_filename,
    code_str,
    money,
    read_workbook,
    sha256,
    to_date,
)

STD_MONTH_HOURS = 2080 / 12  # FTE-month basis (P15: FTE from Salary-row hours)
FA_LINE_RE = re.compile(r"CHG\s+([\d.]+)%\s+ON\s+(\d{4})\s*\((\d+)\)\s+(-?[\d,]*\.\d{2})")
UNRESOLVED = "UNRESOLVED"


@dataclass
class Snapshot:
    """One monthly UA workbook as read: its sheets, canonical frames and as-of (§5.2)."""

    path: Path
    sha256: str
    snapshot_id: int
    asof_fy: int
    asof_fp: int
    asof_ord: int
    extract_date: pd.Timestamp | None
    window_start: pd.Timestamp | None
    infos: list[SheetInfo]
    payroll: dict[str, pd.DataFrame] = field(default_factory=dict)  # by scope: itd / window
    gl: dict[str, pd.DataFrame] = field(default_factory=dict)
    control: pd.DataFrame | None = None
    control_totals: pd.Series | None = None
    po_ledger: pd.DataFrame | None = None
    people: pd.DataFrame | None = None  # emplid -> person_key + job attributes; LOCAL ONLY

    @property
    def label(self) -> str:
        """Short label: as-of period, file name and digest prefix."""
        return f"FY{self.asof_fy} P{self.asof_fp:02d} ({self.path.name[:24]}…, {self.sha256[:8]})"


# ---------------- person key (§9: salted hash, never the name) ----------------


def _salt(salt_file: Path) -> bytes:
    env = os.environ.get("FINREP_SALT")
    if env:
        return env.encode()
    salt_file.parent.mkdir(parents=True, exist_ok=True)
    if not salt_file.exists():
        salt_file.write_text(secrets.token_hex(16))
        salt_file.chmod(0o600)
    return salt_file.read_text().strip().encode()


def person_key(emplid, salt: bytes) -> str:
    """Salted, truncated SHA-256 of an Employee Id (``p_…``): the only person key published.

    Names and Employee Ids never leave the local files (§9).
    """
    return "p_" + hashlib.sha256(salt + code_str(emplid).encode()).hexdigest()[:10]


# ---------------- canonical frames ----------------


def _concat(frames):
    frames = [f for f in frames if f is not None and len(f)]
    return pd.concat(frames, ignore_index=True) if frames else None


def canon_payroll(df: pd.DataFrame, sheet: str, salt: bytes) -> pd.DataFrame:
    """Payroll sheet -> canonical columns; the Employee Id becomes :func:`person_key`."""
    out = pd.DataFrame(
        {
            "account": df["Account Number"].map(code_str),
            "account_aa": df["Account Number#2"].map(code_str) if "Account Number#2" in df else "",
            "fiscal_year": df["Fiscal Year"].map(lambda v: int(money(v))),
            "fiscal_period": df["Fiscal Period"].map(lambda v: int(money(v))),
            "post_date": df["Post Date"].map(to_date),
            "earn_date": df.get("Pay Period Earn Date", pd.Series(index=df.index)).map(to_date),
            "person_key": df["Employee Id"].map(lambda v: person_key(v, salt)),
            "salary_or_ere": df["Salary or ERE"].map(lambda v: str(v or "").strip()),
            "object_code": df["Object Code"].map(lambda v: code_str(v, 4)),
            "object_name": df.get("Object Code Name", ""),
            "hours": df["Hours Worked"].map(money),
            "amount": df["Expenditure Amount"].map(money),
            "doc_type": df.get("Document Type Code", ""),
            "abor": df.get("ABOR Code Description", ""),
            "paygroup": df.get("Paygroup Description", ""),
            "org": df.get("Job Department Description", ""),
            "earning": df.get("Earning Description", ""),
            "sub_account": df.get("Sub Account Number", ""),
            "src_sheet": sheet,
            "src_row": df["_src_row"],
        }
    )
    return out


def canon_gl(df: pd.DataFrame, sheet: str) -> pd.DataFrame:
    """General-ledger (transactions) sheet -> canonical columns."""
    return pd.DataFrame(
        {
            "account": df["Account Number"].map(code_str),
            "sub_account": df.get("Sub Account Number", ""),
            "object_code": df["Object Code"].map(lambda v: code_str(v, 4)),
            "object_name": df.get("Object Code Name", ""),
            "consolidation": df["Consolidation Code"].map(lambda v: str(v or "").strip()),
            "fiscal_year": df["Fiscal Year"].map(lambda v: int(money(v))),
            "fiscal_period": df["Period Number"].map(lambda v: int(money(v))),
            "balance_type": df["Balance Type Code"].map(lambda v: str(v or "").strip()),
            "post_date": df["Post Date"].map(to_date),
            "doc_label": df.get("Document Label", ""),
            "vendor": df.get("Vendor Name", ""),
            "description": df.get("Description", ""),
            "amount": df["Current Month Actuals"].map(money),
            "enc_amount": df["Encumbrance Amount"].map(money),
            "src_sheet": sheet,
            "src_row": df["_src_row"],
        }
    )


#: Control-sheet columns that always hold money: coerced strictly (a value that is not money
#: raises).
CONTROL_MONEY_COLUMNS = (
    "Budget",
    "Total Expense and Transfers Out",
    "Total Actuals and Transfers",
    "Encumbrances and Pre-Encumbrances",
    "Balance Available Including Encumbrances",
    "Budget Balance Available",
)
#: Control-sheet columns that are never money.
CONTROL_TEXT_COLUMNS = ("Account Number", "Account Name", "Expiration Date", "_src_row")


def _is_money(v) -> bool:
    try:
        money(v)
        return True
    except (TypeError, ValueError):
        return False


def canon_control(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series | None]:
    """Split a control sheet into account rows and its totals row, money as float.

    Columns in :data:`CONTROL_MONEY_COLUMNS` are coerced strictly. Any other column (except
    :data:`CONTROL_TEXT_COLUMNS`) is coerced only when every value parses as money, so a text
    column such as an organization name is left out instead of stopping the read, and every
    numeric column still reaches check R2a.
    """
    acct = df["Account Number"].map(code_str)
    num_cols = [
        c
        for c in df.columns
        if c not in CONTROL_TEXT_COLUMNS
        and (c in CONTROL_MONEY_COLUMNS or df[c].map(_is_money).all())
    ]
    vals = df[num_cols].apply(lambda s: s.map(money))
    is_total = ~acct.str.fullmatch(r"\d+")
    rows = vals[~is_total].copy()
    rows.insert(0, "account", acct[~is_total].values)
    rows.insert(
        1, "account_name", df.loc[~is_total, "Account Name"].values if "Account Name" in df else ""
    )
    rows["src_row"] = df.loc[~is_total, "_src_row"].values
    totals = vals[is_total].iloc[0] if is_total.any() else None
    return rows.reset_index(drop=True), totals


def canon_po(df: pd.DataFrame, sheet: str) -> pd.DataFrame:
    """Purchase-order ledger sheet -> canonical columns."""
    return pd.DataFrame(
        {
            "account": df["Account Number"].map(code_str),
            "po": df["PO Number"].map(code_str),
            "object_code": df["Object Code"].map(lambda v: code_str(v, 4)),
            "vendor": df.get("Vendor (Ledger Entry Description)", ""),
            "fiscal_year": df["Fiscal Year"].map(lambda v: int(money(v))),
            "period": df["Period Number"].map(code_str),
            "available": df["Available Balance of Encumbrance"].map(money),
            "liquidated": df["Liquidated Encumbrance"].map(money),
            "src_sheet": sheet,
            "src_row": df["_src_row"],
        }
    )


def load_snapshot(
    path: str | Path, snapshot_id: int, salt: bytes, asof: tuple[int, int] | None = None
) -> Snapshot:
    """Read one workbook into a :class:`Snapshot`.

    The as-of period comes from the file name unless ``asof`` is given; every sheet is classified
    by its header row (:func:`finrep.workbook.read_workbook`) and canonicalized.
    """
    path = Path(path)
    infos, frames = read_workbook(path)
    fy, fp = asof or asof_from_filename(path.name)
    snap = Snapshot(
        path, sha256(path), snapshot_id, fy, fp, periods.period_ord(fy, fp), None, None, infos
    )
    for info in infos:
        df = frames.get(info.name)
        if df is None or not len(df):
            continue
        if info.role == "payroll":
            snap.payroll[info.scope] = _concat(
                [snap.payroll.get(info.scope), canon_payroll(df, info.name, salt)]
            )
            ppl = pd.DataFrame(
                {
                    "emplid": df["Employee Id"].map(code_str),
                    "org": df.get("Job Department Description", ""),
                    "abor": df.get("ABOR Code Description", ""),
                    "paygroup": df.get("Paygroup Description", ""),
                }
            )
            ppl["person_key"] = ppl["emplid"].map(lambda v: person_key(v, salt))
            snap.people = _concat([snap.people, ppl.drop_duplicates()])
        elif info.role == "gl":
            snap.gl[info.scope] = _concat([snap.gl.get(info.scope), canon_gl(df, info.name)])
        elif info.role == "control":
            snap.control, snap.control_totals = canon_control(df)
        elif info.role == "po_ledger":
            snap.po_ledger = _concat([snap.po_ledger, canon_po(df, info.name)])
    win = [
        d["post_date"]
        for d in (snap.gl.get("window"), snap.payroll.get("window"))
        if d is not None
    ]
    if win:
        allp = pd.concat(win)
        snap.extract_date, snap.window_start = allp.max(), allp.min()
    return snap


def _tag(df: pd.DataFrame, s: Snapshot) -> pd.DataFrame:
    df = df.copy()
    df["snapshot_id"], df["src_sha256"], df["asof_ord"] = s.snapshot_id, s.sha256, s.asof_ord
    df["src_file"] = s.path.name
    return df


# ---------------- assembly ----------------


@dataclass
class Assembly:
    """The rows chosen from a series of snapshots, by kind, with the evidence tables (§5.3)."""

    snapshots: list[Snapshot]
    asof_ord: int
    labor: pd.DataFrame  # chosen payroll rows (person level, local only)
    nonlabor: pd.DataFrame  # chosen GL AC non-PERS rows (+ derived)
    encumbrance: pd.DataFrame  # GL EX/IE rows (ITD-covered accounts)
    dropped_post_asof: pd.DataFrame  # CHK19
    superseded: pd.DataFrame  # window rows replaced by ITD sheets (info)
    adjustments: pd.DataFrame  # CHK09
    derived: pd.DataFrame  # CHK22 evidence table
    itd_accounts: set[str]
    notes: list[str] = field(default_factory=list)


def assemble(snapshots: list[Snapshot], fa_rate: float = 0.1111) -> Assembly:
    """Combine monthly snapshots into one set of rows per kind.

    The latest snapshot wins; inception-to-date sheets supersede monthly windows, rows posted
    after the as-of are dropped (CHK19) and pre-window history is derived only with evidence
    (CHK22).
    """
    snaps = sorted(snapshots, key=lambda s: (s.asof_ord, s.snapshot_id))
    final = snaps[-1]
    asof = final.asof_ord

    # 1. labor: payroll ITD sheets -> partition replacement (complete by period)
    lab_frames = [
        _tag(s.payroll["itd"].assign(object_code=s.payroll["itd"]["object_code"]), s)
        for s in snaps
        if "itd" in s.payroll
    ]
    if not lab_frames:
        raise ValueError("no payroll ITD sheet in any snapshot; cannot build labor actuals")
    labor, lab_drop, lab_adj = assemble_from_snapshots(lab_frames)

    # 2. non-labor: ITD GL sheets (complete) for the accounts they cover
    itd_gl = [(s, s.gl["itd"]) for s in snaps if "itd" in s.gl]
    itd_frames = [
        _tag(g[g["balance_type"].isin(["AC", "EX", "IE"]) & (g["consolidation"] != "PERS")], s)
        for s, g in itd_gl
    ]
    itd_accounts = set().union(*[set(g["account"]) for _, g in itd_gl]) if itd_gl else set()
    if itd_frames:
        gl_itd, gl_drop, gl_adj = assemble_from_snapshots(itd_frames)
    else:
        gl_itd = gl_drop = gl_adj = pd.DataFrame()
    last_itd_extract = max((s.extract_date for s, _ in itd_gl), default=None)

    # 3. window GL rows: union; superseded where an ITD GL sheet covers the account
    win = _concat([_tag(s.gl["window"], s) for s in snaps if "window" in s.gl])
    win = win[
        win["balance_type"].isin(["AC", "EX", "IE"]) & (win["consolidation"] != "PERS")
    ].copy()
    win["period_ord"] = win["fiscal_year"] * 100 + win["fiscal_period"]
    sup_mask = win["account"].isin(itd_accounts)
    if last_itd_extract is not None:
        sup_mask &= win["post_date"] <= last_itd_extract
    superseded = win[sup_mask]
    win = win[~sup_mask]
    win_late = win[win["period_ord"] > asof]
    win = win[win["period_ord"] <= asof]

    # 4. derived pre-window history for accounts without ITD GL detail (CHK22)
    derived_rows, evidence = _derive_prewindow(snaps, labor, fa_rate, itd_accounts)

    gl_all = _concat([gl_itd, win, derived_rows])
    nonlabor = gl_all[gl_all["balance_type"] == "AC"].copy()
    enc = gl_all[gl_all["balance_type"].isin(["EX", "IE"])].copy()

    def _post_asof(df):
        if df is None or not len(df):
            return pd.DataFrame()
        po = df["fiscal_year"].astype(int) * 100 + df["fiscal_period"].astype(int)
        return df[po > asof]

    dropped = _concat(
        [
            _post_asof(lab_drop).assign(stream="labor"),
            _post_asof(gl_drop).assign(stream="gl_itd"),
            win_late.assign(stream="gl_window"),
        ]
    )
    adj = _concat(
        [
            lab_adj.assign(stream="labor") if len(lab_adj) else None,
            gl_adj.assign(stream="gl_itd") if len(gl_adj) else None,
        ]
    )
    return Assembly(
        snaps,
        asof,
        labor,
        nonlabor,
        enc,
        dropped if dropped is not None else pd.DataFrame(),
        superseded,
        adj if adj is not None else pd.DataFrame(),
        evidence,
        itd_accounts,
    )


def _derive_prewindow(snaps, labor, fa_rate, itd_accounts):
    """Pre-window non-labor history for accounts with no ITD GL sheet (admin accounts).

    Uses the EARLIEST snapshot whose control row exists for the account:
      residual = control Total Expense - (payroll ITD rows of that snapshot
                 + window GL rows of snapshots <= it, posted <= its extract date)
    and accepts it only if |residual - fa_rate * payroll posted before the window| <= $0.05.
    """
    rows, ev = [], []
    for s in snaps:
        if s.control is None or "window" not in s.gl or "itd" not in s.payroll:
            continue
        for _, c in s.control.iterrows():
            a = c["account"]
            if a in itd_accounts or any(e["account"] == a for e in ev):
                continue
            pay = s.payroll["itd"]
            pay_a = pay[pay["account"] == a]
            wins = _concat(
                [t.gl["window"] for t in snaps if t.asof_ord <= s.asof_ord and "window" in t.gl]
            )
            w_a = wins[
                (wins["account"] == a)
                & (wins["balance_type"] == "AC")
                & (wins["consolidation"] != "PERS")  # labor comes from payroll (R9)
                & (wins["post_date"] <= s.extract_date)
            ]
            detail = pay_a["amount"].sum() + w_a["amount"].sum()
            control = float(c["Total Expense and Transfers Out"])
            resid = round(control - detail, 2)
            start = w_a["post_date"].min() if len(w_a) else s.window_start
            pre = pay_a[pay_a["post_date"] < start]
            hyp = round(fa_rate * pre["amount"].sum(), 2)
            ok = abs(resid - hyp) <= 0.05
            ev.append(
                {
                    "account": a,
                    "snapshot": s.label,
                    "control_total_expense": control,
                    "detail": round(detail, 2),
                    "residual": resid,
                    "window_start": start,
                    "prewindow_payroll": round(pre["amount"].sum(), 2),
                    "fa_hypothesis": hyp,
                    "diff": round(resid - hyp, 2),
                    "accepted": ok,
                }
            )
            if abs(resid) < 0.005:
                continue
            by_p = pre.groupby(["fiscal_year", "fiscal_period"])["amount"].sum()
            parts = (
                (by_p * fa_rate).round(2)
                if ok and len(by_p)
                else pd.Series({(s.asof_fy, s.asof_fp): resid})
            )
            parts.iloc[-1] += round(resid - parts.sum(), 2)  # cent-exact to residual
            for (fy, fp), amt in parts.items():
                rows.append(
                    {
                        "account": a,
                        "sub_account": "",
                        "object_code": "7950" if ok else "",
                        "object_name": "F&A derived from control (CHK22)" if ok else UNRESOLVED,
                        "consolidation": "IDEX" if ok else "",
                        "fiscal_year": int(fy),
                        "fiscal_period": int(fp),
                        "balance_type": "AC",
                        "post_date": pd.NaT,
                        "doc_label": "derived",
                        "vendor": "",
                        "description": "",
                        "amount": round(float(amt), 2),
                        "enc_amount": 0.0,
                        "src_sheet": "derived:" + s.path.name,
                        "src_row": -1,
                        "snapshot_id": s.snapshot_id,
                        "src_sha256": s.sha256,
                        "asof_ord": s.asof_ord,
                        "src_file": s.path.name,
                        "period_ord": int(fy) * 100 + int(fp),
                        "source_kind": "ua_derived",
                    }
                )
    return (pd.DataFrame(rows) if rows else None), pd.DataFrame(ev)


# ---------------- mapping to fact_cost (plan §4) ----------------


def map_fact_cost(
    asm: Assembly,
    object_codes: pd.DataFrame,
    accounts: pd.DataFrame,
    team_map: pd.DataFrame | None = None,
    fy_start_month: int = 7,
) -> tuple[pd.DataFrame, dict]:
    """Return ``(fact_cost, warnings)`` for actuals and encumbrances.

    Labor stays person-keyed (local file only); every published view aggregates (§9).
    """
    oc = object_codes.set_index("object_code")
    ac = accounts.set_index("account")
    warn: dict[str, pd.DataFrame] = {}

    lab = asm.labor.copy()
    lab["source"], lab["kind"] = "ua_actual", "actual"
    lab["eoc"] = lab["object_code"].map(oc["eoc"])
    ere = lab["salary_or_ere"].str.upper().eq("ERE")
    lab.loc[ere, "eoc"] = "FRINGE"  # the row type wins over a stale seed
    lab["fte"] = (lab["hours"].where(~ere, 0.0) / STD_MONTH_HOURS).round(4)
    team = None
    if team_map is not None and len(team_map):
        team = team_map.drop_duplicates("person_key").set_index("person_key")
        lab["team"] = lab["person_key"].map(team["team"])
        lab["wbs"] = lab["person_key"].map(team["wbs"])
    else:
        lab["team"], lab["wbs"] = "", ""
    unmapped = lab["wbs"].isna() | lab["wbs"].eq("")
    lab.loc[unmapped, "wbs"] = lab.loc[unmapped, "account"].map(ac["default_wbs"])
    lab.loc[unmapped, "team"] = "(unmapped)"
    warn["CHK04"] = (
        lab.loc[unmapped].groupby("account")["person_key"].nunique().rename("people").reset_index()
    )

    gl = asm.nonlabor.copy()
    gl["source"] = gl.get("source_kind", pd.Series("ua_actual", index=gl.index)).fillna(
        "ua_actual"
    )
    gl["kind"] = "actual"
    gl["eoc"] = gl["object_code"].map(oc["eoc"])
    gl.loc[gl["object_name"].eq(UNRESOLVED), "eoc"] = UNRESOLVED
    gl["wbs"] = gl["account"].map(ac["default_wbs"])
    gl["team"], gl["person_key"], gl["fte"], gl["hours"] = "", "", 0.0, 0.0

    enc = asm.encumbrance.copy()
    enc["source"], enc["kind"] = "ua_encumbrance", "encumbrance"
    enc["amount"] = enc["enc_amount"]
    enc["eoc"] = enc["object_code"].map(oc["eoc"])
    enc.loc[enc["balance_type"].eq("IE"), "eoc"] = enc.loc[
        enc["balance_type"].eq("IE"), "eoc"
    ].fillna("LABOR_DIRECT")
    enc["wbs"] = enc["account"].map(ac["default_wbs"])
    enc["team"], enc["person_key"], enc["fte"], enc["hours"] = "", "", 0.0, 0.0

    cols = [
        "fiscal_year",
        "fiscal_period",
        "account",
        "object_code",
        "eoc",
        "wbs",
        "team",
        "person_key",
        "source",
        "kind",
        "amount",
        "fte",
        "hours",
        "src_file",
        "src_sheet",
        "src_row",
        "src_sha256",
        "snapshot_id",
    ]
    extra = {
        "labor": ["salary_or_ere", "abor", "org", "post_date"],
        "gl": ["consolidation", "balance_type", "vendor", "post_date"],
        "enc": ["consolidation", "balance_type", "vendor", "post_date"],
    }
    fc = pd.concat(
        [lab[cols + extra["labor"]], gl[cols + extra["gl"]], enc[cols + extra["enc"]]],
        ignore_index=True,
    )
    fc["fiscal_year"] = fc["fiscal_year"].astype(int)
    fc["fiscal_period"] = fc["fiscal_period"].astype(int)
    fc["period_ord"] = fc["fiscal_year"] * 100 + fc["fiscal_period"]
    cal = fc.apply(
        lambda r: periods.ua_period_to_calendar(
            r["fiscal_year"], r["fiscal_period"], fy_start_month
        ),
        axis=1,
        result_type="expand",
    )
    fc["cal_year"], fc["cal_month"], fc["is_period13"] = cal[0], cal[1], cal[2]
    fc["contract"] = fc["account"].map(ac["contract"])
    fc["product"] = fc["account"].map(ac["product"])
    fc["in_scope"] = fc["account"].map(ac["in_scope"]).astype(str).eq("True")
    fc["amount"] = fc["amount"].round(2)

    warn["CHK01"] = (
        fc[fc["eoc"].isna()]
        .groupby(["account", "object_code"])["amount"]
        .agg(["count", "sum"])
        .reset_index()
    )
    warn["CHK02"] = (
        fc[fc["contract"].isna()].groupby("account")["amount"].agg(["count", "sum"]).reset_index()
    )
    return fc, warn


def parse_fa_lines(nonlabor: pd.DataFrame) -> pd.DataFrame:
    """F&A (IDEX) lines with their stated base: 'CHG 11.110% ON 6240 (02)  213.20'."""
    fa = nonlabor[nonlabor["consolidation"].eq("IDEX") & nonlabor["balance_type"].eq("AC")].copy()
    m = fa["description"].astype(str).str.extract(FA_LINE_RE)
    fa["rate_pct"] = pd.to_numeric(m[0], errors="coerce")
    fa["base_object"] = m[1]
    fa["base_amount"] = pd.to_numeric(m[3].str.replace(",", ""), errors="coerce")
    return fa
