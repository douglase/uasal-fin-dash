# `finrep.report`

`finrep report`: execute the notebook on out/ and export offline HTML (plan M7).

## Functions

| Function | Summary |
|---|---|
| [`render`](#render) | Execute the UA workbook report notebook and write it as offline HTML. |

## Module constants

- `ROOT` = `PosixPath('<repo>')`
- `NB` = `PosixPath('<repo>/notebooks/ua_workbook_report.ipynb')`

### render

```python
finrep.report.render(out_dir: 'str | Path | None' = None, kernel: 'str' = 'python3') -> 'Path'
```

Execute the UA workbook report notebook and write it as offline HTML.

**Parameters**

- **out_dir** (*str or Path, optional*): Where `ua_workbook_report.html` is written (default `out/`).
- **kernel** (*str*): Jupyter kernel name.

**Returns**

- **Path**: The HTML file written.
