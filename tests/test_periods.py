# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Pure-Python tests (no pandas) so they also run in browser sessions."""

from finrep.periods import period_ord, ua_period_to_calendar

CASES = [  # (fy, period, fy_start_month, expected)
    (2027, 1, 7, (2026, 7, False)),
    (2027, 3, 7, (2026, 9, False)),
    (2027, 6, 7, (2026, 12, False)),
    (2027, 7, 7, (2027, 1, False)),
    (2026, 12, 7, (2026, 6, False)),
    (2026, 13, 7, (2026, 6, True)),
    (2027, 1, 10, (2026, 10, False)),
    (2027, 12, 10, (2027, 9, False)),
    (2027, 1, 1, (2027, 1, False)),
    (2027, 13, 1, (2027, 12, True)),
]


def test_calendar_cases():
    for fy, p, start, exp in CASES:
        got = ua_period_to_calendar(fy, p, fy_start_month=start)
        assert got == exp, (fy, p, start, got, exp)


def test_period13_sorts_between_fiscal_years():
    assert period_ord(2026, 12) < period_ord(2026, 13) < period_ord(2027, 1)


def test_out_of_range_rejected():
    for bad in [(2027, 0), (2027, 14)]:
        try:
            period_ord(*bad)
        except ValueError:
            continue
        raise AssertionError(bad)
