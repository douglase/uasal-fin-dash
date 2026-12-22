"""Bridge to the pdmbomgen budget tables (plan §6.2, milestone M4).

pdmbomgen's cost model of record is two CSV tables next to the CAD BOM export:
``specs.csv`` (``File, Spec[, Note]``: which procurement category covers each CAD file) and
``costs.csv`` (``Spec, WAG, ROM, Quote, Note, ...``: what each category costs). *Every extra
column passes through pdmbomgen untouched*, so this bridge needs no pdmbomgen change: the
budget repository adds ``WBS``, ``EOC`` and ``Need By`` columns and this module reads them.

Rules implemented here

* ``Best = Quote, else ROM, else WAG`` (pdmbomgen's rule, recomputed; decision P3 forbids
  reading the generated ``*_Budget.xlsx``, whose formula cells carry no cached values).
* A *cost-only spec* is a ``costs.csv`` row whose spec covers no part of the BOM (planned
  ahead of CAD). pdmbomgen omits it from its total and warns V16; finrep carries it as its own
  ETC line and excludes it from the R6 reconciliation (decision P30).
* ``remaining = max(Best - actual, open encumbrance)`` per spec: the estimate to complete is what
  the cost model still expects, but never less than what is already on order (open purchase
  orders become cost when invoiced). It is phased into the ``Need By`` month (or the month after
  the as-of date if that is already past); a ``Note`` containing ``[closed]`` zeroes the
  remainder. A spec whose ``actual + encumbered`` already exceeds ``Best`` is warning CHK23: the
  WAG/ROM/Quote in ``costs.csv`` is stale and the budget repository should update it.
* The WAG/ROM/Quote maturity travels to the report as *estimate confidence* (T5, F5).
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

import pandas as pd

from finrep.config import Project, cal_to_fiscal, parse_month, period_ord
from finrep.validate import try_norm

try:  # pdmbomgen is optional at runtime; its money parser is reused when present
    from bomgen import _parse_money as _bomgen_money
except Exception:  # pragma: no cover
    _bomgen_money = None

MATURITY = ["Quote", "ROM", "WAG"]


def parse_money(s: str) -> float | None:
    """Parse ``'$18,500'`` -> ``18500.0``; blank or unparseable -> ``None``.

    Delegates to pdmbomgen's parser when it is installed so both tools agree.

    Examples
    --------
    >>> parse_money("$18,500")
    18500.0
    >>> parse_money("TBD") is None
    True
    """
    if _bomgen_money is not None:
        return _bomgen_money(s)
    t = re.sub(r"[$,\s]", "", str(s or ""))
    try:
        return float(t) if t else None
    except ValueError:
        return None


def read_costs(path: str | Path) -> pd.DataFrame:
    """Read ``costs.csv`` and compute ``best`` and ``maturity`` per spec.

    Returns
    -------
    pandas.DataFrame
        One row per spec with the pass-through columns preserved and these added:
        ``wag, rom, quote`` (floats or NaN), ``best``, ``maturity`` (``Quote``/``ROM``/``WAG``
        or ``uncosted``), ``wbs`` (normalized from ``WBS``), ``eoc`` (from ``EOC``),
        ``need_by`` (from ``Need By``, else ``Due``), ``closed`` (``[closed]`` in the note). A
        ``WBS`` cell may
        be ``"5.1.7.1 Schmidt Optics"``: the code is its first token, the rest is pdmbomgen's lane
        label.
    """
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    return _costs_frame(rows, reader.fieldnames or [])


def _costs_frame(rows: list[dict], columns: list[str]) -> pd.DataFrame:
    """:func:`read_costs` on rows already read (none, for a project without a pdmbomgen budget)."""
    df = pd.DataFrame(rows, columns=columns).fillna("")
    df = df.rename(columns={"Spec": "spec"})
    for col in ("WAG", "ROM", "Quote"):
        df[col.lower()] = df.get(col, "").map(parse_money)
    best, mat = [], []
    for _, r in df.iterrows():
        for col in MATURITY:
            v = r[col.lower()]
            if v is not None and v == v:
                best.append(float(v))
                mat.append(col)
                break
        else:
            best.append(float("nan"))
            mat.append("uncosted")
    df["best"], df["maturity"] = best, mat
    # pdmbomgen also reads the WBS column (lane labels for its Sankey), so a cell may carry a title
    # after the
    # code, e.g. "5.1.7.1 Schmidt Optics": the code is the first token.
    df["wbs"] = (
        df["WBS"].map(lambda v: try_norm(str(v).split()[0]) if str(v).strip() else "")
        if "WBS" in df.columns
        else ""
    )
    df["eoc"] = df["EOC"].str.strip() if "EOC" in df.columns else ""
    nb = df["Need By"] if "Need By" in df.columns else pd.Series("", index=df.index)
    due = df["Due"] if "Due" in df.columns else pd.Series("", index=df.index)
    df["need_by"] = nb.where(nb.astype(str).str.strip().ne(""), due).astype(str).str.strip()
    df["closed"] = df.get("Note", pd.Series("", index=df.index)).str.contains(
        r"\[closed\]", case=False
    )
    df["uncertainty"] = df["Uncertainty"] if "Uncertainty" in df.columns else ""
    df["vendor"] = df["Vendor"] if "Vendor" in df.columns else ""
    df["note"] = df["Note"] if "Note" in df.columns else ""
    df = df[df["spec"].astype(str).str.strip().ne("")].reset_index(drop=True)
    return df


def read_specs(path: str | Path) -> pd.DataFrame:
    """Read ``specs.csv`` (``File, Spec, Note``)."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    return df.rename(columns={"File": "file", "Spec": "spec", "Note": "note"})


