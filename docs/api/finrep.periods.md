# `finrep.periods`

UA fiscal-period helpers. Plan §5.2 step 6; decision P11 (periods are the time key).

## Functions

| Function | Summary |
|---|---|
| [`period_ord`](#period_ord) | Sortable key: FY2026 P13 -> 202613 sorts before FY2027 P01 -> 202701. |
| [`ua_period_to_calendar`](#ua_period_to_calendar) | Return (cal_year, cal_month, is_period13). |

### period_ord

```python
finrep.periods.period_ord(fiscal_year: 'int', fiscal_period: 'int') -> 'int'
```

Sortable key: FY2026 P13 -> 202613 sorts before FY2027 P01 -> 202701.

### ua_period_to_calendar

```python
finrep.periods.ua_period_to_calendar(fiscal_year: 'int', fiscal_period: 'int', fy_start_month: 'int' = 7) -> 'tuple[int, int, bool]'
```

Return (cal_year, cal_month, is_period13).

FY is named by the calendar year in which it ENDS (UA FY2027 = Jul 2026..Jun 2027;
federal FY2027 = Oct 2026..Sep 2027). P13 maps to the FY's last month, flagged.
