"""UA Analytics adapter: raw University of Arizona reports -> :class:`finrep.ledger.Ledger`.

The monthly workbooks (:mod:`finrep.workbook`) were assembled by hand from UA Analytics; this
adapter reads the reports themselves, as downloaded, and fills the four frames of the generic
ledger (``actuals``, ``payroll``, ``encumbrances``, ``control_totals``). Everything downstream
(forecast, NF 533 tables, budget report, pdmbomgen bridge, checks R1-R4, R6, R10) is unchanged.
Select it in ``finrep.toml``::

    [project]
    adapter = "ua_analytics"

    [paths]
    ua_reports = "data/ua"      # one sub-folder per month-end, any name; no sub-folders = one
    month

The rules:

* **Every report is inception-to-date (ITD)** (decision D1). The newest month alone supplies all
  detail; earlier months supply control totals (R2 for each month) and prior-period changes
  (UA2). There is no posting-window logic, no derived history and no replay.
* **Files are classified by header signature** (:data:`SIGNATURES`), never by name (D3). The header
  is the first of the top 10 rows that matches a signature; data runs to the first blank row;
  rows whose ``Account Number`` is not all digits (totals, filter footers) are dropped and
  counted. CSV may be UTF-8 (with or without BOM), UTF-16 or cp1252, comma or tab delimited;
  every sheet of an ``.xlsx`` is tried and a sheet that is not a table is skipped. A value UA
  writes
  once as a cell merged down a column (the balances file's fiscal year and period) is read on every
  row it covers, as Excel shows it.
* **Columns in** :data:`finrep.workbook.NOT_READ` (names, supervisors, pay rates, position
  numbers) are dropped at read time, before any value is stored (plan §9).
* **Cross-file duplicates** (D4): within a month, a row of one stream that also appears in another
  export is kept once and reported (CHK25).
* **Copies inside one export** (P71): a sheet made by pasting reports one after another (the data
  dump) starts its order again at each report: the fiscal period, or the date within one period,
  goes
  back. A row repeated after such a restart is a copy and is dropped (CHK31); a row repeated inside
  one stretch is kept, as separate transactions.
* **As-of** (D5) comes from the balances file's ``Fiscal Year`` / ``Period Number``; it must agree
  with every ``ME<MM><YY>`` code in the file names and with ``finrep.toml`` ``as_of`` (UA1).
* **Labor** (D6): general-ledger lines whose consolidation is in :data:`LABOR_CONSOLIDATIONS` are
  left out of ``actuals``; labor comes from the payroll reports, and R9 checks the two agree.
* **Crosswalks** (:data:`BALANCE_TYPES`): a label outside them, or a fiscal period that is not
  1-13, keeps the row out of the ledger and is reported with its dollars (CHK26).

Notes
-----
The ledger frames carry their own ``src_file`` / ``src_sheet`` / ``src_row`` / ``src_sha256`` per
row (``Ledger.per_row_sources``), so every ``fact_cost`` row traces to one row of one export.
``Ledger.files`` holds one combined entry per frame plus one ``ua:<month>/<file>[:<sheet>]`` entry
per export.
"""

from __future__ import annotations

import codecs
import csv
import functools
import hashlib
import io
import itertools
import posixpath
import re
import zipfile
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from pathlib import Path

import numpy as np
import pandas as pd

from finrep.actuals import FA_LINE_RE
from finrep.checks import CENT, CheckResult
from finrep.config import Project, cal_to_fiscal, period_ord
from finrep.ledger import Ledger, open_po_lines, sha256
from finrep.workbook import NOT_READ, code_str, money, norm_header, to_date

__all__ = [
    "SIGNATURES",
    "BALANCE_TYPES",
    "LABOR_CONSOLIDATIONS",
    "DESCRIPTION_COLUMNS",
    "ENCUMBRANCE_FLAGS",
    "READ_COLUMNS",
    "NOT_READ_HERE",
    "CHUNK_ROWS",
    "Export",
    "Month",
    "read_report",
    "read_month",
    "read_months",
    "loose_files",
    "canon_po",
    "to_ledger",
    "check_po1",
    "check_enc1",
    "encumbrance_lines",
    "COPY_RULES",
    "PURCHASING_DOCUMENTS",
    "check_f25",
    "check_f30",
    "checks",
    "read_ua_analytics",
]

HEADER_SEARCH_ROWS = 10
#: Data rows gathered before they are turned into a :class:`pandas.DataFrame` (bounds the
#: memory of a large sheet).
CHUNK_ROWS = 50_000
TEXT_SUFFIXES = (".csv", ".tsv", ".txt")
EXCEL_SUFFIXES = (".xlsx", ".xlsm")

#: Alternative names of the general ledger's balance-type and consolidation columns.
BALANCE_TYPE_COLUMNS = ("Balance Type Description", "Balance Type Code")
CONSOLIDATION_COLUMNS = (
    "Consolidation Object Name",
    "Consolidation Code",
    "Consolidation Object Code",
)
#: Line-description columns, in order of preference. ``Document Description`` is not one of them:
#: it describes the document, not the line, and never carries the F&A formula.
DESCRIPTION_COLUMNS = (
    "Description",
    "Line Description",
    "Transaction Line Description",
    "Transaction Description",
    "Ledger Entry Description",
    "Transaction Ledger Entry Description",
)

#: Required headers per role; a tuple lists alternatives, any one of which will do.
SIGNATURES: dict[str, tuple] = {
    "control": (
        "Fiscal Year",
        "Period Number",
        "Account Number",
        "Budget",
        "Total Expense and Transfers Out",
        "Encumbrances and Pre-Encumbrances",
    ),
    "gl": (
        "Account Number",
        "Object Code",
        "Post Date",
        "Current Month Actuals",
        "Encumbrance Amount",
        "Fiscal Year",
        "Period Number",
        BALANCE_TYPE_COLUMNS,
        CONSOLIDATION_COLUMNS,
    ),
    "payroll": (
        "Account Number",
        "Salary or ERE",
        "Fiscal Year",
        "Fiscal Period",
        "Employee Id",
        "Object Code",
        "Expenditure Amount",
        "Hours Worked",
        "Post Date",
    ),
    "po_ledger": (
        "PO Number",
        "Account Number",
        "Object Code",
        "Available Balance of Encumbrance",
        "Liquidated Encumbrance",
    ),
}
#: Columns never read by this adapter: :data:`finrep.workbook.NOT_READ` (names, supervisors,
#: pay rates, position numbers) plus two payroll columns of the UA Analytics data dump that
#: nothing uses and that describe a person's pay: ``ERE Rate`` and ``Earning Description``
#: (which can name a type of leave).
NOT_READ_HERE = frozenset(NOT_READ | {"ERE Rate", "Earning Description"})
#: The raw columns each role's reader uses; no other column's values are stored (plan §9).
READ_COLUMNS: dict[str, frozenset] = {
    "control": frozenset(
        {
            "Fiscal Year",
            "Period Number",
            "Account Number",
            "Budget",
            "Total Expense and Transfers Out",
            "Encumbrances and Pre-Encumbrances",
            "Budget Balance Available",
            "Percent Used",
        }
    ),
    "gl": frozenset(
        {
            "Account Number",
            "Object Code",
            "Object Code Name",
            "Post Date",
            "Fiscal Year",
            "Period Number",
            "Document",
            "Document Number",
            "Reference Document Number",
            "Vendor Name",
            "Category Description",
            "Current Month Actuals",
            "Encumbrance Amount",
            *DESCRIPTION_COLUMNS,
            *BALANCE_TYPE_COLUMNS,
            *CONSOLIDATION_COLUMNS,
        }
    ),
    "payroll": frozenset(
        {
            "Account Number",
            "Fiscal Year",
            "Fiscal Period",
            "Object Code",
            "Employee Id",
            "Salary or ERE",
            "Post Date",
            "Hours Worked",
            "Expenditure Amount",
            # Only to tell two payroll lines apart (D4, P71); never written out (P88).
            "Pay Period Earn Date",
            "Document Number",
            "Document Type Code",
        }
    ),
    "po_ledger": frozenset(
        {
            "Fiscal Year",
            "Period Number",
            "PO Number",
            "FRS PO Number",
            "Account Number",
            "Object Code",
            "Vendor (Ledger Entry Description)",
            "Vendor",
            "Encumbrance Flag",
            "Transaction Date",
            "Available Balance of Encumbrance",
            "Liquidated Encumbrance",
        }
    ),
}
#: The raw column whose dollars are reported for rows that are not read (check CHK30).
RAW_DOLLARS = {
    "control": "Total Expense and Transfers Out",
    "gl": "Current Month Actuals",
    "payroll": "Expenditure Amount",
    "po_ledger": "Available Balance of Encumbrance",
}
#: The roles whose rows are read. ``po_ledger`` rows give the open purchase orders when the
#: report has an ``Encumbrance Flag`` (the data dump's PO Data; question Q5, decision P66);
#: without one they are only listed.
STREAMS = ("control", "gl", "payroll", "po_ledger")
#: ``Encumbrance Flag`` crosswalk: whether a purchase-order line is still open. A value outside
#: it keeps the row out of the open purchase orders and is reported with its dollars (CHK26).
ENCUMBRANCE_FLAGS = {
    "Y": "open",
    "YES": "open",
    "O": "open",
    "OPEN": "open",
    "N": "closed",
    "NO": "closed",
    "C": "closed",
    "CLOSED": "closed",
}

#: Balance-type crosswalk: UA's descriptions (the reports carry no codes, Q4) and the codes
#: themselves.
BALANCE_TYPES = {
    "ACTUALS (BALANCE SHEET)": "AC",
    "ACTUALS": "AC",
    "INTERNAL ENCUMBRANCE": "IE",
    "EXTERNAL ENCUMBRANCE": "EX",
    "AC": "AC",
    "IE": "IE",
    "EX": "EX",
}
#: Consolidations whose general-ledger lines are labor (taken from the payroll reports instead,
#: D6).
LABOR_CONSOLIDATIONS = frozenset({"PERSONAL SERVICES", "PERS"})
#: The only ``Category Description`` that CHK27 does not report.
EXPENSE_CATEGORY = "EXPENSES"
FA_OBJECT = "7950"
#: PO-report lines that are F&A on labor pre-encumbrances (``ICR Encumbrance LLPE <id>``, and
#: their reversals ``LLPR``): internal encumbrances in the general ledger, not purchase orders
#: (P88). F&A on an order (``ICR Encumbrance PO <number>``) stays with the order.
INTERNAL_PO_VENDOR = r"(?i)ICR Encumbrance LLP[A-Z]\b"
#: Balance types that UA re-sets at the start of each fiscal year: internal encumbrances (payroll
#: and F&A) are closed at the year end and set up again in period 1, so only the as-of year's
#: lines are open (P88; ties to the balances file to the cent).
YEARLY_ENCUMBRANCES = frozenset({"IE"})
ME_CODE_RE = re.compile(r"(?<![A-Za-z0-9])ME(\d{2})(\d{2})(?!\d)")


# ---------------------------------------------------------------- reading one file


