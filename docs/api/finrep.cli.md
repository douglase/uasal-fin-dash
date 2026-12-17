# `finrep.cli`

`finrep` command line.

Two pipelines share one command:

* **UA Analytics monthly workbooks** (unchanged): `finrep init-inputs`, `finrep build`,
  `finrep report` with no `-c` read `data/raw/*.xlsx` exactly as before.
* **Generic ledger projects**: the same verbs with `-c path/to/finrep.toml` run
  `finrep.project` on that project, plus `finrep check -c` (load and validate only) and
  `finrep wbs-doc -c` (the generated WBS dictionary).

## Functions

| Function | Summary |
|---|---|
| [`main`](#main) | Run the `finrep` command line; return the exit status. |

### main

```python
finrep.cli.main(argv=None) -> 'int'
```

Run the `finrep` command line; return the exit status.
