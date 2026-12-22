# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""The UA Analytics adapter (:mod:`finrep.ua_analytics`) on synthetic month-end exports.

Synthetic data only, built in ``tmp_path`` by :mod:`tests.ua_synth`; invented accounts (1000001,
1000002).
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from finrep import ua_analytics as UA
from finrep.config import ConfigError, load_project
from finrep.controls import check_r2
from finrep.project import build
from finrep.workbook import NOT_READ
from tests import ua_synth as S

pytest.importorskip("openpyxl")

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "carruthers"


def _by(results):
    return {r.check_id: r for r in results}


def _month(tmp_path, asof=4, name="2026-10", **kw):
    return UA.read_month(S.write_month(tmp_path / name, asof, **kw))


def _project(object_codes=None, rate=S.FA_RATE):
    """A Project stand-in for check_fa: the [[indirect]] F&A rate and object_codes.fa_base."""
    oc = (
        object_codes
        if object_codes is not None
        else pd.DataFrame(
            {
                "object_code": ["1140", "1800", "3230", "5110", "7950"],
                "object_name": ["Salaries", "ERE", "Supplies", "Equipment", "F&A"],
                "fa_base": ["True", "True", "True", "False", "False"],
            }
        )
    )
    return SimpleNamespace(indirect=[{"object_code": "7950", "rate": rate}], table=lambda key: oc)


# ---------------------------------------------------------------- reading


@pytest.mark.parametrize(
    "encoding, delimiter, suffix",
    [
        ("utf-8-sig", ",", ".csv"),
        ("utf-8", ",", ".csv"),
        ("utf-16", "\t", ".csv"),
        ("utf-16-le", "\t", ".txt"),
        ("cp1252", ",", ".csv"),
        ("utf-8", "\t", ".tsv"),
    ],
)
def test_read_csv_encodings_and_delimiters(tmp_path, encoding, delimiter, suffix):
    _, gl = S.ledger(2)
    rows = [r[: len(S.GL_H)] for r in gl]
    rows[0][S.G_CONS] = "Personal Services – ü"  # a non-ASCII character survives
    path = tmp_path / f"gl{suffix}"
    S.write_csv(path, S.GL_H, rows, encoding=encoding, delimiter=delimiter)
    [e] = UA.read_report(path, "m")
    assert e.role == "gl" and e.rows == len(rows) and e.ignored == 0 and e.header_row == 1
    assert e.frame["Consolidation Object Name"].iloc[0] == "Personal Services – ü"


def test_xlsx_title_rows_extra_sheet_and_supervisor(tmp_path):
    S.write_month(tmp_path, 4)
    exports = UA.read_report(tmp_path / "TO2_TO4_Current_Account_Balances.xlsx", "m")
    [e] = exports  # the Notes sheet is skipped silently
    assert (e.role, e.sheet, e.header_row, e.rows) == ("control", "Balances", 3, 2)
    assert e.dropped_cols == ["Supervisor Name"] and "Supervisor Name" not in e.frame.columns


def test_xlsx_value_merged_down_a_column_is_read_on_every_row(tmp_path):
    import openpyxl

    S.write_month(tmp_path, 4)
    path = tmp_path / "TO2_TO4_Current_Account_Balances.xlsx"
    wb = openpyxl.load_workbook(path)
    ws = wb["Balances"]
    ws.merge_cells("A1:J1")  # a title across columns: left alone
    for col in "AB":  # Fiscal Year, Period Number written once
        ws.merge_cells(f"{col}4:{col}5")
    wb.save(path)
    m = UA.read_month(tmp_path)
    assert m.control[["fiscal_year", "fiscal_period"]].values.tolist() == [[2027, 4], [2027, 4]]
    assert len(m.unknown) == 0 and UA.check_f26([m]).status == "PASS"
    [e] = [e for e in m.exports if e.role == "control"]
    assert e.note == "2 merged cell(s) read as the value above"
    assert UA.check_bal1([m])[0].status == "PASS"


def test_ua0_lists_the_periods_each_export_covers(tmp_path):
    t = UA.check_ua0([_month(tmp_path)]).table.set_index("file")["periods"]
    assert t["ME1026_TO2-TO4_GFM_Account_Detail.csv"] == "FY2027 P01 – FY2027 P04"
    assert t["ME1026_ITD_Payroll_with_SET.csv"] == "FY2027 P01"  # the subset written by ua_synth
    assert t["TO2_TO4_Current_Account_Balances.xlsx"] == "FY2027 P04"


def test_footer_and_totals_rows_dropped_and_counted(tmp_path):
    S.write_month(tmp_path, 4)
    [e] = UA.read_report(tmp_path / "ME1026_TO2-TO4_GFM_Account_Detail.csv", "m")
    assert e.ignored == 2  # the totals row and the filter footer
    assert e.frame["Account Number"].str.fullmatch(r"\d+").all()


def test_data_after_a_blank_row_is_reported_with_its_dollars(tmp_path):
    """A blank row ends the table; account-numbered rows below it are unread but CHK30 lists them.

    The listing carries their dollars.
    """
    pay, _ = S.ledger(1)
    path = tmp_path / "2026-07" / "p.csv"
    path.parent.mkdir()
    S.write_csv(
        path, S.PAY_H, pay[:2] + [[""] * len(S.PAY_H)] + pay[2:4] + [["Pivot of the above"]]
    )
    [e] = UA.read_report(path)
    assert (e.rows, e.ignored, len(e.after_end)) == (2, 1, 2)
    f30 = UA.check_f30([UA.read_month(path.parent)])
    usd = sum(r[S.P_AMT] for r in pay[2:4])
    assert f30.status == "WARN" and f30.summary.startswith(
        f"2 row(s), ${usd:,.2f}, below a blank row were not read: p.csv from row 5 (2 rows"
    )


def test_a_second_block_after_a_blank_row_is_read(tmp_path):
    """The header repeated below a blank row (or inside the data) starts another block."""
    pay, _ = S.ledger(1)
    path = tmp_path / "p.csv"
    S.write_csv(
        path,
        S.PAY_H,
        pay[:2]
        + [[""] * len(S.PAY_H), ["Second account"], S.PAY_H]
        + pay[2:4]
        + [S.PAY_H]
        + pay[4:],
    )
    [e] = UA.read_report(path)
    assert (e.rows, e.ignored, e.after_end, e.header_repeats) == (len(pay), 1, None, [6, 9])
    assert e.frame["_src_row"].tolist() == [2, 3, 7, 8] + list(range(10, 10 + len(pay) - 4))


def test_xlsx_is_streamed_in_chunks(tmp_path, monkeypatch):
    """Chunked reading gives the same frame; a wrong <dimension> tag does not truncate it."""
    import zipfile

    folder = S.write_dump(tmp_path / "m", 4)
    dump = next(folder.glob("Data_Dump*.xlsx"))
    whole = {e.sheet: e.frame for e in UA.read_report(dump)}
    monkeypatch.setattr(UA, "CHUNK_ROWS", 4)
    chunked = {e.sheet: e.frame for e in UA.read_report(dump)}
    assert whole.keys() == chunked.keys() and all(whole[k].equals(chunked[k]) for k in whole)
    bad = tmp_path / "bad.xlsx"
    with zipfile.ZipFile(dump) as z, zipfile.ZipFile(bad, "w") as w:
        for n in z.namelist():
            data = z.read(n)
            w.writestr(
                n,
                re.sub(rb'<dimension ref="[^"]*"/>', b'<dimension ref="A1"/>', data)
                if "worksheets/" in n
                else data,
            )
    assert {e.sheet: e.rows for e in UA.read_report(bad)} == {k: len(v) for k, v in whole.items()}


