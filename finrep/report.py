# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""`finrep report`: execute the notebook on out/ and export offline HTML (plan M7)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NB = ROOT / "notebooks" / "ua_workbook_report.ipynb"


def render(out_dir: str | Path | None = None, kernel: str = "python3") -> Path:
    """Execute the UA workbook report notebook and write it as offline HTML.

    Parameters
    ----------
    out_dir : str or Path, optional
        Where ``ua_workbook_report.html`` is written (default ``out/``).
    kernel : str
        Jupyter kernel name.

    Returns
    -------
    Path
        The HTML file written.
    """
    import nbformat
    from nbclient import NotebookClient
    from nbconvert import HTMLExporter

    out_dir = Path(out_dir or ROOT / "out")
    nb = nbformat.read(NB, as_version=4)
    nb.cells[1].source = nb.cells[1].source.replace(
        'OUT = "../out"', f'OUT = "{out_dir.resolve().as_posix()}"'
    )
    NotebookClient(
        nb, timeout=600, kernel_name=kernel, resources={"metadata": {"path": str(NB.parent)}}
    ).execute()
    nbformat.write(nb, out_dir / "ua_workbook_report.executed.ipynb")
    exp = HTMLExporter(template_name="lab")
    exp.exclude_input = True
    exp.exclude_input_prompt = True
    exp.exclude_output_prompt = True
    html, _ = exp.from_notebook_node(nb)
    # offline and private: drop the template's CDN <script src=...> tags (require.js, MathJax)
    html = re.sub(r'<script[^>]*\ssrc="https?://[^"]+"[^>]*>\s*</script>', "", html)
    path = out_dir / "ua_workbook_report.html"
    path.write_text(html)
    return path
