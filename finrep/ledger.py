"""Generic ledger adapter: long-format CSV extracts -> ``fact_cost`` actuals and encumbrances.

Most accounting systems can export three flat files; this adapter reads them and produces the
same ``fact_cost`` columns the University of Arizona workbook adapter produces, so every table,
figure and check downstream is adapter-agnostic.

Input files (paths from ``[paths]`` in ``finrep.toml``; all columns read as text):

``actuals.csv``
    One row per posted non-payroll transaction:
    ``post_date, fiscal_year, fiscal_period, account, object_code, object_name, amount,
    doc_number, vendor, description[, wbs, po_number]``.
``payroll.csv``
    One row per payroll distribution line:
    ``fiscal_year, fiscal_period, account, object_code, person_id, salary_or_ere, hours, amount``,
    optionally ``post_date`` and ``earn_date`` (the last day of the pay period the line was earned
    in, ISO; the workforce view counts FTE by the months worked, P90).
    ``person_id`` is hashed with a local salt at read time (never published); hours on
    ``SALARY`` rows give FTE-months (hours / 173.33, decision P15).
``encumbrances.csv``
    Encumbrance *transactions* (positive when a commitment is recorded, negative when it is
    relieved): ``fiscal_year, fiscal_period, account, object_code, doc_number, vendor, amount,
    description[, po_number]``. The optional ``po_number`` names the purchase order a line belongs
    to (a payment, an amendment, the order's F&A), so ``po_map`` can map the order once (P89).
``control_totals.csv``
    The accounting system's own cumulative totals per account and period, used by check R2:
    ``fiscal_year, fiscal_period, account, cum_expense, open_encumbrance``.

WBS assignment, in order of precedence: an explicit ``wbs`` on the row; the purchase order's
``po_map`` row, by document or purchase order number: its ``wbs`` (split by ``pct`` across
several rows), else its pdmbomgen spec's (``costs.csv`` ``WBS``); the person's ``team_map`` row
(labor); the account's ``default_wbs``. Unmapped rows are warnings CHK01/CHK02/CHK04 and fail R4
when the account is in scope. Rows posted after the as-of month are dropped with warning CHK19
(the extract may run past the last closed month; actuals for open months are never reported).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, replace
from pathlib import Path

import pandas as pd

from finrep.actuals import STD_MONTH_HOURS, _salt, person_key
from finrep.config import Project, period_ord, team_map_shares
from finrep.periods import ua_period_to_calendar
from finrep.validate import try_norm

FACT_COLUMNS = [
    "fiscal_year",
    "fiscal_period",
    "period_ord",
    "cal_year",
    "cal_month",
    "is_period13",
    "account",
    "contract",
    "product",
    "in_scope",
    "object_code",
    "eoc",
    "wbs",
    "team",
    "person_key",
    "labor_category",
    "salary_or_ere",
    "source",
    "kind",
    "amount",
    "fte",
    "hours",
    "spec",
    "doc_number",
    "vendor",
    "description",
    "post_date",
    "earn_date",
    "src_file",
    "src_sheet",
    "src_row",
    "src_sha256",
    "snapshot_id",
]


#: How :func:`build_fact_actuals` placed a row on the WBS (``wbs_rule`` with ``explain=True``), in
#: order of precedence.
WBS_RULES = {
    "row": "the row's own wbs column",
    "po_map": "po_map.csv order -> costs.csv spec WBS",
    "po_map_wbs": "po_map.csv order -> its wbs",
    "team_map": "the person's team_map.csv row",
    "unmapped": "the account's default_wbs (person not in team_map, CHK04)",
    "default": "the account's default_wbs in accounts.csv",
}


def sha256(path: str | Path) -> str:
    """Hex SHA-256 of a file (provenance for every output)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class Ledger:
    """The three raw extracts plus the control totals, read as text, with their hashes.

    Attributes
    ----------
    actuals, payroll, encumbrances, control_totals : pandas.DataFrame
    files : dict of str to dict
        Provenance: one entry per frame (``file``, ``sha256``, ``rows``); an adapter may add more.
    per_row_sources : bool
        False (the CSV extracts): every row of a frame comes from the one file in ``files``.
        True: the frames carry their own ``src_file``, ``src_sheet`` and ``src_sha256`` per row
        (an adapter that reads several exports per frame, :mod:`finrep.ua_analytics`), and
        :func:`build_fact_actuals` keeps them.
    purchase_orders : pandas.DataFrame or None
        Purchase-order lines with an open/closed ``status``, when the accounting data has them
        (the UA Analytics PO report with an ``Encumbrance Flag``): ``account``, ``po_number``,
        ``vendor``, ``object_code``, ``status``, ``fiscal_year``, ``fiscal_period``,
        ``transaction_date``, ``available``, ``liquidated``. Management information for the open-PO
        list (:func:`finrep.tables.open_purchase_orders`); never part of cost. None when absent.
    """

    actuals: pd.DataFrame
    payroll: pd.DataFrame
    encumbrances: pd.DataFrame
    control_totals: pd.DataFrame
    files: dict[str, dict] = field(default_factory=dict)
    per_row_sources: bool = False
    purchase_orders: pd.DataFrame | None = None


