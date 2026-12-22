"""``po_map.csv`` by document or purchase order number, with a WBS, an account and splits (P89)."""

import pandas as pd

from finrep import ledger as L
from finrep import pdmbom as B
from finrep.config import _po_map_issues
from finrep.ua_analytics import _po_number


def po_map(rows):
    """A ``po_map`` table from (doc_number, spec, wbs, account, pct) tuples."""
    return pd.DataFrame(rows, columns=["doc_number", "spec", "wbs", "account", "pct"], dtype=str)


def lines(rows):
    """Ledger lines from (account, doc_number, po_number, amount) tuples."""
    df = pd.DataFrame(rows, columns=["account", "doc_number", "po_number", "amount"])
    df["amount"] = df["amount"].astype(float)
    return df


WBS = pd.DataFrame({"wbs": ["5.1.1.1", "5.1.1.2", "5.1.8.3", "5.1.9.1", "5.2.1.2", "5.2.9"]})


def test_a_payment_follows_its_purchase_order():
    """A line matches on its own document first, then on the purchase order it belongs to."""
    pm = L._po_map_table(
        po_map([("34029146", "COMPUTE", "", "", ""), ("835202", "DET", "", "", "")])
    )
    out = L._map_orders(
        lines(
            [
                ("4281270", "34029146", "835202", 100.0),  # the amendment: its own row
                ("4281270", "36000001", "835202", -40.0),  # a payment on the order
                ("4281270", "0", "835202", 11.11),  # the order's F&A line
                ("4281270", "36000002", "999999", 5.0),  # another order: unmapped
            ]
        ),
        pm,
    )
    assert out["spec"].tolist() == ["COMPUTE", "DET", "DET", ""]


def test_a_split_keeps_every_cent_and_an_account_row_wins():
    """Shares split a line to the cent; a row for the line's account beats an every-account row."""
    pm = L._po_map_table(
        po_map(
            [
                ("829232", "", "5.1.9.1", "", "30"),
                ("829232", "", "5.2.9", "", "30"),
                ("829232", "", "5.1.1.1", "", "40"),
                ("880384", "", "5.1.1.2", "4281270", ""),
                ("880384", "", "5.2.1.2", "4280720", ""),
            ]
        )
    )
    out = L._map_orders(
        lines(
            [
                ("4281270", "1", "829232", 25499.71),
                ("4281270", "2", "880384", 487169.0),
                ("4280720", "3", "880384", 12500.0),
            ]
        ),
        pm,
    )
    first = out[out["doc_number"].eq("1")]
    assert first["_po_wbs"].tolist() == ["5.1.9.1", "5.2.9", "5.1.1.1"]
    assert round(first["amount"].sum(), 2) == 25499.71
    assert first["amount"].tolist() == [7649.91, 7649.91, 10199.89]
    assert out.loc[out["doc_number"].eq("2"), "_po_wbs"].tolist() == ["5.1.1.2"]
    assert out.loc[out["doc_number"].eq("3"), "_po_wbs"].tolist() == ["5.2.1.2"]


def test_po_map_wbs_beats_the_spec_and_default():
    """A ``po_map`` WBS places the row and says so; unmapped rows take the account default."""
    df = L._map_orders(
        lines([("4281270", "1", "790645", 10.0), ("4281270", "2", "", 1.0)]),
        L._po_map_table(po_map([("790645", "", "5.1.6.1", "", "")])),
    )
    ac = pd.DataFrame({"default_wbs": ["5.1.1.1"]}, index=["4281270"])
    L._place_nonlabor(df, ac, None, row_wbs=False)
    assert df["wbs"].tolist() == ["5.1.6.1", "5.1.1.1"]
    assert df["wbs_rule"].tolist() == [L.WBS_RULES["po_map_wbs"], L.WBS_RULES["default"]]
    assert "_po_wbs" not in df.columns


def test_po_map_rules():
    """Rule R7: a spec or a wbs, a known wbs, shares adding to 100 and no split spec."""
    assert _po_map_issues(po_map([("1", "S", "", "", ""), ("2", "", "5.2.9", "", "")]), WBS) == []
    issues = _po_map_issues(
        po_map(
            [
                ("1", "", "", "", ""),
                ("2", "S", "5.2.9", "", ""),
                ("3", "", "9.9.9", "", ""),
                ("4", "", "5.2.9", "", "60"),
                ("4", "", "5.1.9.1", "", "30"),
                ("5", "S", "", "", "50"),
                ("5", "", "5.2.9", "", "50"),
            ]
        ),
        WBS,
    )
    text = " | ".join(issues)
    for message, doc in (
        ("needs a spec or a wbs", "'1'"),
        ("has both a spec and a wbs", "'2'"),
        ("wbs is not a code of wbs.csv", "'3'"),
        ("does not add to 100", "'4'"),
        ("a split row cannot name a spec", "'5'"),
    ):
        assert message in text and doc in text.split(message)[1].split("|")[0]


def test_ua_po_number_only_on_purchasing_documents():
    """``Reference Document Number`` is the order number only on purchasing documents."""
    gl = pd.DataFrame(
        {
            "document": ["PO", "PREQ", "POA", "PCPC", "ICR", "PO"],
            "ref_doc": ["835202", "835202", "835202", "68089", "", ""],
        }
    )
    assert _po_number(gl).tolist() == ["835202", "835202", "835202", "", "", ""]


def test_a_specs_totals_leave_out_the_fa_on_its_order():
    """F&A placed with an order is on the order's WBS, not in the spec's actual or open order."""
    hw = pd.DataFrame(
        {
            "spec": ["COMPUTE"],
            "wbs": ["5.1.8.3"],
            "eoc": ["EQUIPMENT"],
            "maturity": ["Quote"],
            "best": [100.0],
            "need_by": [""],
            "in_bom": [False],
            "closed": [False],
            "vendor": [""],
            "note": [""],
            "uncertainty": [None],
        }
    )
    fact = pd.DataFrame(
        {
            "period_ord": [202610, 202610],
            "kind": ["encumbrance", "encumbrance"],
            "spec": ["COMPUTE", "COMPUTE"],
            "eoc": ["EQUIPMENT", "INDIRECT"],
            "amount": [100.0, 11.11],
        }
    )
    row = B.hardware_status(hw, fact, 202610).iloc[0]
    assert row["encumbered"] == 100.0


def test_a_pdm_bom_export_in_utf16_is_read(tmp_path):
    """SolidWorks PDM writes its BOM export as UTF-16 with a byte-order mark; R6 reads it."""
    text = "Level,Qty,Number,Name\n1,1,ESC-FA001.SLDASM,Top\n2,2,ESC-FP080.SLDPRT,Isolator\n"
    for enc in ("utf-16", "utf-8-sig", "utf-8"):
        path = tmp_path / f"bom-{enc}.csv"
        path.write_text(text, encoding=enc)
        assert B.bom_files(path) == {"esc-fa001.sldasm", "esc-fp080.sldprt"}
