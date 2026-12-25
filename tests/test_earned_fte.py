"""FTE by the month worked, from each payroll line's pay-period earn date (P90)."""

import datetime as dt
from types import SimpleNamespace

import pandas as pd

from finrep.tables import earned_fte

PROJECT = SimpleNamespace(pay_period_days=14, fy_start_month=7)


def biweekly(first_end: str, count: int, hours: float = 80.0, team: str = "Optics"):
    """Salary lines of one person paid every 14 days, ``count`` periods from ``first_end``."""
    start = dt.date.fromisoformat(first_end)
    ends = [(start + dt.timedelta(days=14 * k)).isoformat() for k in range(count)]
    return pd.DataFrame({"team": team, "hours": hours, "earn_date": ends})


def test_a_steady_full_time_person_is_one_fte_in_every_month():
    """Three pay dates post in May 2026, yet May counts 1.0 FTE like April and June."""
    sal = biweekly("2026-03-15", 12)  # pay periods ending every other Sunday to Aug 16
    fte = earned_fte(sal, PROJECT).set_index("month")["fte"]
    for month in ("Apr 2026", "May 2026", "Jun 2026", "Jul 2026"):
        assert abs(fte[month] - 1.0) < 0.01, (month, fte[month])


def test_the_last_month_counts_only_the_days_on_file():
    """The as-of month's last pay period ends on the 25th: the days after it are not zeros."""
    sal = biweekly("2026-09-13", 4)  # last period ends 2026-10-25
    fte = earned_fte(sal, PROJECT).set_index("month")["fte"]
    assert abs(fte["Oct 2026"] - 1.0) < 0.01


def test_half_time_and_the_fiscal_period():
    """Half the hours is 0.5 FTE; the month is keyed by its fiscal period (July start)."""
    out = earned_fte(biweekly("2026-06-07", 6, hours=40.0), PROJECT)
    jul = out[out["month"].eq("Jul 2026")].iloc[0]
    assert abs(jul["fte"] - 0.5) < 0.01 and jul["period_ord"] == 202701
