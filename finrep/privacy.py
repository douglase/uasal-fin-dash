# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Small-cell suppression for published labor tables (plan §9).

Primary suppression hides a group's dollars when it has fewer than `min_cell` people. Because the
report also prints the month's labor total (T1), a single hidden cell could be recovered by
subtraction, so complementary suppression keeps hiding the next-smallest visible group until the
hidden groups together hold at least `min_cell` people (FCSM Statistical Policy Working Paper 22,
Report on Statistical Disclosure Limitation Methodology, rev. 2005: cell suppression for tables).
"""

from __future__ import annotations

import pandas as pd


def suppress(
    df: pd.DataFrame, people: str, value: str, by: str | None = None, min_cell: int = 3
) -> pd.Series:
    """Return a boolean mask of rows whose `value` must be hidden.

    Within each `by` group (e.g. a period): hide rows with people < min_cell; then, while the
    hidden
    rows hold fewer than min_cell people in total and visible rows remain, also hide the visible
    row with the fewest people. If any row is hidden, at least two are (or all rows are).
    """
    hide = df[people] < min_cell
    groups = df.groupby(by).groups.values() if by else [df.index]
    for idx in groups:
        sub = df.loc[idx]
        h = hide.loc[idx]
        if not h.any():
            continue
        rest = sub[~h].sort_values(people)
        while (sub.loc[h[h].index, people].sum() < min_cell or h.sum() < 2) and len(rest):
            h.loc[rest.index[0]] = True
            rest = rest.iloc[1:]
        hide.loc[idx] = h
    return hide
