"""Edge cases of the UA adapter's copy detection, encumbrances and ENC1 (review of P88).

They pin behaviour down, including the four defects the review found and P88 then fixed (the
payroll row key across report formats, the rule for a stream with none, ENC1's wording, period 13
in the PO report) and limits of the rule that are deliberate.
"""

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from finrep import ua_analytics as UA

from . import ua_synth as S

KEY_ONLY = {"earn_date", "pay_document", "pay_document_type"}


def rows(spec, **cols):
    """Canonical GL-like rows from ``(fiscal_year, period, post_date, amount)`` tuples."""
    return pd.DataFrame(
        [
            dict(account="1000001", fiscal_year=y, fiscal_period=p, post_date=d, amount=a, **cols)
            for y, p, d, a in spec
        ]
    ).assign(src_file="dump.xlsx", src_sheet="GL", src_row=range(2, 2 + len(spec)))


def pay_export(name: str, with_document: bool) -> UA.Export:
    """One payroll line, as the data dump gives it or as the separate payroll report does."""
    frame = {
        "Account Number": ["1000001"],
        "Object Code": ["1100"],
        "Employee Id": ["00012345"],
        "Fiscal Year": [2027],
        "Fiscal Period": [3],
        "Post Date": ["2026-09-15"],
        "Hours Worked": [80.0],
        "Expenditure Amount": [1000.0],
        "_src_row": [2],
    }
    if with_document:
        frame |= {
            "Pay Period Earn Date": ["2026-09-05"],
            "Document Number": ["D1"],
            "Document Type Code": ["PAY"],
        }
    return UA.Export("2026-09", Path(name), "", "payroll", "x", frame=pd.DataFrame(frame))


def enc_month(gl, control, as_of=(2027, 4)):
    gl = pd.DataFrame(
        gl, columns=["balance_type", "fiscal_year", "fiscal_period", "account", "enc_amount"]
    )
    return SimpleNamespace(
        gl=gl, control=control, as_of=as_of, ord=as_of[0] * 100 + as_of[1], label="Oct 2026"
    )


def balances(accounts, amounts, period=4):
    return pd.DataFrame(
        dict(account=accounts, fiscal_year=2027, fiscal_period=period, open_encumbrance=amounts)
    )


# ---------------------------------------------------------------- the payroll row key


def test_one_payroll_line_in_two_exports_of_the_same_format_counts_once():
    a = UA.canon_payroll(pay_export("payroll.csv", False))
    b = UA.canon_payroll(pay_export("itd.csv", False))
    union, dropped = UA._union([a, b])
    assert len(union) == 1 and len(dropped) == 1
    a, b = (UA.canon_payroll(pay_export(n, True)) for n in ("monthly.xlsx", "itd.xlsx"))
    assert len(UA._union([a, b])[0]) == 1


def test_one_payroll_line_in_a_report_with_and_without_the_document_columns_counts_once():
    with_doc = UA.canon_payroll(pay_export("dump.xlsx", True))
    without = UA.canon_payroll(pay_export("payroll.csv", False))
    union, _ = UA._union([without, with_doc])
    assert len(union) == 1 and union["amount"].sum() == 1000.0


def test_a_folder_with_the_dump_and_the_separate_payroll_reports_counts_payroll_once(tmp_path):
    alone = UA.read_month(S.write_month(tmp_path / "alone", 4))
    both = tmp_path / "both"
    S.write_month(both, 4)
    S.write_dump(both, 4)
    assert UA.read_month(both).payroll["amount"].sum() == alone.payroll["amount"].sum()


def test_key_only_payroll_columns_reach_no_output(tmp_path):
    """The payroll document is read for the row key only; the earn date reaches the ledger (P90).

    The earn date (a pay period's last day) lets the workforce view count FTE by the month
    worked; the document number and type still stop at the month's frames, and no check shows
    any of them.
    """
    m = UA.read_month(S.write_dump(tmp_path / "m", 4, pasted=True))
    assert KEY_ONLY <= set(m.payroll.columns) and len(m.copies)  # in memory, with copies dropped
    led = UA.to_ledger([m])
    assert set(KEY_ONLY) & set(led.payroll.columns) == {"earn_date"}
    for r in UA.checks([m]):
        assert r.table is None or not set(KEY_ONLY) & set(r.table.columns), r.check_id
        assert not any(k in json.dumps(r.summary) for k in KEY_ONLY), r.check_id