FRAMES = ("actuals", "payroll", "encumbrances", "control_totals")


def open_po_lines(po: pd.DataFrame | None, as_of_ord: int) -> pd.DataFrame:
    """Return the PO report lines that make up the open commitments at the as-of (P71).

    Lines whose ``status`` is ``open``, posted through the as-of. A line with a fiscal year but no
    period is a balance brought forward: an order's net at the start of that year. When there are
    such lines, the latest year that has them (not after the as-of) is the starting point: its
    brought-forward lines and the lines of that year and later are used, and earlier years' lines,
    already summed in those balances, are not (an order closed at the year end has no such line and
    drops out). Without them, every open line through the as-of is used.

    Parameters
    ----------
    po : pandas.DataFrame or None
        :attr:`Ledger.purchase_orders`.
    as_of_ord : int
        ``fiscal_year * 100 + fiscal_period`` of the as-of.

    Returns
    -------
    pandas.DataFrame
        The lines, in their original order (empty when ``po`` is None or empty).
    """
    if po is None or not len(po):
        return pd.DataFrame(columns=[] if po is None else po.columns)
    p = po[po["status"].eq("open")]
    fy = pd.to_numeric(p["fiscal_year"], errors="coerce")
    fp = pd.to_numeric(p["fiscal_period"], errors="coerce")
    o = fy * 100 + fp
    through = (o <= as_of_ord) | (
        o.isna() & ~(fy > as_of_ord // 100)
    )  # a later year's balance forward is not yet
    p, fy, fp = (x[through] for x in (p, fy, fp))
    bf = fp.isna() & fy.notna() & (fy <= as_of_ord // 100)
    if bf.any():
        p = p[fy.isna() | (fy >= fy[bf].max())]
    return p


def filter_accounts(ledger: Ledger, accounts: list[str]) -> tuple[Ledger, pd.DataFrame]:
    """Keep only the listed accounts' rows (``[filter] accounts``) in every frame of a ledger.

    Parameters
    ----------
    ledger : Ledger
    accounts : list of str
        The Account Numbers to keep.

    Returns
    -------
    ledger : Ledger
        A copy whose four frames (and ``purchase_orders``) hold only the listed accounts' rows;
        ``files`` is unchanged.
    left_out : pandas.DataFrame
        One row per other account found (check CHK28): ``account``, ``rows``, and the dollars left
        out: ``actuals``, ``payroll`` and ``encumbrances`` (sums of ``amount``) and ``control``
        (the
        account's latest cumulative expense in ``control_totals``).
    """
    keep, kept, rest = set(accounts), {}, {}
    for name in FRAMES:
        df = getattr(ledger, name)
        acct = (
            df["account"].astype(str).str.strip()
            if "account" in df.columns
            else pd.Series("", index=df.index, dtype=object)
        )
        inside = acct.isin(keep)
        kept[name] = df[inside].reset_index(drop=True)
        rest[name] = df[~inside].assign(account=acct[~inside].replace("", "(blank)"))
    num = lambda s: pd.to_numeric(s, errors="coerce").fillna(0.0)  # noqa: E731
    rows = []
    for a in sorted(set().union(*(set(r["account"]) for r in rest.values()))):
        row = {"account": a, "rows": sum(int(r["account"].eq(a).sum()) for r in rest.values())}
        for name in ("actuals", "payroll", "encumbrances"):
            r = rest[name]
            row[name] = (
                round(float(num(r.loc[r["account"].eq(a), "amount"]).sum()), 2)
                if "amount" in r.columns
                else 0.0
            )
        c = rest["control_totals"]
        c = c[c["account"].eq(a)]
        latest = (
            (num(c["fiscal_year"]) * 100 + num(c["fiscal_period"])).idxmax() if len(c) else None
        )
        row["control"] = (
            round(float(num(c["cum_expense"])[latest]), 2) if latest is not None else 0.0
        )
        rows.append(row)
    left_out = pd.DataFrame(
        rows, columns=["account", "rows", "actuals", "payroll", "encumbrances", "control"]
    )
    po = ledger.purchase_orders
    if po is not None:
        kept["purchase_orders"] = po[po["account"].astype(str).str.strip().isin(keep)].reset_index(
            drop=True
        )
    return replace(ledger, **kept), left_out


def _money(s: pd.Series) -> pd.Series:
    return (
        pd.to_numeric(
            s.astype(str).str.replace(r"[$,\s]", "", regex=True).replace("", "0"), errors="raise"
        )
        .astype(float)
        .round(2)
    )


def read_ledger(project: Project) -> Ledger:
    """Read ``actuals``, ``payroll``, ``encumbrances`` and ``control_totals`` for a project.

    Parameters
    ----------
    project : Project

    Returns
    -------
    Ledger
        Frames with numeric ``amount``/``hours`` columns coerced; everything else stays text.
        :attr:`Ledger.files` records each file's SHA-256 and row count.

    Raises
    ------
    FileNotFoundError
        ``actuals`` or ``payroll`` is missing (``encumbrances`` and ``control_totals`` may be
        absent, giving empty frames).
    """
    frames, files = {}, {}
    required = {"actuals": True, "payroll": True, "encumbrances": False, "control_totals": False}
    for key, must in required.items():
        if not project.has(key) or not project.path(key).exists():
            if must:
                raise FileNotFoundError(
                    f"{key}: {project.path(key) if project.has(key) else 'not configured'}"
                )
            frames[key] = pd.DataFrame()
            continue
        path = project.path(key)
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
        df["src_row"] = range(2, len(df) + 2)  # spreadsheet row numbers (header = 1)
        files[key] = {"file": path.name, "sha256": sha256(path), "rows": len(df)}
        frames[key] = df
    for key in ("actuals", "encumbrances"):
        if len(frames[key]):
            frames[key]["amount"] = _money(frames[key]["amount"])
    if len(frames["payroll"]):
        frames["payroll"]["amount"] = _money(frames["payroll"]["amount"])
        frames["payroll"]["hours"] = pd.to_numeric(
            frames["payroll"]["hours"].replace("", "0")
        ).astype(float)
    if len(frames["control_totals"]):
        for c in ("cum_expense", "open_encumbrance"):
            if c in frames["control_totals"].columns:
                frames["control_totals"][c] = _money(frames["control_totals"][c])
    return Ledger(
        frames["actuals"],
        frames["payroll"],
        frames["encumbrances"],
        frames["control_totals"],
        files,
    )


def _sources(df: pd.DataFrame, ledger: Ledger, key: str) -> None:
    """Set ``src_file``/``src_sheet``/``src_sha256`` from ``ledger.files[key]``.

    Rows that carry their own sources keep them.
    """
    if ledger.per_row_sources:
        return
    df["src_file"], df["src_sheet"] = ledger.files[key]["file"], key
    df["src_sha256"] = ledger.files[key]["sha256"]


def _calendar(fc: pd.DataFrame, fy_start_month: int) -> pd.DataFrame:
    fc["fiscal_year"] = fc["fiscal_year"].astype(int)
    fc["fiscal_period"] = fc["fiscal_period"].astype(int)
    fc["period_ord"] = fc["fiscal_year"] * 100 + fc["fiscal_period"]
    cal = [
        ua_period_to_calendar(fy, fp, fy_start_month)
        for fy, fp in zip(fc["fiscal_year"], fc["fiscal_period"])
    ]
    fc["cal_year"] = [c[0] for c in cal]
    fc["cal_month"] = [c[1] for c in cal]
    fc["is_period13"] = [c[2] for c in cal]
    return fc


def split_labor(lab: pd.DataFrame, shares: pd.DataFrame) -> pd.DataFrame:
    """Give each payroll line its person's ``team``, ``wbs`` and ``labor_category``.

    These come from the person's ``team_map`` rows.

    A person with several rows (decision P69) has each line split across them by ``share``:
    ``amount``
    to the cent, with any rounding cent on the largest share so every line still sums to its
    original
    amount; ``hours`` and ``fte`` in proportion. A person with one row keeps the line whole; a
    person
    with none gets empty ``team``/``wbs`` (the account's default WBS follows, check CHK04).

    Parameters
    ----------
    lab : pandas.DataFrame
        Payroll lines with ``person_id``, ``amount``, ``hours`` and ``fte``.
    shares : pandas.DataFrame
        From :func:`finrep.config.team_map_shares`.

    Returns
    -------
    pandas.DataFrame
        ``lab`` with one row per line and ``team_map`` row (or one, unmatched), in the original
        order.
    """
    lab = lab.drop(
        columns=[c for c in ("team", "wbs", "labor_category") if c in lab.columns]
    ).copy()
    lab["_line"] = range(len(lab))
    out = lab.merge(shares, on="person_id", how="left", sort=False)
    for c in ("team", "wbs", "labor_category"):
        out[c] = out[c].fillna("")
    out["share"] = out["share"].fillna(1.0)
    out = _split_shares(out)
    return (
        out.sort_values("_line", kind="stable")
        .drop(columns=["_line", "share"])
        .reset_index(drop=True)
    )


def _split_shares(out: pd.DataFrame) -> pd.DataFrame:
    """Split the ``amount`` of lines that appear on several rows (same ``_line``) by ``share``.

    To the cent, with any rounding cent on the largest share so every line still sums to its
    original amount; ``hours`` and ``fte``, when present, in proportion. Rows of a line that
    appears once keep it whole.
    """
    split = out["_line"].duplicated(keep=False)
    if not split.any():
        return out
    amt = pd.to_numeric(out["amount"], errors="coerce").fillna(0.0)
    part = (amt * out["share"]).round(2)
    part[~split] = amt[~split]
    cents = (
        amt.groupby(out["_line"]).transform("first") - part.groupby(out["_line"]).transform("sum")
    ).round(2)
    top = out.assign(_s=out["share"]).sort_values(["_line", "_s"], ascending=[True, False]).index
    first = pd.Series(False, index=out.index)
    first[top[~out.loc[top, "_line"].duplicated()]] = True
    out["amount"] = (part + cents.where(first & split, 0.0)).round(2)
    for c in ("hours", "fte"):
        if c in out.columns:
            out.loc[split, c] = (
                pd.to_numeric(out.loc[split, c], errors="coerce").fillna(0.0)
                * out.loc[split, "share"]
            ).round(4)
    return out


#: Columns of :func:`unmapped_people`.
UNMAPPED_COLUMNS = [
    "person_id",
    "reason",
    "similar_team_map_id",
    "accounts",
    "first_period",
    "last_period",
    "lines",
    "hours",
    "amount",
]


def _id_shape(s: pd.Series) -> pd.Series:
    """Return an Employee Id without the spellings that break the join.

    Strips spaces, a trailing ``.0`` and leading zeros.
    """
    return s.astype(str).str.strip().str.replace(r"\.0+$", "", regex=True).str.lstrip("0")


def unmapped_people(payroll: pd.DataFrame, team_map: pd.DataFrame) -> pd.DataFrame:
    """List the people whose payroll falls back to their account's ``default_wbs``, one row each.

    These are the subjects of warning CHK04.

    The join is :func:`build_fact_actuals`'s, through :func:`split_labor`, so the people listed are
    exactly the ones CHK04 counts: a ``person_id`` absent from ``team_map``, or present only on
    rows with no ``wbs``. The table holds raw Employee Ids and is for fixing ``team_map`` locally:
    never write it to ``out/`` or anywhere git tracks. It holds no names (finrep never reads them,
    plan
    §9).

    Parameters
    ----------
    payroll : pandas.DataFrame
        :attr:`Ledger.payroll`: ``person_id``, ``account``, ``fiscal_year``, ``fiscal_period``,
        ``hours``, ``amount``.
    team_map : pandas.DataFrame
        The ``team_map`` table, read as text (may be empty).

    Returns
    -------
    pandas.DataFrame
        Columns :data:`UNMAPPED_COLUMNS`: ``reason`` is ``not in team_map`` or ``in team_map
        without a wbs``; ``similar_team_map_id`` is a ``team_map`` id that matches once spaces, a
        trailing ``.0`` and leading zeros are ignored (the id is mistyped there), else ``""``;
        ``accounts`` is comma-separated; ``first_period`` and ``last_period`` are period ordinals
        (``fiscal_year * 100 + fiscal_period``); ``lines``, ``hours`` and ``amount`` are the
        person's payroll lines and their totals. Sorted by ``amount``, largest first.
    """
    if not len(payroll):
        return pd.DataFrame(columns=UNMAPPED_COLUMNS)
    lab = payroll.copy()
    lab["person_id"] = lab["person_id"].astype(str)
    lab["hours"] = _money(lab["hours"]) if "hours" in lab.columns else 0.0
    lab["amount"] = _money(lab["amount"])
    lab["fte"] = lab["fte"] if "fte" in lab.columns else 0.0
    tm = team_map if team_map is not None else pd.DataFrame(columns=["person_id"])
    if len(tm):
        lab = split_labor(lab, team_map_shares(tm)[0])
    else:
        lab["wbs"] = ""
    miss = lab[lab["wbs"].eq("")].copy()
    if not len(miss):
        return pd.DataFrame(columns=UNMAPPED_COLUMNS)
    miss["_ord"] = [period_ord(y, p) for y, p in zip(miss["fiscal_year"], miss["fiscal_period"])]
    g = miss.groupby("person_id")
    out = pd.DataFrame(
        {
            "accounts": g["account"].agg(lambda s: ", ".join(sorted(set(s.astype(str))))),
            "first_period": g["_ord"].min(),
            "last_period": g["_ord"].max(),
            "lines": g.size(),
            "hours": g["hours"].sum().round(2),
            "amount": g["amount"].sum().round(2),
        }
    ).reset_index()
    known = set(tm["person_id"].astype(str)) if len(tm) else set()
    out["reason"] = [
        "in team_map without a wbs" if p in known else "not in team_map" for p in out["person_id"]
    ]
    shape = (
        dict(zip(_id_shape(pd.Series(sorted(known), dtype=str)), sorted(known))) if known else {}
    )
    out["similar_team_map_id"] = [
        shape.get(s, "") if r == "not in team_map" else ""
        for s, r in zip(_id_shape(out["person_id"]), out["reason"])
    ]
    out = out.sort_values(["amount", "person_id"], ascending=[False, True], kind="stable")
    return out[UNMAPPED_COLUMNS].reset_index(drop=True)


def _po_map_table(po_map: pd.DataFrame | None) -> pd.DataFrame | None:
    """Normalize ``po_map.csv`` for :func:`_map_orders` (None when the table is empty).

    Columns ``_key`` (``doc_number``), ``spec``, ``_po_wbs`` (``wbs``), ``_acct`` (``account``,
    ``""`` for every account) and ``share`` (``pct`` / 100, 1 when blank). Rule R7 has checked the
    table (:func:`finrep.config._po_map_issues`).
    """
    if po_map is None or not len(po_map):
        return None
    col = lambda c: po_map.get(c, pd.Series("", index=po_map.index)).astype(str).str.strip()  # noqa: E731
    return pd.DataFrame(
        {
            "_key": col("doc_number"),
            "spec": col("spec"),
            "_po_wbs": col("wbs").map(try_norm),
            "_acct": col("account"),
            "share": pd.to_numeric(col("pct").replace("", "100"), errors="coerce") / 100.0,
        }
    ).reset_index(drop=True)


def _map_orders(df: pd.DataFrame, pm: pd.DataFrame | None) -> pd.DataFrame:
    """Give actual or encumbrance rows their ``po_map`` ``spec`` and ``_po_wbs`` (P89).

    A row matches the ``po_map`` rows whose ``doc_number`` is the row's ``doc_number``, or else its
    ``po_number`` (the purchase order a payment, amendment or F&A line belongs to, when the
    adapter gives it). Rows naming the row's account win over rows for every account. A line
    matched by several rows (a split) becomes one row per share, ``amount`` to the cent with any
    rounding cent on the largest share, as :func:`split_labor` splits a person's payroll.

    Parameters
    ----------
    df : pandas.DataFrame
        Rows with ``account``, ``amount`` and ``doc_number`` (optional ``po_number``).
    pm : pandas.DataFrame or None
        From :func:`_po_map_table`.

    Returns
    -------
    pandas.DataFrame
        ``df`` with ``spec`` and ``_po_wbs`` (``""`` when unmapped), split rows in place.
    """
    df = df.copy()
    if pm is None or not len(df):
        df["spec"], df["_po_wbs"] = "", ""
        return df
    text = lambda c: (  # noqa: E731
        df[c].fillna("").astype(str).str.strip()
        if c in df.columns
        else pd.Series("", index=df.index)
    )
    keys = set(pm["_key"])
    doc, po_no, acct = text("doc_number"), text("po_number"), text("account")
    key = doc.where(doc.isin(keys), po_no.where(po_no.isin(keys), ""))
    own = set(zip(pm["_key"], pm["_acct"]))
    df["_line"] = range(len(df))
    df["_key"] = key.values
    df["_acct"] = [a if (k, a) in own else "" for k, a in zip(key, acct)]
    out = df.merge(pm, on=["_key", "_acct"], how="left", sort=False)
    out["spec"] = out["spec"].fillna("")
    out["_po_wbs"] = out["_po_wbs"].fillna("")
    out["share"] = out["share"].fillna(1.0)
    out = _split_shares(out)
    return (
        out.sort_values("_line", kind="stable")
        .drop(columns=["_line", "_key", "_acct", "share"])
        .reset_index(drop=True)
    )


def _wbs_from_spec(hw: pd.DataFrame | None, spec: str) -> str:
    """Look up the hardware model WBS of a spec (``""`` when unknown).

    Parameters
    ----------
    hw : pandas.DataFrame or None
        :func:`finrep.pdmbom.hardware_model` output indexed by ``spec`` (None when absent).
    spec : str
        A pdmbomgen spec id.

    Returns
    -------
    str
        The spec's ``wbs``, or ``""`` when the spec is unknown.
    """
    if hw is None or spec == "" or spec not in hw.index:
        return ""
    return str(hw.loc[spec, "wbs"])


def _place_nonlabor(
    df: pd.DataFrame, ac: pd.DataFrame, hw: pd.DataFrame | None, row_wbs: bool
) -> None:
    """Give non-labor rows their WBS and ``wbs_rule``: row ``wbs`` > ``po_map`` > ``default_wbs``.

    Parameters
    ----------
    df : pandas.DataFrame
        Actual or encumbrance rows with ``spec`` and ``account`` set; gets ``wbs`` and
        ``wbs_rule`` (in place).
    ac : pandas.DataFrame
        The ``accounts`` table indexed by ``account``; supplies ``default_wbs``.
    hw : pandas.DataFrame or None
        The hardware model indexed by ``spec``, for :func:`_wbs_from_spec`.
    row_wbs : bool
        Honour the row's own ``wbs`` column when it has one (actuals); encumbrances have none.

    Notes
    -----
    The rules are :data:`WBS_RULES` ``row``, ``po_map_wbs`` or ``po_map`` (the ``po_map`` row's
    own ``wbs``, else its spec's) and ``default``, in that order. ``_po_wbs`` (from
    :func:`_map_orders`) is consumed.
    """
    explicit = (
        df["wbs"].map(try_norm)
        if row_wbs and "wbs" in df.columns
        else pd.Series("", index=df.index)
    )
    from_map = (
        df.pop("_po_wbs").fillna("").astype(str)
        if "_po_wbs" in df.columns
        else pd.Series("", index=df.index)
    )
    from_spec = df["spec"].map(lambda s: _wbs_from_spec(hw, s))
    df["wbs"] = explicit.where(explicit.ne(""), from_map.where(from_map.ne(""), from_spec))
    df["wbs_rule"] = WBS_RULES["row"]
    df.loc[explicit.eq(""), "wbs_rule"] = WBS_RULES["po_map"]
    df.loc[explicit.eq("") & from_map.ne(""), "wbs_rule"] = WBS_RULES["po_map_wbs"]
    df.loc[df["wbs"].eq(""), "wbs_rule"] = WBS_RULES["default"]
    df["wbs"] = df["wbs"].where(df["wbs"].ne(""), df["account"].map(ac["default_wbs"]))


def _place_labor(lab: pd.DataFrame, ac: pd.DataFrame, tm: pd.DataFrame) -> pd.DataFrame:
    """Give payroll rows their team, WBS and ``wbs_rule``: ``team_map`` > ``default_wbs``.

    Parameters
    ----------
    lab : pandas.DataFrame
        Payroll rows with ``person_id`` and ``account``.
    ac : pandas.DataFrame
        The ``accounts`` table indexed by ``account``; supplies ``default_wbs``.
    tm : pandas.DataFrame
        The ``team_map`` table (may be empty).

    Returns
    -------
    lab : pandas.DataFrame
        The rows (split per :func:`split_labor` when ``tm`` has rows) with ``team``, ``wbs``,
        ``labor_category`` and ``wbs_rule``; people not in ``team_map`` fall to the account's
        ``default_wbs`` with team ``(unmapped)``.
    f04 : pandas.DataFrame
        Warning CHK04: distinct unmapped ``people`` per ``account``.
    """
    if len(tm):
        lab = split_labor(lab, team_map_shares(tm)[0])
    else:
        lab["team"], lab["wbs"], lab["labor_category"] = "", "", ""
    unmapped = lab["wbs"].eq("")
    lab["wbs_rule"] = WBS_RULES["team_map"]
    lab.loc[unmapped, "wbs_rule"] = WBS_RULES["unmapped"]
    lab.loc[unmapped, "wbs"] = lab.loc[unmapped, "account"].map(ac["default_wbs"])
    lab.loc[unmapped, "team"] = "(unmapped)"
    f04 = (
        lab.loc[unmapped].groupby("account")["person_key"].nunique().rename("people").reset_index()
    )
    return lab, f04


def _actual_rows(
    ledger: Ledger, ac: pd.DataFrame, po: pd.DataFrame | None, hw: pd.DataFrame | None
) -> pd.DataFrame:
    """Non-labor actuals as ``fact_cost`` rows of kind ``actual``, placed on their WBS.

    Parameters
    ----------
    ledger : Ledger
        Its ``actuals`` frame.
    ac, po, hw : pandas.DataFrame
        ``accounts`` indexed by ``account``, ``po_map`` from :func:`_po_map_table` (or None) and
        the hardware model indexed by ``spec`` (or None).

    Returns
    -------
    pandas.DataFrame
        One row per ledger line with the labor columns blank and the sources set.
    """
    gl = ledger.actuals.copy()
    gl["source"], gl["kind"] = "ledger_actual", "actual"
    gl = _map_orders(gl, po)
    _place_nonlabor(gl, ac, hw, row_wbs=True)
    gl["team"], gl["person_key"], gl["labor_category"], gl["salary_or_ere"] = "", "", "", ""
    gl["fte"], gl["hours"] = 0.0, 0.0
    _sources(gl, ledger, "actuals")
    return gl


def _payroll_rows(
    ledger: Ledger, ac: pd.DataFrame, tm: pd.DataFrame, salt: str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Payroll lines as person-keyed ``fact_cost`` rows of kind ``actual``.

    Parameters
    ----------
    ledger : Ledger
        Its ``payroll`` frame.
    ac : pandas.DataFrame
        ``accounts`` indexed by ``account``.
    tm : pandas.DataFrame
        The ``team_map`` table (may be empty).
    salt : str
        The project's hashing salt for :func:`finrep.actuals.person_key`.

    Returns
    -------
    lab : pandas.DataFrame
        Rows with ``person_key`` (``person_id`` dropped), ``fte`` from ``SALARY`` hours, the
        placement from :func:`_place_labor`, blank order columns and the optional ``post_date``.
    f04 : pandas.DataFrame
        Warning CHK04 from :func:`_place_labor`.
    """
    lab = ledger.payroll.copy()
    lab["source"], lab["kind"] = "ledger_payroll", "actual"
    lab["person_key"] = lab["person_id"].map(lambda v: person_key(v, salt))
    lab["salary_or_ere"] = lab["salary_or_ere"].str.upper()
    ere = lab["salary_or_ere"].eq("ERE")
    lab["fte"] = (lab["hours"].where(~ere, 0.0) / STD_MONTH_HOURS).round(4)
    lab, f04 = _place_labor(lab, ac, tm)
    lab["spec"], lab["doc_number"], lab["vendor"], lab["description"] = "", "", "", ""
    # optional pay date (pay-period end) per line: lets the expense summary group labor by pay
    # period
    lab["post_date"] = (
        lab["post_date"].fillna("").astype(str) if "post_date" in lab.columns else ""
    )
    # optional last day of the pay period each line was earned in: the workforce view counts
    # FTE in the months worked, not the months paid (P90)
    lab["earn_date"] = (
        lab["earn_date"].fillna("").astype(str) if "earn_date" in lab.columns else ""
    )
    _sources(lab, ledger, "payroll")
    return lab.drop(columns=["person_id"]), f04


def _encumbrance_rows(
    ledger: Ledger, ac: pd.DataFrame, po: pd.DataFrame | None, hw: pd.DataFrame | None
) -> pd.DataFrame:
    """Encumbrance transactions as ``fact_cost`` rows of kind ``encumbrance``.

    Parameters
    ----------
    ledger : Ledger
        Its ``encumbrances`` frame (may be empty, in which case it is returned as is).
    ac, po, hw : pandas.DataFrame
        As for :func:`_actual_rows`.

    Returns
    -------
    pandas.DataFrame
        Rows placed by ``po_map`` spec then ``default_wbs`` (an encumbrance has no row ``wbs``),
        with the labor columns blank and the sources set.
    """
    enc = ledger.encumbrances.copy()
    if not len(enc):
        return enc
    enc["source"], enc["kind"] = "ledger_encumbrance", "encumbrance"
    enc = _map_orders(enc, po)
    _place_nonlabor(enc, ac, hw, row_wbs=False)
    enc["team"], enc["person_key"], enc["labor_category"], enc["salary_or_ere"] = "", "", "", ""
    enc["fte"], enc["hours"], enc["post_date"] = 0.0, 0.0, ""
    _sources(enc, ledger, "encumbrances")
    return enc


def _assemble(
    parts: list[pd.DataFrame],
    oc: pd.DataFrame,
    ac: pd.DataFrame,
    fy_start_month: int,
    explain: bool,
) -> pd.DataFrame:
    """Add the account and object-code columns to each part and stack them as ``fact_cost``.

    Parameters
    ----------
    parts : list of pandas.DataFrame
        The actual, payroll and (when present) encumbrance rows; each is updated in place.
    oc : pandas.DataFrame
        ``object_codes`` indexed by ``object_code``; supplies ``eoc`` (``ERE`` lines are
        ``FRINGE``).
    ac : pandas.DataFrame
        ``accounts`` indexed by ``account``; supplies ``contract``, ``product``, ``in_scope``.
    fy_start_month : int
        For the calendar columns (:func:`_calendar`).
    explain : bool
        Unused: ``wbs_rule`` is always kept after :data:`FACT_COLUMNS` here (CHK18 reads it) and
        :func:`build_fact_actuals` drops it unless asked to explain.

    Returns
    -------
    pandas.DataFrame
        Columns :data:`FACT_COLUMNS` (plus ``wbs_rule`` with ``explain``), ``amount`` rounded to
        cents and ``wbs`` as text, every row of every part.
    """
    for df in parts:
        df["eoc"] = df["object_code"].map(oc["eoc"])
        if "salary_or_ere" in df.columns:
            df.loc[df["salary_or_ere"].eq("ERE"), "eoc"] = "FRINGE"
        df["contract"] = df["account"].map(ac["contract"])
        df["product"] = df["account"].map(ac["product"])
        df["in_scope"] = df["account"].map(ac["in_scope"]).astype(str).str.lower().eq("true")
        df["snapshot_id"] = 0
        for c in ("object_name", "description", "vendor", "doc_number", "post_date", "earn_date"):
            if c not in df.columns:
                df[c] = ""
    cols = FACT_COLUMNS + ["wbs_rule"]  # dropped by build_fact_actuals unless explain
    fc = pd.concat([df.reindex(columns=cols) for df in parts], ignore_index=True)
    fc = _calendar(fc, fy_start_month)
    fc["amount"] = fc["amount"].astype(float).round(2)
    fc["wbs"] = fc["wbs"].fillna("").astype(str)
    return fc


def _drop_open_months(
    fc: pd.DataFrame, as_of_ord: int, warn: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Drop rows posted after the as-of month, recording them as warning CHK19.

    Parameters
    ----------
    fc : pandas.DataFrame
        Assembled ``fact_cost`` rows with ``period_ord``.
    as_of_ord : int
        :attr:`Project.as_of_ord`; rows with a later ``period_ord`` are dropped.
    warn : dict of str to pandas.DataFrame
        Gets ``CHK19``: count and sum of the dropped amounts per ``kind`` and ``account``.

    Returns
    -------
    pandas.DataFrame
        The remaining rows, reindexed from 0.
    """
    post = fc["period_ord"] > as_of_ord
    warn["CHK19"] = (
        fc[post].groupby(["kind", "account"])["amount"].agg(["count", "sum"]).reset_index()
    )
    return fc[~post].reset_index(drop=True)


def _unmapped_warnings(
    fc: pd.DataFrame, hw: pd.DataFrame | None, has_enc: bool, warn: dict[str, pd.DataFrame]
) -> None:
    """Record warnings CHK01, CHK02 and (with a hardware model and encumbrances) CHK18.

    Parameters
    ----------
    fc : pandas.DataFrame
        The final ``fact_cost`` rows.
    hw : pandas.DataFrame or None
        The hardware model indexed by ``spec``; its WBS set identifies hardware elements.
    has_enc : bool
        Whether the ledger had encumbrance rows (CHK18 is only computed then).
    warn : dict of str to pandas.DataFrame
        Gets ``CHK01`` (object codes with no ``eoc``, per account), ``CHK02`` (accounts not in
        ``accounts.csv``) and ``CHK18`` (encumbrances on a hardware WBS with no ``po_map`` spec,
        except orders ``po_map`` places there by ``wbs`` on purpose).
    """
    warn["CHK01"] = (
        fc[fc["eoc"].isna()]
        .groupby(["account", "object_code"])["amount"]
        .agg(["count", "sum"])
        .reset_index()
    )
    warn["CHK02"] = (
        fc[fc["contract"].isna()].groupby("account")["amount"].agg(["count", "sum"]).reset_index()
    )
    if hw is not None and has_enc:
        hw_wbs = set(hw["wbs"])
        chosen = fc.get("wbs_rule", pd.Series("", index=fc.index)).eq(WBS_RULES["po_map_wbs"])
        e = fc[
            (fc["kind"] == "encumbrance") & fc["wbs"].isin(hw_wbs) & fc["spec"].eq("") & ~chosen
        ]
        warn["CHK18"] = e.groupby(["account", "doc_number"])["amount"].sum().reset_index()


def build_fact_actuals(
    project: Project,
    ledger: Ledger,
    hardware: pd.DataFrame | None = None,
    salt_file: Path | None = None,
    explain: bool = False,
) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Map the ledger to ``fact_cost`` rows of kind ``actual`` and ``encumbrance``.

    Parameters
    ----------
    project : Project
        Supplies ``object_codes``, ``accounts``, ``team_map`` and ``po_map``.
    ledger : Ledger
        From :func:`read_ledger`.
    hardware : pandas.DataFrame, optional
        :func:`finrep.pdmbom.hardware_model` output; gives each spec its WBS and EOC so purchase
        orders mapped in ``po_map`` land on the hardware element.
    salt_file : pathlib.Path, optional
        Where the per-project hashing salt lives (default ``<project>/data/.salt``, git-ignored).
    explain : bool, optional
        Add a ``wbs_rule`` column saying how each row got its WBS (see :data:`WBS_RULES`); used
        by ``finrep build --explain-wbs`` and check CHK33. Off by default, so ``fact_cost.csv`` is
        unchanged.

    Returns
    -------
    fact : pandas.DataFrame
        Columns :data:`FACT_COLUMNS` (plus ``wbs_rule`` with ``explain``). Labor rows are
        person-keyed (salted hash) and must stay local; every published view aggregates them.
    warnings : dict of str to pandas.DataFrame
        ``CHK01`` unmapped object codes, ``CHK02`` unmapped accounts, ``CHK04`` people not in
        ``team_map``, ``CHK18`` hardware-WBS encumbrances with no ``po_map`` spec.

    Notes
    -----
    WBS placement, in order of precedence (:data:`WBS_RULES`): the row's own ``wbs``
    (:func:`_place_nonlabor`), the purchase order's spec WBS, the person's ``team_map`` row
    (:func:`_place_labor`), the account's ``default_wbs``. The parts are stacked by
    :func:`_assemble`; rows after the as-of month are dropped by :func:`_drop_open_months`.
    """
    oc = project.table("object_codes").set_index("object_code")
    ac = project.table("accounts").set_index("account")
    tm = project.table("team_map").copy()
    po = _po_map_table(project.table("po_map"))
    hw = hardware.set_index("spec") if hardware is not None and len(hardware) else None
    salt = _salt(salt_file or project.root / "data" / ".salt")
    warn: dict[str, pd.DataFrame] = {}

    gl = _actual_rows(ledger, ac, po, hw)
    lab, warn["CHK04"] = _payroll_rows(ledger, ac, tm, salt)
    enc = _encumbrance_rows(ledger, ac, po, hw)

    parts = [gl, lab] + ([enc] if len(enc) else [])
    fc = _assemble(parts, oc, ac, project.fy_start_month, explain)
    fc = _drop_open_months(fc, project.as_of_ord, warn)
    _unmapped_warnings(fc, hw, len(enc) > 0, warn)
    if not explain:
        fc = fc.drop(columns=["wbs_rule"])
    return fc, warn
