# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Synthetic UA Analytics month-end exports for the adapter tests.

Every account, person and vendor is invented.

:func:`write_month` writes one month folder of FY2027 (July start), shaped like the real downloads:

* balances (xlsx: two title rows, an extra sheet that is not a table, ``Supervisor Name``,
  ``Organization`` text, ``Percent Used`` printed as ``"xx.xx%"``);
* general-ledger detail for the main account (UTF-8 with BOM, comma, a totals row and a filter
  footer) and the admin account (UTF-16, tab);
* payroll: the month's file, an inception-to-date file that is a subset of it (D4), and the admin
  account's file in cp1252;
* PO history.

Everything reconciles: balances = Σ detail (R2), balances arithmetic holds (BAL1), GL labor lines =
payroll (R9). Nothing here is real data; account numbers start at 1000001.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

MAIN, ADMIN = "1000001", "1000002"
FY = 2027
CAL = {1: (2026, 7), 2: (2026, 8), 3: (2026, 9), 4: (2026, 10), 5: (2026, 11)}
GL_H = [
    "Account Number",
    "Object Code",
    "Object Code Name",
    "Post Date",
    "Document",
    "Document Number",
    "Document Description",
    "Current Month Actuals",
    "Encumbrance Amount",
    "Fiscal Year",
    "Period Number",
    "Category Description",
    "Consolidation Object Name",
    "Vendor Name",
    "Balance Type Description",
]
GL_DESC = "Description"  # the line description (question Q2); written only with desc=True
PAY_H = [
    "Salary or ERE",
    "Fiscal Year",
    "Fiscal Period",
    "Account Number",
    "Employee Id",
    "Employee Name",
    "Object Code",
    "Expenditure Amount",
    "Hours Worked",
    "Post Date",
    "Account Distribution Percentage",
    "Job FTE",
    "Job Department Description",
]
BAL_H = [
    "Fiscal Year",
    "Period Number",
    "Account Number",
    "Organization",
    "Supervisor Name",
    "Budget",
    "Total Expense and Transfers Out",
    "Encumbrances and Pre-Encumbrances",
    "Budget Balance Available",
    "Percent Used",
]
PO_H = [
    "PO Number",
    "Account Number",
    "Object Code",
    "Consolidation Code",
    "Vendor",
    "Transaction Date",
    "Available Balance of Encumbrance",
    "Liquidated Encumbrance",
]
BUDGET = {MAIN: 500000.00, ADMIN: 60000.00}
PRE_ENC = {MAIN: 1500.00, ADMIN: 0.00}
FA_RATE = 0.1111
AC, IE, EX = "ACTUALS (BALANCE SHEET)", "INTERNAL ENCUMBRANCE", "EXTERNAL ENCUMBRANCE"
# GL row indices
G_ACCT, G_AMT, G_ENC, G_PER, G_CAT, G_CONS, G_BT, G_DESC = 0, 7, 8, 10, 11, 12, 14, 15
# payroll row indices
P_PER, P_ACCT, P_EMP, P_AMT = 2, 3, 4, 7


def date(p: int, day: int) -> str:
    y, m = CAL[p]
    return f"{m:02d}/{day:02d}/{y}"


def gl_row(
    acct,
    obj,
    name,
    p,
    doc,
    docno,
    amount=0.0,
    enc=0.0,
    bt=AC,
    cons="Supplies",
    vendor="-",
    category="EXPENSES",
    desc="",
    day=10,
    period=None,
):
    """One general-ledger row (``period`` overrides the written Period Number, e.g. ``"BB"``)."""
    return [
        acct,
        obj,
        name,
        date(p, day),
        doc,
        docno,
        name,
        amount,
        enc,
        FY,
        p if period is None else period,
        category,
        cons,
        vendor,
        bt,
        desc,
    ]


def fa_desc(base_obj: str, base: float) -> str:
    """UA's F&A line description, ``CHG 11.110% ON <obj> (01) <base>``."""
    return f"CHG {100 * FA_RATE:.3f}% ON {base_obj} (01) {base:,.2f}"