# ---------------------------------------------------------------- stretches


def test_gl_stretches_across_the_year_end():
    """A year-end close line (period 13) posted in July, among period 1's, starts nothing."""
    df = rows(
        [
            (2026, 12, "2026-06-28", 1.0),
            (2027, 1, "2026-07-03", 2.0),
            (2026, 13, "2026-07-10", 3.0),  # one step back: 13 counts as 12
            (2027, 1, "2026-07-12", 4.0),
            (2026, 12, "2026-06-28", 1.0),  # the first line again, one month back
        ]
    )
    assert UA._stretches(df, (), *UA.COPY_RULES["gl"]).tolist() == [0] * 5
    assert len(UA._drop_copies(df, stream="gl")[0]) == 5
    back_two = rows([(2027, 2, "2026-08-03", 9.0), (2026, 12, "2026-06-28", 1.0)])
    assert UA._stretches(back_two, (), *UA.COPY_RULES["gl"]).tolist() == [0, 1]


def test_po_rule_no_longer_starts_a_stretch_from_period_13_to_12():
    """A change P88 made to the PO report too: 13 counts as 12, so 13 -> 12 is no step back.

    Under P71 (``fiscal_year * 100 + period`` going down) row 2 started a stretch and the third
    row, a copy of the first, was dropped.
    """
    df = rows([(2026, 13, "", 1.0), (2026, 12, "", 2.0), (2026, 13, "", 1.0)])
    assert UA._stretches(df, (), *UA.COPY_RULES["po_ledger"]).tolist() == [0, 0, 0]
    assert len(UA._drop_copies(df, stream="po_ledger")[1]) == 0


@pytest.mark.parametrize(
    "header_rows, expected",
    [
        ([5], [0, 0, 0, 1, 1, 1]),
        ([5, 5], [0, 0, 0, 1, 1, 1]),  # listed twice: one stretch, not two
        ([1], [0] * 6),  # above the first data row: the table's own header
        ([9], [0] * 6),  # below the last row: nothing follows it
        ([], [0] * 6),
    ],
)
def test_a_repeated_header_starts_a_stretch_only_between_rows(header_rows, expected):
    one = [
        (2027, 4, "2026-10-02", 5.0),
        (2027, 4, "2026-10-09", 6.0),
        (2027, 4, "2026-10-20", 7.0),
    ]
    df = rows(one + one)
    df["src_row"] = [2, 3, 4, 6, 7, 8]
    assert UA._stretches(df, header_rows, *UA.COPY_RULES["gl"]).tolist() == expected
    as_text = df.assign(src_row=df["src_row"].astype(str))  # row numbers read back from a CSV
    assert UA._stretches(as_text, header_rows, *UA.COPY_RULES["gl"]).tolist() == expected
    no_rows = df.drop(columns="src_row")
    assert UA._stretches(no_rows, header_rows, *UA.COPY_RULES["gl"]).tolist() == [0] * 6


def test_limit_a_short_gl_report_pasted_again_without_its_header_is_kept_twice():
    """A limit of P88's rule, stated so that it is a decision and not a surprise.

    A general-ledger or payroll report that spans one or two months, pasted again with no header
    row between, steps back less than two months: nothing marks the second copy, every row is
    kept twice and no check of the adapter says so (P71's rule dropped the copy). Only R2, against
    the balances file, can show it.
    """
    month = [(2027, 4, "2026-10-02", 5.0), (2027, 4, "2026-10-09", 6.0)]
    kept, gone = UA._drop_copies(rows(month + month), stream="gl")
    assert len(kept) == 4 and not len(gone)
    two_months = [(2027, 3, "2026-09-02", 1.0), (2027, 4, "2026-10-02", 5.0)]
    assert len(UA._drop_copies(rows(two_months + two_months), stream="payroll")[0]) == 4
    assert len(UA._drop_copies(rows(month + month), stream="po_ledger")[0]) == 2  # P71's rule
    with_header = rows(month + month).assign(src_row=[2, 3, 5, 6])
    assert len(UA._drop_copies(with_header, header_rows=[4], stream="gl")[0]) == 2


