#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Profile an uncontrolled UA Analytics .xlsx into a small, upload-safe markdown summary.

Implements milestone M1 of the project plan: the implementing Claude
instance gets the file's STRUCTURE (sheets, header row, columns, types, total
rows, sample rows) without ever seeing the full data.

Usage:
    python3 profile_xlsx.py EXPORT.xlsx                 # writes EXPORT_profile.md
    python3 profile_xlsx.py EXPORT.xlsx -o profile.md --rows 10
    python3 profile_xlsx.py EXPORT.xlsx --max-distinct 400   # list more codes
    python3 profile_xlsx.py EXPORT.xlsx --no-redact     # private use only

Redaction (default ON, best effort - READ THE OUTPUT BEFORE UPLOADING):
  * Person columns (header matches name/employee/emplid/payee, or a plan alias
    for emplid/person_name) are replaced by stable tokens P01, P02, ...
  * Name parts seen in those columns are also masked as [name] wherever they
    appear in other text cells (e.g. transaction descriptions).
  * Person-level amounts are NOT hidden; with names tokenized they are not
    linkable, but check the sample rows if that matters for your upload.
Nothing is written except the one markdown file. The source file is opened read-only.
"""

import argparse
import datetime as dt
import hashlib
import pathlib
import re
import sys
from typing import NamedTuple

import openpyxl
import pandas as pd

# Canonical fields and header aliases, copied from plan section 3.2 (source_map).
ALIASES = {
    "period": r"fiscal period|fiscal month|period|accounting period",
    "fiscal_year": r"fiscal year|fy",
    "account": r"account|account number|acct",
    "sub_account": r"sub-account|sub account",
    "object_code": r"object code|object|obj code",
    "object_name": r"object code name|object name",
    "object_consolidation": r"object consolidation|consolidation",
    "amount": r"actual|actuals|amount|transaction amount|expense",
    "encumbrance": r"encumbrance|open encumbrance|commitments",
    "budget": r"budget|current budget",
    "emplid": r"emplid|employee id",
    "person_name": r"employee name|name|payee",
    "fte": r"fte|distribution %|percent effort",
    "doc_number": r"document number|doc nbr|po number",
    "vendor": r"vendor|vendor name",
    "description": r"description|transaction description|line description",
}
ALIAS_RX = {k: re.compile(rf"^\s*(?:{v})\s*$", re.I) for k, v in ALIASES.items()}
PERSON_RX = re.compile(r"\b(name|employee|emplid|payee|person)\b", re.I)
NOT_PERSON_RX = re.compile(r"\b(object|account|vendor|department|org|fund|project)\b", re.I)
TOTAL_RX = re.compile(r"^\s*(grand\s+total|sub-?total|total)\b", re.I)
MONTH_RX = re.compile(
    r"^\s*((jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?([\s\-']*\d{2,4})?"
    r"|\d{4}[-/]\d{1,2}|(period|pd|p)\s*\d{1,2})\s*$",
    re.I,
)
HEADER_SEARCH_ROWS = 30
CELL_MAX = 40
# canonical fields whose numbers identify things (never summed as control totals)
ID_FIELDS = {
    "account",
    "sub_account",
    "object_code",
    "emplid",
    "doc_number",
    "fiscal_year",
    "period",
    "person_name",
    "object_name",
}


def txt(v) -> str:
    """Return a cell as text: blanks and NaN empty, dates ISO, floats by ``repr``."""
    if v is None or (isinstance(v, float) and v != v):
        return ""
    if isinstance(v, (pd.Timestamp, dt.datetime, dt.date)):
        return v.isoformat()[:19]
    if isinstance(v, float):
        return repr(v)
    return str(v).strip()


def short(s: str) -> str:
    """Make a cell safe for a Markdown table and cut it at ``CELL_MAX`` characters."""
    s = s.replace("\r", "").replace("\n", " ⏎ ").replace("|", "\\|")
    return s if len(s) <= CELL_MAX else s[: CELL_MAX - 1] + "…"


def md_table(header: list[str], rows: list[list[str]]) -> str:
    """Render a Markdown table."""
    out = ["| " + " | ".join(short(h) or " " for h in header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(short(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def canonical_for(header: str) -> str:
    """Guess the canonical finrep column a UA header maps to (blank when none)."""
    # object_name before object_code, sub_account before account: most specific first
    order = [
        "object_name",
        "object_consolidation",
        "object_code",
        "sub_account",
        "account",
        "emplid",
        "person_name",
        "fiscal_year",
        "period",
        "encumbrance",
        "budget",
        "amount",
        "fte",
        "doc_number",
        "vendor",
        "description",
    ]
    for k in order:
        if ALIAS_RX[k].match(header):
            return k
    return ""


def kind_of(series: pd.Series) -> str:
    """Classify a text column: empty, number, code with leading zeros, date, text or mixed."""
    vals = series[series != ""]
    if vals.empty:
        return "empty"
    num = pd.to_numeric(vals.str.replace(r"[$,()\s]", "", regex=True), errors="coerce")
    if num.notna().mean() > 0.95:
        lead0 = vals.str.match(r"^0\d").mean() > 0.2
        return "code (numeric text, leading zeros)" if lead0 else "number"
    dates = pd.to_datetime(vals, errors="coerce", format="mixed")
    if dates.notna().mean() > 0.95:
        return "date"
    return "text" if num.notna().mean() < 0.05 else "mixed"


class Redactor:
    """Replace people's names with ``P01``, ``P02``… and scrub them from free text (when on)."""

    def __init__(self, on: bool):
        self.on, self.tokens, self.parts = on, {}, set()

    def person(self, v: str) -> str:
        """Token for a person's name, the same name always getting the same token."""
        if not self.on or not v:
            return v
        if v not in self.tokens:
            self.tokens[v] = f"P{len(self.tokens) + 1:02d}"
            self.parts.update(
                p for p in re.split(r"[\s,.;]+", v) if len(p) >= 3 and not p.isdigit()
            )
        return self.tokens[v]

    def text(self, v: str) -> str:
        """Free text with every known name part replaced by ``[name]``."""
        if not self.on or not v or not self.parts:
            return v
        rx = re.compile(
            r"\b(" + "|".join(map(re.escape, sorted(self.parts, key=len, reverse=True))) + r")\b",
            re.I,
        )
        return rx.sub("[name]", v)


