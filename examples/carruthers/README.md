# Carruthers FUVC: the worked example

A complete finrep project with synthetic data: NRL's Far Ultraviolet Camera/Spectrograph (Apollo 16, experiment S-201)
as a performer-to-NASA instrument project, reported as of December 1971. The write-up, including what is historical and
what is invented, is `docs/guide/example-carruthers.md` (published under *User guide → Worked example*).

```bash
python3 make_data.py                 # regenerate data/, labor_forecast.csv, baseline.csv (deterministic)
python3 make_history.py              # regenerate history/1971-07.csv .. 1971-11.csv, the reports before this one
finrep build  -c finrep.toml         # -> out/ (fact_cost.csv is local only)
finrep report -c finrep.toml         # -> out/ledger_*.html (cost report, budget by WBS, recent expenses)
finrep wbs-doc -c finrep.toml        # -> out/WBS_DICTIONARY.md
```

`budget/` holds pdmbomgen's own Carruthers tables with the columns the financial report needs; the write-up lists them.