#: Encodings tried, in order, for a PDM BOM export: SolidWorks PDM writes UTF-16 with a byte-order
#: mark; other tools write UTF-8 (with or without one) or Windows-1252. The order is pdmbomgen's.
BOM_ENCODINGS = ("utf-8-sig", "utf-16", "cp1252")


def bom_files(path: str | Path) -> set[str]:
    """Filenames (``Number`` column, case-folded, stripped) present in a PDM BOM export.

    The file is read in the first of :data:`BOM_ENCODINGS` that decodes it.
    """
    for enc in BOM_ENCODINGS:
        try:
            df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding=enc)
            break
        except (UnicodeDecodeError, UnicodeError):
            continue
    else:  # cp1252 decodes almost anything; reached only for a file no encoding reads
        raise ValueError(f"{path}: cannot read the BOM export as {', '.join(BOM_ENCODINGS)}")
    col = "Number" if "Number" in df.columns else df.columns[2]
    return {str(v).strip().lower() for v in df[col] if str(v).strip()}


def hardware_model(project: Project) -> pd.DataFrame:
    """Join ``costs.csv``, ``specs.csv`` and the BOM into one hardware cost model.

    Parameters
    ----------
    project : Project
        Uses ``[budget].costs``, ``[budget].specs`` and ``[budget].bom``. Without
        ``[budget].costs``
        (no pdmbomgen budget) the model has no rows.

    Returns
    -------
    pandas.DataFrame
        :func:`read_costs` columns plus ``in_bom`` (the spec covers at least one BOM file:
        False marks a *cost-only spec*), ``files`` (count of specs.csv rows) and
        ``need_by_ord`` (``fiscal_year*100 + fiscal_period`` of ``need_by``, or NaN).
    """
    # a project without a pdmbomgen budget has no hardware rows (R6 then has nothing to reconcile)
    costs = (
        read_costs(project.path("costs"))
        if project.has("costs")
        else _costs_frame([], ["Spec", "WAG", "ROM", "Quote"])
    )
    specs = (
        read_specs(project.path("specs"))
        if project.has("specs")
        else pd.DataFrame(columns=["file", "spec"])
    )
    bom = bom_files(project.path("bom")) if project.has("bom") else set()
    present = specs[specs["file"].str.strip().str.lower().isin(bom)] if len(specs) else specs
    costs["files"] = (
        costs["spec"].map(specs.groupby("spec").size()).fillna(0).astype(int) if len(specs) else 0
    )
    costs["in_bom"] = costs["spec"].isin(set(present["spec"])) if len(present) else False

    def ord_of(s):
        if not s:
            return float("nan")
        y, m = parse_month(s)
        return float(period_ord(*cal_to_fiscal(y, m, project.fy_start_month)))

    costs["need_by_ord"] = costs["need_by"].map(ord_of)
    return costs