def test_only_the_columns_a_reader_uses_are_stored(tmp_path):
    """Of the dump's 49 payroll columns, the reader keeps 9.

    Names, rates, leave and positions are never read.
    """
    m = UA.read_month(S.write_dump(tmp_path / "m", 4))
    for e in m.exports:
        assert set(e.frame.columns) - {"_src_row"} <= UA.READ_COLUMNS[e.role], e.sheet
    pay = next(e for e in m.exports if e.sheet == "ITD Payroll Data")
    assert set(pay.dropped_cols) == set(S.NEVER_READ_VALUES)
    led = UA.to_ledger([m])
    for df in [
        led.actuals,
        led.payroll,
        led.encumbrances,
        led.control_totals,
        led.purchase_orders,
        m.gl,
        m.payroll,
    ]:
        assert not df.astype(str).isin(list(S.NEVER_READ_VALUES.values())).any().any()
    for e in m.exports:
        assert not e.frame.astype(str).isin(list(S.NEVER_READ_VALUES.values())).any().any()
    assert all(
        c in UA.check_priv([m]).summary
        for c in ("ERE Rate", "Earning Description", "Position Number")
    )


def test_duplicate_headers_are_suffixed(tmp_path):
    pay, _ = S.ledger(1)
    path = tmp_path / "p.csv"
    S.write_csv(path, S.PAY_H + ["Account Number"], [r + [r[S.P_ACCT]] for r in pay])
    [e] = UA.read_report(path)
    assert "Account Number#2" in e.headers and e.role == "payroll"


def test_not_read_columns_never_stored(tmp_path):
    m = _month(tmp_path)
    for e in m.exports:
        assert not set(e.frame.columns) & NOT_READ
    assert {c for e in m.exports for c in e.dropped_cols} == {"Employee Name", "Supervisor Name"}
    led = UA.to_ledger([m])
    for df in (
        led.actuals,
        led.payroll,
        led.encumbrances,
        led.control_totals,
        m.gl,
        m.payroll,
        m.control,
    ):
        text = df.astype(str)
        assert not text.isin(["INVENTED NAME", "INVENTED SUPERVISOR"]).any().any()
    res = UA.check_priv([m])
    assert res.status == "PASS" and "Employee Name, Supervisor Name" in res.summary


# ---------------------------------------------------------------- classification


def test_each_file_classified_by_its_headers(tmp_path):
    S.write_month(tmp_path, 4)
    (tmp_path / "README.txt").write_text("Anonymization notes.\n")
    roles = {e.path.name: e.role for e in UA.read_month(tmp_path).exports}
    assert roles == {
        "TO2_TO4_Current_Account_Balances.xlsx": "control",
        "ME1026_TO2-TO4_GFM_Account_Detail.csv": "gl",
        "ME1026_SOBO_GFM_Account_Detail.csv": "gl",
        "ME1026_TO2-TO4_Payroll.csv": "payroll",
        "ME1026_ITD_Payroll_with_SET.csv": "payroll",
        "SOBO_Payroll_with_SET.csv": "payroll",
        "ME1026_PO_History.csv": "po_ledger",
        "README.txt": "other",
    }


def test_gl_without_a_balance_type_column_is_other(tmp_path):
    _, gl = S.ledger(1)
    keep = [i for i, h in enumerate(S.GL_H) if h != "Balance Type Description"]
    path = tmp_path / "gl.csv"
    S.write_csv(path, [S.GL_H[i] for i in keep], [[r[i] for i in keep] for r in gl])
    [e] = UA.read_report(path)
    assert e.role == "other" and "signature" in e.note
    ua0 = UA.check_ua0([UA.read_month(tmp_path)])
    assert ua0.table["role"].tolist() == ["other"]


def test_balance_type_codes_are_accepted(tmp_path):
    _, gl = S.ledger(1)
    h = [("Balance Type Code" if c == "Balance Type Description" else c) for c in S.GL_H]
    rows = [r[: len(S.GL_H)] for r in gl]
    for r in rows:
        r[S.G_BT] = {S.AC: "AC", S.IE: "IE", S.EX: "EX"}[r[S.G_BT]]
    S.write_csv(tmp_path / "gl.csv", h, rows)
    m = UA.read_month(tmp_path)
    assert len(m.unknown) == 0 and set(m.gl["balance_type"]) == {"AC", "IE", "EX"}


def test_plain_actuals_label_is_actuals(tmp_path):
    extra = [S.gl_row(S.MAIN, "3230", "Supplies", 4, "JV", "JV1", 40.00, bt="Actuals")]
    m = _month(tmp_path, extra_gl=extra, balances_file=False)
    assert len(m.unknown) == 0 and m.gl.loc[
        m.gl["doc_number"].eq("JV1"), "balance_type"
    ].tolist() == ["AC"]


@pytest.mark.parametrize(
    "raw, value",
    [
        ("4", 4),
        ("04", 4),
        (4.0, 4),
        ("4.0", 4),
        ("2,027", 2027),
        (2027, 2027),
        ("BB", None),
        ("4.5", None),
        ("", None),
        (None, None),
        ("-1", None),
    ],
)
def test_whole_numbers_as_ua_prints_them(raw, value):
    """Fiscal year and period parse as the workbook readers' int(money(v)) does.

    Anything else goes to CHK26.
    """
    assert UA._int(raw) == value


# ---------------------------------------------------------------- D4: duplicates across exports


def _content(df):
    cols = [c for c in df.columns if not c.startswith("src_")]
    return df[cols].astype(str).sort_values(cols).reset_index(drop=True)


def test_union_drops_cross_file_copies_in_either_order(tmp_path):
    a = _month(tmp_path / "a")
    b_dir = S.write_month(tmp_path / "b" / "2026-10", 4)
    itd = b_dir / "ME1026_ITD_Payroll_with_SET.csv"
    itd.rename(b_dir / "ZZZ_ITD_Payroll_with_SET.csv")  # now read after the monthly file
    b = UA.read_month(b_dir)
    pay, _ = S.ledger(4)
    assert len(a.payroll) == len(b.payroll) == len(pay)
    assert _content(a.payroll).equals(_content(b.payroll))
    assert len(a.duplicates) == len(b.duplicates) == 4
    for m in (a, b):  # the ITD file adds no row: it is the one dropped, whatever the order
        assert set(m.duplicates["kept_in"]) == {"2026-10/ME1026_TO2-TO4_Payroll.csv:"}
        assert (
            m.duplicates["src_file"].str.endswith("ITD_Payroll_with_SET.csv").all()
            and m.duplicates["whole_export"].all()
        )
    f25 = UA.check_f25([a])
    assert f25.status == "INFO" and f25.summary == (
        "Wholly contained in another export, so read once: 2026-10/"
        "ME1026_ITD_Payroll_with_SET.csv in 2026-10/ME1026_TO2-TO4_Payroll.csv "
        "(4 rows, $9,825.00)"
    )


def test_partial_overlap_is_still_a_warning(tmp_path):
    """Two exports that each add rows: the copies are dropped and CHK25 warns."""
    pay, _ = S.ledger(2)
    S.write_csv(tmp_path / "a.csv", S.PAY_H, pay[:5])
    S.write_csv(tmp_path / "b.csv", S.PAY_H, pay[3:])
    m = UA.read_month(tmp_path)
    assert (
        len(m.payroll) == len(pay)
        and len(m.duplicates) == 2
        and not m.duplicates["whole_export"].any()
    )
    f25 = UA.check_f25([m])
    usd = sum(r[S.P_AMT] for r in pay[3:5])
    assert (
        f25.status == "WARN"
        and f25.summary
        == f"2 payroll rows (${usd:,.2f}) dropped as copies of rows in another export"
    )


