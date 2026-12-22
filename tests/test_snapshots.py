# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
import pandas as pd
import pytest

from finrep.snapshots import assemble_from_snapshots
from finrep.ingest_ua_raw import load_ua_analytics_export, missing_headers, EXPECTED_HEADERS


def snap(sid, sha, asof, rows):
    """rows: list of (fy, period, account, object_code, amount)."""
    df = pd.DataFrame(
        rows, columns=["fiscal_year", "fiscal_period", "account", "object_code", "amount"]
    )
    df["snapshot_id"], df["src_sha256"], df["asof_ord"] = sid, sha, asof
    return df


JUL = snap(
    1,
    "aaa",
    202701,
    [(2026, 12, "A", "1150", 100.0), (2027, 1, "A", "1150", 200.0), (2027, 2, "A", "1150", 40.0)],
)  # partial P02
SEP = snap(
    2,
    "bbb",
    202703,
    [
        (2026, 12, "A", "1150", 100.0),
        (2027, 1, "A", "1150", 200.0),
        (2027, 2, "A", "1150", 90.0),
        (2027, 3, "A", "1150", 300.0),
        (2027, 4, "A", "1150", 25.0),
    ],
)  # partial P04


def total(df):
    return round(df["amount"].sum(), 2)


def test_identical_file_counts_once():
    chosen, _, _ = assemble_from_snapshots([JUL, JUL.assign(snapshot_id=9)])
    assert total(chosen) == 300.0


def test_latest_snapshot_wins_and_partials_dropped():
    chosen, dropped, _ = assemble_from_snapshots([JUL, SEP])
    assert total(chosen) == 100 + 200 + 90 + 300
    assert set(dropped["period_ord"]) == {202702, 202704}


def test_prior_period_adjustment_detected():
    sep_restated = SEP.copy()
    sep_restated.loc[sep_restated["fiscal_period"] == 1, "amount"] = 180.0
    _, _, adj = assemble_from_snapshots([JUL, sep_restated])
    assert adj["period_ord"].tolist() == [202701]
    assert adj["delta"].tolist() == [-20.0]


def test_no_adjustment_when_closed_periods_unchanged():
    _, _, adj = assemble_from_snapshots([JUL, SEP])
    assert adj.empty


def test_two_files_same_asof_raises():
    other = SEP.assign(snapshot_id=3, src_sha256="ccc")
    with pytest.raises(ValueError):
        assemble_from_snapshots([SEP, other])


def test_bb_period_rejected_with_clear_message():
    bb = snap(1, "aaa", 202701, [(2027, 1, "A", "3230", 10.0)])
    bb["fiscal_period"] = "BB"
    with pytest.raises(ValueError, match="BB"):
        assemble_from_snapshots([bb])


def test_header_contract_passes_on_expected():
    assert missing_headers(EXPECTED_HEADERS["gl"], "gl") == []


def test_header_contract_reports_missing():
    assert "Current Month Actuals" in missing_headers(["AccountNumber"], "gl")


@pytest.mark.xfail(raises=NotImplementedError, strict=True)
def test_raw_loader_placeholder():
    load_ua_analytics_export("unused.xlsx", "gl")
