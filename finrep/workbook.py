# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Read UA *Monthly Financial Report* workbooks (one .xlsx per month, many sheets).

Plan refs: §5.1-5.2 (profile first; fail loudly), §5.8 (export quirks), §9 (data handling),
decisions P8 (multi-stream), P11 (time key), P40-P46 (this loader).

What the May/June 2026 workbooks showed (receipts in the project's verification log):
* Stream sheets keep identical headers month to month; only sheet NAMES change
  ("May Transaction Detail" vs "June Transactions Detail"). So sheets are classified by
  HEADER SIGNATURE, and names only decide ITD vs monthly-window scope.
* Monthly transaction/payroll sheets are POSTING WINDOWS (May: posted 2026-05-11..06-08,
  June: 06-08..07-08), not complete fiscal periods. Only "ITD" / "No EE" sheets are
  complete by period.
* SOBO sheets are not decoys: they are the ONLY detail for the project's admin-support
  accounts. Their data block ends at the first blank row; pasted pivots follow.
* Headers carry non-breaking spaces and duplicates (Object Code x3, Document Number x2,
  Account Number x2); duplicates are suffixed "#2", "#3".
* Per-person pay rates, position numbers and names are never read (FORBIDDEN / NOT_READ).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from finrep.ingest_ua_raw import FORBIDDEN_HEADERS

# Columns we never materialize: per-person pay rates / re-identifiers (§9, FORBIDDEN_HEADERS)
# and person names (person identity is carried only as a salted hash of Employee Id).
NOT_READ = set(FORBIDDEN_HEADERS) | {"Employee Name", "Account Supervisor", "Supervisor Name"}

ROLE_SIGNATURES: dict[str, set[str]] = {
    "control": {
        "Account Number",
        "Budget",
        "Total Expense and Transfers Out",
        "Encumbrances and Pre-Encumbrances",
    },
    "payroll": {
        "Salary or ERE",
        "Fiscal Year",
        "Fiscal Period",
        "Employee Id",
        "Object Code",
        "Expenditure Amount",
        "Hours Worked",
        "Post Date",
    },
    "gl": {
        "Account Number",
        "Object Code",
        "Consolidation Code",
        "Current Month Actuals",
        "Encumbrance Amount",
        "Fiscal Year",
        "Period Number",
        "Balance Type Code",
        "Post Date",
    },
    "po_ledger": {
        "PO Number",
        "Account Number",
        "Object Code",
        "Available Balance of Encumbrance",
        "Liquidated Encumbrance",
    },
}
ITD_NAME_RE = re.compile(r"\bITD\b|No\s*EE", re.I)
MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
        1,
    )
}
HEADER_SEARCH_ROWS = 10


def norm_header(h) -> str:
    r"""Normalize a header cell: ``'Account\xa0Number' -> 'Account Number'``.

    Non-breaking spaces become spaces; newlines and runs of spaces collapse to one.
    """
    return re.sub(r"\s+", " ", str(h if h is not None else "").replace("\xa0", " ")).strip()