def test_union_contained_export_taken_last():
    """An export whose rows all appear elsewhere is dropped whole, in either order.

    Identical exports keep one.
    """

    def frame(src, values):
        return pd.DataFrame(
            {
                "account": ["1000001"] * len(values),
                "amount": values,
                "src_file": src,
                "src_sheet": "",
                "src_row": range(len(values)),
                "src_sha256": "",
            }
        )

    for order in (
        (("big", [1.0, 2.0, 3.0]), ("small", [2.0, 3.0])),
        (("small", [2.0, 3.0]), ("big", [1.0, 2.0, 3.0])),
    ):
        u, d = UA._union([frame(*x) for x in order])
        assert (
            len(u) == 3
            and set(u["src_file"]) == {"big"}
            and set(d["src_file"]) == {"small"}
            and d["whole_export"].all()
        )
    u, d = UA._union([frame("x", [1.0, 2.0]), frame("y", [1.0, 2.0])])
    assert set(u["src_file"]) == {"x"} and set(d["src_file"]) == {"y"} and d["whole_export"].all()


def test_identical_rows_inside_one_export_are_kept(tmp_path):
    m = _month(tmp_path)
    supplies = m.gl[m.gl["doc_number"].str.startswith("PC")]
    assert len(supplies) == 8 and supplies.duplicated(["doc_number", "amount"]).sum() == 4


def test_copies_after_a_period_restart_are_dropped():
    """P71: a row repeated inside one stretch is kept; one repeated after a restart is not."""

    def frame(rows):
        return pd.DataFrame(
            [dict(account="1000001", fiscal_year=2027, fiscal_period=p, amount=a) for p, a in rows]
        ).assign(
            src_file="dump.xlsx", src_sheet="GL", src_row=range(2, 2 + len(rows)), src_sha256=""
        )

    #            report 1 (P1-P2)                 report 2 (P1-P3), pasted below
    df = frame([(1, 5.0), (1, 5.0), (2, 7.0), (1, 5.0), (1, 5.0), (2, 7.0), (2, 9.0), (3, 1.0)])
    kept, gone = UA._drop_copies(df)
    assert kept["amount"].tolist() == [
        5.0,
        5.0,
        7.0,
        9.0,
        1.0,
    ]  # the pair in one stretch: both kept
    assert gone["src_row"].tolist() == [5, 6, 7] and set(gone["stretches"]) == {2}
    k1, g1 = UA._drop_copies(
        frame([(1, 5.0), (1, 5.0), (2, 7.0), (3, 1.0)])
    )  # one report: nothing dropped
    assert len(k1) == 4 and not len(g1)
    nop = frame([(1, 5.0), (None, 8.0), (2, 7.0)])  # a no-period row starts nothing
    assert len(UA._drop_copies(nop)[1]) == 0 and UA._stretches(nop).tolist() == [0, 0, 0]


def test_a_report_pasted_below_one_ending_in_the_same_period():
    """P71: the next report starts in the period the one above ended in.

    Its date going back starts the stretch.
    """
    rows = [
        (1, "2026-07-02", 5.0),
        (1, "2026-07-14", 7.0),
        (1, "2026-07-14", 7.0),
        (1, "2026-07-22", 9.0),
        (1, "2026-07-14", 7.0),
        (1, "2026-07-14", 7.0),
        (1, "2026-07-22", 9.0),
        (2, "2026-08-03", 4.0),
    ]
    df = pd.DataFrame(
        [
            dict(
                account="1000001",
                fiscal_year=2027,
                fiscal_period=p,
                transaction_date=d,
                available=a,
            )
            for p, d, a in rows
        ]
    ).assign(src_file="dump.xlsx", src_sheet="PO Data", src_row=range(2, 10))
    assert UA._stretches(df).tolist() == [0, 0, 0, 0, 1, 1, 1, 1]
    kept, gone = UA._drop_copies(df)
    assert kept["available"].tolist() == [5.0, 7.0, 7.0, 9.0, 4.0] and gone[
        "src_row"
    ].tolist() == [6, 7, 8]


def _gl_rows(rows, **cols):
    return pd.DataFrame(
        [
            dict(account="1000001", fiscal_year=y, fiscal_period=p, post_date=d, amount=a, **cols)
            for y, p, d, a in rows
        ]
    ).assign(src_file="dump.xlsx", src_sheet="GL", src_row=range(2, 2 + len(rows)))


def test_one_gl_report_in_post_date_order_keeps_its_repeated_lines():
    """P88: a GL report runs in post-date order, with a just-closed period's lines among the next.

    The one-month step back and the date going back start nothing for the GL and payroll, so two
    identical charges in that report are both kept. The PO report's rule (also the default of
    :func:`_drop_copies`) would have dropped the second.
    """
    rows = [
        (2026, 9, "2026-04-02", 5.0),  # a March charge posted in April
        (2026, 10, "2026-04-03", 7.0),
        (2026, 9, "2026-04-06", 1.0),  # another late March line: one month back
        (2026, 9, "2026-04-02", 5.0),  # the same charge again, date back within the period
    ]
    df = _gl_rows(rows)
    assert UA._stretches(df, (), *UA.COPY_RULES["gl"]).tolist() == [0, 0, 0, 0]
    kept, gone = UA._drop_copies(df, stream="gl")
    assert len(kept) == 4 and not len(gone)
    assert UA._drop_copies(df)[1]["src_row"].tolist() == [5]  # the PO report's rule


def test_a_gl_report_pasted_again_is_still_dropped():
    """P88: a repeated header, or a step back of two months or more, still starts a stretch."""
    one = [
        (2026, 8, "2026-02-03", 5.0),
        (2026, 9, "2026-03-03", 6.0),
        (2026, 10, "2026-04-02", 7.0),
    ]
    restart = _gl_rows(one + one)  # 2026 P10 back to P8: two months
    kept, gone = UA._drop_copies(restart, stream="gl")
    assert kept["amount"].tolist() == [5.0, 6.0, 7.0] and gone["src_row"].tolist() == [5, 6, 7]
    short = _gl_rows(one[1:] + one[1:])  # P10 back to P9: one month, so only the header tells
    short["src_row"] = [2, 3, 5, 6]  # the header is repeated on file row 4
    assert not len(UA._drop_copies(short, stream="gl")[1])
    kept, gone = UA._drop_copies(short, header_rows=[4], stream="gl")
    assert len(kept) == 2 and gone["src_row"].tolist() == [5, 6]


def test_period_13_counts_as_12_or_as_its_own_period():
    """``[project] period_13``: ``merge`` (the default) or ``split``, in the search for copies."""
    close = _gl_rows([(2026, 13, "", 1.0), (2026, 12, "", 2.0), (2026, 13, "", 1.0)])
    po, gl = UA.COPY_RULES["po_ledger"], UA.COPY_RULES["gl"]
    # merged, 13 to 12 is no step back; split, it is one month back: a new stretch for the PO
    # report
    assert UA._stretches(close, (), *po).tolist() == [0, 0, 0]
    assert UA._stretches(close, (), *po, period_13="split").tolist() == [0, 1, 1]
    assert not len(UA._drop_copies(close, stream="po_ledger")[1])
    kept, gone = UA._drop_copies(close, stream="po_ledger", period_13="split")
    assert kept["amount"].tolist() == [1.0, 2.0] and gone["src_row"].tolist() == [4]
    # the general ledger needs two months back: split, a June line among July's is two (12, 13, 1)
    july = _gl_rows(
        [
            (2026, 12, "2026-06-28", 1.0),
            (2026, 13, "2026-07-02", 3.0),  # forward in both
            (2027, 1, "2026-07-03", 2.0),
            (2026, 13, "2026-07-10", 3.0),  # one month back in both
            (2027, 1, "2026-07-12", 4.0),
            (2026, 12, "2026-06-28", 1.0),  # merged: one month back; split: two
        ]
    )
    assert UA._stretches(july, (), *gl).tolist() == [0] * 6
    assert UA._stretches(july, (), *gl, period_13="split").tolist() == [0, 0, 0, 0, 0, 1]
    assert len(UA._drop_copies(july, stream="gl")[0]) == 6
    assert len(UA._drop_copies(july, stream="gl", period_13="split")[0]) == 5
    # a row keeps its own period either way
    assert UA._drop_copies(close, stream="gl", period_13="split")[0]["fiscal_period"].max() == 13