def ledger(asof, late=None, extra_gl=()):
    """Raw payroll and GL rows through period ``asof``.

    ``late=(period, amount)`` adds a supplies charge to an earlier period, posted in ``asof``.
    """
    pay, gl = [], []
    for p in range(1, asof + 1):
        for acct, emp, sal, hrs in (
            (MAIN, "900001", 5000.00, 80.0),
            (MAIN, "900002", 2500.00, 40.0),
            (ADMIN, "900003", 1200.00, 20.0),
        ):
            ere = round(sal * 0.31, 2)
            pay.append(
                [
                    "Salary",
                    FY,
                    p,
                    acct,
                    emp,
                    "INVENTED NAME",
                    "1140",
                    sal,
                    hrs,
                    date(p, 25),
                    100,
                    1.0,
                    "Dept A",
                ]
            )
            pay.append(
                [
                    "ERE",
                    FY,
                    p,
                    acct,
                    emp,
                    "INVENTED NAME",
                    "1800",
                    ere,
                    0,
                    date(p, 25),
                    100,
                    1.0,
                    "Dept A",
                ]
            )
        for acct in (MAIN, ADMIN):
            lab = round(sum(r[P_AMT] for r in pay if r[P_ACCT] == acct and r[P_PER] == p), 2)
            gl.append(
                gl_row(
                    acct,
                    "1140",
                    "Salaries",
                    p,
                    "PAY",
                    f"PY{p:02d}{acct[-1]}",
                    lab,
                    cons="Personal Services",
                    desc="Payroll distribution",
                    day=26,
                )
            )
            gl.append(
                gl_row(
                    acct,
                    "7950",
                    "F&A",
                    p,
                    "ICR",
                    f"ICR{p:02d}{acct[-1]}",
                    round(lab * FA_RATE, 2),
                    cons="Indirect Cost Recovery Expense",
                    desc=fa_desc("1140", lab),
                    day=28,
                )
            )
        for _ in range(2):  # the same charge twice in one file: both kept
            gl.append(
                gl_row(
                    MAIN,
                    "3230",
                    "Supplies",
                    p,
                    "PCDO",
                    f"PC{p:03d}",
                    1200.00 + p,
                    vendor="Invented Supply Co",
                    desc="Shop supplies",
                )
            )
    gl.append(
        gl_row(
            MAIN,
            "5110",
            "Equipment",
            1,
            "PO",
            "P0000101",
            enc=10000.00,
            bt=EX,
            cons="Capital Equipment",
            vendor="Invented Optics Inc",
            desc="Optics order",
            day=5,
        )
    )
    if asof >= 3:
        gl.append(
            gl_row(
                MAIN,
                "5110",
                "Equipment",
                3,
                "PO",
                "P0000101",
                enc=-2000.00,
                bt=EX,
                cons="Capital Equipment",
                vendor="Invented Optics Inc",
                desc="Optics order",
                day=12,
            )
        )
        gl.append(
            gl_row(
                MAIN,
                "5110",
                "Equipment",
                3,
                "PREQ",
                "P0000101",
                2000.00,
                cons="Capital Equipment",
                vendor="Invented Optics Inc",
                desc="Optics invoice",
                day=12,
            )
        )
    gl.append(
        gl_row(
            ADMIN,
            "1140",
            "Salaries",
            1,
            "SE",
            "SE0001",
            enc=800.00,
            bt=IE,
            cons="Personal Services",
            desc="Salary encumbrance",
            day=2,
        )
    )
    if late:
        p, amt = late
        row = gl_row(
            MAIN,
            "3230",
            "Supplies",
            p,
            "PCDO",
            "PCLATE",
            amt,
            vendor="Invented Supply Co",
            desc="Late charge",
        )
        row[3] = date(asof, 3)
        gl.append(row)
    gl += [list(r) + [""] * (len(GL_H) + 1 - len(r)) for r in extra_gl]
    return pay, gl


def balances(asof, pay, gl):
    """The balances file's rows, computed from the detail as UA would."""
    out = []
    for acct in (MAIN, ADMIN):
        exp = sum(r[P_AMT] for r in pay if r[P_ACCT] == acct) + sum(
            r[G_AMT]
            for r in gl
            if r[G_ACCT] == acct and r[G_BT] == AC and r[G_CONS] != "Personal Services"
        )
        enc = (
            sum(r[G_ENC] for r in gl if r[G_ACCT] == acct and r[G_BT] in (IE, EX)) + PRE_ENC[acct]
        )
        b = BUDGET[acct]
        out.append(
            [
                FY,
                asof,
                acct,
                "Invented Operations Division",
                "INVENTED SUPERVISOR",
                b,
                round(exp, 2),
                round(enc, 2),
                round(b - exp - enc, 2),
                f"{100 * (exp + enc) / b:.2f}%",
            ]
        )
    return out


