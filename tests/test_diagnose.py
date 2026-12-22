# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""``finrep build -c ... --verbose`` (finrep.diagnose, P67): diagnostics with no id or name."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from finrep.cli import main
from finrep.diagnose import id_shape
from finrep.project import build
from tests import ua_synth as S
from tests.test_ua_analytics import make_project

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "carruthers"
TM_HEADER = "person_id,team,wbs,labor_category,start,end\n"


@pytest.mark.parametrize(
    "value, shape",
    [
        ("90000123", "8 digits"),
        ("09000012", "8 digits, leading 0"),
        ("900001.0", "number ending .0 (read as a decimal)"),
        (" 900001", "has spaces around it"),
        ("Test, Alpha", "has letters or spaces (a name?)"),
        ("", "blank"),
        ("9000-01", "other characters"),
    ],
)
def test_id_shape_describes_without_showing(value, shape):
    assert id_shape(value) == shape


def _verbose(toml, capsys) -> str:
    rc = build(toml, quiet=True, verbose=True)
    err = capsys.readouterr().err
    assert rc in (0, 2)
    return err


def test_verbose_explains_a_team_map_that_does_not_join(tmp_path, capsys):
    toml = make_project(tmp_path / "p", {"2026-10": 4}, "2026-10")
    (toml.parent / "team_map.csv").write_text(
        "person_id,team,wbs,labor_category,start,end,alloc_pct\n900001.0,PMO,1,,,,\n"
        " 900002,Systems,4.1,,,,\n"
        "900003,Optics,4.1,,,,60\n900003,Optics,1,,,,40\nTest Person,X,9.9,,,,\n"
    )
    err = _verbose(toml, capsys)
    assert "[paths] team_map = 'team_map.csv'" in err and "(5 rows)" in err
    assert "payroll: 3 people · id format: 6 digits: 3" in err
    assert "join: 1 of 3 payroll people found in team_map; 2 not found ($" in err
    assert (
        "team_map: 1 person split across 2 rows; their labor is divided by alloc_pct (P69)" in err
    )
    assert (
        "hint: 2 of the missing would match if spaces, a trailing .0 or leading zeros were ignored"
        in err
    )
    assert "number ending .0 (read as a decimal): 1" in err and "has spaces around it: 1" in err
    assert "NOT an active chargeable leaf in wbs.csv (R4 will stop the build): 9.9" in err
    assert "labor team (unmapped): 2 people" in err and "labor team Optics: 1 person" in err
    for secret in ["900001", "900002", "900003", "Test Person", *S.NEVER_READ_VALUES.values()]:
        assert secret not in err  # no id, name or never-read value is printed


def test_verbose_says_when_team_map_is_not_set(tmp_path, capsys):
    toml = make_project(tmp_path / "p", {"2026-10": 4}, "2026-10")
    toml.write_text(toml.read_text().replace('team_map = "team_map.csv"\n', ""))
    err = _verbose(toml, capsys)
    assert (
        "[paths] team_map is not set: every person's labor falls back to their account's "
        "default_wbs" in err
    )
    assert "team_map: not configured or empty, so all 3 people ($" in err


def test_verbose_changes_no_output(tmp_path, capsys):
    """The ledger example builds the same files with and without --verbose.

    The summary stays on stdout.
    """
    a, b = tmp_path / "a", tmp_path / "b"
    for d in (a, b):
        shutil.copytree(EXAMPLE, d, ignore=shutil.ignore_patterns("out"))
    rc = main(["build", "-c", str(a / "finrep.toml"), "--quiet"])
    shutil.copy(a / "data" / ".salt", b / "data" / ".salt")  # same salt, same person keys
    assert main(["build", "-c", str(b / "finrep.toml"), "-v"]) == rc
    cap = capsys.readouterr()
    assert "[debug" in cap.err and "[debug" not in cap.out and "fact rows" in cap.out
    assert (
        "[filter] accounts: not set (every account)" in cap.err
        and "payroll -> team_map join" in cap.err
    )
    for name in (
        "fact_cost.csv",
        "hardware.csv",
        "tables/T1.csv",
        "tables/T2.csv",
        "tables/workforce.csv",
    ):
        assert (a / "out" / name).read_bytes() == (b / "out" / name).read_bytes(), name


def test_build_reports_a_settings_error_without_a_traceback(tmp_path, capsys):
    """A team_map in the old name-keyed draft format: R7 names the file, the CLI prints it.

    The CLI exits 2.
    """
    toml = make_project(tmp_path / "p", {"2026-10": 4}, "2026-10")
    (toml.parent / "team_map.csv").write_text(
        "name,team,instrument,wbs\nInvented Person,PMO,ESC,4.1\n"
    )
    assert main(["build", "-c", str(toml)]) == 2
    out = capsys.readouterr().out
    assert "has problems, nothing was built" in out
    assert (
        "[R7] team_map: missing columns ['person_id', 'labor_category', 'start', 'end'] in " in out
    )
    assert str(toml.parent / "team_map.csv") in out