def test_period_13_setting_reaches_the_reader_and_is_checked(tmp_path, monkeypatch):
    seen = []
    real = UA._drop_copies

    def spy(df, header_rows=(), stream="", period_13="merge"):
        seen.append(period_13)
        return real(df, header_rows, stream, period_13)

    monkeypatch.setattr(UA, "_drop_copies", spy)
    toml = make_project(tmp_path / "p", {"2026-10": 4}, "2026-10")
    project = load_project(toml)
    assert project.period_13 == "merge"  # the default
    UA.read_ua_analytics(project)
    assert seen and set(seen) == {"merge"}
    seen.clear()
    text = toml.read_text().replace("[project]\n", '[project]\nperiod_13 = "split"\n', 1)
    toml.write_text(text)
    project = load_project(toml)
    merged_hash = load_project(make_project(tmp_path / "q", {"2026-10": 4}, "2026-10"))
    assert project.build_settings_sha256 != merged_hash.build_settings_sha256  # report sees it
    UA.read_ua_analytics(project)
    assert seen and set(seen) == {"split"}
    toml.write_text(text.replace('period_13 = "split"', 'period_13 = "thirteen"'))
    with pytest.raises(ConfigError, match=r"\[R7\] project.period_13: period_13 = 'thirteen'"):
        load_project(toml)


def test_payroll_lines_that_differ_only_in_document_or_earn_date_are_kept():
    """P88: two pay lines alike in every read column but the document are two transactions.

    The header repeated between them makes them two stretches; without the document in the row
    key the second would be dropped as a copy of the first.
    """
    df = _gl_rows([(2026, 9, "2026-03-05", 100.0)] * 2, earn_date="2026-02-20")
    df["src_row"] = [2, 4]  # header repeated on file row 3
    two_docs = df.assign(pay_document=["A1", "A2"])
    kept, gone = UA._drop_copies(two_docs, header_rows=[3], stream="payroll")
    assert len(kept) == 2 and not len(gone)
    one_doc = df.assign(pay_document="A1")
    assert len(UA._drop_copies(one_doc, header_rows=[3], stream="payroll")[1]) == 1


def test_internal_encumbrances_count_from_the_as_of_year():
    """P88: UA re-sets payroll and F&A encumbrances each July; purchase orders carry over."""
    gl = pd.DataFrame(
        [
            dict(balance_type=b, fiscal_year=y, fiscal_period=p, account="1", enc_amount=a)
            for b, y, p, a in [
                ("EX", 2026, 5, 1000.0),  # last year's order: still open
                ("IE", 2026, 5, 300.0),  # last year's payroll encumbrance: closed at the year end
                ("IE", 2027, 1, 250.0),  # set up again in period 1
                ("AC", 2027, 2, 9.0),
            ]
        ]
    )
    m = SimpleNamespace(gl=gl, as_of=(2027, 4))
    assert UA.encumbrance_lines(m)["enc_amount"].tolist() == [1000.0, 250.0]
    assert len(UA.encumbrance_lines(SimpleNamespace(gl=gl, as_of=None))) == 3


def test_enc1_ties_encumbrances_to_the_balances_file():
    """ENC1 (P88): EX from inception + IE of the as-of year = Encumbrances and Pre-Encumbrances."""
    gl = pd.DataFrame(
        [
            dict(balance_type=b, fiscal_year=y, fiscal_period=p, account=acct, enc_amount=a)
            for b, y, p, acct, a in [
                ("EX", 2026, 5, "1", 1000.0),
                ("IE", 2026, 5, "1", 300.0),
                ("IE", 2027, 1, "1", 250.0),
                ("EX", 2027, 2, "2", 40.0),
                ("EX", 2027, 5, "2", 999.0),  # after the as-of: not yet
            ]
        ]
    )
    ctl = pd.DataFrame(
        dict(account=["1", "2"], fiscal_year=[2027, 2027], fiscal_period=[4, 4])
    ).assign(open_encumbrance=[1250.0, 50.0])
    m = SimpleNamespace(gl=gl, control=ctl, as_of=(2027, 4), ord=202704, label="Oct 2026")
    r = UA.check_enc1(m)
    assert r.status == "WARN" and "1 of 2 accounts tie" in r.summary
    t = r.table.set_index("account")
    assert t.loc["1", "diff"] == 0 and t.loc["2", "diff"] == -10.0
    m.control = ctl.assign(open_encumbrance=[1250.0, 40.0])
    assert UA.check_enc1(m).status == "PASS"


def test_fa_on_labor_pre_encumbrances_is_not_a_purchase_order():
    """P88: ``ICR Encumbrance LLPE`` PO-report lines are internal; F&A on an order is not."""
    frame = pd.DataFrame(
        {
            "Account Number": ["1000001"] * 3,
            "PO Number": ["", "", "835202"],
            "Object Code": ["7950", "7950", "7950"],
            "Vendor (Ledger Entry Description)": [
                "ICR Encumbrance LLPE 20260705200001",
                "ICR Encumbrance LLPR 20260403100001",
                "ICR Encumbrance PO 835202",
            ],
            "Encumbrance Flag": ["Y", "Y", "Y"],
            "Available Balance of Encumbrance": [100.0, 5.0, 30.0],
            "Liquidated Encumbrance": [0.0, 0.0, 0.0],
            "_src_row": [2, 3, 4],
        }
    )
    e = UA.Export("2026-10", Path("dump.xlsx"), "PO Data", "po_ledger", "", frame=frame)
    assert UA.canon_po(e)["status"].tolist() == ["internal", "internal", "open"]


def test_pasted_reports_in_the_dump_build_like_the_separate_exports(tmp_path):
    """The real dump's pattern: last month's report pasted above this month's in each sheet.

    The copies are dropped and reported with their dollars (CHK31); totals and every tie are as
    without them.
    """
    from finrep.project import read_fact_cost

    ref = make_project(tmp_path / "ref", {"2026-10": 4}, "2026-10", writer=S.write_dump)
    toml = make_project(
        tmp_path / "dump", {"2026-10": 4}, "2026-10", writer=S.write_dump, pasted=True
    )
    assert build(ref, quiet=True) == 0 and build(toml, quiet=True) == 0
    out = toml.parent / "out"
    assert _totals(read_fact_cost(out)) == _totals(read_fact_cost(ref.parent / "out"))
    by = {c["check_id"]: c for c in json.load(open(out / "checks.json"))["checks"]}
    for cid in ("R1", "R2", "R9", "PO1"):
        assert by[cid]["status"] == "PASS", (cid, by[cid]["summary"])
    pay, _ = S.ledger(4)
    n_pay = sum(1 for r in pay if r[S.P_PER] < 4)
    f31 = by["CHK31"]
    assert f31["status"] == "WARN" and f"{n_pay:,} payroll rows (" in f31["summary"]
    assert (
        "2 PO report rows ($8,000.00)" in f31["summary"]
        and "after its periods start again" in f31["summary"]
    )
    ref_f31 = {
        c["check_id"]: c for c in json.load(open(ref.parent / "out" / "checks.json"))["checks"]
    }["CHK31"]
    assert ref_f31["status"] == "PASS"