def test_an_unknown_stream_takes_the_strictest_rule_as_documented():
    month = [(2027, 4, "2026-10-02", 5.0), (2027, 4, "2026-10-09", 6.0)]
    df = rows(month + month)
    assert len(UA._drop_copies(df, stream="")[0]) == 2  # empty: strict, as documented
    assert len(UA._drop_copies(df, stream="no_such_stream")[0]) == 2


# ---------------------------------------------------------------- internal encumbrances by year


def test_encumbrance_lines_keep_what_cannot_be_dated_and_every_external_line():
    gl = pd.DataFrame(
        [
            dict(balance_type=b, fiscal_year=y, fiscal_period=p, account="1", enc_amount=a)
            for b, y, p, a in [
                ("IE", 2026, 12, 300.0),  # last year's: gone
                ("IE", "2026", 13, -300.0),  # as text, and the year-end close: gone too
                ("IE", None, 1, 5.0),  # no year: kept
                ("IE", "", 1, 6.0),
                ("EX", 2019, 1, 9.0),  # an order from long ago: still counted
                ("AC", 2027, 1, 1.0),  # not an encumbrance
            ]
        ]
    )
    kept = UA.encumbrance_lines(SimpleNamespace(gl=gl, as_of=(2027, 1)))
    assert kept["enc_amount"].tolist() == [5.0, 6.0, 9.0]
    # in period 1, before UA has set this year's up again, no internal encumbrance is open
    assert kept[kept["balance_type"].eq("IE") & kept["fiscal_year"].eq(2027)].empty


def test_ledger_drops_last_years_internal_encumbrances(tmp_path):
    """Through :func:`to_ledger`: the ledger loses the earlier year's IE lines, keeps its EX."""
    m = UA.read_month(S.write_month(tmp_path / "m", 4))
    before = UA.to_ledger([m]).encumbrances
    old = m.gl[m.gl["balance_type"].isin(["EX", "IE"])].copy()
    assert len(old) and set(old["balance_type"]) == {"EX", "IE"}
    old["fiscal_year"] = 2026  # the same lines, a fiscal year earlier
    after = UA.to_ledger([replace(m, gl=pd.concat([m.gl, old], ignore_index=True))]).encumbrances
    added = len(after) - len(before)
    assert added == int(old["balance_type"].eq("EX").sum()) > 0


# ---------------------------------------------------------------- ENC1


def test_enc1_is_information_without_an_encumbrances_column():
    for control in (balances([], []), balances(["1"], [float("nan")])):
        r = UA.check_enc1(enc_month([("EX", 2027, 2, "1", 40.0)], control))
        assert r.status == "INFO" and r.summary.startswith("not run")


def test_enc1_compares_at_the_as_of_only():
    gl = [
        ("EX", 2027, 2, "1", 40.0),
        ("EX", 2027, 5, "1", 999.0),  # posted after the as-of
        ("IE", 2026, 9, "1", 77.0),  # last year's internal
        ("IE", 2027, 1, "1", 10.0),
    ]
    control = pd.concat([balances(["1"], [50.0]), balances(["1"], [12345.0], period=3)])
    r = UA.check_enc1(enc_month(gl, control))  # the period-3 balances row is not this month's
    assert r.status == "PASS"
    row = r.table.iloc[0]
    assert (row["external"], row["internal"], row["ours"], row["balances_file"]) == (
        40,
        10,
        50,
        50,
    )


def test_enc1_flags_an_account_the_balances_file_does_not_have():
    gl = [("EX", 2027, 2, "1", 40.0), ("EX", 2027, 2, "3", 15.0)]
    r = UA.check_enc1(enc_month(gl, balances(["1"], [40.0])))
    t = r.table.set_index("account")
    assert r.status == "WARN" and t.loc["3", "diff"] == 15.0 and t.loc["1", "diff"] == 0.0


