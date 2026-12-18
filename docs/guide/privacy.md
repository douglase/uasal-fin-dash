# Privacy

The report is meant to be shared, inside and outside the performer. Per-person pay must not be derivable from it.

## What never leaves the machine

- `person_id` is replaced at read time by a salted SHA-256 (`finrep.actuals.person_key`); the salt lives in the project's
  `data/.salt`, created on first build and git-ignored. Names, pay rates, and position numbers are never read (the
  University of Arizona (UA) adapter has an explicit `FORBIDDEN_HEADERS` list).
- `out/fact_cost.csv` holds person-keyed rows and is git-ignored; the site build never copies it.
- `rates.csv` and trailing per-person rates never appear in any output.
- The cost-risk report shows labor at the deepest WBS level with at least `min_cell_headcount` people in its forecast,
  pooling smaller elements into their parent ([Cost risk](cost-risk.md)).
- `finrep build --verbose` prints counts, accounts, WBS codes and dollars by account; it describes Employee Ids
  by their format ("8 digits, leading 0") and prints no name, id or per-person pay. `--explain-wbs` likewise: labor
  is shown as a count of people, and a group of fewer than `min_cell_headcount` people shows no dollars of its own.
- `tools/fill_staff_ids.py` and `tools/staff_to_wbs.py` read names to draft `team_map.csv` (P68). They run locally,
  refuse to write a file git would track, and `team_map.csv` itself carries Employee Ids, not names.
- `tools/unmapped_staff.py` prints the name and Employee Id of each person CHK04 counts, to the terminal (P74). It
  never shows a person's dollars, its draft `team_map` rows carry no names, and `--out` refuses a file git would track.
  The package function behind it, `finrep.ledger.unmapped_people`, returns Employee Ids but no names and is never
  called by the build.

## What is published, and how it is protected

Labor dollars appear only by **team** and only where the team has at least `min_cell_headcount` people (default 3). Primary
suppression alone is not enough: the report also prints the month's labor total, so one hidden team could be recovered by
subtraction. `finrep.privacy.suppress` therefore applies **complementary suppression**: it keeps hiding the next-smallest
visible team until the hidden teams together hold at least the floor's number of people (FCSM Statistical Policy Working
Paper 22). The first draft of the UA report leaked a group's pay this way; the fix is tested in `tests/test_privacy.py`.

In the Carruthers example the Optics team has two people, so its dollars are suppressed and so are the Detector team's
(the next-smallest). FTE-months are always shown; headcount is shown exactly at or above the floor and as `<3` below it.

```python
>>> import pandas as pd
>>> from finrep.privacy import suppress
>>> t = pd.DataFrame({"people": [1, 8, 3, 14], "usd": [100.0, 800.0, 300.0, 1400.0]})
>>> suppress(t, "people", "usd").tolist()
[True, False, True, False]
```

## Synthetic data

The example's people are invented and its payroll is generated, so nothing there is sensitive; the suppression still runs,
which is the point of a worked example.
