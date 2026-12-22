# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""UA fiscal-period helpers. Plan §5.2 step 6; decision P11 (periods are the time key)."""

from __future__ import annotations


def period_ord(fiscal_year: int, fiscal_period: int) -> int:
    """Sortable key: FY2026 P13 -> 202613 sorts before FY2027 P01 -> 202701."""
    if not 1 <= int(fiscal_period) <= 13:
        raise ValueError(f"fiscal_period out of range: {fiscal_period}")
    return int(fiscal_year) * 100 + int(fiscal_period)


def ua_period_to_calendar(
    fiscal_year: int, fiscal_period: int, fy_start_month: int = 7
) -> tuple[int, int, bool]:
    """Return (cal_year, cal_month, is_period13).

    FY is named by the calendar year in which it ENDS (UA FY2027 = Jul 2026..Jun 2027;
    federal FY2027 = Oct 2026..Sep 2027). P13 maps to the FY's last month, flagged.
    """
    if not 1 <= fy_start_month <= 12:
        raise ValueError(f"fy_start_month out of range: {fy_start_month}")
    p = int(fiscal_period)
    if not 1 <= p <= 13:
        raise ValueError(f"fiscal_period out of range: {fiscal_period}")
    is_p13 = p == 13
    p = 12 if is_p13 else p
    offset = (fy_start_month - 1) + (p - 1)  # months from Jan of start year
    start_year = int(fiscal_year) - (1 if fy_start_month > 1 else 0)
    return start_year + offset // 12, offset % 12 + 1, is_p13