class _Body(NamedTuple):
    """One sheet below its chosen header row, as the per-section helpers share it."""

    header: list[str]
    body: pd.DataFrame
    excel_row: list[int]
    first_cells: pd.Series
    is_total: pd.Series
    data: pd.DataFrame


def _shape_lines(name: str, ws, g: pd.DataFrame) -> list[str]:
    """Markdown lines opening a sheet: its title, used range and merged ranges."""
    L = [f"## Sheet: `{name}`", ""]
    L.append(
        f"- Used range (openpyxl): {ws.max_row} rows × {ws.max_column} cols; "
        f"non-empty grid after trim: {g.shape[0]} × {g.shape[1]}"
    )
    merges = [str(m) for m in ws.merged_cells.ranges]
    L.append(
        f"- Merged ranges: {len(merges)}"
        + (f" (first: {', '.join(merges[:10])})" if merges else "")
    )
    return L


def _header_lines(g: pd.DataFrame) -> tuple[int, list[str]]:
    """Choose the header row (most alias hits, then most text cells) and list the candidates."""
    cands = []
    for r in range(min(HEADER_SEARCH_ROWS, len(g))):
        row = g.iloc[r]
        hits = sum(bool(canonical_for(c)) for c in row if c)
        strings = sum(
            bool(c) and pd.to_numeric(c, errors="coerce") != pd.to_numeric(c, errors="coerce")
            for c in row
        )
        cands.append((hits, strings, r))
    cands.sort(key=lambda t: (-t[0], -t[1], t[2]))
    hdr = cands[0][2]
    L = [
        "",
        "### Header row candidates (Excel row numbers)",
        "",
        md_table(
            ["Excel row", "alias hits", "text cells", "preview"],
            [
                [str(r + 1), str(h), str(s), " · ".join(c for c in g.iloc[r] if c)[:120]]
                for h, s, r in ([c for c in cands if c[0]][:5] or cands[:3])
            ],
        ),
    ]
    tied = [c for c in cands if c[0] == cands[0][0] and c[0] > 0]
    L.append("")
    L.append(
        f"**Chosen header: Excel row {hdr + 1}**"
        + (f" — WARNING CHK07: {len(tied)} rows tie on alias hits" if len(tied) > 1 else "")
    )
    return hdr, L


def _body_lines(g: pd.DataFrame, hdr: int) -> tuple[_Body, list[str]]:
    """Split the grid below the header into data, blank, total and repeated-header rows."""
    header = [
        h if h else f"(col {openpyxl.utils.get_column_letter(i + 1)})"
        for i, h in enumerate(g.iloc[hdr])
    ]
    body = g.iloc[hdr + 1 :].reset_index(drop=True)
    excel_row = list(range(hdr + 2, hdr + 2 + len(body)))
    first_cells = pd.Series(
        [" ".join(c for c in r[:4] if c) for r in body.itertuples(index=False)],
        index=body.index,
        dtype=object,
    ).astype(str)
    is_blank = body.eq("").all(axis=1)
    is_total = first_cells.str.match(TOTAL_RX) & ~is_blank
    hdr_vals = list(g.iloc[hdr])
    is_rephdr = pd.Series(
        [list(r) == hdr_vals for r in body.itertuples(index=False)], index=body.index, dtype=bool
    )
    is_data = ~(is_blank | is_total | is_rephdr)
    L = [
        "",
        "### Rows",
        "",
        f"- Data rows: {int(is_data.sum()):,} · blank: {int(is_blank.sum()):,} · "
        f"total/subtotal: {int(is_total.sum()):,} · repeated header: {int(is_rephdr.sum()):,}",
    ]
    return _Body(header, body, excel_row, first_cells, is_total, body[is_data]), L