@dataclass
class Export:
    """One table read from one report: a CSV file, or one sheet of a workbook.

    Attributes
    ----------
    month : str
        The month folder's name.
    path : pathlib.Path
    sheet : str
        Worksheet name; ``""`` for CSV.
    role : str
        ``control``, ``gl``, ``payroll``, ``po_ledger``, or ``other`` (no signature matched).
    sha256 : str
        Hash of the whole file.
    header_row : int
        1-based row of the header (0 when no header was found).
    headers : list of str
        The file's columns, less :data:`NOT_READ_HERE` (duplicates suffixed ``#2``, ``#3``).
    dropped_cols : list of str
        :data:`NOT_READ_HERE` columns present in the file and never read.
    frame : pandas.DataFrame or None
        The data rows with ``_src_row``, the row number in the file: raw values of the role's
        :data:`READ_COLUMNS` only.
    ignored : int
        Rows that are neither data nor a header: totals, filter footers, titles, pasted pivots.
    after_end : pandas.DataFrame or None
        Rows after the table's end (a blank row not followed by the header again) whose
        ``Account Number`` looks like data: not read, reported with their dollars (CHK30).
    header_repeats : list of int
        Rows where the header appears again; reading goes on below each (a second block).
    periods : str
        First and last fiscal period of the rows (``FY2026 P07 – FY2027 P05``); blank for
        ``other``.
    note : str
        Why an ``other`` export is not used, or how many merged cells were filled.
    """

    month: str
    path: Path
    sheet: str
    role: str
    sha256: str
    header_row: int = 0
    headers: list[str] = field(default_factory=list)
    dropped_cols: list[str] = field(default_factory=list)
    frame: pd.DataFrame | None = None
    ignored: int = 0
    periods: str = ""
    note: str = ""
    after_end: pd.DataFrame | None = None
    header_repeats: list[int] = field(default_factory=list)

    @property
    def name(self) -> str:
        """``<month>/<file>`` plus ``:<sheet>`` for a worksheet."""
        return f"{self.month}/{self.path.name}" + (f":{self.sheet}" if self.sheet else "")

    @property
    def key(self) -> str:
        """The export's entry in :attr:`finrep.ledger.Ledger.files`."""
        return "ua:" + self.name

    @property
    def rows(self) -> int:
        """Number of data rows read (0 when the stream has no frame)."""
        return 0 if self.frame is None else len(self.frame)


def _has(headers: set[str], req) -> bool:
    return any(r in headers for r in req) if isinstance(req, tuple) else req in headers


def _role(headers: set[str]) -> str:
    hits = [
        (len(sig), role) for role, sig in SIGNATURES.items() if all(_has(headers, r) for r in sig)
    ]
    return max(hits)[1] if hits else "other"


