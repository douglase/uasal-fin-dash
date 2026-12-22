#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Render finrep's numpydoc docstrings to Markdown for the docsify site (``automodapi`` stand-in).

Astropy documents every public module with ``sphinx-automodapi``: a module page with the module
docstring, a summary table of functions and classes, and one entry per object rendered from its
numpydoc docstring. This script produces the same shape as Markdown under ``docs/api/``, so the
docsify site carries a full API reference without a Sphinx build. Private names (leading ``_``) and
re-exports are skipped. Run: ``python3 tools/build_api_docs.py [OUTDIR]`` (default ``docs/api``).
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import re
import sys
from pathlib import Path

import finrep

ROOT = Path(__file__).resolve().parents[1]
SECTIONS = [
    "Parameters",
    "Returns",
    "Yields",
    "Raises",
    "Attributes",
    "Notes",
    "References",
    "See Also",
    "Examples",
]


def parse_numpydoc(doc: str) -> tuple[str, dict[str, str]]:
    """Split a numpydoc docstring into (summary/extended text, {section: body})."""
    lines = inspect.cleandoc(doc or "").splitlines()
    body, sections, cur = [], {}, None
    i = 0
    while i < len(lines):
        line = lines[i]
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if line.strip() in SECTIONS and re.fullmatch(r"-{3,}", nxt.strip() or "x"):
            cur = line.strip()
            sections[cur] = []
            i += 2
            continue
        (sections[cur] if cur else body).append(line)
        i += 1
    return "\n".join(body).strip(), {k: "\n".join(v).strip() for k, v in sections.items()}


def rst_to_md(text: str) -> str:
    """Convert the handful of reST constructs the docstrings use to Markdown."""
    # simple-table (==== rows) -> markdown table, on the raw text so column spans stay aligned
    out, lines, i = [], text.splitlines(), 0
    while i < len(lines):
        if re.fullmatch(r"\s*=+(\s+=+)+\s*", lines[i]):
            rule = lines[i]
            spans = [(m.start(), m.end()) for m in re.finditer(r"=+", rule)]
            rows, i, rules = [], i + 1, 1
            while i < len(lines):
                if re.fullmatch(r"\s*=+(\s+=+)+\s*", lines[i]):
                    rules += 1
                    i += 1
                    if rules == 3 or (rules == 2 and (i >= len(lines) or not lines[i].strip())):
                        break
                    rows.append(None)  # header separator
                    continue
                rows.append(
                    [lines[i][a:b].strip() for a, b in spans[:-1]]
                    + [lines[i][spans[-1][0] :].strip()]
                )
                i += 1
            if None in rows:  # header row(s) above the separator
                k = rows.index(None)
                hdr, data = rows[0], rows[k + 1 :]
            else:  # no header: blank header cells
                hdr, data = [""] * len(spans), rows
            out.append("| " + " | ".join(hdr) + " |")
            out.append("|" + "---|" * len(hdr))
            for r in data:
                if r:
                    out.append("| " + " | ".join(r) + " |")
            continue
        out.append(lines[i])
        i += 1
    text = "\n".join(out)
    text = re.sub(
        r":(?:mod|func|class|attr|data|meth|obj):`~?([^`]+)`", lambda m: f"`{m.group(1)}`", text
    )
    return re.sub(r"``([^`]+)``", r"`\1`", text)


def render_params(body: str) -> str:
    """``name : type`` / indented description blocks -> a Markdown list."""
    items, cur = [], None
    for line in body.splitlines():
        if line and not line.startswith(" "):
            if cur:
                items.append(cur)
            name, _, typ = line.partition(" : ")
            cur = [f"- **{name.strip()}**" + (f" (*{typ.strip()}*)" if typ else ""), []]
        elif cur is not None:
            cur[1].append(line.strip())
    if cur:
        items.append(cur)
    return "\n".join(f"{h}: {' '.join(d).strip()}" if d else h for h, d in items)


def render_doc(doc: str) -> str:
    """Render a numpydoc docstring (sections become headings and lists) as Markdown."""
    text, secs = parse_numpydoc(doc)
    md = [rst_to_md(text)] if text else []
    for name in SECTIONS:
        if name not in secs:
            continue
        body = secs[name]
        md.append(f"\n**{name}**\n")
        if name in ("Parameters", "Returns", "Yields", "Raises", "Attributes"):
            md.append(render_params(rst_to_md(body)))
        elif name == "Examples":
            md.append("```python\n" + body + "\n```")
        else:
            md.append(rst_to_md(body))
    return "\n".join(md)