def test_enc1_summary_says_which_way_the_difference_goes():
    r = UA.check_enc1(enc_month([("EX", 2027, 2, "1", 40.0)], balances(["1"], [50.0])))
    assert r.status == "WARN" and r.table["diff"].iloc[0] == -10.0
    assert "higher" not in r.summary and "$-" not in r.summary


def test_enc1_is_among_the_months_checks_and_names_the_synthetic_pre_encumbrance(tmp_path):
    """Through :func:`checks`: the synthetic balances carry a pre-encumbrance with no GL line."""
    m = UA.read_month(S.write_month(tmp_path / "m", 4))
    r = next(x for x in UA.checks([m]) if x.rule == "ENC1")
    t = r.table.set_index("account")
    assert r.status == "WARN" and t.loc[S.MAIN, "diff"] == -S.PRE_ENC[S.MAIN]
    assert t.loc[S.ADMIN, "diff"] == 0.0
    assert list(r.table.columns) == [
        "account",
        "balances_file",
        "external",
        "internal",
        "ours",
        "diff",
    ]


# ---------------------------------------------------------------- F&A on labor in the PO report


def po_export(vendors, flags, flagged=True):
    n = len(vendors)
    frame = {
        "Account Number": ["1000001"] * n,
        "PO Number": [""] * n,
        "Object Code": ["7950"] * n,
        "Vendor (Ledger Entry Description)": vendors,
        "Available Balance of Encumbrance": [1.0] * n,
        "Liquidated Encumbrance": [0.0] * n,
        "_src_row": range(2, 2 + n),
    }
    if flagged:
        frame["Encumbrance Flag"] = flags
    return UA.Export("m", Path("dump.xlsx"), "PO Data", "po_ledger", "", frame=pd.DataFrame(frame))


@pytest.mark.parametrize(
    "vendor, flag, status",
    [
        ("ICR Encumbrance LLPE 20260705200001", "Y", "internal"),
        ("icr encumbrance llpr 1", "N", "internal"),  # any case; a closed line too
        (" ICR Encumbrance LLPE 2", "Y", "internal"),  # padded in the export
        ("ICR Encumbrance LLPE", "Y", "internal"),  # no id after it
        ("ICR Encumbrance LLPEX 1", "Y", "open"),  # a longer word is something else
        ("ICR Encumbrance LLP 1", "Y", "open"),
        ("ICR Encumbrance PO 835202", "Y", "open"),  # F&A on an order stays with the order
        ("Acme ICR Encumbrance LLPE 1", "Y", "open"),  # only at the start of the description
        (None, "N", "closed"),
    ],
)
def test_which_po_lines_are_internal(vendor, flag, status):
    assert UA.canon_po(po_export([vendor], [flag]))["status"].tolist() == [status]


def test_internal_po_lines_edge_cases():
    # the older PO History has no flag: every row is "n/a", internal or not
    old = UA.canon_po(po_export(["ICR Encumbrance LLPE 1", "Acme"], [], flagged=False))
    assert old["status"].tolist() == ["n/a", "n/a"]
    # an internal line hides a flag outside the crosswalk, which CHK26 would otherwise report
    odd = UA.canon_po(po_export(["ICR Encumbrance LLPE 1", "Acme"], ["MAYBE", "MAYBE"]))
    assert odd["status"].tolist() == ["internal", ""]
    kept, unknown = UA._split_unknown(odd, "po_ledger")
    assert kept["status"].tolist() == ["internal"] and len(unknown) == 1


def test_internal_po_lines_are_in_no_purchase_order_list(tmp_path):
    m = UA.read_month(S.write_dump(tmp_path / "m", 4))
    line = (
        m.po[m.po["status"].eq("open")]
        .iloc[[0]]
        .assign(vendor="ICR Encumbrance LLPE 20260705200001", status="internal", available=4321.0)
    )
    with_internal = replace(m, po=pd.concat([m.po, line], ignore_index=True))
    orders = UA.to_ledger([with_internal]).purchase_orders
    assert len(orders) == len(UA.to_ledger([m]).purchase_orders)
    assert 4321.0 not in orders["available"].tolist()
    assert UA.check_po1(with_internal).summary == UA.check_po1(m).summary
