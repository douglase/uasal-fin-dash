# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Seed tests: pure Python, run in browser sessions too."""

from pathlib import Path

from finrep.seeds import EOC_ENUM, build_object_codes, build_wbs, classify

ROOT = Path(__file__).resolve().parents[1]
SEEDS = ROOT / "inputs" / "seeds"
SEEN = set(
    """1140 1141 1150 1164 1180 1190 1212 1213 1229 1340 1360 1375 1382 1383
2114 2117 2119 2120 2121 2130 3230 3240 3340 3350 3490 3511 3880 4120 4150 4210 4220 4290
4620 4690 5150 5175 5230 5290 5520 5560 5760 5775 6240 6241 6242 6340 6341 6342 7690 7760
7950""".split()
)


def _rows():
    return build_object_codes(SEEDS / "ua_object_codes_source.csv", SEEN)


def test_every_project_code_classified():
    got = {r["object_code"] for r in _rows()}
    assert SEEN <= got, SEEN - got


def test_key_codes():
    by = {r["object_code"]: r for r in _rows()}
    assert by["1150"]["eoc"] == "LABOR_DIRECT" and by["1150"]["is_labor"]
    assert by["2121"]["eoc"] == "FRINGE" and by["2121"]["fa_base"]
    for c in ("2120", "2130", "7760", "7950"):
        assert by[c]["fa_base"] is False, c
    assert by["7950"]["eoc"] == "INDIRECT"
    assert by["7760"]["eoc"] == "EQUIPMENT"
    assert by["3350"]["eoc"] == "SUBCONTRACT"
    assert by["6342"]["eoc"] == "TRAVEL"
    assert by["5290"]["eoc"] == "MATERIALS"


def test_eoc_enum_valid():
    assert {r["eoc"] for r in _rows()} <= set(EOC_ENUM)


def test_revenue_codes_not_seeded():
    assert classify("0330", "Private Grants", "0500", "Gifts, Grants & Contracts")["eoc"] is None


def test_build_wbs_reads_a_wbs_csv():
    wbs = {w["wbs"]: w for w in build_wbs(ROOT / "examples" / "carruthers" / "wbs.csv")}
    assert len(wbs) == 40 and wbs["5.1.1.1"]["parent"] == "5.1.1"


def test_7760_is_capital_sponsor_hardware():
    by = {r["object_code"]: r for r in _rows()}
    r = by["7760"]
    assert r["eoc"] == "EQUIPMENT" and r["capital_class"] == "CAPITAL_SPONSOR_HW"
    assert r["fa_base"] is False
    assert by["7690"]["capital_class"] == "CAPITAL"  # other capital codes unchanged (Q9)
    assert by["5290"]["capital_class"] == ""


def test_every_capital_group_code_excluded():
    """A1 / P25: every capital-group code is seeded as capital and kept out of the F&A base."""
    import csv
    from finrep.seeds import is_capital

    by = {r["object_code"]: r for r in _rows()}
    with open(SEEDS / "ua_object_codes_source.csv", encoding="utf-8-sig") as fh:
        cap = [
            r["object_code"].zfill(4)
            for r in csv.DictReader(fh)
            if is_capital(
                r["object_code"].zfill(4),
                r["reports_to_code"].strip(),
                (r.get("qr_group") or "").strip(),
            )
        ]
    assert cap
    for c in cap:
        assert c in by, c
        assert by[c]["fa_base"] is False and by[c]["capital_class"], c
    assert by["7120"]["capital_class"] == "CAPITAL"  # Land, Buildings & Improvements
    assert by["7640"]["capital_class"] == "CAPITAL"  # 0070 roll-up, no qr_group
    assert "5513" not in by or not by["5513"]["capital_class"]  # 0070 but not a 7xxx capital code


def test_subcontracts_in_fa_base():
    """A4 / P26: subcontract codes stay in the F&A base."""
    from finrep.seeds import SUBCONTRACT_CODES

    by = {r["object_code"]: r for r in _rows()}
    for c in SUBCONTRACT_CODES:
        assert by[c]["eoc"] == "SUBCONTRACT" and by[c]["fa_base"] is True, c
        assert "A4" in by[c]["note"], c


def test_ua_travel_group_is_its_own_element_of_cost():
    """Every UA object code in the crosswalk's Travel group maps to TRAVEL (and nothing else does),
    so the report's travel curve and the T1 Travel row read straight from the UA export."""
    import pandas as pd
    from finrep.seeds import classify

    src = pd.read_csv(SEEDS / "ua_object_codes_source.csv", dtype=str, keep_default_na=False)
    seed = pd.read_csv(SEEDS / "object_codes.csv", dtype=str).set_index("object_code")
    travel = src[src["qr_group"].eq("Travel")]
    assert len(travel) == 12
    assert (seed.reindex(travel["object_code"])["eoc"] == "TRAVEL").all()
    assert set(seed.index[seed["eoc"].eq("TRAVEL")]) == set(travel["object_code"])
    assert seed.loc[seed["eoc"].eq("TRAVEL"), "fa_base"].astype(str).eq("True").all()
    assert classify("6241", "TRAVEL-OUT OF STATE AIRLINES", "6240", "Travel")["eoc"] == "TRAVEL"
    assert (
        classify("3253", "Participant Support-Travel", "1400", "Outside & Professional Services")[
            "eoc"
        ]
        == "OTHER_DIRECT"
    )