def bomgen_api_total(project: Project) -> float | None:
    """Run pdmbomgen's own budget roll-up on the project's BOM and return its Best total.

    Uses the installed ``bomgen`` package (``pip install "pdmbomgen @
    git+https://github.com/douglase/pdmbomgen"``)
    exactly as the ``bomgen`` command does, so R6 compares finrep's recomputation with the tool of
    record rather than with a saved log. Returns ``None`` when pdmbomgen is not installed or the
    project has no ``[budget].bomgen_toml``.
    """
    try:
        import bomgen as bg
    except Exception:
        return None
    if not (project.has("bomgen_toml") and project.has("bom")):
        return None
    warnings: list[str] = []
    cfg = bg.load_config(project.path("bomgen_toml"))
    header, rows = bg.read_csv(project.path("bom"))
    root = bg.build_tree(header, rows, cfg, warnings)
    bg.derive(root, cfg)
    external = False
    if project.has("specs"):
        bg.apply_spec_table(root, bg.read_spec_table(project.path("specs"), warnings), warnings)
        external = True
    costs, cost_cols = bg.read_cost_table(project.path("costs"), warnings)
    rollup = bg.budget_rollup(
        root,
        cfg,
        warnings,
        header=header,
        costs=costs,
        cost_cols=cost_cols,
        external_specs=external,
    )
    try:
        return round(float(rollup["counts"]["totalBest"]), 2)
    except (KeyError, TypeError):
        return None


def bomgen_log_total(path: str | Path) -> float | None:
    """Pull ``total Best $…`` out of a saved bomgen build log, if the file exists."""
    p = Path(path)
    if not p.exists():
        return None
    m = re.search(r"total Best \$\s*([\d,]+(?:\.\d+)?)", p.read_text(errors="replace"))
    return float(m.group(1).replace(",", "")) if m else None


def reconcile_r6(hw: pd.DataFrame, log_total: float | None) -> dict:
    """Rule R6: Σ Best over specs **in the BOM** must equal bomgen's own total.

    Returns
    -------
    dict
        ``finrep_total``, ``bomgen_total`` (None when no log), ``delta``, ``cost_only`` (list of
        specs excluded), ``status`` (``PASS``/``FAIL``/``INFO`` when no log is available).
    """
    in_bom = hw[hw["in_bom"] & hw["best"].notna()]
    total = round(float(in_bom["best"].sum()), 2)
    cost_only = sorted(hw.loc[~hw["in_bom"], "spec"])
    if log_total is None:
        return dict(
            finrep_total=total, bomgen_total=None, delta=None, cost_only=cost_only, status="INFO"
        )
    delta = round(total - log_total, 2)
    return dict(
        finrep_total=total,
        bomgen_total=log_total,
        delta=delta,
        cost_only=cost_only,
        status="PASS" if abs(delta) < 0.005 else "FAIL",
    )


