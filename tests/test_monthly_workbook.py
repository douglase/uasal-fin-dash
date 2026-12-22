# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Synthetic monthly-report workbooks reproducing every quirk found in the May/June 2026
files (the project's verification log). No real data: workbooks are built in tmp_path."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

openpyxl = pytest.importorskip("openpyxl")

from finrep import checks as C  # noqa: E402
from finrep.actuals import assemble, load_snapshot  # noqa: E402
from finrep.workbook import asof_from_filename, read_workbook  # noqa: E402

D = dt.datetime
PAY_H = [
    "Salary or ERE",
    "Fiscal Year",
    "Fiscal Period",
    "Account Number",
    "Post Date",
    "Pay Period Earn Date",
    "Employee Id",
    "Employee Name",
    "Position Number",
    "Object Code",
    "Object Code Name",
    "Hours Worked",
    "Expenditure Amount",
    "Account Number",
    "Annual Rate (Primary Job)",
    "ABOR Code Description",
    "Job Department Description",
]
GL_H = [
    "Account\xa0Number",
    "Object Code",
    "Object Code Name",
    "Consolidation Code",
    "Post Date",
    "Description",
    "Current Month Actuals",
    "Encumbrance Amount",
    "Fiscal Year",
    "Period Number",
    "Object Code",
    "Balance Type Code",
]
CTL_H = [
    "Account Number",
    "Account Name",
    "Expiration Date",
    "Budget",
    "Total Expense and Transfers Out",
    "Encumbrances and Pre-Encumbrances",
]
MAIN, ADMIN = "1000001", "1000002"  # invented account numbers


def pay(acct, fp, post, emp, amt, kind="Salary", hours=10.0, fy=2026):
    return [
        kind,
        fy,
        fp,
        int(acct),
        post,
        post,
        emp,
        "NAME",
        999,
        1140 if kind == "Salary" else 1800,
        "x",
        hours if kind == "Salary" else 0,
        amt,
        int(acct),
        123456.0,
        "University Staff",
        "Dept",
    ]


def gl(acct, fp, post, obj, amt, cons="GEXP", desc="-", bt="AC", enc=0.0, fy=2026):
    return [
        int(acct),
        obj,
        "x",
        cons,
        post,
        desc,
        amt if bt == "AC" else 0.0,
        enc,
        fy,
        fp,
        obj,
        bt,
    ]


def sheet(wb, name, headers, rows, below=None):
    ws = wb.create_sheet(name)
    ws.append(headers)
    for r in rows:
        ws.append(r)
    if below:
        ws.append([None] * len(headers))
        for r in below:
            ws.append(r)


def make(tmp_path, month, control, pay_itd, gl_win, sobo_gl, gl_itd=None):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    sheet(wb, "TO2 & TO4 ITD Account Summary", CTL_H, control)
    sheet(
        wb,
        f"{month} Payroll Data",
        PAY_H,
        [r for r in pay_itd if r[2] == {"May": 11, "June": 12}[month]],
    )
    sheet(wb, f"TO2 {month} EE Pyrl ITD Data", PAY_H, pay_itd)
    sheet(wb, f"{month} Transactions & Payroll", GL_H, gl_win)
    sheet(
        wb,
        f"SOBO {month} Trans & Payroll",
        GL_H,
        sobo_gl,
        below=[["pivot", 1], ["Grand Total", 2]],
    )
    sheet(wb, f"{month} Actuals by Obj Code", ["Object Code", "Sum"], [[1140, 1]])
    if gl_itd is not None:
        sheet(wb, f"{month}Transactions No EE", GL_H, gl_itd)
    p = tmp_path / f"{month}_2026_Monthly_Financial_Report_test.xlsx"
    wb.save(p)
    return p


@pytest.fixture
def pair(tmp_path):
    e1, e2 = 101, 102
    pay_may = [
        pay(MAIN, 10, D(2026, 4, 20), e1, 1000.0),
        pay(MAIN, 11, D(2026, 5, 13), e1, 1000.0),
        pay(MAIN, 11, D(2026, 5, 13), e1, 200.0, kind="ERE"),
        pay(ADMIN, 10, D(2026, 4, 20), e2, 900.0),
        pay(ADMIN, 11, D(2026, 5, 13), e2, 900.0),
    ]
    pay_jun = pay_may + [
        pay(MAIN, 12, D(2026, 6, 10), e1, 1000.0),
        pay(ADMIN, 12, D(2026, 6, 10), e2, 900.0),
        pay(ADMIN, 13, D(2026, 7, 8), e2, 50.0),
    ]

    def fa(b):
        return f"CHG 11.110% ON 1140 (01)         {b:.2f}"

    gl_hist = [
        gl(MAIN, 10, D(2026, 4, 21), 3230, 5000.0),
        gl(MAIN, 11, D(2026, 5, 2), 3230, 300.0),
    ]
    gl_may_win = [
        gl(MAIN, 11, D(2026, 5, 12), 3230, 400.0),
        gl(MAIN, 12, D(2026, 6, 8), 3230, 50.0),
        gl(MAIN, 11, D(2026, 5, 13), 1140, 1200.0, cons="PERS"),
    ]
    gl_jun_win = [
        gl(MAIN, 12, D(2026, 6, 9), 3230, 600.0),
        gl(MAIN, 13, D(2026, 7, 8), 3230, 7.0),
        gl(MAIN, 12, D(2026, 6, 10), 1140, 1000.0, cons="PERS"),
    ]
    sobo_may = [
        gl(ADMIN, 11, D(2026, 5, 13), 7950, 99.99, cons="IDEX", desc=fa(900.0)),
        gl(ADMIN, 11, D(2026, 5, 13), 1140, 900.0, cons="PERS"),
    ]
    sobo_jun = [
        gl(ADMIN, 12, D(2026, 6, 10), 7950, 99.99, cons="IDEX", desc=fa(900.0)),
        gl(ADMIN, 12, D(2026, 6, 10), 1140, 900.0, cons="PERS"),
    ]
    # May control: main = all labor + GL posted by May extract (06-08); admin = labor + F&A incl.
    # pre-window
    ctl_may = [
        [int(MAIN), "TO 2", "12/31/2028", 100000, 1000 + 1000 + 200 + 5000 + 300 + 400 + 50, 0],
        [int(ADMIN), "Admin", "12/31/2028", 5000, 900 + 900 + 99.99 + 99.99, 0],
        ["Account Totals", None, None, 105000, 0, 0],
    ]
    ctl_may[2][4] = ctl_may[0][4] + ctl_may[1][4]
    stale = [list(r) for r in ctl_may]  # June sheet not refreshed
    may = make(tmp_path, "May", ctl_may, pay_may, gl_may_win, sobo_may)
    jun = make(
        tmp_path,
        "June",
        stale,
        pay_jun,
        gl_jun_win,
        sobo_jun,
        gl_itd=gl_hist + [r for r in gl_may_win + gl_jun_win if r[3] != "PERS"],
    )
    return may, jun


def _asm(pair):
    snaps = [load_snapshot(p, i, b"salt") for i, p in enumerate(pair)]
    return assemble(snaps, fa_rate=0.1111)


def test_asof_from_filename():
    assert asof_from_filename("May_2026_Monthly_Financial_Report.xlsx") == (2026, 11)
    assert asof_from_filename("June_2026_x.xlsx") == (2026, 12)
    assert asof_from_filename("July 2026 report.xlsx") == (2027, 1)
    with pytest.raises(ValueError):
        asof_from_filename("report.xlsx")


def test_sheets_classified_by_headers_not_names(pair):
    infos, frames = read_workbook(pair[1])
    got = {i.name: (i.role, i.scope) for i in infos}
    assert got["TO2 June EE Pyrl ITD Data"] == ("payroll", "itd")
    assert got["June Payroll Data"] == ("payroll", "window")
    assert got["JuneTransactions No EE"] == ("gl", "itd")
    assert got["SOBO June Trans & Payroll"] == ("gl", "window")  # SOBO is data, not a decoy
    assert got["June Actuals by Obj Code"] == ("other", "other")


def test_forbidden_and_name_columns_never_read(pair):
    _, frames = read_workbook(pair[0])
    cols = set(frames["TO2 May EE Pyrl ITD Data"].columns)
    assert not cols & {"Employee Name", "Annual Rate (Primary Job)", "Position Number"}
    assert {"Account Number", "Account Number#2"} <= cols  # duplicate header suffixed


def test_nbsp_header_and_block_stops_at_blank_row(pair):
    infos, frames = read_workbook(pair[0])
    sobo = next(i for i in infos if i.name.startswith("SOBO"))
    assert sobo.n_rows == 2 and sobo.n_below == 2  # pasted pivot not ingested
    assert "Account Number" in frames["May Transactions & Payroll"].columns


def test_windows_are_unioned_and_itd_supersedes(pair):
    a = _asm(pair)
    main = a.nonlabor[a.nonlabor["account"] == MAIN]
    assert round(main["amount"].sum(), 2) == 5000 + 300 + 400 + 50 + 600  # ITD sheet, P13 excluded
    admin = a.nonlabor[a.nonlabor["account"] == ADMIN]
    assert set(admin["src_sheet"].str.split(":").str[0]) >= {
        "SOBO May Trans & Payroll",
        "SOBO June Trans & Payroll",
    }


def test_post_asof_rows_dropped_f19(pair):
    d = _asm(pair).dropped_post_asof
    assert set(d["stream"]) == {"labor", "gl_itd"} and round(d["amount"].sum(), 2) == 57.0


def test_prewindow_history_derived_only_with_evidence(pair):
    a = _asm(pair)
    ev = a.derived.set_index("account")
    assert ev.loc[ADMIN, "accepted"] and abs(ev.loc[ADMIN, "residual"] - 99.99) < 0.01
    der = a.nonlabor[a.nonlabor.get("source_kind").eq("ua_derived")]
    assert round(der["amount"].sum(), 2) == 99.99 and set(der["object_code"]) == {"7950"}


def test_control_checks(pair):
    a = _asm(pair)
    r8 = next(r for r in C.check_control_vs_detail(a) if r.rule == "R8")
    r2 = next(r for r in C.check_control_vs_detail(a) if r.rule == "R2")
    assert r8.status == "PASS"  # later ITD replayed to May extract = May control
    assert r2.status == "FAIL" and "STALE CONTROL" in r2.summary and "P11" in r2.summary


def test_window_checks(pair):
    out = {r.check_id: r.status for r in C.check_windows(_asm(pair))}
    assert out["W1:gl"] == "PASS" and out["W2:window-in-itd"] == "PASS"


def test_r9_and_f20(pair):
    a = _asm(pair)
    assert all(r.status == "PASS" for r in C.check_r9(a))
    assert C.check_f20(a)[0].status == "PASS"


def test_fa_checks_flag_excluded_base():
    oc = pd.DataFrame(
        {
            "object_code": ["1140", "7760"],
            "object_name": ["sal", "cap"],
            "fa_base": ["True", "False"],
            "capital_class": ["", "CAPITAL_SPONSOR_HW"],
        }
    )
    nl = pd.DataFrame(
        {
            "consolidation": ["IDEX"] * 3,
            "balance_type": ["AC"] * 3,
            "description": [
                "CHG 11.110% ON 1140 (01)  100.00",
                "CHG 11.110% ON 1140 (02)  100.00",
                "CHG 11.110% ON 7760 (01)  1,000.00",
            ],
            "amount": [11.11, -11.11, 111.10],
        }
    )
    asm = type("A", (), {"nonlabor": nl})()
    res = {r.check_id: r for r in C.check_fa(asm, oc, 0.1111)}
    assert res["FA1"].status == "PASS"  # reversal (negative) still recomputes
    assert res["CHK24"].status == "WARN" and res["CHK24"].table["fa"].sum() == pytest.approx(
        111.10
    )


def test_waivers_turn_fail_into_draft_or_waived():
    r = [
        C.CheckResult("R2:abcd1234", "R2", "t", "FAIL", "s"),
        C.CheckResult("R2:ffff0000", "R2", "t", "FAIL", "s"),
    ]
    w = pd.DataFrame(
        {
            "check_id": ["R2:abcd*", "R2:ffff*"],
            "reason": ["x", "y"],
            "approved_by": ["", "Ed"],
            "approved_on": ["", "2026-12-01"],
        }
    )
    assert [x.status for x in C.apply_waivers(r, w)] == [
        "FAIL",
        "FAIL",
    ]  # waivers are off by default
    assert (
        all(x.waivable for x in r) and C.blocking_failures(r, False) == []
    )  # listed, not blocking
    got = [x.status for x in C.apply_waivers(r, w, enabled=True)]
    assert got == ["DRAFT", "WAIVED"]
