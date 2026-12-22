# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Assemble actuals from overlapping monthly snapshots. Plan §5.3, §5.5; decision P12.

PARTITION REPLACEMENT by (fiscal_year, fiscal_period), not row-level dedup:
UA extracts carry no transaction ID and legitimately contain identical lines.
  1. Byte-identical files (same src_sha256) count once.
  2. Rows for periods after a snapshot's as-of are partial -> dropped, reported (CHK19).
  3. Each period is taken from the latest snapshot covering it.
  4. Differences vs. the previous snapshot for the same period -> CHK09.
Required columns: snapshot_id, src_sha256, asof_ord, fiscal_year, fiscal_period,
account, object_code, amount. fiscal_period must already be numeric 1..13
(PO 'BB' is mapped to opening balance at P01 by the loader, decision P11).
"""

from __future__ import annotations

import pandas as pd

ADJ_KEY = ["account", "object_code"]
CENT = 0.005


def _numeric_periods(s: pd.Series) -> pd.Series:
    out = pd.to_numeric(s, errors="coerce")
    bad = s[out.isna() | ~out.between(1, 13)].unique().tolist()
    if bad:
        raise ValueError(
            f"non-numeric/out-of-range fiscal_period values {bad}; "
            "map 'BB' etc. in the loader (decision P11)"
        )
    return out.astype(int)


def assemble_from_snapshots(
    frames: list[pd.DataFrame],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return (chosen_rows, dropped_post_asof_rows, prior_period_adjustments)."""
    df = pd.concat(frames, ignore_index=True)

    keep_id = df.groupby("src_sha256")["snapshot_id"].transform("min")
    df = df[df["snapshot_id"] == keep_id].copy()

    df["period_ord"] = df["fiscal_year"].astype(int) * 100 + _numeric_periods(df["fiscal_period"])

    late = df["period_ord"] > df["asof_ord"]
    dropped = df[late].copy()
    df = df[~late]

    win_asof = df.groupby("period_ord")["asof_ord"].transform("max")
    chosen = df[df["asof_ord"] == win_asof]
    clash = chosen.groupby("period_ord")["snapshot_id"].nunique()
    if (clash > 1).any():
        raise ValueError(
            "Different files claim the same as-of for periods "
            f"{clash[clash > 1].index.tolist()}; resolve before ingesting."
        )
    superseded = df[df["asof_ord"] != win_asof]

    if superseded.empty:
        adj = pd.DataFrame(columns=["period_ord", *ADJ_KEY, "old", "new", "delta"])
    else:
        prev_asof = superseded.groupby("period_ord")["asof_ord"].transform("max")
        prev = superseded[superseded["asof_ord"] == prev_asof]
        new = chosen.groupby(["period_ord", *ADJ_KEY])["amount"].sum()
        old = prev.groupby(["period_ord", *ADJ_KEY])["amount"].sum()
        both = pd.concat({"old": old, "new": new}, axis=1).fillna(0.0)
        both = both[
            both.index.get_level_values("period_ord").isin(
                old.index.get_level_values("period_ord")
            )
        ]
        both["delta"] = (both["new"] - both["old"]).round(2)
        adj = both[both["delta"].abs() >= CENT].reset_index()

    return chosen.reset_index(drop=True), dropped.reset_index(drop=True), adj
