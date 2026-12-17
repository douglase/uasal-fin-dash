# `finrep.init_inputs`

`finrep init-inputs`: build the UA workbook pipeline's control workbook from its seed tables.

Needs openpyxl. Writes inputs/report_inputs.xlsx with headers, EOC/boolean drop-downs, and
seed rows. person-level tabs are left EMPTY (§9). The seeds are UA's public object codes, committed
in
`inputs/seeds/`, and the project's `accounts.csv`, `splits.csv` and `wbs.csv`, which are
kept
with the project's data and copied into `inputs/seeds/` of a checkout (decision P63).

## Functions

| Function | Summary |
|---|---|
| [`main`](#main) | Write the control workbook from `seeds` to `out`. |

## Module constants

- `SEEDS` = `PosixPath('<repo>/inputs/seeds')`
- `WBS_DROPDOWNS` = `[('team_map', 'wbs'), ('labor_forecast', 'wbs'), ('nonlabor_forecast', 'wbs'), ('spec_map', 'wbs'), ('baseline', 'wbs'), ('changes', 'wbs'), ('splits', 'wbs'...`
- `EMPTY_TABS` = `{'settings': ['key', 'value', 'notes'], 'source_map': ['canonical', 'required', 'aliases', 'dtype'], 'team_map': ['emplid', 'person_name', 'team', 'org', 'fu...`
- `SETTINGS` = `[('as_of_fiscal_year', '2027', 'UA FY (P11)'), ('as_of_fiscal_period', '03', 'P11'), ('report_fy_start_month', '10', ''), ('ua_fy_start_month', '7', ''), ('f...`

### main

```python
finrep.init_inputs.main(out: 'str | Path' = None, seeds: 'str | Path' = PosixPath('<repo>/inputs/seeds'), inputs: 'str | Path | None' = None) -> 'Path'
```

Write the control workbook from `seeds` to `out`.

`out` defaults to `<inputs>/report_inputs.xlsx`.

`inputs` is a project's own inputs folder (its `seeds/` and `waivers.csv`, kept in its
data
repository); without it the checkout's `inputs/` is used.
