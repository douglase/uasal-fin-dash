# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""WBS code normalization and R10 (WBS integrity) validation.

Codes carry NO leading zeros (5.1.7.1).

R10 was "R8" in the WBS implementation prompt until plan P38; R8 is the ITD reconciliation and R9
the labor stream (P12).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

WBS_COLUMNS = [
    "wbs",
    "parent",
    "level",
    "title",
    "nasa_l2",
    "mil881_ref",
    "element_type",
    "chargeable",
    "report_in_t2",
    "active",
    "status",
    "institution",
    "cam",
    "risk",
    "description",
    "hw_deliverables",
    "data_deliverables",
    "basis",
]
ROOT = "0"
CODE_RE = re.compile(r"^[1-9]\d*(\.[1-9]\d*)*$")
YN_COLS = ("chargeable", "report_in_t2", "active")
ELEMENT_TYPES = {"summary", "control_account", "work_package"}
STATUSES = {"proposed", "confirm", "confirmed"}


@dataclass(frozen=True)
class Issue:
    """One R10 finding: the rule, the WBS code concerned and a message."""

    rule: str
    code: str
    message: str

    def __str__(self) -> str:
        return f"[{self.rule}] {self.code}: {self.message}"


def norm_code(x) -> str:
    """'05.01.07.01' -> '5.1.7.1'; 4.0 -> '4'; 'L05.01' -> '5.1'."""
    if x is None:
        return ""
    if isinstance(x, float):
        if x != x:
            return ""
        if x.is_integer():
            return str(int(x))
    s = str(x).strip()
    if s == "":
        return ""
    s = re.sub(r"^[A-Za-z]+[-_ ]?", "", s)
    if re.fullmatch(r"\d+\.0+", s):
        s = s.split(".")[0]
    if not re.fullmatch(r"\d+(\.\d+)*", s):
        raise ValueError(f"not a WBS code: {x!r}")
    return ".".join(str(int(g)) for g in s.split("."))


def try_norm(x) -> str:
    """Normalize a WBS code, or return it stripped when it is not a valid code."""
    try:
        return norm_code(x)
    except ValueError:
        return str(x).strip()


def excel_ambiguous(code: str) -> bool:
    """Tell whether Excel would read ``code`` as a number and drop a zero (``5.10`` -> ``5.1``)."""
    segs = code.split(".")
    return len(segs) == 2 and segs[1].endswith("0")


def code_key(code: str) -> tuple:
    """Sort key that orders WBS codes numerically segment by segment (root first)."""
    if code == ROOT:
        return ()
    return tuple(int(p) if p.isdigit() else 10**9 for p in str(code).split("."))


def read_wbs_csv(path, normalize: bool = True) -> pd.DataFrame:
    """Read ``wbs.csv`` as text, normalizing the ``wbs`` and ``parent`` codes by default."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if normalize:
        for col in ("wbs", "parent"):
            df[col] = df[col].map(try_norm)
    return df


def check_wbs(df: pd.DataFrame) -> list[Issue]:
    """R10: the WBS integrity rules on a ``wbs.csv`` table; an empty list means it passes."""
    missing = [c for c in WBS_COLUMNS if c not in df.columns]
    if missing:
        return [Issue("R10.0", "", f"missing columns {missing}")]
    issues: list[Issue] = []
    d = df[WBS_COLUMNS].fillna("").astype(str).apply(lambda s: s.str.strip())
    for c in sorted(set(d.loc[d["wbs"].duplicated(keep=False), "wbs"])):
        issues.append(Issue("R10.1", c, "duplicate code"))
    for c in d["wbs"]:
        if c == ROOT:
            continue
        if not CODE_RE.match(c):
            issues.append(Issue("R10.1", c, "code is not '0' or N(.N)* (no leading zeros)"))
        elif excel_ambiguous(c):
            issues.append(
                Issue("R10.1", c, "Excel reads this as a number and drops the trailing zero")
            )
    if (d["wbs"] == ROOT).sum() != 1:
        issues.append(Issue("R10.1", ROOT, "expected exactly one root '0'"))
    rows = d.drop_duplicates("wbs").set_index("wbs")
    for code, r in rows.iterrows():
        if r["element_type"] not in ELEMENT_TYPES:
            issues.append(Issue("R10.6", code, f"element_type={r['element_type']!r}"))
        if r["status"] not in STATUSES:
            issues.append(Issue("R10.6", code, f"status={r['status']!r}"))
        for col in YN_COLS:
            if r[col] not in ("Y", "N"):
                issues.append(Issue("R10.6", code, f"{col}={r[col]!r}"))
        if not r["level"].isdigit():
            issues.append(Issue("R10.6", code, f"level={r['level']!r}"))
    children: dict[str, list[str]] = {}
    for code, r in rows.iterrows():
        if code == ROOT:
            if r["parent"] or r["level"] != "1":
                issues.append(Issue("R10.2", code, "root must have blank parent and level 1"))
            continue
        p = r["parent"]
        if p not in rows.index:
            issues.append(Issue("R10.2", code, f"parent {p!r} does not exist"))
            continue
        children.setdefault(p, []).append(code)
        if (
            r["level"].isdigit()
            and rows.at[p, "level"].isdigit()
            and int(r["level"]) != int(rows.at[p, "level"]) + 1
        ):
            issues.append(Issue("R10.2", code, "level != parent level + 1"))
        if CODE_RE.match(code):
            exp = ROOT if "." not in code else code.rsplit(".", 1)[0]
            if p != exp:
                issues.append(Issue("R10.2", code, f"parent {p} is not the code prefix"))
            if r["level"].isdigit() and int(r["level"]) != code.count(".") + 2:
                issues.append(Issue("R10.2", code, "level != segments + 1"))
    for code, r in rows.iterrows():
        kids = children.get(code, [])
        active = r["active"] == "Y"
        should = (not kids) and r["element_type"] != "summary" and active
        if (r["chargeable"] == "Y") != should:
            issues.append(
                Issue(
                    "R10.3",
                    code,
                    f"chargeable={r['chargeable']}, expected {'Y' if should else 'N'}",
                )
            )
        if (
            active
            and r["element_type"] == "summary"
            and not any(rows.at[k, "active"] == "Y" for k in kids)
        ):
            issues.append(Issue("R10.4", code, "active summary has no active child"))
        p = r["parent"]
        if active and code != ROOT and p in rows.index and rows.at[p, "active"] != "Y":
            issues.append(Issue("R10.5", p, f"inactive but has active child {code}"))
    return issues
