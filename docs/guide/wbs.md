# Work breakdown structure

The WBS is the project's own classification of its money: *what was it built for*. `wbs.csv` is both the structure and the
dictionary. Every chargeable line in `fact_cost` carries a leaf code; summary elements only ever receive sums.

## Structure

- **Level 1** `0`: the project.
- **Level 2**: the NASA standard space-flight elements 1–11 (NPR 7120.5 Figure H-2, NASA WBS Handbook Appendix C). Elements the
  project does not use are kept with `active = N` so the numbering stays standard: a NASA reader finds `5` Payload where they
  expect it.
- **Level 3** under `5`: one element per instrument.
- **Level 4** under an instrument: the MIL-STD-881 Appendix F payload elements in standard order (systems engineering,
  integration and test, and program management (SEIT/PM) with support equipment; structures and mechanisms; thermal;
  electrical power; pointing, command, and control interface; signal electronics; optical assembly; sensor; flight
  software; other). `mil881_ref` records the mapping even where the local numbering differs.
- **Level 5**: work packages, including separate leaves for contracted items so subcontract cost stays separable.

The Carruthers example (40 elements, 22 chargeable leaves) and the data-repository template's starter WBS both follow
this pattern.

## Columns

`wbs, parent, level, title, nasa_l2, mil881_ref, element_type, chargeable, report_in_t2, active, status, institution, cam, risk,
description, hw_deliverables, data_deliverables, basis`. The dictionary fields follow the LSST Camera WBS dictionary (LCA-125).

## Code format

Canonical codes carry no leading zeros (`5.1.7.1`; root `0`). Zero-padded inputs (`05.01.07.01`) and prefixed ones (`L05.01`)
are normalized on read by `finrep.validate.norm_code`:

```python
>>> from finrep.validate import norm_code
>>> norm_code("05.01.07.01")
'5.1.7.1'
```

Always read codes as text: Excel turns `5.10` into `5.1`; `finrep.validate.excel_ambiguous` flags the codes that would suffer.

## Rule R10

`finrep.validate.check_wbs` enforces, as hard errors:

| Sub-rule | Requirement |
|---|---|
| R10.1 | codes unique, well-formed, not Excel-ambiguous |
| R10.2 | every non-root parent exists and `level == parent.level + 1` |
| R10.3 | `chargeable == Y` ⇔ leaf ∧ not summary ∧ active |
| R10.4 | no active summary without an active child |
| R10.5 | an inactive element has no active descendants |
| R10.6 | enumerations valid (`element_type`, `status`, Y/N fields) |

and `finrep.checks.check_fact_wbs` (rule R4 for an unknown code, R10 for a known but non-chargeable one) that every
`fact_cost` row lands on a chargeable, active element.

## Reporting depth

`report_in_t2 = Y` marks the elements shown as rows in the WBS table (T2); leaves with `N` roll into the nearest reported
ancestor (`finrep.model.rollup`). This is NPR 9501.2 §2.5.4's selective depth: report where the risk is, not uniformly. Changing
the flags changes the number of rows but never a total (there is a test for that).

## The dictionary document

`finrep wbs-doc -c project/finrep.toml` writes `out/WBS_DICTIONARY.md`: an indented tree (● chargeable, `(inactive)`, `?` awaiting
confirmation) and one section per element in code order. It is regenerated, never hand-edited; see the
[example's WBS dictionary](../example/WBS_DICTIONARY.md).