def test_union_unit_occurrence_counts():
    """A row twice in export A and once in export B is twice in the union, whatever the order."""

    def frame(src, n):
        return pd.DataFrame(
            {
                "account": ["1000001"] * n,
                "amount": [5.0] * n,
                "src_file": src,
                "src_sheet": "",
                "src_row": range(n),
                "src_sha256": "",
            }
        )

    for order in ((("A", 2), ("B", 1)), (("B", 1), ("A", 2))):
        u, d = UA._union([frame(*x) for x in order])
        assert (len(u), len(d)) == (2, 1)


# ---------------------------------------------------------------- D5: as-of and UA1


def test_as_of_from_the_balances_file(tmp_path):
    m = _month(tmp_path)
    assert (m.as_of, m.as_of_source, m.control_periods) == (
        (2027, 4),
        "balances file",
        [(2027, 4)],
    )
    assert len(m.me_codes) == 5 and {c for _, c in m.me_codes} == {(2027, 4)}
    assert UA.check_ua1([m]).status == "PASS"


def test_as_of_falls_back_to_file_names(tmp_path):
    m = _month(tmp_path, balances_file=False)
    assert (m.as_of, m.as_of_source) == ((2027, 4), "file names")
    res = UA.check_ua1([m])  # not blocking, but said: R2 has no control total for the month
    assert (
        res.status == "WARN"
        and "no balances file" in res.summary
        and "0 of 1 months" in res.summary
    )


def test_last_post_date_in_the_inventory(tmp_path):
    m = _month(tmp_path)
    assert m.last_post_date == "2026-10-28"
    assert "last post date 2026-10-28" in UA.check_ua0([m]).summary


def test_ua1_fails_on_a_file_from_another_month(tmp_path):
    folder = S.write_month(tmp_path / "2026-10", 4)
    shutil.copy(folder / "ME1026_PO_History.csv", folder / "ME0926_PO_History.csv")
    res = UA.check_ua1([UA.read_month(folder)])
    assert (
        res.status == "FAIL"
        and "ME0926_PO_History.csv says FY2027 P03, the month is FY2027 P04" in res.summary
    )


def test_ua1_fails_when_the_balances_file_covers_two_periods(tmp_path):
    def two(bal):
        bal[1][1] = 3

    res = UA.check_ua1([_month(tmp_path, bal_override=two)])
    assert res.status == "FAIL" and "covers 2 periods" in res.summary


def test_ua1_fails_without_any_as_of(tmp_path):
    m = _month(tmp_path, balances_file=False, me=False)
    res = UA.check_ua1([m])
    assert (
        m.as_of is None
        and res.status == "FAIL"
        and "so its as-of is unknown: add that month's Current" in res.summary
    )


def test_ua1_says_which_month_supplied_the_detail(tmp_path):
    """A newer folder with no as-of sorts first; UA1 says the older folder was used.

    It does not report a toml mismatch.
    """
    S.write_month(tmp_path / "ua" / "2026-10", 4)
    S.write_dump(tmp_path / "ua" / "2026-11", 5, balances_file=False)
    months = UA.read_months(tmp_path / "ua")
    assert [m.name for m in months] == ["2026-11", "2026-10"]
    res = UA.check_ua1(
        months, SimpleNamespace(as_of=(2027, 5), as_of_ord=202705, as_of_label="Nov 2026")
    )
    assert res.status == "FAIL" and "finrep.toml as_of" not in res.summary
    assert (
        "so 2026-10 (FY2027 P04) was taken as the newest month and supplied the detail, not "
        "2026-11" in res.summary
    )


# ---------------------------------------------------------------- BAL1


def test_bal1_passes(tmp_path):
    [res] = UA.check_bal1([_month(tmp_path)])
    assert res.status == "PASS" and res.check_id == "BAL1:202704"
    assert "on 2 of 2 rows; Percent Used agrees on 2 of 2" in res.summary


def test_bal1_fails_on_one_cent(tmp_path):
    def off(bal):
        bal[0][8] = round(bal[0][8] + 0.01, 2)

    [res] = UA.check_bal1([_month(tmp_path, bal_override=off)])
    assert (
        res.status == "FAIL" and "on 1 of 2 rows" in res.summary and "off by $0.01" in res.summary
    )
    row = res.table.set_index("account").loc[S.MAIN]
    assert row["balance_diff"] == 0.01


def test_bal1_fails_on_a_wrong_percent(tmp_path):
    def off(bal):
        bal[1][9] = "99.99%"

    [res] = UA.check_bal1([_month(tmp_path, bal_override=off)])
    assert res.status == "FAIL" and "Percent Used agrees on 1 of 2" in res.summary


# ---------------------------------------------------------------- R9


def test_r9_passes_on_consistent_data(tmp_path):
    res = UA.check_r9(_month(tmp_path))
    assert res.status == "PASS" and res.summary.startswith("8 of 8 account-periods tie")


def test_r9_warns_on_a_one_dollar_difference(tmp_path):
    extra = [S.gl_row(S.MAIN, "1140", "Salaries", 2, "PAY", "PYX", 1.00, cons="Personal Services")]
    res = UA.check_r9(_month(tmp_path, extra_gl=extra))
    assert res.status == "WARN"
    bad = res.table[res.table["diff"].abs() > 0.005]
    assert bad[["account", "fiscal_year", "fiscal_period", "diff"]].values.tolist() == [
        [S.MAIN, 2027, 2, 1.0]
    ]


def test_r9_stops_at_the_as_of(tmp_path):
    m = _month(tmp_path)
    m.payroll = pd.concat(
        [m.payroll, m.payroll.iloc[[0]].assign(fiscal_period=5)], ignore_index=True
    )
    res = UA.check_r9(m)  # a pay line of the next month: CHK19, not R9
    assert res.status == "PASS" and res.summary.startswith("8 of 8 account-periods tie")


def test_r9_says_when_the_gl_is_not_inception_to_date(tmp_path):
    m = _month(tmp_path)
    m.gl = m.gl[m.gl["fiscal_period"].eq(4)]  # a GL export of the month only
    res = UA.check_r9(m)
    assert res.status == "WARN" and "2 of 8 account-periods tie" in res.summary
    assert "starts at FY2027 P04, after the payroll (FY2027 P01)" in res.summary


def test_r9_not_run_without_gl(tmp_path):
    folder = S.write_month(tmp_path, 4)
    for f in folder.glob("*GFM*"):
        f.unlink()
    assert UA.check_r9(UA.read_month(folder)).status == "INFO"


# ---------------------------------------------------------------- UA2


def test_ua2_shows_a_late_posting_with_its_dollars(tmp_path):
    a = UA.read_month(S.write_month(tmp_path / "2026-09", 3))
    b = UA.read_month(S.write_month(tmp_path / "2026-10", 4, late=(2, 150.00)))
    [res] = UA.check_ua2([a, b])
    assert res.check_id == "UA2:202703-202704" and res.status == "INFO"
    assert res.table[["account", "fiscal_period", "change"]].values.tolist() == [
        [S.MAIN, 2, 150.0]
    ]
    assert "net $150.00" in res.summary


def test_ua2_quiet_when_nothing_changed(tmp_path):
    S.write_month(tmp_path / "ua" / "2026-09", 3)
    S.write_month(tmp_path / "ua" / "2026-10", 4)
    months = UA.read_months(tmp_path / "ua")
    [res] = UA.check_ua2(months)
    assert res.summary.startswith("no change to any account-period through FY2027 P03")


# ---------------------------------------------------------------- CHK26, CHK27


