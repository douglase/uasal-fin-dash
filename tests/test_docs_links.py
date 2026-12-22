# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Every Markdown link in ``docs/`` resolves the way docsify resolves it (``relativePath: true``).

A page's links are relative to that page; the sidebar's and any ``/``-prefixed link are relative
to the site root. Links to the compiled example (``example/*.html``, ``':ignore'``) are raw hrefs
that docsify leaves alone and the browser resolves against ``index.html``, whatever the route, so
they must be written from the site root without a leading ``/`` (the site lives under a project
path such as ``/uasal-fin-dash/``) and are checked against the files that ``scripts/build_site.sh``
copies.
"""

import posixpath
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+'([^']*)')?\)")
SITE_FILES = {
    "example/ledger_cost_report.html",
    "example/ledger_budget_report.html",
    "example/ledger_expense_summary.html",
    "example/ledger_risk_report.html",
    "example/budget/dashboard.html",
    "example/budget/index.html",
    "example/checks.md",
    "example/WBS_DICTIONARY.md",
    "example/meta.json",
    "CHANGES.md",
    "LICENSE",
}


def _exists(route: str) -> bool:
    route = route.lstrip("/")
    if route in SITE_FILES:
        return True
    if route == "" or route.endswith("/"):
        return (DOCS / route / "README.md").exists()
    return (DOCS / route).exists() or (DOCS / (route + ".md")).exists()


def test_docs_links_resolve():
    bad = []
    for page in sorted(DOCS.rglob("*.md")):
        if "vendor" in page.parts:
            continue
        rel = page.relative_to(DOCS).as_posix()
        for href, opt in LINK.findall(page.read_text()):
            if href.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target = href.split("#")[0].split("?")[0]
            if opt == "ignore" or target.endswith(".html"):
                if target.startswith("/") or target.startswith("."):
                    bad.append(
                        (
                            rel,
                            href,
                            "raw link must be written from the site root with no leading / or ../",
                        )
                    )
                elif not _exists(target):
                    bad.append((rel, href, "no such published file"))
                continue
            base = (
                "" if (target.startswith("/") or rel == "_sidebar.md") else posixpath.dirname(rel)
            )
            route = posixpath.normpath(posixpath.join("/", base, target)) if target else "/" + rel
            if target.endswith("/"):
                route += "/"
            if rel == "_sidebar.md" and not target.startswith("/"):
                bad.append((rel, href, "sidebar links must start with /"))
            elif not _exists(route):
                bad.append((rel, href, f"resolves to {route}, which does not exist"))
    assert not bad, "\n".join(f"{p}: ({h}) {why}" for p, h, why in bad)