def sha256(path: str | Path) -> str:
    """Return the hex SHA-256 digest of a file, read in 1 MiB chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def asof_from_filename(name: str, fy_start_month: int = 7) -> tuple[int, int]:
    """'May_2026_Monthly_Financial_Report…' -> (2026, 11): UA FY is named by the year it ends."""
    m = re.search(
        r"(?i)(january|february|march|april|may|june|july|august|september|"
        r"october|november|december)[\s_-]*(\d{4})",
        name,
    )
    if not m:
        raise ValueError(f"no '<Month>_<YYYY>' in file name {name!r}; set as_of in settings")
    month, year = MONTHS[m.group(1).lower()], int(m.group(2))
    fy = year + (1 if month >= fy_start_month and fy_start_month > 1 else 0)
    period = (month - fy_start_month) % 12 + 1
    return fy, period


@dataclass
class SheetInfo:
    """What a sheet of a UA Analytics export holds, from its name and header row."""

    name: str
    role: str  # control | payroll | gl | po_ledger | other
    scope: str  # itd | window | control | other
    header_row: int  # Excel row number (1-based)
    headers: list[str]
    n_rows: int = 0  # data rows in the block
    end_row: int = 0  # last Excel row of the block
    n_below: int = 0  # non-blank rows after the block (pasted pivots etc.)
    skipped_cols: list[str] = field(default_factory=list)


def _dedup(headers: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for h in headers:
        seen[h] = seen.get(h, 0) + 1
        out.append(h if seen[h] == 1 else f"{h}#{seen[h]}")
    return out


def _role(headers: set[str]) -> str:
    hits = {r: len(sig & headers) / len(sig) for r, sig in ROLE_SIGNATURES.items()}
    best = max(hits, key=hits.get)
    return best if hits[best] == 1.0 else "other"


def _blank(row) -> bool:
    return all(v is None or (isinstance(v, str) and not v.strip()) for v in row)


def read_workbook(path: str | Path) -> tuple[list[SheetInfo], dict[str, pd.DataFrame]]:
    """Classify every sheet and read each stream sheet's data block (object dtype).

    Returns (sheet infos, {sheet name: DataFrame}). DataFrames carry `_src_row` (Excel row).
    NOT_READ columns are dropped before any value is stored.
    """
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    infos: list[SheetInfo] = []
    frames: dict[str, pd.DataFrame] = {}
    try:
        for ws in wb.worksheets:
            rows = ws.iter_rows(values_only=True)
            head = []
            for _ in range(HEADER_SEARCH_ROWS):
                try:
                    head.append(next(rows))
                except StopIteration:
                    break
            best_i, best_role, best_hdr = 0, "other", []
            for i, r in enumerate(head):
                hdr = [norm_header(v) for v in r]
                role = _role(set(hdr))
                if role != "other":
                    best_i, best_role, best_hdr = i, role, hdr
                    break
            if best_role == "other":
                infos.append(SheetInfo(ws.title, "other", "other", 0, []))
                continue
            scope = (
                "control"
                if best_role == "control"
                else "itd"
                if ITD_NAME_RE.search(ws.title)
                else "window"
            )
            cols = _dedup(best_hdr)
            keep = [j for j, c in enumerate(cols) if c and c.split("#")[0] not in NOT_READ]
            info = SheetInfo(
                ws.title,
                best_role,
                scope,
                best_i + 1,
                [cols[j] for j in keep],
                skipped_cols=[c for c in cols if c.split("#")[0] in NOT_READ],
            )
            data, excel_row, ended, rest = [], best_i + 1, False, []
            for k, r in enumerate(head[best_i + 1 :]):
                excel_row += 1
                if _blank(r):
                    ended, rest = True, head[best_i + 2 + k :]
                    break
                data.append([r[j] if j < len(r) else None for j in keep] + [excel_row])
            if not ended:
                for r in rows:
                    excel_row += 1
                    if _blank(r):
                        ended = True
                        break
                    data.append([r[j] if j < len(r) else None for j in keep] + [excel_row])
            below = (
                (sum(1 for r in rest if not _blank(r)) + sum(1 for r in rows if not _blank(r)))
                if ended
                else 0
            )
            info.n_rows, info.end_row, info.n_below = len(data), best_i + 1 + len(data), below
            frames[ws.title] = pd.DataFrame(
                data, columns=info.headers + ["_src_row"], dtype=object
            )
            infos.append(info)
    finally:
        wb.close()
    return infos, frames


# ---------- value coercion (plan §5.2 step 6) ----------


def code_str(v, width: int = 0) -> str:
    """Codes stay text: 1000001.0 -> '1000001'; '06' stays '06'; width pads with zeros."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return s.zfill(width) if width and s.isdigit() else s


def money(v) -> float:
    """Parse a money cell: ``$``, commas and ``(…)`` negatives; blank or ``-`` is 0.0."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("$", "").replace(",", "")
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    if s in ("", "-"):
        return 0.0
    return -float(s) if neg else float(s)


def to_date(v):
    """Coerce a cell to ``datetime`` (``NaT`` when it cannot be parsed)."""
    if isinstance(v, dt.datetime):
        return v
    if isinstance(v, dt.date):
        return dt.datetime(v.year, v.month, v.day)
    return pd.to_datetime(v, errors="coerce")


def read_pivot_grand_totals(
    path: str | Path, name_regex: str = r"Actuals by Obj Code"
) -> dict[str, dict[str, float]]:
    """Read UA's own pivot sheets (cross-checks only, P8).

    Returns ``{sheet: {row label: Grand Total}}`` for pivots laid out as ``Row Labels`` x
    columns with a ``Grand Total`` column.
    """
    import openpyxl

    out: dict[str, dict[str, float]] = {}
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            if not re.search(name_regex, ws.title, re.I):
                continue
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            hi = next((i for i, r in enumerate(rows) if r and r[0] == "Row Labels"), None)
            if hi is None or "Grand Total" not in rows[hi]:
                continue
            gt = rows[hi].index("Grand Total")
            tot = {}
            for r in rows[hi + 1 :]:
                lab = code_str(r[0]) if r and r[0] is not None else ""
                if lab.isdigit() or lab == "Grand Total":
                    tot[lab] = round(money(r[gt]), 2)
            out[ws.title] = tot
    finally:
        wb.close()
    return out