def write_csv(path, header, rows, encoding="utf-8-sig", delimiter=",", footer=None, total=None):
    """Write rows the way UA Analytics exports them (CRLF; optional totals row and footer)."""
    buf = io.StringIO(newline="")
    w = csv.writer(buf, delimiter=delimiter, lineterminator="\r\n")
    w.writerow(header)
    for r in rows:
        w.writerow(["" if v is None else v for v in r])
    if total:
        w.writerow(total)
    if footer:
        w.writerow([])
        w.writerow([footer])
    Path(path).write_bytes(buf.getvalue().encode(encoding))


# The UA Analytics data dump of 2026-12-03 (one workbook, five sheets): its column names exactly as
# exported,
# non-breaking space and leading space included.
DUMP_PAY_H = [
    "Salary or ERE",
    "Display ERE",
    "Fiscal Year",
    "Fiscal Period",
    "Account Number",
    "Post Date",
    "Pay Period Earn Date",
    "Employee Id",
    "Employee Name",
    "Position Number",
    "Account Supervisor",
    "Organization-Code",
    "Sub Object Description",
    "Cost Sharing Account Number",
    "Document Type Code",
    "Organization-Name",
    "Project Name",
    "Job FTE",
    "Document Number",
    "Sub Account Number",
    "Cost Share Type",
    "Sub Object Code",
    "Project Code",
    "Balance Type Code",
    "Earning Description",
    "ERE Rate",
    "Account Number",
    "Account Distribution Percentage by Position Number",
    "Object Code",
    "Object Code Name",
    "Hours Worked",
    "Expenditure Amount",
    "Account Name",
    "Fund Group Code",
    "Fund Group Name",
    "Sub Fund Group Code",
    "Sub Fund Group Description",
    "Planning Fund Category",
    "Planning Fund Type",
    "Planning Fund Description",
    "Planning Fund Code",
    "Job Department",
    "Job Department Description",
    "ABOR Code Description",
    "Paygroup Description",
    "Annual Rate (Primary Job)",
    "Budget Summary Code",
    "Budget Group Code",
    "Budget Group Description",
]
DUMP_PO_H = [
    "Fiscal Year",
    "Period Number",
    "PO Number",
    "FRS PO Number",
    "Account Number",
    "Account Name",
    "Consolidation Code",
    "Sub Account Number",
    "Object Code",
    "Sub Object Code",
    "Vendor (Ledger Entry Description)",
    "Encumbrance Flag",
    "Department Number",
    "Department Name",
    "Transaction Date",
    "Available Balance of Encumbrance",
    "Liquidated Encumbrance",
]
DUMP_GL_H = [
    "Organization-Code",
    "Organization-Name",
    "Account\xa0Number",
    "Account Name",
    "Sub Account Number",
    "Sub Account Name",
    "Object Code",
    "Reports to Chart Code",
    "Object Code Name",
    "Consolidation Code",
    "Level Code",
    "Reports to Object Code",
    "Sub Object Code",
    "Transaction Date",
    "Document",
    "Document Number",
    " Document Number",
    "Origin",
    "e-Doc Link",
    "Post Date",
    "Reference Document Number",
    "Organization Document Number",
    "Organization Reference ID",
    "Project Code",
    "Document Description",
    "Entry",
    "Description",
    "Fund Group Name",
    "Sub Fund Group Description",
    "Current Budget Amount",
    "Current Month Actuals",
    "Encumbrance Amount",
    "Project Name",
    "Income Stream Account Number",
    "Fiscal Year",
    "Period Number",
    "Document Type Name",
    "Description",
    "Document Type Name",
    "Document Type Name",
    "Object Code",
    "Object Code",
    "Category Description",
    "Consolidation Object Name",
    "Consolidation Sort Code",
    "Sub Account Report Code",
    "Vendor Name",
    "Budget Shell Code",
    "Unofficial Organization Level 1 Code",
    "Balance Type Description",
    "Balance Type Code",
    "Document Label",
]
#: Invented values in the columns that must never be read (plan §9): none may reach a frame.
NEVER_READ_VALUES = {
    "Employee Name": "INVENTED NAME",
    "Position Number": "INVENTED-POSITION",
    "Account Supervisor": "INVENTED SUPERVISOR",
    "Annual Rate (Primary Job)": "INVENTED-RATE",
    "ERE Rate": "INVENTED-ERE-RATE",
    "Earning Description": "INVENTED LEAVE",
}
BT_CODES = {AC: "AC", IE: "IE", EX: "EX"}


