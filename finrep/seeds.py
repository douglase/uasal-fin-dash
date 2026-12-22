# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Seed-table builders for the control workbook (plan §3.3–3.5; decisions P13, P14, P20, P23).

Pure Python (no pandas) so it runs in browser sessions. Rules are deliberately simple
and visible; Ed reviews the generated `object_codes` tab before it is authoritative.
"""

from __future__ import annotations

import csv
from pathlib import Path

# F&A base exclusions (P14). Tuition / tuition remission, plus capital (see open Q9).
TUITION_CODES = {"2111", "2120", "2130", "2210"}
SUBCONTRACT_CODES = {"3340", "3345", "3350"}  # A4 / P26: in the F&A base (Ed, confirmed)
CAPITAL_SPONSOR_HW = {"7760"}  # Ed 2026-11-26: capital sponsor hardware (P24)
# A1 / P25: every capital code group is excluded from the F&A base.
CAPITAL_GROUPS = {"Capital Equipment Acquisitions", "Land, Buildings & Improvements"}
CAPITAL_ROLLUP = "0070"  # Net Capital Addition (Deductions)


def is_capital(code: str, reports_to: str, qr_group: str) -> bool:
    """Capital = a capital qr_group, or a 7xxx code rolling up to 0070 (A1)."""
    return qr_group in CAPITAL_GROUPS or (reports_to == CAPITAL_ROLLUP and code.startswith("7"))


EOC_ENUM = [
    "LABOR_DIRECT",
    "FRINGE",
    "MATERIALS",
    "SUBCONTRACT",
    "EQUIPMENT",
    "TRAVEL",
    "OTHER_DIRECT",
    "INDIRECT",
]

OBJECT_CODE_COLUMNS = [
    "object_code",
    "object_name",
    "eoc",
    "is_labor",
    "is_fringe",
    "fa_base",
    "include",
    "seen_in_project",
    "reports_to",
    "capital_class",
    "note",
]


def classify(code: str, name: str, reports_to: str, qr_group: str) -> dict:
    """Map one UA object code to an element of cost. eoc=None => not an expense code."""
    code = str(code).zfill(4)
    out = dict(eoc=None, is_labor=False, is_fringe=False, fa_base=False, capital_class="", note="")
    if code in TUITION_CODES:
        out.update(eoc="FRINGE", is_fringe=True, note="tuition: excluded from F&A base (P14)")
    elif reports_to == "1100":
        out.update(eoc="LABOR_DIRECT", is_labor=True, fa_base=True)
    elif reports_to == "1200":
        out.update(eoc="FRINGE", is_fringe=True, fa_base=True)
    elif code in SUBCONTRACT_CODES:
        out.update(
            eoc="SUBCONTRACT", fa_base=True, note="subcontract: in F&A base (assumption A4, P26)"
        )
    elif code in CAPITAL_SPONSOR_HW:
        out.update(
            eoc="EQUIPMENT",
            capital_class="CAPITAL_SPONSOR_HW",
            note="capital sponsor hardware (P24): excluded from F&A base; tie to pdmbomgen spec "
            "via po_map",
        )
    elif is_capital(code, reports_to, qr_group):
        out.update(
            eoc="EQUIPMENT",
            capital_class="CAPITAL",
            note="capital group: excluded from F&A base (assumption A1, P25)",
        )
    elif qr_group == "Travel" or code.startswith("6") and int(code) < 6400:
        out.update(eoc="TRAVEL", fa_base=True)
    elif reports_to == "1800":
        out.update(eoc="INDIRECT", note="F&A charge itself; never in its own base")
    elif reports_to == "1300":
        out.update(eoc="MATERIALS", fa_base=True)
    elif reports_to in ("1400", "1500"):
        out.update(eoc="OTHER_DIRECT", fa_base=True)
    return out


def build_object_codes(crosswalk_csv: str | Path, seen: set[str]) -> list[dict]:
    """Build the ``object_codes.csv`` rows from UA's crosswalk, flagging the codes ``seen``."""
    rows = []
    with open(crosswalk_csv, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            code = r["object_code"].strip().zfill(4)
            c = classify(
                code,
                r["object_code_name"],
                r["reports_to_code"].strip(),
                (r.get("qr_group") or "").strip(),
            )
            if c["eoc"] is None:
                continue  # revenue, balance-sheet, transfers: not seeded
            rows.append(
                dict(
                    object_code=code,
                    object_name=r["object_code_name"].strip(),
                    eoc=c["eoc"],
                    is_labor=c["is_labor"],
                    is_fringe=c["is_fringe"],
                    fa_base=c["fa_base"],
                    include=True,
                    seen_in_project=code in seen,
                    reports_to=r["reports_to_code"].strip(),
                    capital_class=c["capital_class"],
                    note=c["note"],
                )
            )
    return rows


NASA_L2 = [
    ("01", "Project Management"),
    ("02", "Systems Engineering"),
    ("03", "Safety & Mission Assurance"),
    ("04", "Science/Technology"),
    ("05", "Payload(s)"),
    ("06", "Spacecraft"),
    ("07", "Mission Operations"),
    ("08", "Launch Vehicle/Services"),
    ("09", "Ground System(s)"),
    ("10", "Systems Integration & Test"),
    ("11", "Education & Public Outreach"),
]


#: The UA workbook pipeline's WBS: a project input, copied into a checkout of this repository
#: from the project's data repository (not part of the public repository; decision P63).
WBS_SEED = Path(__file__).resolve().parents[1] / "inputs" / "seeds" / "wbs.csv"


def build_wbs(path=None) -> list[dict]:
    """WBS rows from a WBS CSV (default :data:`WBS_SEED`). Codes carry no leading zeros."""
    with open(path or WBS_SEED, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def write_csv(rows: list[dict], path: str | Path) -> None:
    """Write ``rows`` (dicts with the same keys) to ``path`` as CSV, creating the folder."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