def test_verbose_lists_purchase_orders_with_several_rows():
    """An amended order whose report rows carry the running balance.

    Summed overstates; latest matches the GL.
    """
    import pandas as pd
    from finrep.diagnose import duplicate_lines, purchase_order_lines
    from finrep.ledger import Ledger

    src = dict(src_file="2026-10/dump.xlsx", src_sheet="PO Data", src_sha256="x")
    po = pd.DataFrame(
        [
            dict(
                account="1000001",
                po_number="P100",
                vendor="Invented Optics",
                object_code="5100",
                status="open",
                fiscal_year="2027",
                fiscal_period="2",
                transaction_date="2026-08-03",
                available=1000.0,
                liquidated=0.0,
            ),
            dict(
                account="1000001",
                po_number="P100",
                vendor="Invented Optics",
                object_code="5100",
                status="open",
                fiscal_year="2027",
                fiscal_period="3",
                transaction_date="2026-09-14",
                available=1500.0,
                liquidated=0.0,
            ),
            dict(
                account="1000001",
                po_number="P100",
                vendor="Invented Optics",
                object_code="5100",
                status="open",
                fiscal_year="2027",
                fiscal_period="4",
                transaction_date="2026-10-01",
                available=1500.0,
                liquidated=0.0,
            ),
            dict(
                account="1000001",
                po_number="P200",
                vendor="Invented Metals",
                object_code="5100",
                status="open",
                fiscal_year="2027",
                fiscal_period="4",
                transaction_date="2026-10-02",
                available=300.0,
                liquidated=0.0,
            ),
            dict(
                account="1000001",
                po_number="P300",
                vendor="Invented Later",
                object_code="5100",
                status="open",
                fiscal_year="2027",
                fiscal_period="5",
                transaction_date="2026-11-02",
                available=999.0,
                liquidated=0.0,
            ),
        ]
    ).assign(**src, src_row=[5, 6, 7, 8, 9])
    enc = pd.DataFrame(
        [
            dict(
                account="1000001",
                doc_number="P100",
                fiscal_year="2027",
                fiscal_period="2",
                amount=1000.0,
            ),
            dict(
                account="1000001",
                doc_number="P100",
                fiscal_year="2027",
                fiscal_period="3",
                amount=500.0,
            ),
            dict(
                account="1000001",
                doc_number="P200",
                fiscal_year="2027",
                fiscal_period="4",
                amount=300.0,
            ),
            dict(
                account="1000001",
                doc_number="P200",
                fiscal_year="2027",
                fiscal_period="4",
                amount=300.0,
            ),
        ]
    ).assign(
        object_code="5100",
        src_file="2026-10/dump.xlsx",
        src_sheet="Transactions Data",
        src_row=[10, 11, 12, 13],
        src_sha256="x",
    )
    empty = pd.DataFrame(columns=["account", "fiscal_year", "fiscal_period", "amount"])
    led = Ledger(
        actuals=empty, payroll=empty, encumbrances=enc, control_totals=empty, purchase_orders=po
    )
    text = "\n".join(purchase_order_lines(led, 202704))
    assert (
        "4 rows, 2 orders; 1 orders have more than one row (3 rows)" in text
    )  # P300 is after the as-of
    assert "rows are amounts to add: $4,300.00" in text
    assert (
        "LATEST row is its balance: $1,800.00" in text
        and "LARGEST row is its balance: $1,800.00" in text
    )
    assert (
        "on the 2 order numbers found in both: $2,100.00; the PO report on the same orders: "
        "summed $4,300.00, latest $1,800.00" in text
    )
    assert (
        "PO P100 · account 1000001 · Invented Optics · 3 rows over 3 period(s) · summed $4,000.00 "
        "· latest $1,500.00 · "
        "largest $1,500.00 · GL $1,500.00" in text
    )
    assert (
        "FY2027 P3 · 2026-09-14 · object 5100 · open · available $1,500.00 · liquidated $0.00 · "
        "2026-10/dump.xlsx:PO Data row 6" in text
    )
    dup = "\n".join(duplicate_lines(led))
    assert "encumbrances: 1 row(s) repeat another row exactly, $300.00" in dup
    assert (
        "doc_number P200 · account 1000001 · object 5100 · FY2027 P4 · $300.00 × 2: "
        "2026-10/dump.xlsx:Transactions Data row 12; 2026-10/dump.xlsx:Transactions Data row 13"
        in dup
    )