def _column_lines(b: _Body, red: Redactor) -> tuple[list[list[str]], list[int], list[str]]:
    """Describe each column (canonical field, kind, counts, samples); flag a wide month layout.

    Also returns the table's rows and the person columns, which the later sections reuse.
    """
    header, data = b.header, b.data
    person_cols = [
        i
        for i, h in enumerate(header)
        if canonical_for(h) in ("emplid", "person_name")
        or (PERSON_RX.search(h) and not NOT_PERSON_RX.search(h))
    ]
    for i in person_cols:  # register names before any text masking
        data.iloc[:, i].map(red.person)
    rows = []
    for i, h in enumerate(header):
        col = data.iloc[:, i]
        nn = col[col != ""]
        if i in person_cols:
            samp = ", ".join(red.person(v) for v in pd.unique(nn)[:3])
        else:
            samp = ", ".join(red.text(v) for v in pd.unique(nn)[:3])
        rows.append(
            [
                openpyxl.utils.get_column_letter(i + 1),
                h,
                canonical_for(h) or "—",
                kind_of(col),
                f"{len(nn):,}",
                f"{nn.nunique():,}",
                ("PERSON (redacted) " if i in person_cols and red.on else "") + samp,
            ]
        )
    L = [
        "",
        "### Columns",
        "",
        md_table(
            ["col", "header", "→ canonical", "type", "non-empty", "distinct", "samples"], rows
        ),
    ]
    months = [h for h in header if MONTH_RX.match(h)]
    if len(months) >= 3:
        L += [
            "",
            f"**Wide month layout detected** ({len(months)} month-like headers: "
            f"{', '.join(months[:12])}{' …' if len(months) > 12 else ''}) — needs melt.",
        ]
    return rows, person_cols, L


def _money(s: pd.Series) -> pd.Series:
    """Parse money text to numbers: ``$``, commas and spaces dropped, ``(…)`` negative."""
    s = s.str.strip()
    neg = s.str.match(r"^\(.*\)$")
    v = pd.to_numeric(s.str.replace(r"[$,()\s]", "", regex=True), errors="coerce")
    return v.where(~neg, -v)


def _control_total_lines(b: _Body, rows: list[list[str]], person_cols: list[int]) -> list[str]:
    """Sum each numeric column over the data rows and set it against the file's own total rows."""
    header, body, data = b.header, b.body, b.data
    numcols = [
        i
        for i, r in enumerate(rows)
        if r[3] == "number" and i not in person_cols and canonical_for(header[i]) not in ID_FIELDS
    ]
    if not numcols:
        return []
    trows = [["data rows Σ"] + [f"{_money(data.iloc[:, i]).sum():,.2f}" for i in numcols]]
    for idx in body.index[b.is_total][:10]:
        trows.append(
            [f"row {b.excel_row[idx]}: {b.first_cells[idx][:30]}"]
            + [f"{_money(body.iloc[[idx], i]).sum():,.2f}" for i in numcols]
        )
    L = [
        "",
        "### Numeric columns: data-row sums vs the file's own total rows",
        "",
        md_table(["source"] + [header[i] for i in numcols], trows),
    ]
    grand = [
        ix for ix in body.index[b.is_total] if re.match(r"^\s*grand", b.first_cells[ix], re.I)
    ]
    if grand:
        ix = grand[-1]
        diffs = [_money(data.iloc[:, i]).sum() - _money(body.iloc[[ix], i]).sum() for i in numcols]
        checks = [
            f"`{header[i]}` Δ = {d:,.2f} {'✓' if abs(d) < 0.005 else '✗ MISMATCH'}"
            for i, d in zip(numcols, diffs)
            if _money(body.iloc[[ix], i]).notna().any()
        ]
        L.append("\nControl check vs Grand Total (plan R2): " + "; ".join(checks))
    if b.is_total.sum() > 10:
        L.append(f"\n({int(b.is_total.sum()) - 10} more total rows not shown)")
    return L