def _dump_rows(header, records, fill):
    return [[fill(h, r) for h in header] for r in records]


def write_dump(
    folder, asof, blank_before_second_block=False, open_flag="Y", balances_file=True, pasted=False
):
    """Write one month-end folder holding the data dump (and balances) workbook; return its path.

    The dump holds the same transactions as :func:`write_month` (balances, R2 and R9 tie): ITD
    Payroll
    Data and PO Data in two blocks, one per account, the header repeated before the second;
    Monthly Payroll Data, the as-of period's payroll (contained in ITD Payroll Data); Transactions
    Data, the GL without labor (contained in Transactions & Payroll Data). PO Data has an open
    order
    (``open_flag``) whose available balance equals the GL's external encumbrance, and a closed one.
    ``pasted=True`` puts the previous month's report above each sheet's rows, as the real dump does
    (its rows are copies: P71).
    """
    import openpyxl

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    pay, gl = ledger(asof)
    pay_d = [dict(zip(PAY_H, r)) for r in pay]
    gl_d = [dict(zip(GL_H + [GL_DESC], r)) for r in gl]

    def pay_fill(h, r):
        if h in NEVER_READ_VALUES:
            return NEVER_READ_VALUES[h]
        return {
            "Display ERE": r["Salary or ERE"],
            "Pay Period Earn Date": r["Post Date"],
            "Object Code Name": "Salaries",
            "ABOR Code Description": "Staff",
        }.get(h, r.get(h))

    def gl_fill(h, r):
        h = h.replace("\xa0", " ").strip()
        extra = {
            "Balance Type Code": BT_CODES[r["Balance Type Description"]],
            "Consolidation Code": "PERS"
            if r["Consolidation Object Name"] == "Personal Services"
            else "SUPP",
            "Transaction Date": r["Post Date"],
            "Entry": 1,
            "Current Budget Amount": 0,
        }
        return extra[h] if h in extra else r.get(h)

    enc = sum(r[G_ENC] for r in gl if r[G_ACCT] == MAIN and r[G_BT] == EX)
    po = [
        {
            "Fiscal Year": FY,
            "Period Number": 1,
            "PO Number": "P0000101",
            "FRS PO Number": "F0000101",
            "Account Number": MAIN,
            "Object Code": "5110",
            "Consolidation Code": "CAPE",
            "Vendor (Ledger Entry Description)": "Invented Optics Inc",
            "Encumbrance Flag": open_flag,
            "Transaction Date": date(1, 5),
            "Available Balance of Encumbrance": round(enc, 2),
            "Liquidated Encumbrance": round(enc - 10000.00, 2),
        },
        {
            "Fiscal Year": FY,
            "Period Number": 2,
            "PO Number": "P0000102",
            "FRS PO Number": "F0000102",
            "Account Number": ADMIN,
            "Object Code": "3230",
            "Consolidation Code": "SUPP",
            "Vendor (Ledger Entry Description)": "Invented Supply Co",
            "Encumbrance Flag": "N",
            "Transaction Date": date(2, 6),
            "Available Balance of Encumbrance": 0.00,
            "Liquidated Encumbrance": -500.00,
        },
    ]

    wb = openpyxl.Workbook(write_only=True)

    def sheet(name, header, records, fill, split=False):
        ws = wb.create_sheet(name)
        ws.append(header)
        if pasted:  # last month's report, pasted above this month's
            for row in _dump_rows(
                header,
                [r for r in records if (r.get("Fiscal Period") or r.get("Period Number")) < asof],
                fill,
            ):
                ws.append(row)
        if not split:
            for row in _dump_rows(header, records, fill):
                ws.append(row)
            return
        for row in _dump_rows(
            header, [r for r in records if str(r["Account Number"]) == MAIN], fill
        ):
            ws.append(row)
        if blank_before_second_block:
            ws.append([])
        ws.append(header)
        for row in _dump_rows(
            header, [r for r in records if str(r["Account Number"]) != MAIN], fill
        ):
            ws.append(row)

    sheet("ITD Payroll Data", DUMP_PAY_H, pay_d, pay_fill, split=True)
    sheet(
        "Monthly Payroll Data",
        DUMP_PAY_H,
        [r for r in pay_d if r["Fiscal Period"] == asof],
        pay_fill,
    )
    sheet("PO Data", DUMP_PO_H, po, lambda h, r: r.get(h), split=True)
    sheet(
        "Transactions Data",
        DUMP_GL_H,
        [r for r in gl_d if r["Consolidation Object Name"] != "Personal Services"],
        gl_fill,
    )
    sheet("Transactions & Payroll Data", DUMP_GL_H, gl_d, gl_fill)
    y, m = CAL[asof]
    wb.save(folder / f"Data_Dump_v1_{m}.{3}.{y % 100}.xlsx")
    if balances_file:
        bwb = openpyxl.Workbook()
        ws = bwb.active
        ws.append(BAL_H)
        for r in balances(asof, pay, gl):
            ws.append(r)
        bwb.save(folder / "TO2_TO4_Current_Account_Balances.xlsx")
    return folder