def test_f26_and_f27_report_unknown_values_with_dollars(tmp_path):
    extra = [
        S.gl_row(S.MAIN, "3230", "Supplies", 4, "PRE", "PR1", enc=300.00, bt="PRE-ENCUMBRANCE"),
        S.gl_row(S.MAIN, "3230", "Supplies", 4, "JV", "JV1", 40.00, period="BB"),
        S.gl_row(
            S.MAIN,
            "9010",
            "Transfer out",
            4,
            "TF",
            "TF1",
            75.00,
            category="TRANSFERS",
            cons="Transfers",
        ),
    ]
    m = _month(tmp_path, extra_gl=extra)
    f26 = UA.check_f26([m])
    assert (
        f26.status == "WARN"
        and "2 rows kept out: amount $40.00, encumbrance $300.00" in f26.summary
    )
    assert set(f26.table["value"]) == {"PRE-ENCUMBRANCE", "FY 2027, period BB"}
    assert "belongs in ua_analytics.BALANCE_TYPES" in f26.summary
    assert not m.gl["doc_number"].isin(["PR1", "JV1"]).any()  # kept out of the ledger
    f27 = UA.check_f27([m])
    assert f27.status == "INFO" and f27.summary == "2026-10: TRANSFERS 1 rows, $75.00"
    assert "TF1" in UA.to_ledger([m]).actuals["doc_number"].tolist()  # but kept in actuals


def test_f26_f27_pass_on_clean_data(tmp_path):
    m = _month(tmp_path)
    assert UA.check_f26([m]).status == "PASS" and UA.check_f27([m]).status == "PASS"


# ---------------------------------------------------------------- FA1, CHK24


def test_fa1_not_run_without_a_line_description(tmp_path):
    [res] = UA.check_fa(_month(tmp_path), _project())
    assert res.status == "INFO" and res.summary.startswith("not run: no line description")


def test_fa1_and_f24_with_a_line_description(tmp_path):
    fa1, f24 = UA.check_fa(_month(tmp_path, desc=True), _project())
    assert (
        fa1.status == "PASS"
        and fa1.summary.startswith("8 of 8 F&A lines parsed")
        and "(expected 11.11)" in fa1.summary
    )
    assert f24.status == "PASS"


def test_f24_lists_fa_on_a_non_base_code(tmp_path):
    extra = [
        S.gl_row(
            S.MAIN,
            "7950",
            "F&A",
            4,
            "ICR",
            "ICRX",
            round(1000 * S.FA_RATE, 2),
            cons="Indirect Cost Recovery Expense",
            desc=S.fa_desc("5110", 1000.00),
        )
    ]
    fa1, f24 = UA.check_fa(_month(tmp_path, desc=True, extra_gl=extra), _project())
    assert fa1.status == "PASS"
    assert f24.status == "WARN" and f24.table[["base_object", "lines", "fa"]].values.tolist() == [
        ["5110", 1, 111.1]
    ]


def test_fa1_warns_on_a_rate_other_than_the_projects(tmp_path):
    fa1, _ = UA.check_fa(_month(tmp_path, desc=True), _project(rate=0.10))
    assert fa1.status == "WARN" and "(expected 10.0)" in fa1.summary


def test_fa1_reads_other_description_column_names(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "GL_DESC", "Transaction Description")
    m = _month(tmp_path, desc=True)
    fa1, f24 = UA.check_fa(m, _project())
    assert m.has_description and fa1.status == "PASS" and f24.status == "PASS"


def test_f24_not_run_without_fa_base(tmp_path):
    oc = pd.DataFrame({"object_code": ["1140"], "object_name": ["Salaries"]})
    _, f24 = UA.check_fa(_month(tmp_path, desc=True), _project(object_codes=oc))
    assert f24.status == "INFO"


# ---------------------------------------------------------------- the ledger


def test_ledger_frames_and_provenance(tmp_path):
    m = _month(tmp_path)
    led = UA.to_ledger([m])
    assert led.per_row_sources
    assert set(led.actuals["object_code"]) == {"7950", "3230", "5110"}  # no labor GL lines (D6)
    assert sorted(led.encumbrances["amount"].tolist()) == [-2000.0, 800.0, 10000.0]
    assert led.actuals["fiscal_year"].map(type).eq(str).all()
    for df in (led.actuals, led.payroll, led.encumbrances, led.control_totals):
        assert df["src_file"].str.startswith("2026-10/").all() and df["src_row"].gt(1).all()
    key = "ua:2026-10/TO2_TO4_Current_Account_Balances.xlsx:Balances"
    assert led.files[key]["role"] == "control" and led.files[key]["rows"] == 2
    assert (
        led.files["control_totals"]["file"]
        == "2026-10/TO2_TO4_Current_Account_Balances.xlsx:Balances"
    )


def test_newer_pull_of_the_same_period_wins(tmp_path):
    S.write_month(tmp_path / "a-first", 4)

    def more(bal):
        bal[0][6] = 1.00

    S.write_month(tmp_path / "b-second", 4, bal_override=more)
    months = UA.read_months(tmp_path)
    assert [m.key for m in months] == ["a-first", "b-second"]
    c = UA.to_ledger(months).control_totals.set_index("account")
    assert c.loc[S.MAIN, "cum_expense"] == 1.00 and c.loc[S.MAIN, "src_file"].startswith(
        "b-second/"
    )
    assert "Pulled more than once: FY2027 P04" in UA.check_ua1(months).summary


def test_loose_files_listed_not_read(tmp_path):
    S.write_month(tmp_path / "2026-10", 4)
    (tmp_path / "stray.csv").write_text("x\n")
    ua0 = UA.check_ua0(UA.read_months(tmp_path), UA.loose_files(tmp_path))
    assert (
        "1 file(s) outside the month folders" in ua0.summary
        and "stray.csv" in ua0.table["file"].tolist()
    )


def test_bad_money_names_the_file_and_row(tmp_path):
    extra = [S.gl_row(S.MAIN, "3230", "Supplies", 4, "JV", "JV1", "twelve")]
    with pytest.raises(
        ValueError,
        match=r"ME1026_TO2-TO4_GFM_Account_Detail.csv row \d+, column 'Current Month Actuals'",
    ):
        _month(tmp_path, extra_gl=extra, balances_file=False)


# ---------------------------------------------------------------- R2 with sparse periods


def test_r2_carries_cumulative_detail_to_periods_without_postings():
    fact = pd.DataFrame(
        {
            "kind": "actual",
            "account": "1000001",
            "period_ord": [202701, 202703],
            "amount": [10.0, 5.0],
        }
    )
    control = pd.DataFrame(
        {
            "fiscal_year": ["2027"] * 3,
            "fiscal_period": ["1", "2", "3"],
            "account": "1000001",
            "cum_expense": [10.0, 10.0, 15.0],
        }
    )
    proj = SimpleNamespace(as_of_ord=202703, month_label=lambda y, p: f"FY{y} P{p}")
    [res] = check_r2(fact, control, proj)
    assert res.status == "PASS" and res.summary == "3 of 3 account-periods tie to the cent"


# ---------------------------------------------------------------- config and end to end