def _dedup(headers: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for h in headers:
        seen[h] = seen.get(h, 0) + 1
        out.append(h if seen[h] == 1 else f"{h}#{seen[h]}")
    return out


def _blank(row) -> bool:
    return all(v is None or (isinstance(v, str) and not v.strip()) for v in row)


def _decode(raw: bytes) -> str:
    """UTF-8 (BOM or not), UTF-16 (BOM or not), else cp1252."""
    if raw.startswith(codecs.BOM_UTF8):
        return raw[len(codecs.BOM_UTF8) :].decode("utf-8")
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16")
    head = raw[:400]
    if head and head.count(b"\x00") > len(head) // 4:  # UTF-16 without a BOM
        return raw.decode("utf-16-be" if head[0] == 0 else "utf-16-le")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _csv_tables(path: Path) -> list[list]:
    """Parse the file's rows with the delimiter (comma or tab) whose header matches a signature."""
    text = _decode(path.read_bytes())
    order = ("\t", ",") if path.suffix.lower() == ".tsv" else (",", "\t")
    rows = {}
    for d in order:  # the second delimiter only if the first finds no header
        rows[d] = list(csv.reader(io.StringIO(text, newline=""), delimiter=d))
        if _find_header(rows[d]) is not None:
            return rows[d]
    return rows[order[0]]


def _vertical_merges(path: Path) -> dict[str, list[tuple[int, int, int]]]:
    """Find each sheet's cells merged down one column, from the sheet XML.

    Each merge is ``(column index, first row, last row)``. Read-only mode, which streams a
    sheet, does not expose merged cells, so the ``<mergeCell>`` elements are found by scanning
    each sheet's XML as it is decompressed.
    """
    from openpyxl.utils import column_index_from_string
    from xml.etree import ElementTree as ET

    rx = re.compile(
        rb'<(?:[A-Za-z_][\w.-]*:)?mergeCell\b[^>]*?\bref="([A-Z]+)(\d+):([A-Z]+)(\d+)"'
    )
    out: dict[str, list[tuple[int, int, int]]] = {}
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        rels = {
            r.get("Id"): r.get("Target", "")
            for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        }
        for sh in ET.fromstring(z.read("xl/workbook.xml")).iter():
            if not sh.tag.endswith("}sheet"):
                continue
            rid = next((v for k, v in sh.attrib.items() if k.endswith("}id")), "")
            target = rels.get(rid, "")
            member = (
                target.lstrip("/")
                if target.startswith("/")
                else posixpath.normpath(posixpath.join("xl", target))
            )
            if member not in names:
                continue
            found, tail = set(), b""
            with z.open(member) as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    buf = tail + chunk
                    found.update(rx.findall(buf))
                    tail = buf[-512:]
            out[sh.get("name")] = sorted(
                (column_index_from_string(c1.decode()) - 1, int(r1), int(r2))
                for c1, r1, c2, r2 in found
                if c1 == c2 and int(r2) > int(r1)
            )
    return out


def _filled(rows, merges: list[tuple[int, int, int]], count: list[int]):
    """Yield ``rows`` with each vertical merge's value on every row it covers.

    ``count[0]`` counts the cells filled.
    """
    starts: dict[int, list[tuple[int, int]]] = {}
    for col, r1, r2 in merges:
        starts.setdefault(r1, []).append((col, r2))
    active: list[tuple[int, int, object]] = []  # (column, last row, value)
    for n, r in enumerate(rows, start=1):
        r = list(r)
        if active:
            active = [a for a in active if a[1] >= n]
            for col, _, v in active:
                r.extend([None] * (col + 1 - len(r)))
                r[col] = v
                count[0] += 1
        for col, r2 in starts.get(n, ()):
            v = r[col] if col < len(r) else None
            if v is not None:
                active.append((col, r2, v))
        yield r


def _xlsx_tables(path: Path):
    """Stream every sheet's rows as ``(sheet, rows, filled)``.

    A cell merged down one column is read on each row it covers. The workbook is opened
    read-only, so a sheet is never held whole in memory; ``filled`` is a one-item list counting
    the merged cells filled, complete once ``rows`` is consumed.
    """
    import openpyxl

    merges = _vertical_merges(path)
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            ws.reset_dimensions()  # an export's <dimension> may be wrong; read every cell there is
            filled = [0]
            yield (
                ws.title,
                _filled(ws.iter_rows(values_only=True), merges.get(ws.title, []), filled),
                filled,
            )
    finally:
        wb.close()


def _find_header(rows: list) -> tuple[int, str, list[str]] | None:
    for i, r in enumerate(rows[:HEADER_SEARCH_ROWS]):
        hdr = [norm_header(v) for v in r]
        role = _role(set(hdr))
        if role != "other":
            return i, role, hdr
    return None


def _is_header(r, hdr: list[str]) -> bool:
    got = [norm_header(v) for v in r]
    while got and not got[-1]:
        got.pop()
    want = list(hdr)
    while want and not want[-1]:
        want.pop()
    return got == want


def _table(rows, month: str, path: Path, sheet: str, digest: str) -> Export | None:
    """Read one table from ``rows`` (an iterable, consumed once) in chunks of :data:`CHUNK_ROWS`.

    Data are the rows whose ``Account Number`` is all digits. A blank row ends the table unless the
    header appears again below it (a second block, as in the data dump's ITD Payroll Data); the
    header repeated inside the data is skipped the same way. Data-like rows after the end are kept
    aside in ``after_end`` (CHK30); any other row is counted in ``ignored``.
    """
    it = iter(rows)
    head = list(itertools.islice(it, HEADER_SEARCH_ROWS))
    found = _find_header(head)
    if found is None:
        for _ in it:  # consume the stream
            pass
        return None
    i, role, hdr = found
    cols = _dedup(hdr)
    headers = [c for c in cols if c and c.split("#")[0] not in NOT_READ_HERE]
    dropped = [c for c in cols if c and c.split("#")[0] in NOT_READ_HERE]
    keep = [j for j, c in enumerate(cols) if c in READ_COLUMNS[role]]
    names = [cols[j] for j in keep] + ["_src_row"]
    acct = cols.index("Account Number")
    chunks, buf, after, repeats = [], [], [], []
    ignored, ended = 0, False
    for n, r in enumerate(itertools.chain(head[i + 1 :], it), start=i + 2):
        if _blank(r):
            ended = True
            continue
        if code_str(r[acct] if acct < len(r) else None).isdigit():
            row = [r[j] if j < len(r) else None for j in keep] + [n]
            if ended:
                after.append(row)
                continue
            buf.append(row)
            if len(buf) >= CHUNK_ROWS:
                chunks.append(pd.DataFrame(buf, columns=names, dtype=object))
                buf = []
        elif _is_header(r, hdr):
            repeats.append(n)
            ended = False
        else:
            ignored += 1  # totals row, filter footer, title, pivot
    if buf or not chunks:
        chunks.append(pd.DataFrame(buf, columns=names, dtype=object))
    frame = pd.concat(chunks, ignore_index=True) if len(chunks) > 1 else chunks[0]
    return Export(
        month,
        path,
        sheet,
        role,
        digest,
        i + 1,
        headers,
        dropped,
        frame,
        ignored,
        after_end=pd.DataFrame(after, columns=names, dtype=object) if after else None,
        header_repeats=repeats,
    )


def read_report(path: str | Path, month: str = "") -> list[Export]:
    """Read one downloaded report and classify it by its headers.

    Parameters
    ----------
    path : str or pathlib.Path
        A ``.csv`` / ``.tsv`` / ``.txt`` or ``.xlsx`` / ``.xlsm`` export.
    month : str, optional
        The month folder's name, recorded on every :class:`Export`.

    Returns
    -------
    list of Export
        One per table found (a CSV file has at most one; a workbook one per sheet whose headers
        match
        a signature). A file in which nothing matches gives a single ``other`` export, so it is
        listed in the inventory (UA0) instead of vanishing.
    """
    path = Path(path)
    digest = sha256(path)
    suffix = path.suffix.lower()
    if suffix in EXCEL_SUFFIXES:
        tables = _xlsx_tables(path)
    elif suffix in TEXT_SUFFIXES:
        tables = [("", _csv_tables(path), [0])]
    else:
        return [
            Export(
                month,
                path,
                "",
                "other",
                digest,
                note=f"not a report format ({suffix or 'no suffix'})",
            )
        ]
    out = []
    for sheet, rows, filled in tables:
        e = _table(rows, month, path, sheet, digest)
        if e is not None:
            notes = [f"{filled[0]} merged cell(s) read as the value above"] if filled[0] else []
            if e.header_repeats:
                notes.append(
                    f"header repeated at row(s) "
                    f"{', '.join(map(str, e.header_repeats))}: read as one table"
                )
            e.note = "; ".join(notes)
            out.append(e)
    return out or [
        Export(month, path, "", "other", digest, note="headers match no report signature")
    ]


# ---------------------------------------------------------------- canonical frames


def _label(v) -> str:
    return re.sub(r"\s+", " ", code_str(v)).upper()


def _int(v) -> int | None:
    """Read a whole number as UA may print it (``4``, ``"04"``, ``4.0``, ``"2,027"``).

    Anything else is None (CHK26).
    """
    s = code_str(v).replace(",", "")
    if s.isdigit():
        return int(s)
    try:
        f = float(s)
    except ValueError:
        return None
    return int(f) if f.is_integer() and f >= 0 else None


@functools.lru_cache(maxsize=65536)
def _iso_cached(v) -> str:
    if v is None or code_str(v) == "":
        return ""
    d = to_date(v)
    return code_str(v) if d is None or pd.isna(d) else pd.Timestamp(d).date().isoformat()


def _iso(v) -> str:
    """Format a date as ``YYYY-MM-DD``; blank stays blank, an unparseable value is kept as written.

    Cached by value: a report repeats a few hundred dates over many thousand rows.
    """
    try:
        return _iso_cached(v)
    except TypeError:  # an unhashable cell value
        return _iso_cached.__wrapped__(v)


def _first(e: Export, names) -> str | None:
    return next((c for c in names if c in e.frame.columns), None)


def _col(e: Export, name: str | None, fn, default=""):
    """Map one raw column through ``fn``; a value ``fn`` rejects raises with the file and row."""
    if name is None or name not in e.frame.columns:
        return pd.Series(default, index=e.frame.index, dtype=object)
    out = []
    for v, row in zip(e.frame[name], e.frame["_src_row"]):
        try:
            out.append(fn(v))
        except (TypeError, ValueError) as err:
            raise ValueError(
                f"{e.name} row {row}, column {name!r}: cannot read {v!r} ({err})"
            ) from None
    return pd.Series(out, index=e.frame.index, dtype=object)


def _src(e: Export, df: pd.DataFrame) -> pd.DataFrame:
    df["src_file"], df["src_sheet"], df["src_sha256"] = (
        f"{e.month}/{e.path.name}",
        e.sheet,
        e.sha256,
    )
    df["src_row"] = e.frame["_src_row"].astype(int).values
    return df


def _vendor(v) -> str:
    s = code_str(v)
    return "" if s == "-" else s


#: General-ledger document types of UA's purchasing system, whose ``Reference Document Number`` is
#: the purchase order number: the order, its amendments, close, void and reopen, payment requests
#: and credit memos (P89). The F&A encumbrance of an order is a ``PO`` line with no vendor.
PURCHASING_DOCUMENTS = frozenset({"PO", "POA", "POC", "POV", "POR", "PREQ", "PRNC", "CM", "CMNC"})


def _earn_date(pay: pd.DataFrame) -> pd.Series:
    """Give each payroll line its pay period's last day (ISO), ``""`` when unknown (P90).

    UA writes ``1900-01-01`` on lines that belong to no pay period (supplemental pay).
    """
    if "earn_date" not in pay.columns:
        return pd.Series("", index=pay.index, dtype=object)
    d = pay["earn_date"].fillna("").astype(str).str.strip()
    return d.where(d.str.match(r"^(19[5-9]\d|2\d{3})-\d{2}-\d{2}$"), "")


def _po_number(gl: pd.DataFrame) -> pd.Series:
    """Give each GL line of a purchasing document its purchase order number, else ``""`` (P89)."""
    if "ref_doc" not in gl.columns:
        return pd.Series("", index=gl.index, dtype=object)
    ref = gl["ref_doc"].astype(str).str.strip()
    return ref.where(gl["document"].isin(PURCHASING_DOCUMENTS) & ref.ne(""), "")


def canon_gl(e: Export) -> pd.DataFrame:
    """General-ledger detail -> canonical columns (``balance_type`` crosswalked, else ``""``)."""
    bt = _col(e, _first(e, BALANCE_TYPE_COLUMNS), _label)
    df = pd.DataFrame(
        {
            "account": _col(e, "Account Number", code_str),
            "object_code": _col(e, "Object Code", lambda v: code_str(v, 4)),
            "object_name": _col(e, "Object Code Name", code_str),
            "post_date": _col(e, "Post Date", _iso),
            "fiscal_year": _col(e, "Fiscal Year", _int, None),
            "fiscal_period": _col(e, "Period Number", _int, None),
            "period_label": _col(e, "Period Number", code_str),
            "document": _col(e, "Document", code_str),
            "doc_number": _col(e, "Document Number", code_str),
            "ref_doc": _col(e, "Reference Document Number", _vendor),
            "vendor": _col(e, "Vendor Name", _vendor),
            "description": _col(e, _first(e, DESCRIPTION_COLUMNS), code_str),
            "balance_type_label": bt,
            "balance_type": bt.map(lambda b: BALANCE_TYPES.get(b, "")),
            "consolidation": _col(e, _first(e, CONSOLIDATION_COLUMNS), _label),
            "category": _col(e, "Category Description", _label),
            "amount": _col(e, "Current Month Actuals", money).astype(float).round(2),
            "enc_amount": _col(e, "Encumbrance Amount", money).astype(float).round(2),
        }
    )
    return _src(e, df)


def canon_payroll(e: Export) -> pd.DataFrame:
    """Payroll report -> canonical columns.

    ``person_id`` is the raw Employee Id: it is hashed with the project salt when ``fact_cost``
    is built and never written out. ``earn_date``, ``pay_document`` and ``pay_document_type``
    only tell apart two lines that agree on everything else (a correction posted with the
    original, two pay periods paid on one day): they are part of the row key (D4, P71) and never
    reach the ledger (P88). A report without those columns gives ``""``.
    """
    df = pd.DataFrame(
        {
            "account": _col(e, "Account Number", code_str),
            "fiscal_year": _col(e, "Fiscal Year", _int, None),
            "fiscal_period": _col(e, "Fiscal Period", _int, None),
            "period_label": _col(e, "Fiscal Period", code_str),
            "object_code": _col(e, "Object Code", lambda v: code_str(v, 4)),
            "person_id": _col(e, "Employee Id", code_str),
            "salary_or_ere": _col(e, "Salary or ERE", _label),
            "post_date": _col(e, "Post Date", _iso),
            "hours": _col(e, "Hours Worked", money).astype(float),
            "amount": _col(e, "Expenditure Amount", money).astype(float).round(2),
            "earn_date": _col(e, "Pay Period Earn Date", _iso),
            "pay_document": _col(e, "Document Number", code_str),
            "pay_document_type": _col(e, "Document Type Code", code_str),
        }
    )
    return _src(e, df)


def canon_balances(e: Export) -> pd.DataFrame:
    """Convert the current account balances to canonical columns.

    ``percent_used`` stays text so check BAL1 can tell how many decimals UA printed. A money column
    the file lacks is NaN (BAL1 then reports it as not run).
    """

    def money_col(name):
        return _col(e, name, money, float("nan")).astype(float)

    df = pd.DataFrame(
        {
            "fiscal_year": _col(e, "Fiscal Year", _int, None),
            "fiscal_period": _col(e, "Period Number", _int, None),
            "account": _col(e, "Account Number", code_str),
            "budget": money_col("Budget"),
            "cum_expense": money_col("Total Expense and Transfers Out"),
            "open_encumbrance": money_col("Encumbrances and Pre-Encumbrances"),
            "balance_available": money_col("Budget Balance Available"),
            "percent_used": _col(e, "Percent Used", code_str),
        }
    )
    return _src(e, df)


def canon_po(e: Export) -> pd.DataFrame:
    """PO report -> canonical columns; ``status`` is ``open``/``closed`` from ``Encumbrance Flag``.

    ``status`` is ``""`` for a flag outside :data:`ENCUMBRANCE_FLAGS` (CHK26) and ``"n/a"`` when
    the report has no flag column (the older PO History), whose rows are listed but never used.
    It is ``"internal"`` for F&A on labor pre-encumbrances (:data:`INTERNAL_PO_VENDOR`): the
    general ledger carries them as internal encumbrances, so they are not purchase orders (P88).
    """
    flagged = "Encumbrance Flag" in e.frame.columns
    flag = _col(e, "Encumbrance Flag", _label)
    vendor = _col(e, _first(e, ("Vendor (Ledger Entry Description)", "Vendor")), _vendor)
    status = flag.map(lambda f: ENCUMBRANCE_FLAGS.get(f, "")) if flagged else "n/a"
    if flagged:
        status = status.where(~vendor.astype(str).str.match(INTERNAL_PO_VENDOR), "internal")
    df = pd.DataFrame(
        {
            "account": _col(e, "Account Number", code_str),
            "fiscal_year": _col(e, "Fiscal Year", _int, None),
            "fiscal_period": _col(e, "Period Number", _int, None),
            "period_label": _col(e, "Period Number", code_str),
            "po_number": _col(e, "PO Number", code_str),
            "frs_po_number": _col(e, "FRS PO Number", code_str),
            "object_code": _col(e, "Object Code", lambda v: code_str(v, 4)),
            "vendor": vendor,
            "flag_label": flag,
            "status": status,
            "transaction_date": _col(e, "Transaction Date", _iso),
            "available": _col(e, "Available Balance of Encumbrance", money).astype(float).round(2),
            "liquidated": _col(e, "Liquidated Encumbrance", money).astype(float).round(2),
        }
    )
    return _src(e, df)


_CANON = {
    "control": canon_balances,
    "gl": canon_gl,
    "payroll": canon_payroll,
    "po_ledger": canon_po,
}
#: The column that carries each stream's dollars in the receipts (CHK25, CHK26).
DOLLARS = {"control": "cum_expense", "gl": "amount", "payroll": "amount", "po_ledger": "available"}


def _empty(role: str) -> pd.DataFrame:
    e = Export("", Path("x"), "", role, "", frame=pd.DataFrame(columns=["_src_row"]))
    return _CANON[role](e)


#: Payroll columns read only to tell two lines apart (P88). The separate payroll reports do not
#: have them, so they count in the row key only among exports that all do (:func:`_union`).
KEY_ONLY = ("earn_date", "pay_document", "pay_document_type")


def _row_key(df: pd.DataFrame, without=()) -> pd.Series:
    """Make one string per row from every column but the source ones and ``without``.

    Equal keys are copies of one row.
    """
    content = [
        c
        for c in df.columns
        if not c.startswith("src_")
        and c not in ("period_label", "balance_type_label", "flag_label", "ref_doc", *without)
    ]
    key = df[content].apply(
        lambda col: col.map(str)
    )  # str(None) == "None" on every pandas version
    if "balance_type" in df.columns:  # a code and its description are the same balance type
        key["balance_type"] = df["balance_type"].where(
            df["balance_type"].ne(""), df["balance_type_label"]
        )
    return (
        key.iloc[:, 0].str.cat(key.iloc[:, 1:], sep="\x1f") if key.shape[1] > 1 else key.iloc[:, 0]
    )


#: How a pasted report is recognized inside one export, per stream (P71, P88): the smallest step
#: back in months that starts a new stretch, and whether a date going back within one period
#: does. The PO report runs in date order within each period, so a date going back is a new
#: report. The general ledger and the payroll reports run in post-date order with lines for a
#: just-closed period posted among the next period's, so a one-month step back, and a date going
#: back, happen hundreds of times inside one report and start nothing; a repeated header always
#: starts a stretch. Any other stream takes the PO report's rule, the strictest.
COPY_RULES = {"po_ledger": (1, True), "gl": (2, False), "payroll": (2, False)}


def _stretches(
    df: pd.DataFrame,
    header_rows=(),
    min_step: int = 1,
    by_date: bool = True,
    period_13: str = "merge",
) -> pd.Series:
    """Label each row's stretch with a running number (P71).

    A new stretch starts where the fiscal period goes back by at least ``min_step`` months, where
    (with ``by_date``) the date within one period goes back, and at each of ``header_rows`` (the
    file rows where the header is repeated, :attr:`Export.header_repeats`).

    A sheet built by pasting reports one after another (the data dump) starts its order again at
    each report; a report may start in the period the one above it ended in, so a date going back
    within one period can start a stretch too (:data:`COPY_RULES` says for which streams). A row
    with no period (a balance brought forward) takes the period of the row before; a row with no
    date starts nothing by its date.

    ``period_13`` (``[project] period_13``) says how the year-end close period is counted. With
    ``"merge"`` it counts as period 12: going from period 13 to 12, or back from the next year's
    period 1 to either, is at most one month back. With ``"split"`` it is a period of its own
    between period 12 and the next year's period 1: 13 to 12 is one month back, and the next
    year's period 1 back to period 12 is two. Either way a row keeps its own period in the data;
    only where a stretch starts changes.
    """
    year, period = (
        pd.to_numeric(df[c], errors="coerce") for c in ("fiscal_year", "fiscal_period")
    )
    o = (year * 13 + period if period_13 == "split" else year * 12 + period.clip(upper=12)).ffill()
    new = o.diff() <= -min_step
    col = next((c for c in ("transaction_date", "post_date") if c in df.columns), None)
    if by_date and col:
        d = df[col].astype(str).where(df[col].astype(str).str.match(r"\d{4}-\d{2}-\d{2}"))
        prev = d.shift()
        new |= o.eq(o.shift()) & d.notna() & prev.notna() & (d < prev)
    if len(header_rows) and "src_row" in df.columns:
        row = pd.to_numeric(df["src_row"], errors="coerce")
        before = row.shift()
        for h in header_rows:
            new |= (row > h) & (before < h)
    return new.cumsum()


def _drop_copies(
    df: pd.DataFrame, header_rows=(), stream: str = "", period_13: str = "merge"
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Keep each row of one export as often as it appears in one stretch (:func:`_stretches`; P71).

    A row repeated inside one stretch is taken as separate transactions and kept (D4); a row
    repeated in a later stretch is a copy from a report pasted again, and is dropped. As across
    exports (D4), a row appearing ``n_k`` times in stretch ``k`` is kept ``max(n_k)`` times.
    ``stream`` picks the stretch rule (:data:`COPY_RULES`; a stream not listed there, or none,
    takes the PO report's, the strictest); ``header_rows`` are the export's repeated headers;
    ``period_13`` is passed to :func:`_stretches`.

    Returns
    -------
    kept, dropped : pandas.DataFrame
        ``dropped`` carries ``stretches``, the export's number of stretches.
    """
    if not len(df) or "fiscal_year" not in df.columns:
        return df, df.iloc[:0].assign(stretches=pd.Series(dtype=int))
    min_step, by_date = COPY_RULES.get(stream, COPY_RULES["po_ledger"])
    key, seg = _row_key(df), _stretches(df, header_rows, min_step, by_date, period_13)
    dup = (key + "\x1e" + df.groupby([key, seg], sort=False).cumcount().astype(str)).duplicated()
    return (
        df[~dup].reset_index(drop=True),
        df[dup].assign(stretches=int(seg.max()) + 1).reset_index(drop=True),
    )


def _union(frames: list[pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Concatenate one stream's exports, keeping a row repeated in another export once (D4).

    Rows are compared on every content column, less any of :data:`KEY_ONLY` that some export
    lacks. Each export has already lost its copies (:func:`_drop_copies`). Across exports, a row
    appearing
    ``n_i`` times in
    export ``i`` appears ``max(n_i)`` times in the union, whatever the order of the exports. An
    export
    that adds no row (each of its rows appears at least as often in some other export, as the data
    dump's Monthly Payroll Data in its ITD Payroll Data) is taken last, so it is the one whose rows
    are dropped, all of them (``whole_export``; CHK25 reports it as information).

    Returns
    -------
    union, dropped : pandas.DataFrame
        ``dropped`` carries ``kept_in``, the export whose copy was kept, and ``whole_export``.
    """
    df = pd.concat(frames, ignore_index=True)
    if not len(df):
        return df, df.assign(kept_in=pd.Series(dtype=object), whole_export=pd.Series(dtype=bool))
    export = df["src_file"] + ":" + df["src_sheet"]
    # A column only some exports carry cannot tell their rows apart: a line in the data dump and
    # the same line in a payroll report without the document columns must still be one line.
    partial = [
        c for c in KEY_ONLY if c in df.columns and not df[c].ne("").groupby(export).any().all()
    ]
    key = _row_key(df, without=partial)
    counts = pd.crosstab(key, export)
    if counts.shape[1] > 1:
        arr = counts.to_numpy()
        adds_nothing = {
            name: bool((arr[:, j] <= np.delete(arr, j, axis=1).max(axis=1)).all())
            for j, name in enumerate(counts.columns)
        }
        if any(adds_nothing.values()):
            order = export.map(adds_nothing).astype(int).sort_values(kind="stable").index
            df, key, export = (x.loc[order].reset_index(drop=True) for x in (df, key, export))
    occ = df.groupby([key, export], sort=False).cumcount()
    ident = key + "\x1e" + occ.astype(str)
    dup = ident.duplicated()
    kept_in = export.groupby(ident, sort=False).transform("first")
    n_rows, n_dup = export.value_counts(), export[dup].value_counts()
    whole = n_dup.reindex(n_rows.index, fill_value=0).eq(n_rows)
    dropped = df[dup].assign(
        kept_in=kept_in[dup], whole_export=export[dup].map(whole).astype(bool)
    )
    return df[~dup].reset_index(drop=True), dropped.reset_index(drop=True)


# ---------------------------------------------------------------- one month


@dataclass
class Month:
    """Every export of one month-end folder, canonical and de-duplicated.

    Attributes
    ----------
    name : str
        Folder name (any name; months are ordered by as-of, then name).
    exports : list of Export
    gl, payroll, control : pandas.DataFrame
        Canonical rows after D4. ``gl`` and ``payroll`` hold only rows inside the crosswalks.
    duplicates : pandas.DataFrame
        Rows dropped as cross-export duplicates (CHK25), with ``stream`` and ``kept_in``.
    unknown : pandas.DataFrame
        Rows kept out of the ledger: unknown balance type or fiscal period (CHK26).
    as_of : tuple of int or None
        ``(fiscal_year, fiscal_period)``: the balances file's period, else the file names' code.
    as_of_source : str
        ``"balances file"``, ``"file names"`` or ``""`` (unknown).
    control_periods : list of tuple
        Distinct periods in the balances file(s); UA1 requires exactly one.
    me_codes : list of tuple
        ``(file name, (fiscal_year, fiscal_period))`` for every ``ME<MM><YY>`` code in a file name.
    has_description : bool
        Whether any GL export carries a line-description column (FA1, CHK24; question Q2).
    last_post_date : str
        Latest ``Post Date`` in the month's GL and payroll rows (ISO), a proxy for when the reports
        were pulled; ``""`` when there is none.
    key : str
        Unique label used in check ids (see :func:`read_months`).
    po : pandas.DataFrame
        Purchase-order report rows after D4 (:func:`canon_po`), less unknown flags (CHK26).
    copies : pandas.DataFrame
        Rows dropped as copies inside one export (P71, CHK31), with ``stream`` and ``stretches``.
    """

    name: str
    exports: list[Export]
    gl: pd.DataFrame
    payroll: pd.DataFrame
    control: pd.DataFrame
    duplicates: pd.DataFrame
    unknown: pd.DataFrame
    as_of: tuple[int, int] | None
    as_of_source: str
    control_periods: list[tuple[int, int]]
    me_codes: list[tuple[str, tuple[int, int]]]
    has_description: bool
    last_post_date: str = ""
    key: str = ""
    po: pd.DataFrame = field(default_factory=pd.DataFrame)
    copies: pd.DataFrame = field(default_factory=pd.DataFrame)

    @property
    def ord(self) -> int:
        """``fiscal_year * 100 + fiscal_period`` of the as-of (0 when unknown)."""
        return period_ord(*self.as_of) if self.as_of else 0

    @property
    def label(self) -> str:
        """The month's folder name and as-of period, for messages."""
        return (
            f"{self.name} (FY{self.as_of[0]} P{self.as_of[1]:02d})"
            if self.as_of
            else f"{self.name} (as-of unknown)"
        )


def me_code(name: str, fy_start_month: int = 7) -> tuple[int, int] | None:
    """Return the fiscal period of an ``ME<MM><YY>`` (month-end) code in a file name.

    Examples
    --------
    >>> me_code("ME1026_TO2-TO4_Payroll.csv")
    (2027, 4)
    >>> me_code("SOBO_Payroll_with_SET.csv") is None
    True
    """
    m = ME_CODE_RE.search(name)
    if not m or not 1 <= int(m.group(1)) <= 12:
        return None
    return cal_to_fiscal(2000 + int(m.group(2)), int(m.group(1)), fy_start_month)


def _valid_period(p) -> bool:
    return p is not None and not pd.isna(p) and 1 <= int(p) <= 13


def _span(df: pd.DataFrame) -> str:
    """Return the first and last valid fiscal period of a frame, ``FY2026 P07 – FY2027 P05``."""
    o = [
        int(y) * 100 + int(p)
        for y, p in zip(df["fiscal_year"], df["fiscal_period"])
        if y is not None and not pd.isna(y) and _valid_period(p)
    ]
    return "" if not o else _fp(min(o)) if min(o) == max(o) else f"{_fp(min(o))} – {_fp(max(o))}"


def _split_unknown(df: pd.DataFrame, stream: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Rows inside the crosswalks, and the rest (CHK26) with ``field``, ``value`` and ``amount``.

    Purchase-order rows are kept out only for an ``Encumbrance Flag`` outside the crosswalk: their
    period (``BB`` for a balance brought forward) does not decide whether an order is open.
    """
    if stream == "po_ledger":
        bad = df["status"].eq("")
        unk = df[bad].assign(
            stream=stream,
            field="encumbrance flag",
            value=df.loc[bad, "flag_label"].replace("", "(blank)"),
            amount=df.loc[bad, "available"],
        )
        return df[~bad].reset_index(drop=True), unk
    bad_period = df["fiscal_year"].isna() | ~df["fiscal_period"].map(_valid_period)
    bad = bad_period.copy()
    why = pd.Series("", index=df.index, dtype=object)
    why[bad_period] = "fiscal period"
    if stream == "gl":
        bad_bt = df["balance_type"].eq("")
        why[bad_bt & ~bad_period] = "balance type"
        bad |= bad_bt
    unk = df[bad].assign(stream=stream, field=why[bad])
    unk["value"] = [
        r["balance_type_label"]
        if f == "balance type"
        else f"FY {code_str(r['fiscal_year']) or '?'}, "
        f"period {r.get('period_label', code_str(r['fiscal_period'])) or '?'}"
        for f, (_, r) in zip(unk["field"], unk.iterrows())
    ]
    unk["amount"] = unk[DOLLARS[stream]]
    ok = df[~bad].copy()
    for c in ("fiscal_year", "fiscal_period"):
        ok[c] = ok[c].astype(int)
    return ok.reset_index(drop=True), unk


def read_month(
    folder: str | Path,
    name: str | None = None,
    fy_start_month: int = 7,
    period_13: str = "merge",
) -> Month:
    """Read every export in one month-end folder.

    Parameters
    ----------
    folder : str or pathlib.Path
    name : str, optional
        Month label (default: the folder's name).
    fy_start_month : int, optional
        First month of the fiscal year, to read ``ME<MM><YY>`` codes (7 for UA).
    period_13 : str, optional
        ``"merge"`` (default) or ``"split"``: how period 13 is counted when looking for a report
        pasted again inside one export (:func:`_stretches`; ``[project] period_13``).

    Returns
    -------
    Month
    """
    folder = Path(folder)
    name = name or folder.name
    files = sorted(
        p for p in folder.iterdir() if p.is_file() and not p.name.startswith(("~$", "."))
    )
    exports = [e for p in files for e in read_report(p, name)]
    canon = [(e, _CANON[e.role](e)) for e in exports if e.role in STREAMS]
    for e, df in canon:
        e.periods = _span(df)
    copies = []
    for i, (e, df) in enumerate(canon):
        kept, gone = _drop_copies(df, e.header_repeats, e.role, period_13)
        canon[i] = (e, kept)
        if len(gone):
            copies.append(gone.assign(stream=e.role))
    frames = {s: [_empty(s)] + [df for e, df in canon if e.role == s] for s in STREAMS}
    union, dups = {}, []
    for s in STREAMS:
        union[s], d = _union(frames[s])
        if len(d):
            dups.append(d.assign(stream=s))
    gl, unk_gl = _split_unknown(union["gl"], "gl")
    pay, unk_pay = _split_unknown(union["payroll"], "payroll")
    ctl, unk_ctl = _split_unknown(union["control"], "control")
    po, unk_po = _split_unknown(union["po_ledger"], "po_ledger")
    periods = sorted({(int(y), int(p)) for y, p in zip(ctl["fiscal_year"], ctl["fiscal_period"])})
    codes = [(p.name, c) for p in files for c in [me_code(p.name, fy_start_month)] if c]
    if periods:
        as_of, source = periods[-1], "balances file"
    elif codes and len({c for _, c in codes}) == 1:
        as_of, source = codes[0][1], "file names"
    else:
        as_of, source = None, ""
    has_desc = any(
        e.role == "gl" and any(c in e.headers for c in DESCRIPTION_COLUMNS) for e in exports
    )
    unknown = [u for u in (unk_gl, unk_pay, unk_ctl, unk_po) if len(u)]
    month = Month(
        name,
        exports,
        gl,
        pay,
        ctl,
        pd.concat(dups, ignore_index=True) if dups else pd.DataFrame(),
        pd.concat(unknown, ignore_index=True) if unknown else pd.DataFrame(),
        as_of,
        source,
        periods,
        codes,
        has_desc,
        po=po,
        copies=pd.concat(copies, ignore_index=True) if copies else pd.DataFrame(),
    )
    month.key = str(month.ord) if month.ord else name
    dates = [
        d
        for d in pd.concat([gl["post_date"], pay["post_date"]])
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d))
    ]
    month.last_post_date = max(dates, default="")
    return month


def _month_dirs(root: Path) -> list[Path]:
    return sorted(d for d in root.iterdir() if d.is_dir() and not d.name.startswith((".", "_")))


def read_months(
    root: str | Path, fy_start_month: int = 7, period_13: str = "merge"
) -> list[Month]:
    """Read ``[paths] ua_reports``: one :class:`Month` per sub-folder, or the folder itself.

    Returns
    -------
    list of Month
        Ordered by as-of, then folder name; the last is the newest pull. Each gets a unique ``key``
        (its as-of as ``YYYYPP``, or its folder name) used in check ids.
    """
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"UA Analytics reports folder not found: {root}")
    dirs = _month_dirs(root)
    months = (
        [read_month(d, d.name, fy_start_month, period_13) for d in dirs]
        if dirs
        else [read_month(root, root.name, fy_start_month, period_13)]
    )
    months.sort(key=lambda m: (m.ord, m.name))
    ords = [m.ord for m in months]
    for m in months:
        m.key = str(m.ord) if m.ord and ords.count(m.ord) == 1 else m.name
    return months


def loose_files(root: str | Path) -> list[Export]:
    """List files directly in ``ua_reports`` when it has month sub-folders (UA0; never read)."""
    root = Path(root)
    if not _month_dirs(root):
        return []
    return [
        Export("", p, "", "other", sha256(p), note="outside a month folder: not read")
        for p in sorted(root.iterdir())
        if p.is_file() and not p.name.startswith(("~$", "."))
    ]


# ---------------------------------------------------------------- the ledger


def _combined(exports: list[Export], rows: int) -> dict:
    hashes = sorted(e.sha256 for e in exports)
    return {
        "file": " + ".join(e.name for e in exports),
        "rows": rows,
        "sha256": hashlib.sha256("\n".join(hashes).encode()).hexdigest() if hashes else "",
    }


SRC = ["src_file", "src_sheet", "src_row", "src_sha256"]


def encumbrance_lines(month: Month) -> pd.DataFrame:
    """Return the general-ledger lines that make up the open encumbrances (P88).

    Every ``EX`` line (purchase orders: issues less reliefs, from inception), and the ``IE`` lines
    (payroll and F&A, :data:`YEARLY_ENCUMBRANCES`) of the as-of fiscal year only: UA closes those
    at each year end and sets them up again, so an earlier year's lines are no longer open. With no
    as-of (no balances file and no ``ME`` code), every line is kept.
    """
    gl = month.gl
    en = gl[gl["balance_type"].isin(["EX", "IE"])]
    if month.as_of is None:
        return en
    fy = pd.to_numeric(en["fiscal_year"], errors="coerce")
    stale = en["balance_type"].isin(YEARLY_ENCUMBRANCES) & fy.lt(month.as_of[0])
    return en[~stale]


def to_ledger(months: list[Month]) -> Ledger:
    """Fill the generic ledger: detail from the newest month, control totals from every month.

    Parameters
    ----------
    months : list of Month
        From :func:`read_months` (oldest first).

    Returns
    -------
    Ledger
        ``actuals``: GL ``AC`` lines that are not labor (every ``Category Description`` kept).
        ``encumbrances``: GL ``EX`` and ``IE`` lines (:func:`encumbrance_lines`: ``IE`` of the
        as-of fiscal year only), ``amount`` = Encumbrance Amount (issue +, relief -).
        ``payroll``: the payroll reports after D4. ``control_totals``: the balances
        file of every month; an account-period pulled twice takes the newer pull. Fiscal year and
        period are text, as :func:`finrep.ledger.read_ledger` gives them. ``purchase_orders``: the
        newest month's PO report rows when it has an ``Encumbrance Flag`` (else None).
    """
    if not months:
        raise ValueError("no UA Analytics month folder to read")
    new = months[-1]
    gl = new.gl
    labor = gl["consolidation"].isin(LABOR_CONSOLIDATIONS)
    ac = gl[gl["balance_type"].eq("AC") & ~labor]
    actuals = pd.DataFrame(
        {
            "post_date": ac["post_date"],
            "fiscal_year": ac["fiscal_year"].astype(str),
            "fiscal_period": ac["fiscal_period"].astype(str),
            "account": ac["account"],
            "object_code": ac["object_code"],
            "object_name": ac["object_name"],
            "amount": ac["amount"].astype(float),
            "doc_number": ac["doc_number"],
            "po_number": _po_number(ac),
            "vendor": ac["vendor"],
            "description": ac["description"],
            "wbs": "",
        }
    ).join(ac[SRC])
    en = encumbrance_lines(new)
    enc = pd.DataFrame(
        {
            "fiscal_year": en["fiscal_year"].astype(str),
            "fiscal_period": en["fiscal_period"].astype(str),
            "account": en["account"],
            "object_code": en["object_code"],
            "doc_number": en["doc_number"],
            "po_number": _po_number(en),
            "vendor": en["vendor"],
            "amount": en["enc_amount"].astype(float),
            "description": en["description"],
            "post_date": en["post_date"],
        }
    ).join(en[SRC])
    p = new.payroll
    pay = pd.DataFrame(
        {
            "fiscal_year": p["fiscal_year"].astype(str),
            "fiscal_period": p["fiscal_period"].astype(str),
            "account": p["account"],
            "object_code": p["object_code"],
            "person_id": p["person_id"],
            "salary_or_ere": p["salary_or_ere"],
            "hours": p["hours"].astype(float),
            "amount": p["amount"].astype(float),
            "post_date": p["post_date"],
            "earn_date": _earn_date(p),
        }
    ).join(p[SRC])
    ctl = pd.concat([m.control.assign(_pull=i) for i, m in enumerate(months)], ignore_index=True)
    ctl = ctl.sort_values("_pull", kind="stable").drop_duplicates(
        ["fiscal_year", "fiscal_period", "account"], keep="last"
    )
    control = pd.DataFrame(
        {
            "fiscal_year": ctl["fiscal_year"].astype(int).astype(str),
            "fiscal_period": ctl["fiscal_period"].astype(int).astype(str),
            "account": ctl["account"],
            "cum_expense": ctl["cum_expense"].astype(float),
            "open_encumbrance": ctl["open_encumbrance"].astype(float),
            "budget": ctl["budget"].astype(float),
        }
    ).join(ctl[SRC])
    for df in (actuals, enc, pay, control):
        df.reset_index(drop=True, inplace=True)
    po_exports = [
        e for e in new.exports if e.role == "po_ledger" and "Encumbrance Flag" in e.headers
    ]
    purchase_orders = None
    if po_exports:
        po = new.po[new.po["status"].isin(["open", "closed"])]
        text = lambda s: s.map(lambda v: "" if v is None or pd.isna(v) else str(int(v)))  # noqa: E731
        purchase_orders = pd.DataFrame(
            {
                "account": po["account"],
                "po_number": po["po_number"],
                "frs_po_number": po["frs_po_number"],
                "vendor": po["vendor"],
                "object_code": po["object_code"],
                "status": po["status"],
                "fiscal_year": text(po["fiscal_year"]),
                "fiscal_period": text(po["fiscal_period"]),
                "period_label": po["period_label"],
                "transaction_date": po["transaction_date"],
                "available": po["available"].astype(float),
                "liquidated": po["liquidated"].astype(float),
            }
        ).join(po[SRC])
        purchase_orders.reset_index(drop=True, inplace=True)
    role = lambda ms, r: [e for m in ms for e in m.exports if e.role == r]  # noqa: E731
    files = {
        "actuals": _combined(role([new], "gl"), len(actuals)),
        "payroll": _combined(role([new], "payroll"), len(pay)),
        "encumbrances": _combined(role([new], "gl"), len(enc)),
        "control_totals": _combined(role(months, "control"), len(control)),
    }
    if purchase_orders is not None:
        files["purchase_orders"] = _combined(po_exports, len(purchase_orders))
    for m in months:
        for e in m.exports:
            files[e.key] = {
                "file": f"{e.month}/{e.path.name}",
                "sheet": e.sheet,
                "sha256": e.sha256,
                "rows": e.rows,
                "role": e.role,
                "ignored_rows": e.ignored,
            }
    return Ledger(
        actuals, pay, enc, control, files, per_row_sources=True, purchase_orders=purchase_orders
    )


# ---------------------------------------------------------------- checks


def _fp(o: int) -> str:
    return f"FY{o // 100} P{o % 100:02d}"


def _money(x: float) -> str:
    return f"${x:,.2f}"


def check_ua0(months: list[Month], loose: list[Export] = ()) -> CheckResult:
    """UA0: inventory of every export, and each month's latest post date.

    Each export is listed with its month, file, sheet, role, periods covered, rows, ignored rows
    and short hash.
    """
    rows = [
        dict(
            month=m.name,
            as_of=_fp(m.ord) if m.ord else "?",
            file=e.path.name,
            sheet=e.sheet,
            role=e.role,
            periods=e.periods,
            rows=e.rows,
            ignored_rows=e.ignored,
            sha256=e.sha256[:12],
            note=e.note,
        )
        for m in months
        for e in m.exports
    ]
    rows += [
        dict(
            month="",
            as_of="",
            file=e.path.name,
            sheet="",
            role="other",
            periods="",
            rows=0,
            ignored_rows=0,
            sha256=e.sha256[:12],
            note=e.note,
        )
        for e in loose
    ]
    t = pd.DataFrame(
        rows,
        columns=[
            "month",
            "as_of",
            "file",
            "sheet",
            "role",
            "periods",
            "rows",
            "ignored_rows",
            "sha256",
            "note",
        ],
    )
    parts = []
    for m in months:
        n = {r: sum(1 for e in m.exports if e.role == r) for r in tuple(SIGNATURES) + ("other",)}
        parts.append(
            f"{m.label}: "
            + (", ".join(f"{v} {r}" for r, v in n.items() if v) or "no files")
            + f"; {sum(e.ignored for e in m.exports)} non-data rows ignored"
            + (f"; last post date {m.last_post_date}" if m.last_post_date else "")
        )
    if loose:
        parts.append(f"{len(loose)} file(s) outside the month folders, not read")
    return CheckResult(
        "UA0",
        "UA0",
        "UA Analytics exports read (inventory)",
        "INFO",
        f"{len(months)} month folder(s), newest {months[-1].label}. " + " · ".join(parts),
        t,
    )


def check_ua1(months: list[Month], project: Project | None = None) -> CheckResult:
    """UA1: the as-of agrees across the balances file, ``ME<MM><YY>`` names and ``finrep.toml``.

    FAIL (non-waivable) on any disagreement, a balances file covering several periods, or a month
    whose
    as-of is unknown. WARN when a month has no balances file but its file names agree: its as-of is
    then only as good as the names, and R2 has no control total for that month.
    """
    rows, problems, warnings = [], [], []
    for m in months:
        if m.control_periods:
            rows.append(
                dict(
                    month=m.name,
                    source="balances file",
                    file="",
                    as_of=", ".join(_fp(period_ord(*p)) for p in m.control_periods),
                    agrees=len(m.control_periods) == 1,
                )
            )
            if len(m.control_periods) > 1:
                problems.append(
                    f"{m.name}: the balances file covers {len(m.control_periods)} periods, not one"
                )
        elif m.as_of is None:
            problems.append(
                f"{m.name}: no balances file and no ME<MM><YY> code in its file names, so its "
                f"as-of is "
                "unknown: add that month's Current Account Balances report to the folder"
            )
        else:
            warnings.append(
                f"{m.name}: no balances file, so its as-of "
                f"({_fp(m.ord)}) comes from the file names and "
                "R2 has no control total for it"
            )
        for f, c in m.me_codes:
            ok = m.as_of is not None and c == m.as_of
            rows.append(
                dict(
                    month=m.name, source="file name", file=f, as_of=_fp(period_ord(*c)), agrees=ok
                )
            )
            if not ok and m.as_of is not None:
                problems.append(
                    f"{m.name}: {f} says {_fp(period_ord(*c))}, the month is {_fp(m.ord)}"
                )
    new = months[-1]
    unknown = [m.name for m in months if m.as_of is None]
    if unknown and new.as_of is not None:
        problems.append(
            f"a month with an unknown as-of cannot be placed in order, so {new.name} "
            f"({_fp(new.ord)}) was taken as the newest month and supplied the detail, "
            f"not {', '.join(unknown)}"
        )
    if project is not None and not unknown:
        ok = new.as_of == tuple(project.as_of)
        rows.append(
            dict(
                month=new.name,
                source="finrep.toml as_of",
                file="",
                as_of=_fp(project.as_of_ord),
                agrees=ok,
            )
        )
        if not ok and new.as_of is not None:
            problems.append(
                f"finrep.toml as_of is {_fp(project.as_of_ord)} ({project.as_of_label}); "
                f"the newest month {new.name} is {_fp(new.ord)}"
            )
    same = sorted({m.ord for m in months if m.ord and sum(n.ord == m.ord for n in months) > 1})
    note = (
        (
            f" Pulled more than once: "
            f"{', '.join(_fp(o) for o in same)} (the later folder supplies its controls"
            f"{' and the detail' if new.ord in same else ''})."
        )
        if same
        else ""
    )
    t = pd.DataFrame(rows, columns=["month", "source", "file", "as_of", "agrees"])
    if problems:
        return CheckResult(
            "UA1",
            "UA1",
            "As-of agrees: balances file, file names, finrep.toml",
            "FAIL",
            "; ".join(problems) + "." + note,
            t,
        )
    srcs = sum(1 for m in months for _ in m.me_codes)
    with_bal = sum(1 for m in months if m.control_periods)
    return CheckResult(
        "UA1",
        "UA1",
        "As-of agrees: balances file, file names, finrep.toml",
        "WARN" if warnings else "PASS",
        f"newest month {new.name} is {_fp(new.ord)} (from its {new.as_of_source}); "
        + (
            f"{with_bal} of {len(months)} months have a balances file, each covering one period"
            if warnings
            else "every month's balances file covers one period"
        )
        + f"; {srcs} ME<MM><YY> file-name code(s) agree"
        + ("; finrep.toml as_of agrees" if project is not None else "")
        + "."
        + (" " + "; ".join(warnings) + "." if warnings else "")
        + note,
        t,
    )


def _pct_ok(raw: str, used: float, budget: float) -> bool | None:
    """Check UA's printed Percent Used = (expense + encumbrances) / budget, to its decimals."""
    s = str(raw).strip()
    if s in ("", "None", "nan") or abs(budget) < CENT:
        return None
    pct = s.endswith("%")
    num = s.rstrip("%").replace(",", "").strip()
    try:
        v, exp = float(num), Decimal(num).as_tuple().exponent
    except (ValueError, InvalidOperation):
        return False
    decimals = max(0, -exp) if isinstance(exp, int) else 0  # "12.34", "1.234E+1", "0.1234"
    tol = 0.5 * 10**-decimals + 1e-9
    computed = 100.0 * used / budget
    return any(abs(v - c) <= tol for c in ([computed] if pct else [computed, computed / 100.0]))


def check_bal1(months: list[Month]) -> list[CheckResult]:
    """BAL1, per month: Budget − Expense − Encumbrances = Balance Available; Percent Used ties.

    Percent Used must equal used ÷ Budget to its printed decimals.
    """
    out = []
    for m in months:
        c = m.control
        if not len(c):
            continue
        has_bal = c["balance_available"].notna().any()
        has_pct = c["percent_used"].astype(str).str.strip().ne("").any()
        cid = f"BAL1:{m.key}"
        title = f"Balances file arithmetic — {m.label}"
        if not has_bal and not has_pct:
            out.append(
                CheckResult(
                    cid,
                    "BAL1",
                    title,
                    "INFO",
                    "not run: no Budget Balance Available or Percent Used column",
                )
            )
            continue
        t = c[
            [
                "account",
                "fiscal_year",
                "fiscal_period",
                "budget",
                "cum_expense",
                "open_encumbrance",
                "balance_available",
                "percent_used",
            ]
        ].copy()
        used = t["cum_expense"] + t["open_encumbrance"]
        t["computed_balance"] = (t["budget"] - used).round(2)
        t["balance_diff"] = (t["balance_available"] - t["computed_balance"]).round(2)
        t["computed_percent"] = [
            round(100.0 * u / b, 4) if abs(b) >= CENT else None for u, b in zip(used, t["budget"])
        ]
        t["percent_ok"] = [
            _pct_ok(r, u, b) for r, u, b in zip(t["percent_used"], used, t["budget"])
        ]
        bal_bad = t["balance_available"].notna() & (t["balance_diff"].abs() > CENT)
        pct_bad = t["percent_ok"].eq(False)
        n = len(t)
        n_bal, n_pct = (
            int(t["balance_available"].notna().sum()),
            int(t["percent_ok"].notna().sum()),
        )
        summ = (
            f"Budget − Expense − Encumbrances = Balance Available to the cent on "
            f"{n_bal - int(bal_bad.sum())} of {n_bal} rows; "
            f"Percent Used agrees on {n_pct - int(pct_bad.sum())} of {n_pct}"
            + (f" ({n - n_pct} with no budget or no figure)" if n_pct < n else "")
        )
        if bal_bad.any():
            summ += (
                f"; balance off by {_money(float(t.loc[bal_bad, 'balance_diff'].sum()))} in total"
            )
        out.append(
            CheckResult(
                cid, "BAL1", title, "FAIL" if bal_bad.any() or pct_bad.any() else "PASS", summ, t
            )
        )
    return out


def check_r9(month: Month) -> CheckResult:
    """R9: payroll reports = GL labor lines (``AC``, labor consolidation), per account-period.

    Only periods up to the as-of are compared.

    Periods after the as-of are left out, as they are from the ledger (CHK19). When the
    general-ledger
    detail starts after the payroll, the summary says so: the GL export is then not
    inception-to-date
    (D1), and the non-labor charges before it are missing from the ledger as well (R2).
    """
    title = f"Payroll reports = GL labor lines, per account and period — {month.label}"
    if not any(e.role == "gl" for e in month.exports):
        return CheckResult(
            "R9", "R9", title, "INFO", "not run: no general-ledger detail in the newest month"
        )
    key = ["account", "fiscal_year", "fiscal_period"]
    g = month.gl[
        month.gl["balance_type"].eq("AC") & month.gl["consolidation"].isin(LABOR_CONSOLIDATIONS)
    ]
    t = (
        pd.DataFrame(
            {
                "gl_labor": g.groupby(key)["amount"].sum(),
                "payroll": month.payroll.groupby(key)["amount"].sum(),
            }
        )
        .fillna(0.0)
        .round(2)
    )
    if month.ord:
        t = t[
            t.index.get_level_values("fiscal_year") * 100
            + t.index.get_level_values("fiscal_period")
            <= month.ord
        ]
    t["diff"] = (t["gl_labor"] - t["payroll"]).round(2)
    bad = t["diff"].abs() > CENT
    summ = (
        f"{len(t) - int(bad.sum())} of {len(t)} account-periods tie; "
        f"Σ GL labor {_money(t['gl_labor'].sum())}, "
        f"Σ payroll {_money(t['payroll'].sum())}"
        + (f"; max |Δ| {_money(t['diff'].abs().max())}" if bad.any() else "")
    )
    first = {
        s: int((df["fiscal_year"] * 100 + df["fiscal_period"]).min())
        for s, df in (("gl", month.gl), ("payroll", month.payroll))
        if len(df)
    }
    late = len(first) == 2 and first["gl"] > first["payroll"]
    if late:
        summ += (
            f". The general-ledger detail starts at {_fp(first['gl'])}, "
            f"after the payroll ({_fp(first['payroll'])}): "
            f"it is not inception-to-date, so non-labor charges before "
            f"{_fp(first['gl'])} are missing too (R2)"
        )
    return CheckResult(
        "R9", "R9", title, "WARN" if bad.any() or late else "PASS", summ, t.reset_index()
    )


def _through(df: pd.DataFrame, ord_: int) -> pd.DataFrame:
    """Keep rows posted through period ``ord_`` (``fiscal_year * 100 + fiscal_period``).

    A row with no period is kept.
    """
    if not ord_ or not len(df):
        return df
    o = pd.to_numeric(df["fiscal_year"], errors="coerce") * 100 + pd.to_numeric(
        df["fiscal_period"], errors="coerce"
    )
    return df[o.isna() | (o <= ord_)]


def check_po1(month: Month) -> CheckResult:
    """PO1: open purchase orders (``Encumbrance Flag``) = GL external encumbrances, per account.

    Both sides are taken at the as-of.

    The open orders' ``Available Balance of Encumbrance`` (:func:`finrep.ledger.open_po_lines`:
    from the
    latest balances brought forward on) should equal the general ledger's ``EX`` lines (issues less
    reliefs) through the as-of. A closed order line with money still available
    is reported too. WARN on any difference: the open-PO list is then not the GL's commitments.
    """
    title = f"Open purchase orders = GL external encumbrances, per account — {month.label}"
    if not any(e.role == "po_ledger" and "Encumbrance Flag" in e.headers for e in month.exports):
        return CheckResult(
            "PO1",
            "PO1",
            title,
            "INFO",
            "not run: no PO report with an Encumbrance Flag in the newest month",
        )
    po = _through(month.po, month.ord)
    gl = _through(month.gl[month.gl["balance_type"].eq("EX")], month.ord)
    t = (
        pd.DataFrame(
            {
                "open_po_available": open_po_lines(month.po, month.ord)
                .groupby("account")["available"]
                .sum(),
                "gl_external_encumbrance": gl.groupby("account")["enc_amount"].sum(),
            }
        )
        .fillna(0.0)
        .round(2)
    )
    t.index.name = "account"
    t["diff"] = (t["open_po_available"] - t["gl_external_encumbrance"]).round(2)
    bad = t["diff"].abs() > CENT
    closed = po[po["status"].eq("closed") & (po["available"].abs() > CENT)]
    summ = (
        f"{len(t) - int(bad.sum())} of {len(t)} accounts tie: "
        f"Σ open-PO available {_money(t['open_po_available'].sum())}, "
        f"Σ GL external encumbrances {_money(t['gl_external_encumbrance'].sum())}"
        + (f"; max |Δ| {_money(t['diff'].abs().max())}" if bad.any() else "")
    )
    if len(closed):
        summ += (
            f"; {len(closed)} closed PO line(s) still show "
            f"{_money(closed['available'].sum())} available"
        )
    return CheckResult(
        "PO1", "PO1", title, "WARN" if bad.any() or len(closed) else "PASS", summ, t.reset_index()
    )


def check_enc1(month: Month) -> CheckResult:
    """ENC1: open encumbrances = the balances file's encumbrances, per account.

    The balances file's column is ``Encumbrances and Pre-Encumbrances``.

    Ours are :func:`encumbrance_lines` through the as-of: external (``EX``) from inception plus
    internal (``IE``) of the as-of year. WARN on any difference, split into the two kinds so the
    side that differs shows (the internal side is re-set by UA each July, P88).
    """
    title = f"Open encumbrances = balances file, per account — {month.label}"
    ctl = month.control
    if not len(ctl) or ctl["open_encumbrance"].isna().all():
        return CheckResult(
            "ENC1", "ENC1", title, "INFO", "not run: no Encumbrances column in a balances file"
        )
    ctl = ctl[
        (pd.to_numeric(ctl["fiscal_year"]) * 100 + pd.to_numeric(ctl["fiscal_period"])).eq(
            month.ord
        )
    ]
    en = _through(encumbrance_lines(month), month.ord)
    by = en.groupby(["account", "balance_type"])["enc_amount"].sum().unstack(fill_value=0.0)
    t = (
        pd.DataFrame(
            {
                "balances_file": ctl.groupby("account")["open_encumbrance"].sum(),
                "external": by["EX"] if "EX" in by else 0.0,
                "internal": by["IE"] if "IE" in by else 0.0,
            }
        )
        .fillna(0.0)
        .round(2)
    )
    t.index.name = "account"
    t["ours"] = (t["external"] + t["internal"]).round(2)
    t["diff"] = (t["ours"] - t["balances_file"]).round(2)
    bad = t["diff"].abs() > CENT
    summ = (
        f"{len(t) - int(bad.sum())} of {len(t)} accounts tie to the cent: "
        f"Σ ours {_money(t['ours'].sum())}, Σ balances file {_money(t['balances_file'].sum())}"
        + "".join(
            f"; ours {word} by {_money(abs(t.loc[side, 'diff'].sum()))} on "
            + ", ".join(t.index[side])
            for word, side in (("higher", t["diff"] > CENT), ("lower", t["diff"] < -CENT))
            if side.any()
        )
    )
    return CheckResult(
        "ENC1", "ENC1", title, "WARN" if bad.any() else "PASS", summ, t.reset_index()
    )


def _actuals_by_period(m: Month) -> pd.Series:
    key = ["account", "fiscal_year", "fiscal_period"]
    g = m.gl[m.gl["balance_type"].eq("AC") & ~m.gl["consolidation"].isin(LABOR_CONSOLIDATIONS)]
    return (
        pd.concat([g[key + ["amount"]], m.payroll[key + ["amount"]]]).groupby(key)["amount"].sum()
    )


def check_ua2(months: list[Month]) -> list[CheckResult]:
    """UA2: prior-period changes between consecutive months.

    Actuals per account-period through the earlier month's as-of are compared.
    """
    if len(months) < 2:
        return [
            CheckResult(
                "UA2",
                "UA2",
                "Prior-period changes between months",
                "INFO",
                "not run: one month folder",
            )
        ]
    out = []
    for a, b in zip(months, months[1:]):
        cid, title = f"UA2:{a.key}-{b.key}", f"Prior-period changes {a.label} → {b.label}"
        if not a.ord:
            out.append(
                CheckResult(cid, "UA2", title, "INFO", f"not compared: {a.name} has no as-of")
            )
            continue
        t = pd.DataFrame(
            {"earlier": _actuals_by_period(a), "later": _actuals_by_period(b)}
        ).fillna(0.0)
        t = t[
            pd.Series(
                [int(i[1]) * 100 + int(i[2]) <= a.ord for i in t.index], index=t.index, dtype=bool
            )
        ].round(2)
        t["change"] = (t["later"] - t["earlier"]).round(2)
        ch = t[t["change"].abs() > CENT]
        summ = (
            f"no change to any account-period through {_fp(a.ord)} ({len(t)} compared)"
            if not len(ch)
            else f"{len(ch)} of {len(t)} account-periods through {_fp(a.ord)} changed, "
            f"net {_money(ch['change'].sum())}"
        )
        out.append(
            CheckResult(cid, "UA2", title, "INFO", summ, ch.reset_index() if len(ch) else None)
        )
    return out


def check_f25(months: list[Month]) -> CheckResult:
    """CHK25: rows dropped because another export of the same stream already holds them (D4).

    WARN when some export overlaps another in part. An export none of whose rows is new (wholly
    contained in the others, such as a monthly sheet beside an inception-to-date one) is only
    information: it is listed, with its rows and dollars, and read once.
    """
    title = "Rows repeated across exports (kept once)"
    d = [m.duplicates.assign(month=m.name) for m in months if len(m.duplicates)]
    if not d:
        return CheckResult("CHK25", "CHK25", title, "PASS", "none")
    d = pd.concat(d, ignore_index=True)
    d["enc_amount"] = d["enc_amount"].fillna(0.0).astype(float) if "enc_amount" in d else 0.0
    d["dollars"] = 0.0
    for stream, col in DOLLARS.items():
        at = d["stream"].eq(stream)
        if at.any():
            d.loc[at, "dollars"] = d.loc[at, col].astype(float)
    d["export"] = d["src_file"] + d["src_sheet"].map(lambda s: f":{s}" if s else "")
    d["whole_export"] = (
        d["whole_export"].fillna(False).astype(bool) if "whole_export" in d else False
    )
    t = (
        d.groupby(["month", "stream", "export", "whole_export", "kept_in"])
        .agg(
            rows=("src_row", "size"), dollars=("dollars", "sum"), encumbrance=("enc_amount", "sum")
        )
        .round(2)
        .reset_index()
    )
    parts = []
    part = t[~t["whole_export"]]
    if len(part):
        by = part.groupby("stream").agg(rows=("rows", "sum"), dollars=("dollars", "sum"))
        parts.append(
            "; ".join(f"{int(r.rows)} {s} rows ({_money(r.dollars)})" for s, r in by.iterrows())
            + " dropped as copies of rows in another export"
        )
    whole = (
        t[t["whole_export"]]
        .groupby(["month", "export"])
        .agg(
            rows=("rows", "sum"),
            dollars=("dollars", "sum"),
            kept_in=("kept_in", lambda k: sorted(set(k))),
        )
    )

    def contained(exp: str, kept: list[str]) -> str:
        file = exp.partition(":")[0]
        if all(
            k.partition(":")[0] == file for k in kept
        ):  # sheets of one workbook: name the sheets
            sheets = ", ".join(k.partition(":")[2] for k in kept)
            return f"{exp.partition(':')[2]} in {sheets} ({file}"
        return f"{exp} in {', '.join(k.rstrip(':') for k in kept)} ("

    if len(whole):
        parts.append(
            "wholly contained in another export, so read once: "
            + "; ".join(
                f"{contained(exp, r.kept_in)}"
                f"{'; ' if r.kept_in[0].partition(':')[0] == exp.partition(':')[0] else ''}"
                f"{int(r.rows)} rows, {_money(r.dollars)})"
                for (_, exp), r in whole.iterrows()
            )
        )
    return CheckResult(
        "CHK25",
        "CHK25",
        title,
        "WARN" if len(part) else "INFO",
        ". ".join(p[0].upper() + p[1:] for p in parts),
        t,
    )


def check_f31(months: list[Month]) -> CheckResult:
    """CHK31: rows dropped as copies inside one export (P71), with dollars, per stream and export.

    WARN when any row is dropped: the export repeats transactions (reports pasted one after
    another),
    and the totals rest on the copies being copies. A row repeated inside one stretch is kept and
    not
    counted here.
    """
    title = "Rows repeated inside one export (pasted-in reports; kept once)"
    d = [m.copies.assign(month=m.name) for m in months if len(m.copies)]
    if not d:
        return CheckResult("CHK31", "CHK31", title, "PASS", "none")
    d = pd.concat(d, ignore_index=True)
    d["encumbrance"] = d["enc_amount"].fillna(0.0).astype(float) if "enc_amount" in d else 0.0
    d["dollars"] = 0.0
    for stream, col in DOLLARS.items():
        at = d["stream"].eq(stream)
        if at.any():
            d.loc[at, "dollars"] = d.loc[at, col].astype(float)
    d["export"] = d["src_file"] + d["src_sheet"].map(lambda s: f":{s}" if s else "")
    t = (
        d.groupby(["month", "stream", "export"])
        .agg(
            rows=("src_row", "size"),
            dollars=("dollars", "sum"),
            encumbrance=("encumbrance", "sum"),
            stretches=("stretches", "max"),
        )
        .round(2)
        .reset_index()
    )
    by = t.groupby("stream").agg(
        rows=("rows", "sum"), dollars=("dollars", "sum"), encumbrance=("encumbrance", "sum")
    )
    words = {
        "gl": "general-ledger",
        "payroll": "payroll",
        "po_ledger": "PO report",
        "control": "balances-file",
    }
    summ = "; ".join(
        f"{int(r.rows):,} {words.get(s, s)} rows ({_money(r.dollars)}"
        + (f"; encumbrance {_money(r.encumbrance)}" if abs(r.encumbrance) > CENT else "")
        + ")"
        for s, r in by.iterrows()
    )
    return CheckResult(
        "CHK31",
        "CHK31",
        title,
        "WARN",
        summ + " dropped as copies: each repeats a row of the same export after its periods start "
        "again (reports pasted one after another; P71)",
        t,
    )


def check_f26(months: list[Month]) -> CheckResult:
    """CHK26: rows outside the crosswalks (balance type, fiscal period), kept out of the ledger."""
    u = [m.unknown.assign(month=m.name) for m in months if len(m.unknown)]
    if not u:
        return CheckResult(
            "CHK26",
            "CHK26",
            "Values outside the crosswalks (kept out of the ledger)",
            "PASS",
            "none",
        )
    u = pd.concat(u, ignore_index=True)
    u["enc_amount"] = u["enc_amount"].fillna(0.0) if "enc_amount" in u else 0.0
    t = (
        u.groupby(["month", "stream", "field", "value"])
        .agg(rows=("src_row", "size"), amount=("amount", "sum"), encumbrance=("enc_amount", "sum"))
        .round(2)
        .reset_index()
    )
    return CheckResult(
        "CHK26",
        "CHK26",
        "Values outside the crosswalks (kept out of the ledger)",
        "WARN",
        f"{int(t['rows'].sum())} rows kept out: amount {_money(t['amount'].sum())}, encumbrance "
        f"{_money(t['encumbrance'].sum())}; "
        + "; ".join(f"{r.field} {r.value!r} ({r.rows})" for r in t.itertuples())
        + (
            ". A balance type that UA confirms is an expense or an encumbrance belongs in "
            "ua_analytics.BALANCE_TYPES (log the decision)"
            if t["field"].eq("balance type").any()
            else ""
        ),
        t,
    )


def _raw_dollars(v) -> float:
    try:
        return money(v)
    except (TypeError, ValueError):
        return 0.0


def check_f30(months: list[Month]) -> CheckResult:
    """CHK30: rows that look like data (an all-digit ``Account Number``) below a table, not read.

    A table ends at a blank row unless the header appears again below it. Rows after the end are
    usually pasted pivots or notes; ones with an account number may be data cut off by a stray
    blank row, so they are listed with their dollars (:data:`RAW_DOLLARS`).
    """
    title = "Rows that look like data after a table's end (not read)"
    rows = []
    for m in months:
        for e in m.exports:
            if e.after_end is None:
                continue
            col = RAW_DOLLARS.get(e.role)
            usd = (
                sum(_raw_dollars(v) for v in e.after_end[col])
                if col in e.after_end.columns
                else 0.0
            )
            rows.append(
                dict(
                    month=m.name,
                    file=e.path.name,
                    sheet=e.sheet,
                    role=e.role,
                    rows=len(e.after_end),
                    first_row=int(e.after_end["_src_row"].min()),
                    dollars=round(usd, 2),
                )
            )
    if not rows:
        return CheckResult(
            "CHK30",
            "CHK30",
            title,
            "PASS",
            "none: nothing that looks like data follows a table's end",
        )
    t = pd.DataFrame(rows)
    return CheckResult(
        "CHK30",
        "CHK30",
        title,
        "WARN",
        f"{int(t['rows'].sum())} row(s), "
        f"{_money(t['dollars'].sum())}, below a blank row were not read: "
        + "; ".join(
            f"{r.file}{':' + r.sheet if r.sheet else ''} from row {r.first_row} ({r.rows} rows, "
            f"{_money(r.dollars)})"
            for r in t.itertuples()
        )
        + ". If they are data, delete the blank row above them or repeat the header there",
        t,
    )


def check_f27(months: list[Month]) -> CheckResult:
    """CHK27: ``Category Description`` other than EXPENSES (kept in the ledger).

    Reported so transfers or revenue show.
    """
    title = "GL categories other than EXPENSES (kept in the ledger)"
    if not any(
        e.role == "gl" and "Category Description" in e.headers for m in months for e in m.exports
    ):
        return CheckResult(
            "CHK27", "CHK27", title, "INFO", "not run: no Category Description column"
        )
    g = pd.concat(
        [m.gl[m.gl["balance_type"].eq("AC")].assign(month=m.name) for m in months],
        ignore_index=True,
    )
    t = (
        g.groupby(["month", "category"])
        .agg(rows=("amount", "size"), current_month_actuals=("amount", "sum"))
        .round(2)
        .reset_index()
    )
    other = t[t["category"].ne(EXPENSE_CATEGORY)]
    if not len(other):
        return CheckResult("CHK27", "CHK27", title, "PASS", "every actual line is EXPENSES", t)
    return CheckResult(
        "CHK27",
        "CHK27",
        title,
        "INFO",
        "; ".join(
            f"{r.month}: {r.category or '(blank)'} {r.rows} rows, "
            f"{_money(r.current_month_actuals)}"
            for r in other.itertuples()
        ),
        t,
    )


def check_fa(month: Month, project: Project | None = None) -> list[CheckResult]:
    """FA1 and CHK24 on the F&A lines (object 7950), when the GL has a line description (Q2)."""
    title = "F&A lines recompute at the stated rate"
    if not month.has_description:
        return [
            CheckResult(
                "FA1",
                "FA1",
                title,
                "INFO",
                "not run: no line description in the general-ledger export "
                "(question Q2), so CHK24 (F&A on excluded bases) is not run either",
            )
        ]
    fa = month.gl[month.gl["object_code"].eq(FA_OBJECT) & month.gl["balance_type"].eq("AC")].copy()
    m = fa["description"].astype(str).str.extract(FA_LINE_RE)
    fa["rate_pct"] = pd.to_numeric(m[0], errors="coerce")
    fa["base_object"] = m[1]
    fa["base_amount"] = pd.to_numeric(m[3].str.replace(",", ""), errors="coerce")
    parsed = fa["rate_pct"].notna()
    calc = (fa["base_amount"].abs() * fa["rate_pct"] / 100).round(2)
    line_ok = ((fa["amount"].abs() - calc).abs() <= 0.011) | ~parsed
    rates = sorted(fa.loc[parsed, "rate_pct"].round(3).unique().tolist())
    expect = None
    if project is not None:
        expect = next(
            (
                round(float(i["rate"]) * 100, 3)
                for i in project.indirect
                if str(i.get("object_code", "")) == FA_OBJECT
            ),
            None,
        )
    ok = line_ok.all() and (expect is None or set(rates) <= {expect})
    res = [
        CheckResult(
            "FA1",
            "FA1",
            title,
            "PASS" if ok else "WARN",
            f"{int(parsed.sum())} of "
            f"{len(fa)} F&A lines parsed; |amount| = round(rate × |base|) on "
            f"{int((line_ok & parsed).sum())} of {int(parsed.sum())}; rates seen {rates}"
            + (f" (expected {expect})" if expect is not None else "")
            + f"; unparsed lines Σ {_money(fa.loc[~parsed, 'amount'].sum())}",
            fa.loc[
                ~line_ok,
                [
                    "account",
                    "fiscal_year",
                    "fiscal_period",
                    "amount",
                    "description",
                    "src_file",
                    "src_row",
                ],
            ]
            if (~line_ok).any()
            else None,
        )
    ]
    oc = project.table("object_codes") if project is not None else None
    if oc is None or "fa_base" not in oc.columns:
        res.append(
            CheckResult(
                "CHK24",
                "CHK24",
                "F&A charged on bases the object codes exclude",
                "INFO",
                "not run: object_codes has no fa_base column",
            )
        )
        return res
    oc = oc.set_index("object_code")
    base = fa["base_object"].map(oc["fa_base"]).fillna("").map(str).str.strip().str.lower()
    excl = fa[parsed & base.ne("true")]
    t = (
        excl.groupby("base_object")
        .agg(lines=("amount", "size"), base=("base_amount", "sum"), fa=("amount", "sum"))
        .round(2)
        .reset_index()
    )
    if len(t):
        t["object_name"] = t["base_object"].map(oc["object_name"]).fillna("(not in object_codes)")
        t["fa_base"] = t["base_object"].map(oc["fa_base"]).fillna("")
    res.append(
        CheckResult(
            "CHK24",
            "CHK24",
            "F&A charged on bases the object codes exclude",
            "WARN" if len(t) else "PASS",
            (
                f"UA charged "
                f"{_money(t['fa'].sum())} of F&A on {len(t)} base object code(s) whose fa_base is "
                "not True: ask UA Sponsored Projects, or correct object_codes.csv"
            )
            if len(t)
            else "no F&A on excluded bases",
            t if len(t) else None,
        )
    )
    return res


def check_priv(months: list[Month]) -> CheckResult:
    """PRIV: names, supervisors, pay rates and position numbers dropped at read time (plan §9).

    The columns listed are those in :data:`NOT_READ_HERE`; any other column outside the role's
    :data:`READ_COLUMNS` is not stored either.
    """
    cols = sorted({c for m in months for e in m.exports for c in e.dropped_cols})
    return CheckResult(
        "PRIV",
        "PRIV",
        "Names, supervisors, pay rates and position numbers never read (§9)",
        "PASS",
        f"columns dropped at read time: "
        f"{', '.join(cols) or 'none present'}; Employee Id is hashed "
        "with the project salt in fact_cost",
    )


def checks(
    months: list[Month], project: Project | None = None, loose: list[Export] = ()
) -> list[CheckResult]:
    """Every UA-specific check on the raw reports.

    Parameters
    ----------
    months : list of Month
        From :func:`read_months`.
    project : Project, optional
        Supplies ``as_of`` (UA1), the F&A rate (``[[indirect]]`` entry for object 7950; FA1) and
        ``object_codes.fa_base`` (CHK24). Without it those comparisons are skipped.
    loose : list of Export, optional
        From :func:`loose_files`, listed in UA0.

    Returns
    -------
    list of CheckResult
        UA0, UA1, BAL1 (per month), R9, PO1 and ENC1 (newest month), UA2 (per pair of
        consecutive months),
        CHK25, CHK31, CHK26, CHK27, CHK30, FA1 (+ CHK24), PRIV. The generic R2 then reconciles
        detail to every balances file.
    """
    res = [check_ua0(months, list(loose)), check_ua1(months, project)]
    res += check_bal1(months)
    res.append(check_r9(months[-1]))
    res.append(check_po1(months[-1]))
    res.append(check_enc1(months[-1]))
    res += check_ua2(months)
    res += [
        check_f25(months),
        check_f31(months),
        check_f26(months),
        check_f27(months),
        check_f30(months),
    ]
    res += check_fa(months[-1], project)
    res.append(check_priv(months))
    return res


def only_accounts(month: Month, accounts: list[str]) -> Month:
    """Copy ``month`` keeping only the listed accounts' rows.

    The rows of ``gl``, ``payroll``, ``control``, ``po``, ``duplicates``, ``unknown`` and
    ``copies`` are filtered.
    """

    def keep(df):
        if "account" in df.columns:
            return df[df["account"].isin(accounts)].reset_index(drop=True)
        return df

    return replace(
        month,
        gl=keep(month.gl),
        payroll=keep(month.payroll),
        control=keep(month.control),
        duplicates=keep(month.duplicates),
        unknown=keep(month.unknown),
        po=keep(month.po),
        copies=keep(month.copies),
    )


def read_ua_analytics(project: Project) -> tuple[Ledger, list[CheckResult]]:
    """Read ``[paths] ua_reports`` for a project: the ledger and the UA-specific checks.

    Returns
    -------
    ledger : Ledger
        See :func:`to_ledger`: every account. :func:`finrep.project.build` applies ``[filter]
        accounts``.
    results : list of CheckResult
        See :func:`checks`. With ``[filter] accounts`` they see only those accounts' rows, except
        UA0,
        UA1 and PRIV, which are about the files.
    """
    root = project.path("ua_reports")
    months = read_months(root, project.fy_start_month, project.period_13)
    only = project.filter_accounts
    return to_ledger(months), checks(
        [only_accounts(m, only) for m in months] if only else months, project, loose_files(root)
    )