def _stable(o):
    """Sort sets (recursively, inside dicts/lists too): hash randomization would reorder them."""
    if isinstance(o, (set, frozenset)):
        return sorted((_stable(v) for v in o), key=str)
    if isinstance(o, dict):
        return {k: _stable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return type(o)(_stable(v) for v in o)
    return o


def portable(text: str) -> str:
    """Replace this checkout's absolute path with ``<repo>`` so pages are machine-independent."""
    return text.replace(str(ROOT), "<repo>")


def signature(obj) -> str:
    """Return ``name(params) -> return`` for a callable, or its name when inspection fails."""
    try:
        return portable(str(inspect.signature(obj)))
    except (TypeError, ValueError):
        return "(...)"


def module_page(mod) -> str:
    """Render one module's page: its docstring, a table of public names, then each entry."""
    name = mod.__name__
    lines = [f"# `{name}`", "", render_doc(mod.__doc__ or "_No module docstring._"), ""]
    funcs = [
        (n, o)
        for n, o in inspect.getmembers(mod, inspect.isfunction)
        if o.__module__ == name and not n.startswith("_")
    ]
    classes = [
        (n, o)
        for n, o in inspect.getmembers(mod, inspect.isclass)
        if o.__module__ == name and not n.startswith("_")
    ]
    consts = [
        (n, o)
        for n, o in vars(mod).items()
        if n.isupper()
        and not n.startswith("_")
        and not inspect.ismodule(o)
        and isinstance(o, (str, int, float, list, tuple, dict, set, frozenset, Path))
    ]
    if funcs:
        lines += ["## Functions", "", "| Function | Summary |", "|---|---|"]
        for n, o in funcs:
            summ = (
                (parse_numpydoc(o.__doc__ or "")[0].split("\n\n")[0] or "")
                .replace("\n", " ")
                .replace("|", "\\|")
            )
            lines.append(f"| [`{n}`](#{n.lower()}) | {rst_to_md(summ)} |")
        lines.append("")
    if classes:
        lines += ["## Classes", "", "| Class | Summary |", "|---|---|"]
        for n, o in classes:
            summ = (
                (parse_numpydoc(o.__doc__ or "")[0].split("\n\n")[0] or "")
                .replace("\n", " ")
                .replace("|", "\\|")
            )
            lines.append(f"| [`{n}`](#{n.lower()}) | {rst_to_md(summ)} |")
        lines.append("")
    if consts:
        lines += ["## Module constants", ""]
        for n, o in consts:
            r = portable(repr(_stable(o)))
            lines.append(f"- `{n}` = `{r if len(r) < 160 else r[:157] + '...'}`")
        lines.append("")
    for n, o in funcs:
        lines += [
            f"### {n}",
            "",
            f"```python\n{name}.{n}{signature(o)}\n```",
            "",
            render_doc(o.__doc__ or "_Undocumented._"),
            "",
        ]
    for n, o in classes:
        lines += [
            f"### {n}",
            "",
            f"```python\nclass {name}.{n}{signature(o)}\n```",
            "",
            render_doc(o.__doc__ or "_Undocumented._"),
            "",
        ]
        methods = [
            (mn, mo)
            for mn, mo in inspect.getmembers(o, inspect.isfunction)
            if not mn.startswith("_") and mo.__qualname__.startswith(o.__name__)
        ]
        props = [
            (mn, mo)
            for mn, mo in inspect.getmembers(o, lambda x: isinstance(x, property))
            if not mn.startswith("_")
        ]
        for mn, mo in methods:
            lines += [
                f"#### {n}.{mn}",
                "",
                f"```python\n{mn}{signature(mo)}\n```",
                "",
                render_doc(mo.__doc__ or ""),
                "",
            ]
        if props:
            lines += [f"#### Properties of {n}", ""]
            for mn, mo in props:
                d = inspect.cleandoc(mo.__doc__ or "").replace("\n", " ")
                lines.append(f"- `{mn}`" + (f": {rst_to_md(d)}" if d else ""))
            lines.append("")
    return "\n".join(lines)


def main(outdir: Path) -> list[Path]:
    """Write one page per ``finrep`` module plus the index into ``outdir``; return the paths."""
    outdir.mkdir(parents=True, exist_ok=True)
    written, index = (
        [],
        [
            "# API reference",
            "",
            "_Generated from the numpydoc docstrings by `tools/build_api_docs.py`; do not edit by "
            "hand. "
            "One page per module, in the layout of astropy's `automodapi`: module summary, "
            "function and "
            "class tables, then every public object with its signature and docstring._",
            "",
            "| Module | Purpose |",
            "|---|---|",
        ],
    )
    for info in sorted(pkgutil.iter_modules(finrep.__path__), key=lambda m: m.name):
        if info.name.startswith("_"):
            continue
        mod = importlib.import_module(f"finrep.{info.name}")
        page = outdir / f"finrep.{info.name}.md"
        page.write_text(module_page(mod))
        written.append(page)
        summ = (
            (parse_numpydoc(mod.__doc__ or "")[0].split("\n\n")[0] or "")
            .replace("\n", " ")
            .replace("|", "\\|")
        )
        index.append(f"| [`finrep.{info.name}`](finrep.{info.name}.md) | {rst_to_md(summ)} |")
    (outdir / "README.md").write_text("\n".join(index) + "\n")
    written.append(outdir / "README.md")
    return written


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "api"
    for p in main(out):
        print(f"wrote {p}")