def make_project(
    dst: Path, months: dict[str, int], as_of: str, writer=S.write_month, **month_kw
) -> Path:
    """Copy the Carruthers example to the UA Analytics adapter and write months with ``writer``."""
    shutil.copytree(EXAMPLE, dst, ignore=shutil.ignore_patterns("out", ".salt", "data"))
    t = (dst / "finrep.toml").read_text()
    t = t.replace('as_of = "1971-12"', f'as_of = "{as_of}"').replace(
        'period_start = "1970-07"', 'period_start = "2026-07"'
    )
    t = t.replace('period_end = "1972-09"', 'period_end = "2028-06"')
    t = t.replace('baseline_date = "1970-07-01"', 'baseline_date = "2026-07-01"')
    t = t.replace("[project]\n", '[project]\nadapter = "ua_analytics"\n', 1)
    t, n = re.subn(
        r"actuals = .*\npayroll = .*\nencumbrances = .*\ncontrol_totals = .*\n",
        'ua_reports = "data/ua"\n',
        t,
    )
    assert n == 1
    t = re.sub(
        r"\[\[indirect\]\][\s\S]*?(?=\[notebooks\])",
        '[[indirect]]\nobject_code = "7950"\nname = "F&A"\nrate = 0.1111\n'
        'base = ["LABOR_DIRECT", "FRINGE", "MATERIALS", "OTHER_DIRECT", "TRAVEL"]\n\n',
        t,
    )
    (dst / "finrep.toml").write_text(t)
    (dst / "accounts.csv").write_text(
        "account,sub_account,contract,product,default_wbs,fund_source,in_scope,note\n"
        f"{S.MAIN},,TO-SYN,INSTR,5.1.1.1,sponsor,True,main\n{S.ADMIN},,TO-SYN,INSTR,1,sponsor,True,admin\n"
    )
    (dst / "object_codes.csv").write_text(
        "object_code,object_name,eoc,is_labor,is_fringe,fa_base,include,note\n"
        "1140,Salaries,LABOR_DIRECT,True,False,True,True,\n1800,ERE,FRINGE,False,True,True,True,\n"
        "3230,Supplies,OTHER_DIRECT,False,False,True,True,\n5110,Equipment,EQUIPMENT,False,False,False,True,\n"
        "7950,F&A,INDIRECT,False,False,False,True,\n"
    )
    (dst / "data" / "ua").mkdir(parents=True)
    for folder, period in months.items():
        writer(dst / "data" / "ua" / folder, period, **month_kw)
    return dst / "finrep.toml"


def test_config_requires_ua_reports(tmp_path):
    toml = make_project(tmp_path / "p", {"2026-10": 4}, "2026-10")
    text = toml.read_text()
    toml.write_text(text.replace('ua_reports = "data/ua"\n', ""))
    with pytest.raises(ConfigError, match=r"\[R7\] ua_reports: \[paths\] ua_reports is required"):
        load_project(toml)
    toml.write_text(text.replace('"data/ua"', '"data/nowhere"'))
    with pytest.raises(ConfigError, match="ua_reports: folder not found"):
        load_project(toml)
    toml.write_text(text.replace('adapter = "ua_analytics"', 'adapter = "sap"'))
    with pytest.raises(ConfigError, match="project.adapter: unknown adapter 'sap'"):
        load_project(toml)
    toml.write_text(text)
    assert load_project(toml).adapter == "ua_analytics"


@pytest.fixture(
    scope="module",
    params=[{"2026-10": 4}, {"2026-09": 3, "2026-10": 4}],
    ids=["one-month", "two-months"],
)
def ua_build(request, tmp_path_factory):
    toml = make_project(tmp_path_factory.mktemp("ua") / "p", request.param, "2026-10")
    rc = build(toml, quiet=True)
    out = toml.parent / "out"
    return rc, json.load(open(out / "checks.json")), out, len(request.param)


def test_end_to_end_build_passes(ua_build):
    rc, chk, _, n = ua_build
    assert rc == 0
    by = {c["check_id"]: c for c in chk["checks"]}
    for cid in ("R1", "R2", "R4", "R10", "UA1", "R9", "PRIV"):
        assert by[cid]["status"] == "PASS", (cid, by[cid]["summary"])
    assert by["R2"]["summary"] == f"{2 * n} of {2 * n} account-periods tie to the cent"
    assert not [c for c in chk["checks"] if c["rule"] == "R2" and c["status"] != "PASS"]
    bal1 = [c for c in chk["checks"] if c["rule"] == "BAL1"]
    assert len(bal1) == n and all(c["status"] == "PASS" for c in bal1)
    assert (
        by["UA1"]["waivable"] is False
        and by["CHK25"]["status"] == "INFO"
        and by["CHK30"]["status"] == "PASS"
    )
    assert by["PO1"]["status"] == "INFO"  # PO History has no Encumbrance Flag
    assert by["UA0"]["status"] == "INFO" and by["FA1"]["status"] == "INFO"


def test_end_to_end_provenance_and_privacy(ua_build):
    _, _, out, _ = ua_build
    fact = pd.read_csv(out / "fact_cost.csv", dtype=str)
    act = fact[fact["kind"].eq("actual")]
    assert (
        act["src_file"].str.match(r"2026-10/(ME1026_|SOBO_)").all()
        and act["src_row"].notna().all()
    )
    assert not fact.isin(["900001", "900002", "900003"]).any().any()  # Employee Id is hashed
    text = (out / "fact_cost.csv").read_text()
    assert "INVENTED NAME" not in text and "INVENTED SUPERVISOR" not in text


def test_end_to_end_as_of_mismatch_is_non_waivable(tmp_path):
    toml = make_project(tmp_path / "p", {"2026-10": 4}, "2026-10")
    toml.write_text(toml.read_text().replace('as_of = "2026-10"', 'as_of = "2026-11"'))
    rc = build(toml, quiet=True)
    by = {c["check_id"]: c for c in json.load(open(toml.parent / "out" / "checks.json"))["checks"]}
    assert (
        rc == 2
        and by["UA1"]["status"] == "FAIL"
        and "finrep.toml as_of is FY2027 P05" in by["UA1"]["summary"]
    )


def test_filter_accounts_scopes_the_ua_checks(tmp_path):
    toml = make_project(tmp_path / "p", {"2026-09": 3, "2026-10": 4}, "2026-10")
    toml.write_text(
        toml.read_text() + f"\n[filter]\naccounts = [{S.MAIN}]\n"
    )  # a bare number works as well as text
    assert build(toml, quiet=True) == 0
    chk = json.load(open(toml.parent / "out" / "checks.json"))
    by = {c["check_id"]: c for c in chk["checks"]}
    assert by["R11"]["status"] == "PASS" and by["CHK28"]["status"] == "WARN"
    assert by["CHK28"]["summary"].startswith(f"1 other account(s) left out: {S.ADMIN} (")
    assert (
        by["R2"]["summary"] == "2 of 2 account-periods tie to the cent"
    )  # P03 and P04, main account only
    assert by["R9"]["summary"].startswith("4 of 4 account-periods tie")
    assert {r["account"] for r in by["R9"]["table"]} == {S.MAIN}
    for c in chk["checks"]:
        if c["rule"] == "BAL1":
            assert "to the cent on 1 of 1 rows" in c["summary"]
    assert "2 gl, 3 payroll" in by["UA0"]["summary"]  # every file is still listed


# ---------------------------------------------------------------- the UA Analytics data dump (one
# workbook)


def _totals(fact):
    return fact.groupby(["kind", "account"])["amount"].sum().round(2).to_dict()


@pytest.mark.parametrize(
    "blank", [False, True], ids=["blocks-adjacent", "blank-row-before-second-block"]
)
def test_data_dump_builds_like_the_separate_exports(tmp_path, blank):
    """The five-sheet dump plus the balances file builds like the separate exports.

    The fact_cost totals are the same and every UA check passes; the two contained sheets are
    information (CHK25), the open PO ties (PO1).
    """
    from finrep.project import read_fact_cost

    ref = make_project(tmp_path / "ref", {"2026-10": 4}, "2026-10")
    toml = make_project(
        tmp_path / "dump",
        {"2026-10": 4},
        "2026-10",
        writer=S.write_dump,
        blank_before_second_block=blank,
    )
    assert build(ref, quiet=True) == 0 and build(toml, quiet=True) == 0
    out = toml.parent / "out"
    assert _totals(read_fact_cost(out)) == _totals(read_fact_cost(ref.parent / "out"))
    by = {c["check_id"]: c for c in json.load(open(out / "checks.json"))["checks"]}
    for cid in ("R1", "R2", "R4", "UA1", "R9", "PO1", "CHK26", "CHK30", "CHK31", "FA1", "PRIV"):
        assert by[cid]["status"] == "PASS", (cid, by[cid]["summary"])
    assert (
        by["CHK25"]["status"] == "INFO"
        and "Monthly Payroll Data in ITD Payroll Data" in by["CHK25"]["summary"]
    )
    assert "Transactions Data in Transactions & Payroll Data" in by["CHK25"]["summary"]
    po = pd.read_csv(out / "tables" / "open_pos.csv", dtype=str)
    assert po[["account", "po_number", "vendor", "available"]].values.tolist() == [
        [S.MAIN, "P0000101", "Invented Optics Inc", "8000.0"]
    ]
    meta = json.load(open(out / "meta.json"))
    assert meta["open_pos"] == {"orders": 1, "lines": 1, "available": 8000.0}
    assert json.load(open(ref.parent / "out" / "meta.json"))["open_pos"] is None
    assert not (ref.parent / "out" / "tables" / "open_pos.csv").exists()


