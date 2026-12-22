# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Control-workbook WBS tabs.

`wbs` (editable), `_lists` (hidden, CHARGEABLE_WBS) and `wbs_tree` (read-only).
"""

from __future__ import annotations

from .validate import ELEMENT_TYPES, STATUSES, WBS_COLUMNS, YN_COLS, code_key

EDIT_ROWS = 1000


def chargeable_codes(wbs) -> list[str]:
    """List the chargeable, active WBS codes in code order (the ``CHARGEABLE_WBS`` list)."""
    m = (wbs["chargeable"].str.strip() == "Y") & (wbs["active"].str.strip() == "Y")
    return sorted(wbs.loc[m, "wbs"].str.strip(), key=code_key)


def _list_dv(ws, col_idx, formula, last_row, strict=True):
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    L = get_column_letter(col_idx)
    dv = DataValidation(
        type="list", formula1=formula, allow_blank=True, errorStyle="stop" if strict else "warning"
    )  # warning: split IDs allowed
    dv.add(f"{L}2:{L}{last_row}")
    ws.add_data_validation(dv)


def _text_col(ws, col_idx, last_row):
    for r in range(2, last_row + 1):
        ws.cell(r, col_idx).number_format = "@"


def _define_name(wb, name, ref):
    from openpyxl.workbook.defined_name import DefinedName

    dn = DefinedName(name, attr_text=ref)
    try:
        wb.defined_names[name] = dn  # openpyxl >= 3.1
    except Exception:
        wb.defined_names.append(dn)  # older openpyxl


def write_wbs_tabs(wb, wbs) -> None:
    """Write (or replace) the ``wbs``, ``wbs_tree`` and hidden ``_lists`` tabs of a workbook."""
    for name in ("wbs", "wbs_tree", "_lists"):
        if name in wb.sheetnames:
            del wb[name]
    ws = wb.create_sheet("wbs")
    ws.append(WBS_COLUMNS)
    for rec in wbs[WBS_COLUMNS].to_dict("records"):
        ws.append([int(rec[c]) if c == "level" else str(rec[c]) for c in WBS_COLUMNS])
    ws.freeze_panes = "A2"
    last = max(len(wbs) + 1, EDIT_ROWS)

    def col(c):
        return WBS_COLUMNS.index(c) + 1

    for c in ("wbs", "parent"):
        _text_col(ws, col(c), last)
    _list_dv(ws, col("element_type"), '"' + ",".join(sorted(ELEMENT_TYPES)) + '"', last)
    _list_dv(ws, col("status"), '"' + ",".join(sorted(STATUSES)) + '"', last)
    for c in YN_COLS:
        _list_dv(ws, col(c), '"Y,N"', last)

    lists = wb.create_sheet("_lists")
    lists.sheet_state = "hidden"
    lists["A1"] = "CHARGEABLE_WBS"
    codes = chargeable_codes(wbs)
    for i, c in enumerate(codes, start=2):
        lists.cell(i, 1, c).number_format = "@"
    _define_name(wb, "CHARGEABLE_WBS", f"'_lists'!$A$2:$A${len(codes) + 1}")

    tree = wb.create_sheet("wbs_tree")
    tree.append(["GENERATED - do not edit. Rebuilt from the wbs seed on every init-inputs."])
    tree.append(["wbs", "title", "chargeable", "active", "status"])
    for r in sorted(wbs.to_dict("records"), key=lambda r: code_key(r["wbs"])):
        tree.append(
            [
                r["wbs"],
                "    " * (int(r["level"]) - 1) + r["title"],
                "Y" if r["chargeable"] == "Y" else "",
                r["active"],
                r["status"],
            ]
        )
        tree.cell(tree.max_row, 1).number_format = "@"
    tree.protection.sheet = True


def add_wbs_dropdown(ws, header: str) -> bool:
    """Give the ``header`` column of ``ws`` a ``CHARGEABLE_WBS`` dropdown.

    Returns False when the sheet has no such column.
    """
    cols = [c.value for c in ws[1]]
    if header not in cols:
        return False
    i = cols.index(header) + 1
    _text_col(ws, i, EDIT_ROWS)
    _list_dv(ws, i, "CHARGEABLE_WBS", EDIT_ROWS, strict=False)
    return True