def write_month(
    folder,
    asof,
    late=None,
    extra_gl=(),
    bal_override=None,
    me=True,
    desc=False,
    balances_file=True,
):
    """Write one month-end folder; return its path.

    Parameters
    ----------
    folder : path
    asof : int
        Fiscal period of FY2027 (1-5).
    late : tuple, optional
        ``(period, amount)``: a charge to an earlier period first seen in this pull (UA2).
    extra_gl : sequence of list, optional
        Extra GL rows (see :func:`gl_row`); the balances file includes them.
    bal_override : callable, optional
        Called with the balances rows before they are written (to break BAL1).
    me : bool
        Prefix file names with the ``ME<MM><YY>_`` month-end code.
    desc : bool
        Add the GL line-description column (FA1, CHK24).
    balances_file : bool
        Write the balances workbook.
    """
    import openpyxl

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    pay, gl = ledger(asof, late, extra_gl)
    y, m = CAL[asof]
    code = f"ME{m:02d}{y % 100:02d}_" if me else ""
    if balances_file:
        bal = balances(asof, pay, gl)
        if bal_override:
            bal_override(bal)
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Balances"
        ws.append(["Current Account Balances"])
        ws.append(["Run for synthetic test"])
        ws.append(BAL_H)
        for r in bal:
            ws.append(r)
        wb.create_sheet("Notes").append(["This sheet is not a table."])
        wb.save(folder / "TO2_TO4_Current_Account_Balances.xlsx")
    gl_h = GL_H + [GL_DESC] if desc else GL_H
    cut = (lambda r: r) if desc else (lambda r: r[: len(GL_H)])
    main_gl = [cut(r) for r in gl if r[G_ACCT] == MAIN]
    admin_gl = [cut(r) for r in gl if r[G_ACCT] == ADMIN]
    total = round(sum(r[G_AMT] for r in main_gl if isinstance(r[G_AMT], (int, float))), 2)
    write_csv(
        folder / f"{code}TO2-TO4_GFM_Account_Detail.csv",
        gl_h,
        main_gl,
        total=["Total", "", "", "", "", "", "", total],
        footer="Filters: Fiscal Year = 2027",
    )
    write_csv(
        folder / f"{code}SOBO_GFM_Account_Detail.csv",
        gl_h,
        admin_gl,
        encoding="utf-16",
        delimiter="\t",
    )
    main_pay = [r for r in pay if r[P_ACCT] == MAIN]
    write_csv(folder / f"{code}TO2-TO4_Payroll.csv", PAY_H, main_pay)
    write_csv(
        folder / f"{code}ITD_Payroll_with_SET.csv", PAY_H, main_pay[:4]
    )  # a subset: dropped once (D4)
    write_csv(
        folder / "SOBO_Payroll_with_SET.csv",
        PAY_H,
        [r for r in pay if r[P_ACCT] == ADMIN],
        encoding="cp1252",
    )
    write_csv(
        folder / f"{code}PO_History.csv",
        PO_H,
        [
            [
                "P0000101",
                MAIN,
                "5110",
                "CAPE",
                "Invented Optics Inc",
                "07/05/2026",
                8000.00,
                -2000.00,
            ]
        ],
    )
    return folder
