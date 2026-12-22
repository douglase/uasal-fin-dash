#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Build ua_object_codes.csv from UA Financial Services' published workbooks.

Source page: https://finance.arizona.edu/accounting/object-codes/
Inputs (download from that page; file names carry UA's update date):
  CROSSWALK  snp_crosswalk_<date>.xlsx or srecnp_crosswalk_<date>.xlsx
             -> sheet "Object Code Listing": the full active list (Chart UA)
  QUICKREF   object-code-quick-reference-<date>.xlsx
             -> Revenue/Expense section and group headings (subset of codes)

Usage:
  python3 build_object_codes.py CROSSWALK.xlsx QUICKREF.xlsx [-o ua_object_codes.csv]

Output columns:
  object_code          4-digit text, zero-padded ("0010"), as UA writes them
  object_code_name     as published
  reports_to_code      financial-statement reporting object code, 4-digit text
  reports_to_name      as published
  qr_section           Revenue | Expense | (blank: not on the quick reference)
  qr_group             quick-reference group heading, e.g. "Travel"
  source               crosswalk file name the row came from
Codes are text: open the CSV in Excel via Data > From Text/CSV with the code
columns set to Text, or Excel will strip the leading zeros.
"""

import argparse
import csv
import pathlib
import sys

import openpyxl


def code4(v) -> str:
    """Return an object code as four digits (``"760"`` -> ``"0760"``); text passes through."""
    if v is None:
        return ""
    s = str(v).strip()
    return s.zfill(4) if s.isdigit() else s


def read_listing(path: pathlib.Path) -> list[dict]:
    """Read the ``Object Code Listing`` sheet of the crosswalk workbook into rows."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = list(wb["Object Code Listing"].iter_rows(values_only=True))
    hdr = next(i for i, r in enumerate(rows) if r and r[0] == "Object Code")
    expected = (
        "Object Code",
        "Object Code Name",
        "Reports to Object Code",
        "Reports to Object Code Name",
    )
    if tuple(rows[hdr][:4]) != expected:
        sys.exit(f"unexpected header in {path.name}: {rows[hdr][:4]}")
    out = []
    for r in rows[hdr + 1 :]:
        if r[0] is None:
            if any(r):
                sys.exit(f"row with blank code but other content: {r}")
            continue
        out.append(
            {
                "object_code": code4(r[0]),
                "object_code_name": str(r[1]).strip(),
                "reports_to_code": code4(r[2]),
                "reports_to_name": (str(r[3]).strip() if r[3] is not None else ""),
            }
        )
    return out


def read_quickref(path: pathlib.Path) -> dict[str, tuple[str, str, str]]:
    """Read the quick-reference workbook: ``{code: (section, group, description)}``.

    Columns flow top-to-bottom within each section, then left-to-right, and a group heading
    carries over into the next column. A heading is either a text cell in the code column, or
    a text cell in the description column with no code.
    """
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    grid = [list(r) + [None] * (ws.max_column + 2) for r in ws.iter_rows(values_only=True)]
    ncol = ws.max_column
    starts = [
        i
        for i, r in enumerate(grid)
        if isinstance(r[0], str) and r[0].strip().upper().endswith("OBJECT CODES")
    ]
    out = {}
    for s, e in zip(starts, starts[1:] + [len(grid)]):
        section = grid[s][0].split()[0].title()
        group = ""
        for c in range(0, ncol, 3):
            for r in grid[s + 1 : e]:
                code, desc = r[c], r[c + 1]
                if code == "OBJECT CODE" or (code is None and desc is None):
                    continue
                if isinstance(code, int) or (isinstance(code, str) and code.strip().isdigit()):
                    out[code4(code)] = (section, group, str(desc or "").strip())
                elif isinstance(code, str) and desc is None:
                    group = code.strip()
                elif code is None and isinstance(desc, str):
                    group = desc.strip()
                else:
                    sys.exit(f"unparsed quick-reference cell: {code!r} / {desc!r}")
    return out


def main() -> int:
    """Command line: ``build_object_codes.py CROSSWALK.xlsx QUICKREF.xlsx [-o OUT.csv]``."""
    ap = argparse.ArgumentParser()
    ap.add_argument("crosswalk", type=pathlib.Path)
    ap.add_argument("quickref", type=pathlib.Path)
    ap.add_argument("-o", "--out", type=pathlib.Path, default=pathlib.Path("ua_object_codes.csv"))
    a = ap.parse_args()

    listing = read_listing(a.crosswalk)
    qr = read_quickref(a.quickref)
    codes = [r["object_code"] for r in listing]
    if len(codes) != len(set(codes)):
        sys.exit("duplicate object codes in listing")

    in_listing = set(codes)
    qr_only = sorted(set(qr) - in_listing)
    name_diff = [
        (c, qr[c][2], r["object_code_name"])
        for r in listing
        for c in [r["object_code"]]
        if c in qr and qr[c][2] != r["object_code_name"]
    ]
    for r in listing:
        sec, grp, _ = qr.get(r["object_code"], ("", "", ""))
        r.update(qr_section=sec, qr_group=grp, source=a.crosswalk.name)

    fields = [
        "object_code",
        "object_code_name",
        "reports_to_code",
        "reports_to_name",
        "qr_section",
        "qr_group",
        "source",
    ]
    with a.out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, quoting=csv.QUOTE_MINIMAL)
        w.writeheader()
        w.writerows(sorted(listing, key=lambda r: r["object_code"]))

    print(
        f"wrote {a.out}: {len(listing)} codes; {sum(1 for r in listing if r['qr_section'])} "
        f"tagged from quick reference ({len(qr)} codes on it)"
    )
    if qr_only:
        print(
            f"WARNING: {len(qr_only)} quick-reference codes not in the active listing: "
            f"{', '.join(qr_only[:20])}{' …' if len(qr_only) > 20 else ''}"
        )
    if name_diff:
        print(
            f"note: {len(name_diff)} codes named differently on the quick reference "
            f"(listing name kept), e.g. {name_diff[:3]}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