def _distinct_value_lines(
    b: _Body, rows: list[list[str]], person_cols: list[int], red: Redactor, max_distinct: int
) -> list[str]:
    """List the values of low-cardinality text columns (mapping inputs, e.g. object codes)."""
    header, data = b.header, b.data
    lc = [
        i
        for i, r in enumerate(rows)
        if i not in person_cols
        and r[3] in ("text", "code (numeric text, leading zeros)", "mixed")
        and 1 < data.iloc[:, i][data.iloc[:, i] != ""].nunique() <= max_distinct
        and canonical_for(header[i]) not in ("amount", "encumbrance", "budget", "fte")
    ]
    L = []
    for i in lc[:8]:
        vc = data.iloc[:, i][data.iloc[:, i] != ""].map(red.text).value_counts()
        L += [
            "",
            f"### Distinct values: `{header[i]}` ({len(vc)})",
            "",
            md_table(["value", "rows"], [[red.text(k), f"{v:,}"] for k, v in vc.items()]),
        ]
    return L


def _sample_row_lines(b: _Body, person_cols: list[int], red: Redactor, nrows: int) -> list[str]:
    """Show the first ``nrows`` data rows, redacted, without the entirely empty columns."""
    header, data = b.header, b.data
    samp = data.head(nrows).copy()
    for i in range(samp.shape[1]):
        f = red.person if i in person_cols else red.text
        samp.iloc[:, i] = samp.iloc[:, i].map(f)
    keep = [i for i in range(len(header)) if (data.iloc[:, i] != "").any()]
    L = [
        "",
        f"### First {len(samp)} data rows" + (" (redacted)" if red.on else ""),
        "",
        md_table(
            ["Excel row"] + [header[i] for i in keep],
            [[str(b.excel_row[ix])] + [samp.loc[ix].iloc[i] for i in keep] for ix in samp.index],
        ),
    ]
    dropped = len(header) - len(keep)
    if dropped:
        L.append(f"\n({dropped} entirely empty columns omitted)")
    L.append("")
    return L


def profile_sheet(
    name: str, ws, df: pd.DataFrame, nrows: int, red: Redactor, max_distinct: int = 40
) -> list[str]:
    """Markdown lines profiling one sheet: shape, header, each column's kind, sample and codes."""
    g = df.map(txt) if hasattr(df, "map") else df.applymap(txt)
    L = _shape_lines(name, ws, g)
    if g.empty:
        return L + ["- Sheet is empty.", ""]
    hdr, lines = _header_lines(g)
    L += lines
    b, lines = _body_lines(g, hdr)
    L += lines
    rows, person_cols, lines = _column_lines(b, red)
    L += lines
    L += _control_total_lines(b, rows, person_cols)
    L += _distinct_value_lines(b, rows, person_cols, red, max_distinct)
    L += _sample_row_lines(b, person_cols, red, nrows)
    return L


def main() -> int:
    """Command line: profile an export to Markdown (redacted unless ``--no-redact``)."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("xlsx", type=pathlib.Path)
    ap.add_argument("-o", "--out", type=pathlib.Path)
    ap.add_argument("--rows", type=int, default=10, help="sample data rows per sheet")
    ap.add_argument(
        "--max-distinct",
        type=int,
        default=40,
        help="list value counts for text columns with up to this many distinct values",
    )
    ap.add_argument("--no-redact", action="store_true")
    a = ap.parse_args()
    src = a.xlsx
    out = a.out or src.with_name(src.stem + "_profile.md")
    sha = hashlib.sha256(src.read_bytes()).hexdigest()
    red = Redactor(not a.no_redact)

    wb = openpyxl.load_workbook(src, read_only=False, data_only=True)
    frames = pd.read_excel(src, sheet_name=None, header=None, dtype=object)
    L = [
        f"# Profile: `{src.name}`",
        "",
        f"- sha256: `{sha}`",
        f"- size: {src.stat().st_size:,} bytes",
        f"- sheets: {', '.join(f'`{s}`' for s in wb.sheetnames)}",
        f"- generated: {dt.datetime.now().isoformat(timespec='seconds')} by profile_xlsx.py",
        "- redaction: ON (best effort — review before sharing)"
        if red.on
        else "- redaction: OFF — PRIVATE, do not upload",
        "",
    ]
    for name in wb.sheetnames:
        df = frames[name]
        g = df.dropna(how="all").dropna(axis=1, how="all")
        df = df.loc[: g.index.max() if len(g) else -1, : g.columns.max() if len(g.columns) else -1]
        L += profile_sheet(name, wb[name], df.reset_index(drop=True), a.rows, red, a.max_distinct)
    if red.on:
        L += [
            "---",
            f"Redaction summary: {len(red.tokens)} distinct people tokenized "
            f"(P01–P{len(red.tokens):02d}); mapping NOT saved anywhere.",
        ]
    out.write_text("\n".join(L) + "\n")
    print(f"wrote {out} ({out.stat().st_size:,} bytes, ~{out.stat().st_size // 4:,} tokens)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
