# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Robustness fixes to the UA workbook readers (UA Analytics adapter plan, step 1).

Synthetic data only; invented account numbers.
"""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from finrep import checks as C
from finrep.actuals import canon_control
from finrep.workbook import NOT_READ, SheetInfo, read_workbook

ACCT = "1000001"


def test_canon_control_leaves_text_columns_out():
    """A text column (an organization name) no longer stops the read; money still coerces."""
    df = pd.DataFrame(
        {
            "Fiscal Year": ["2027"],
            "Period Number": ["4"],
            "Account Number": [ACCT],
            "Organization": ["Example Operations Division"],
            "Budget": ["$1,000.00"],
            "Total Expense and Transfers Out": ["250.50"],
            "Encumbrances and Pre-Encumbrances": ["(10.00)"],
            "Budget Balance Available": ["759.50"],
            "Other Amount": ["5"],
            "_src_row": [2],
        }
    )
    rows, totals = canon_control(df)
    assert "Organization" not in rows.columns and totals is None
    r = rows.iloc[0]
    assert r["account"] == ACCT and r["account_name"] == ""  # no Account Name column
    assert (
        r["Budget"],
        r["Total Expense and Transfers Out"],
        r["Encumbrances and Pre-Encumbrances"],
    ) == (1000.0, 250.5, -10.0)
    assert (
        r["Other Amount"] == 5.0 and r["Fiscal Year"] == 2027.0
    )  # unlisted numeric columns kept (R2a)


def test_canon_control_known_money_column_is_strict():
    df = pd.DataFrame(
        {"Account Number": [ACCT], "Account Name": ["x"], "Budget": ["not money"], "_src_row": [2]}
    )
    with pytest.raises(ValueError):
        canon_control(df)


def test_canon_control_unchanged_on_an_all_numeric_sheet():
    """Every column that parsed before is still a numeric column, totals row included."""
    df = pd.DataFrame(
        {
            "Account Number": [ACCT, "Account Totals"],
            "Account Name": ["A", None],
            "Expiration Date": ["12/31/2028", None],
            "Budget": [100.0, 100.0],
            "Total Expense and Transfers Out": [40.0, 40.0],
            "Encumbrances and Pre-Encumbrances": [0, 0],
            "Balance Available Including Encumbrances": [60.0, 60.0],
            "Percent Used": [0.4, 0.4],
            "_src_row": [2, 3],
        }
    )
    rows, totals = canon_control(df)
    assert list(rows.columns) == [
        "account",
        "account_name",
        "Budget",
        "Total Expense and Transfers Out",
        "Encumbrances and Pre-Encumbrances",
        "Balance Available Including Encumbrances",
        "Percent Used",
        "src_row",
    ]
    assert totals["Budget"] == 100.0 and len(rows) == 1


def test_supervisor_name_never_read(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    assert "Supervisor Name" in NOT_READ
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Account Summary"
    ws.append(
        [
            "Account Number",
            "Account Name",
            "Supervisor Name",
            "Budget",
            "Total Expense and Transfers Out",
            "Encumbrances and Pre-Encumbrances",
        ]
    )
    ws.append([int(ACCT), "A", "SOMEONE", 100, 40, 0])
    wb.save(tmp_path / "x.xlsx")
    infos, frames = read_workbook(tmp_path / "x.xlsx")
    assert infos[0].role == "control" and infos[0].skipped_cols == ["Supervisor Name"]
    assert "Supervisor Name" not in frames["Account Summary"].columns


def _asm(sheets):
    """Make an Assembly stand-in: one snapshot with payroll sheets {name: (headers, frame)}."""
    infos = [
        SheetInfo(name, "payroll", "itd", 1, headers) for name, (headers, _) in sheets.items()
    ]
    frame = pd.concat([f for _, f in sheets.values()], ignore_index=True)
    return SimpleNamespace(snapshots=[SimpleNamespace(infos=infos, payroll={"itd": frame})])


def _pay(sheet, aa):
    return pd.DataFrame({"account": [ACCT, ACCT], "account_aa": aa, "src_sheet": sheet})


def test_f20_not_applicable_without_second_account_column():
    res = C.check_f20(_asm({"P": (["Account Number"], _pay("P", ["", ""]))}))[0]
    assert res.status == "INFO" and "not applicable" in res.summary and "2 rows" in res.summary


def test_f20_compares_only_sheets_with_the_column():
    both = ["Account Number", "Account Number#2"]
    res = C.check_f20(
        _asm(
            {"A": (both, _pay("A", [ACCT, ACCT])), "B": (["Account Number"], _pay("B", ["", ""]))}
        )
    )[0]
    assert (
        res.status == "PASS"
        and res.summary.startswith("0 of 2")
        and "2 rows from sheets without" in res.summary
    )
    res = C.check_f20(_asm({"A": (both, _pay("A", [ACCT, "1000002"]))}))[0]
    assert res.status == "WARN" and res.summary == "1 of 2 payroll rows differ"