def test_unknown_encumbrance_flag_is_reported_with_its_dollars(tmp_path):
    m = UA.read_month(S.write_dump(tmp_path / "m", 4, open_flag="MAYBE"))
    f26 = UA.check_f26([m])
    assert (
        f26.status == "WARN"
        and "encumbrance flag 'MAYBE' (1)" in f26.summary
        and "amount $8,000.00" in f26.summary
    )
    assert m.po["po_number"].tolist() == ["P0000102"]
    po1 = UA.check_po1(m)
    assert po1.status == "WARN" and po1.summary.startswith(
        "0 of 1 accounts tie: Σ open-PO available $0.00, "
        "Σ GL external encumbrances $8,000.00; max |Δ| $8,000.00"
    )


def test_po1_reports_a_closed_line_with_money_available(tmp_path):
    m = UA.read_month(S.write_dump(tmp_path / "m", 4))
    m.po.loc[m.po["po_number"].eq("P0000102"), "available"] = 25.0
    po1 = UA.check_po1(m)
    assert po1.status == "WARN" and po1.summary.endswith(
        "; 1 closed PO line(s) still show $25.00 available"
    )


def test_open_purchase_orders_table(tmp_path):
    """Open lines through the as-of, summed per order.

    A line with no period (BB) is kept, a later one is not.
    """
    from finrep import tables as T

    po = pd.DataFrame(
        {
            "account": ["1", "1", "1", "1", "2"],
            "po_number": ["A", "A", "B", "C", "D"],
            "vendor": ["V", "V", "W", "X", "Y"],
            "object_code": ["5110"] * 5,
            "status": ["open", "open", "open", "open", "closed"],
            "fiscal_year": ["2027", "", "2027", "2027", "2027"],
            "fiscal_period": ["1", "", "2", "6", "1"],
            "transaction_date": ["2026-07-05", "", "2026-08-01", "2026-12-01", "2026-07-01"],
            "available": [100.0, 50.0, 300.0, 70.0, 0.0],
            "liquidated": [-10.0, 0.0, 0.0, 0.0, -5.0],
        }
    )
    t = T.open_purchase_orders(po, SimpleNamespace(as_of_ord=202705))
    assert t[["po_number", "available", "liquidated", "lines"]].values.tolist() == [
        ["B", 300.0, 0.0, 1],
        ["A", 150.0, -10.0, 2],
    ]
    assert (
        T.open_purchase_orders(None, SimpleNamespace(as_of_ord=202705)).columns.tolist()
        == T.OPEN_PO_COLUMNS
    )


def test_open_po_lines_start_at_the_balances_brought_forward():
    """P71: the latest year's no-period lines (balances brought forward) and that year's lines.

    Earlier years' lines are in those balances, and an order closed at the year end (no such
    line) drops out.
    """
    from finrep import tables as T
    from finrep.ledger import open_po_lines

    rows = [
        ("A", "2026", "10", 1000.0),
        ("A", "2026", "11", -200.0),
        ("A", "2027", "", 800.0),
        ("A", "2027", "2", -100.0),
        ("B", "2026", "9", 50.0),  # closed at the year end
        ("C", "2027", "3", 300.0),
        ("C", "2027", "6", 70.0),
    ]  # P6 is after the as-of
    po = pd.DataFrame(
        [
            dict(
                account="1",
                po_number=n,
                vendor="V",
                object_code="5110",
                status="open",
                fiscal_year=y,
                fiscal_period=p,
                transaction_date="",
                available=a,
                liquidated=0.0,
            )
            for n, y, p, a in rows
        ]
    )
    assert open_po_lines(po, 202704)[["po_number", "available"]].values.tolist() == [
        ["A", 800.0],
        ["A", -100.0],
        ["C", 300.0],
    ]
    t = T.open_purchase_orders(po, SimpleNamespace(as_of_ord=202704))
    assert t[["po_number", "available", "lines"]].values.tolist() == [
        ["A", 700.0, 2],
        ["C", 300.0, 1],
    ]
    assert open_po_lines(po, 202612)["po_number"].tolist() == [
        "A",
        "A",
        "B",
    ]  # before FY2027: no balance forward yet
    assert open_po_lines(None, 202704).empty


def test_open_purchase_orders_one_row_per_order():
    """An order's object-code lines and its F&A lines ('ICR Encumbrance PO ...') are one row.

    F&A is kept apart. Lines with no PO number are one row per document.
    """
    from finrep import tables as T

    rows = [
        ("835", "Invented Ventures", "7690", 1000.0),
        ("835", "Invented Ventures", "7760", 500.0),
        ("835", "ICR Encumbrance PO 835", "7950", 166.65),
        ("-", "ICR Encumbrance LLPE 1", "7950", 40.0),
        ("-", "ICR Encumbrance LLPE 1", "7950", 2.0),
        ("-", "ICR Encumbrance LLPE 2", "7950", 30.0),
    ]
    po = pd.DataFrame(
        [
            dict(
                account="1",
                po_number=n,
                vendor=v,
                object_code=o,
                status="open",
                fiscal_year="2027",
                fiscal_period="2",
                transaction_date="2026-08-01",
                available=a,
                liquidated=0.0,
            )
            for n, v, o, a in rows
        ]
    )
    t = T.open_purchase_orders(
        po, SimpleNamespace(as_of_ord=202704, indirect=[{"object_code": "7950"}])
    )
    assert t.columns.tolist() == T.OPEN_PO_COLUMNS
    assert t[
        ["po_number", "vendor", "object_codes", "available", "fa_available", "lines"]
    ].values.tolist() == [
        ["835", "Invented Ventures", "7690, 7760, 7950", 1666.65, 166.65, 3],
        ["-", "ICR Encumbrance LLPE 1", "7950", 42.0, 42.0, 2],
        ["-", "ICR Encumbrance LLPE 2", "7950", 30.0, 30.0, 1],
    ]


def test_filter_accounts_trims_the_purchase_orders(tmp_path):
    from finrep.ledger import filter_accounts

    led = UA.to_ledger([UA.read_month(S.write_dump(tmp_path / "m", 4))])
    assert set(led.purchase_orders["account"]) == {S.MAIN, S.ADMIN}
    only, _ = filter_accounts(led, [S.ADMIN])
    assert only.purchase_orders["po_number"].tolist() == ["P0000102"]


def test_unmapped_staff_takes_names_from_the_as_of_months_reports(tmp_path, capsys):
    """tools/unmapped_staff.py (P74): with no names file, the as-of month's payroll gives names.

    They are read by the tool, never by the adapter.
    """
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import unmapped_staff as US

    toml = make_project(tmp_path / "p", {"2026-10": 4}, "2026-10")
    assert US.main([str(toml)]) == 0
    out = capsys.readouterr().out
    assert "not mapped (CHK04)" in out and "names from: " in out and "INVENTED NAME" in out
    assert US.NO_NAME not in out
