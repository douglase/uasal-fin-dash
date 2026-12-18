# User guide

_The narrative documentation for people who install, run and extend `finrep`. Pages are written in the style of the
[astropy documentation guide](https://docs.astropy.org/en/latest/development/docguide.html): each subpackage has a
narrative page here with examples, and the [API reference](../api/) is generated from the numpydoc docstrings._

## What `finrep` is

`finrep` is a Python package (the repository is `uasal-fin-dash`) that turns accounting extracts, a project's planning tables and a
[pdmbomgen](https://github.com/douglase/pdmbomgen) hardware budget into NF 533-traceable monthly cost reports. Its design rules,
in order of importance:

1. **One long table.** Every actual, commitment, forecast and plan line is a row of `fact_cost` with a WBS code, an element of
   cost and a period. Every table in the report is a `groupby` over it, so the NPR's summation identities hold by construction
   (decision P2; see the [decision log](../development/decisions.md)).
2. **Receipts, not trust.** Every check (rules `R*`, `W*`, `X*`; warnings `F*`) writes its numbers to `checks.md`. A failed
   *non-waivable* rule (the report's own arithmetic and structure: R1, R3, R4, R7, R10; and UA1, the UA Analytics as-of)
   always stops the build; a failed *waivable* rule (a disagreement with an outside reference) is listed first and, by
   default, does not; see [Checks and waivers](checks-and-waivers.md).
3. **Actuals come from the accounting system; forecasts stay forecasts.** The two are never blended in an actual column, and
   the plan (baseline + authorized changes) is never derived from the forecast.
4. **Nothing personal leaves the machine.** Person-level rows are keyed by a salted hash and live only in the local `out/`;
   published labor tables are suppressed below a headcount floor.
5. **Adapters at the edge.** The format of the accounting export is the only thing that changes between institutions; it is
   isolated in an adapter that produces `fact_cost` columns. Three ship: the University of Arizona monthly financial workbook
   (the original), a generic ledger-CSV adapter, and the raw UA Analytics reports feeding the generic pipeline.

What these rules cover, set against wider cost-control practice, and what is proposed next, is in the
[cost-control feature matrix](../development/feature-matrix.md).

## Package layout

| Module | Role |
|---|---|
| `finrep.config` | `finrep.toml` loader, fiscal-period helpers, rule R7 |
| `finrep.ledger` | generic ledger adapter → `fact_cost` actuals and encumbrances |
| `finrep.ua_analytics` | the raw UA Analytics reports → the generic `Ledger`, with checks UA0–UA2, BAL1, R9, CHK25–CHK27, FA1/CHK24, PRIV |
| `finrep.workbook`, `finrep.actuals`, `finrep.build`, `finrep.checks` | the University of Arizona workbook adapter and its checks (unchanged by the generic pipeline) |
| `finrep.pdmbom` | the pdmbomgen bridge: hardware cost model, R6, remaining-to-complete |
| `finrep.forecast` | labor, non-labor and indirect estimate-to-complete; baseline and change rows |
| `finrep.risk` | Monte Carlo on the EAC: labor by WBS element and hardware by spec, pdmbomgen's conventions ([Cost risk](cost-risk.md)) |
| `finrep.history` | the report history: one snapshot per report month, the EAC trend and the bridge from the report before ([Report history](history.md)) |
| `finrep.reserve` | the reserve against the open liens and threats, check CHK34 ([Reserve, liens and threats](reserve.md)) |
| `finrep.model` | assembly, WBS roll-up, the NF 533 column arithmetic, variances |
| `finrep.tables`, `finrep.figures` | T1–T8 and F1–F21 as pure functions |
| `finrep.controls` | checks with receipts for the generic pipeline |
| `finrep.project` | `finrep build -c` / `finrep report -c` drivers, provenance, WBS dictionary |
| `finrep/notebooks/` | the three ledger reports, package data named by `[notebooks]` |
| `finrep.validate`, `finrep.privacy`, `finrep.periods`, `finrep.snapshots`, `finrep.seeds` | shared pieces |

## Reading order

[Installation](installation.md) → [Getting started](getting-started.md) → [The data model](data-model.md) → the topic pages
→ [Worked example](example-carruthers.md).