def hardware_status(hw: pd.DataFrame, fact: pd.DataFrame, as_of_ord: int) -> pd.DataFrame:
    """Per-spec actuals, open encumbrance and remaining estimate-to-complete (T5).

    Parameters
    ----------
    hw : pandas.DataFrame
        :func:`hardware_model` output.
    fact : pandas.DataFrame
        ``fact_cost`` actuals and encumbrances carrying a ``spec`` column (from ``po_map``).
    as_of_ord : int
        Period key of the as-of month; only rows at or before it count.

    Returns
    -------
    pandas.DataFrame
        ``spec, wbs, eoc, maturity, best, actual, encumbered, remaining, need_by, in_bom,
        closed, vendor, note, over_best``. ``remaining`` is ``max(best - actual, encumbered)``,
        0 for closed specs, the open encumbrance for uncosted specs that have one and NaN
        otherwise (never 0; warning CHK14). ``over_best`` (CHK23) flags
        ``actual + encumbered > best``.
    """
    f = fact[fact["period_ord"] <= as_of_ord]
    if (
        "eoc" in f.columns
    ):  # a spec's cost basis is direct cost; F&A on its order is not part of it (P89)
        f = f[f["eoc"].ne("INDIRECT")]
    act = f[f["kind"].eq("actual")].groupby("spec")["amount"].sum()
    enc = f[f["kind"].eq("encumbrance")].groupby("spec")["amount"].sum()
    out = hw[
        [
            "spec",
            "wbs",
            "eoc",
            "maturity",
            "best",
            "need_by",
            "in_bom",
            "closed",
            "vendor",
            "note",
            "uncertainty",
        ]
    ].copy()
    out["actual"] = out["spec"].map(act).fillna(0.0).round(2)
    out["encumbered"] = out["spec"].map(enc).fillna(0.0).round(2)
    rem = (
        pd.concat([(out["best"] - out["actual"]).clip(lower=0), out["encumbered"]], axis=1)
        .max(axis=1)
        .round(2)
    )
    rem = rem.where(~out["closed"], 0.0)
    uncosted = out["best"].isna()
    out["remaining"] = rem.where(
        ~uncosted, out["encumbered"].where(out["encumbered"] > 0, float("nan"))
    )
    out["over_best"] = (~uncosted) & ((out["actual"] + out["encumbered"]) > out["best"] + 0.005)
    return out


def hardware_etc_rows(
    status: pd.DataFrame, project: Project, accounts_default: str
) -> pd.DataFrame:
    """Phase each spec's ``remaining`` into forecast rows.

    The rows carry ``kind='forecast'`` and ``source='hw_fcst'``.

    The remainder lands in the ``need_by`` month, or in the month after the as-of date when
    ``need_by`` is blank or already past (plan §6.2 default: lump in the need-by month).

    Parameters
    ----------
    status : pandas.DataFrame
        From :func:`hardware_status`.
    project : Project
    accounts_default : str
        Account to book hardware forecasts to (the hardware task's job order).

    Returns
    -------
    pandas.DataFrame
        ``fact_cost``-shaped rows (subset of columns) with ``spec`` set.
    """
    nxt = project.as_of_ord
    fy, fp = divmod(nxt, 100)
    fy, fp = (fy + 1, 1) if fp >= 12 else (fy, fp + 1)
    next_ord = period_ord(fy, fp)
    rows = []
    for _, r in status.iterrows():
        if not (r["remaining"] == r["remaining"]) or r["remaining"] <= 0:
            continue
        o = float("nan")
        if r["need_by"]:
            y, m = parse_month(r["need_by"])
            o = period_ord(*project.cal_to_period(y, m))
        o = int(o) if o == o and o > project.as_of_ord else next_ord
        rows.append(
            dict(
                fiscal_year=o // 100,
                fiscal_period=o % 100,
                account=accounts_default,
                object_code="",
                eoc=r["eoc"] or "MATERIALS",
                wbs=r["wbs"],
                team="",
                person_key="",
                source="hw_fcst",
                kind="forecast",
                amount=round(float(r["remaining"]), 2),
                fte=0.0,
                hours=0.0,
                spec=r["spec"],
                description=f"{r['maturity']} remainder",
            )
        )
    return pd.DataFrame(rows)