def test_po_readings_drop_copies_and_brought_forward_rows():
    """The data dump's pattern: each transaction repeated, plus a no-period FY-start row.

    That row carries last year's net.
    """
    import pandas as pd
    from finrep.diagnose import purchase_order_lines
    from finrep.ledger import Ledger

    def row(fy, fp, date, avail, liq, n):
        return [
            dict(
                account="1000001",
                po_number="P1",
                vendor="Invented Optics",
                object_code="7690",
                status="open",
                fiscal_year=fy,
                fiscal_period=fp,
                transaction_date=date,
                available=avail,
                liquidated=liq,
            )
        ] * n

    po = pd.DataFrame(
        row("2026", "10", "2026-04-21", 1000.0, 0.0, 3)
        + row("2026", "11", "2026-05-02", -200.0, -200.0, 1)
        + row("2027", "", "2026-07-31", 800.0, 0.0, 2)
        + row("2027", "2", "2026-08-20", -100.0, -100.0, 1)
    )
    po = po.assign(
        src_file="2026-10/dump.xlsx", src_sheet="PO Data", src_row=range(2, 9), src_sha256="x"
    )
    ctl = pd.DataFrame(
        [
            dict(
                account="1000001",
                fiscal_year="2027",
                fiscal_period="4",
                cum_expense=0.0,
                open_encumbrance=700.0,
            )
        ]
    )
    empty = pd.DataFrame(columns=["account", "fiscal_year", "fiscal_period", "amount"])
    gl = pd.DataFrame(
        [dict(fiscal_year="2026", fiscal_period="10", amount=1000.0)] * 2
        + [
            dict(fiscal_year="2026", fiscal_period="11", amount=-200.0),
            dict(fiscal_year="2027", fiscal_period="", amount=800.0),
            dict(fiscal_year="2027", fiscal_period="2", amount=-100.0),
        ]
    ).assign(
        account="1000001",
        doc_number="E1",
        object_code="7690",
        src_file="2026-10/dump.xlsx",
        src_sheet="Transactions Data",
        src_row=range(20, 25),
        src_sha256="x",
    )
    text = "\n".join(
        purchase_order_lines(
            Ledger(
                actuals=empty,
                payroll=empty,
                encumbrances=gl,
                control_totals=ctl,
                purchase_orders=po,
            ),
            202704,
        )
    )
    assert "rows are amounts to add: $4,300.00" in text
    assert (
        "PO report: 3 rows are exact copies of another row (all columns but the source row), "
        "$2,800.00" in text
    )
    assert "  A. all rows once each: $1,500.00" in text
    assert (
        "  B. without the 1 rows that have no fiscal period (FY2027; $800.00, taken as balances "
        "brought forward): $700.00" in text
    )
    assert (
        "  C. the rows without a fiscal period plus the later rows of the same fiscal year only "
        "(finrep's open-PO list and "
        "PO1, P71): $700.00" in text
    )
    assert (
        "GL encumbrance lines (EX and IE) through the as-of: 1 rows are exact copies ($1,000.00); "
        "1 rows have no "
        "fiscal period ($800.00)" in text
    )
    assert (
        "  1000001: $1,500.00 · $700.00 · $700.00 | $2,500.00 · $1,500.00 · $700.00 | $700.00"
        in text
    )


def test_po_matches_the_gl_by_frs_po_number():
    import pandas as pd
    from finrep.diagnose import purchase_order_lines
    from finrep.ledger import Ledger

    po = pd.DataFrame(
        [
            dict(
                account="1000001",
                po_number="P9",
                frs_po_number="F9",
                vendor="Invented",
                object_code="7690",
                status="open",
                fiscal_year="2027",
                fiscal_period="2",
                transaction_date="2026-08-01",
                available=500.0,
                liquidated=0.0,
            )
        ]
        * 2
    ).assign(src_file="f", src_sheet="PO Data", src_row=[2, 3], src_sha256="x")
    gl = pd.DataFrame(
        [
            dict(
                account="1000001",
                doc_number="F9",
                fiscal_year="2027",
                fiscal_period="2",
                amount=500.0,
                object_code="7690",
                src_file="f",
                src_sheet="GL",
                src_row=5,
                src_sha256="x",
            )
        ]
    )
    empty = pd.DataFrame(columns=["account", "fiscal_year", "fiscal_period", "amount"])
    text = "\n".join(
        purchase_order_lines(
            Ledger(
                actuals=empty,
                payroll=empty,
                encumbrances=gl,
                control_totals=empty,
                purchase_orders=po,
            ),
            202704,
        )
    )
    assert "1 order(s) matched to the GL by FRS PO Number rather than PO Number" in text
    assert (
        "on the 1 order numbers found in both: $500.00; the PO report on the same orders: summed "
        "$1,000.00" in text
    )
    assert (
        "PO P9 · account 1000001 · Invented · 2 rows over 1 period(s) · summed $1,000.00 · latest "
        "$500.00 · "
        "largest $500.00 · GL $500.00" in text
    )
