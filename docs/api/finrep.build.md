# `finrep.build`

`finrep build`: monthly-report workbooks -> fact_cost + receipts (plan M3, §5, §7).

Offline by design: reads data/raw/*.xlsx, writes out/ (both git-ignored, §9).
Outputs
  out/fact_cost.csv        actuals + encumbrances (labor rows person-keyed: LOCAL ONLY)
  out/checks.md / .json    every check with its numbers (aggregates only; safe to share)
  out/controls.csv         UA control rows per snapshot
  data/team_map_template.csv   emplid + job attributes, no pay; Ed fills `team`, `wbs`
Exit code 2 if a non-waivable check (R1, R3, R4, R7, R10) fails, or, with waivers=True, if a
waivable
check fails without a covering row in inputs/waivers.csv. Waivers are off by default: waivable
failures are listed at the top of checks.md and do not stop the build.

## Functions

| Function | Summary |
|---|---|
| [`build`](#build) | Run the UA workbook pipeline: `raw_dir/*.xlsx` -> `out_dir/fact_cost.csv` and checks. |
| [`render_checks_md`](#render_checks_md) | Render the check results and build metadata as the Markdown of `out/checks.md`. |

## Module constants

- `ROOT` = `PosixPath('<repo>')`
- `SEEDS` = `PosixPath('<repo>/inputs/seeds')`

### build

```python
finrep.build.build(raw_dir: 'str | Path' = PosixPath('<repo>/data/raw'), out_dir: 'str | Path' = PosixPath('<repo>/out'), fa_rate: 'float' = 0.1111, quiet: 'bool' = False, waivers: 'bool' = False, inputs: 'str | Path | None' = None) -> 'int'
```

Run the UA workbook pipeline: `raw_dir/*.xlsx` -> `out_dir/fact_cost.csv` and checks.

**Parameters**

- **raw_dir, out_dir** (*path*): The monthly workbooks and where the outputs go.
- **fa_rate** (*float*): The F&A rate the F&A checks expect.
- **quiet** (*bool*): Print nothing but failures.
- **waivers** (*bool*): Apply `inputs/waivers.csv` and treat uncovered waivable failures as blocking.
- **inputs** (*path, optional*): The project's inputs folder (`seeds/` and `waivers.csv`); default: the checkout's.

**Returns**

- **int**: 0, or 2 when a blocking failure stopped the build.

### render_checks_md

```python
finrep.build.render_checks_md(results, meta) -> 'str'
```

Render the check results and build metadata as the Markdown of `out/checks.md`.
