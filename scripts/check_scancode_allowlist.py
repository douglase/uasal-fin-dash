#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Fail CI if scancode-toolkit detects a license outside the allowlist.

Reads a scancode JSON report (the ``--json-pp`` output) and walks every file's
``license_detections``. Each detection's ``license_expression`` is split into its license keys
(the AND/OR/WITH operators and parentheses removed) and every key is checked against
:data:`ALLOWED`. Any other key fails the script, with a report of where it was found.

Everything in this repository is MIT: finrep's own code and the vendored docsify and Prism files
under ``docs/vendor/`` (see ``docs/development/license.md`` for the audit). A hit outside the
allowlist means a new vendored file or pasted code needs a license review before it is merged.

Usage: ``python scripts/check_scancode_allowlist.py <scancode.json or a folder holding it>``.
Exit code 0 when every detection is allowed, 1 on a finding, 2 on a usage error.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

#: ScanCode license keys accepted in this repository, each with its reason. Add a key here, with
#: a reason, when a legitimate detection fails the build, and record it in
#: ``docs/development/license.md``.
ALLOWED: dict[str, str] = {
    "mit": "finrep's own code (LICENSE, the SPDX headers) and the vendored docsify 4.13.1 and "
    "Prism 1.29.0 files (docs/vendor/LICENSE-docsify.txt, LICENSE-prism.txt).",
}

OPERATORS = {"and", "or", "with"}
_TOKEN_RE = re.compile(r"[\s()]+")


def license_keys(expression: str) -> set[str]:
    """Return the license keys of a scancode license expression, operators removed."""
    return {t for t in _TOKEN_RE.split(expression.lower()) if t and t not in OPERATORS}


def find_json(path: Path) -> Path:
    """Return ``path`` if it is a file, else the scancode report found under that folder."""
    if path.is_file():
        return path
    if path.is_dir():
        for p in sorted(path.rglob("*.json")):
            try:
                if json.loads(p.read_text()).get("headers") is not None:
                    return p
            except (json.JSONDecodeError, OSError, AttributeError):
                continue
        raise SystemExit(f"No scancode JSON report found under {path}")
    raise SystemExit(f"Not found: {path}")


def findings(report: dict) -> tuple[int, list[tuple[str, str, str]]]:
    """Return the number of files scanned and each ``(path, expression, key)`` not allowed."""
    bad, scanned = [], 0
    for f in report.get("files", []):
        if f.get("type") != "file":
            continue
        scanned += 1
        for detection in f.get("license_detections") or []:
            expression = detection.get("license_expression") or ""
            for key in sorted(license_keys(expression)):
                if key not in ALLOWED:
                    bad.append((f["path"], expression, key))
    return scanned, bad


def main(argv: list[str]) -> int:
    """Check the report named on the command line; return the exit code."""
    if len(argv) != 2:
        print("usage: check_scancode_allowlist.py <scancode.json or folder>", file=sys.stderr)
        return 2
    scanned, bad = findings(json.loads(find_json(Path(argv[1])).read_text()))
    if not scanned:
        print("FAIL: the report lists no files; was the scan run on the repository?")
        return 1
    if not bad:
        print(
            f"OK: scanned {scanned} files; every detected license is in the allowlist "
            f"({len(ALLOWED)} key(s))."
        )
        return 0
    print(f"FAIL: {len(bad)} detection(s) outside the allowlist:")
    for path, expression, key in bad:
        print(f"  {path}\n    expression: {expression}\n    key not allowed: {key!r}")
    print(
        "\nIf a finding is legitimate, add its key to ALLOWED in "
        "scripts/check_scancode_allowlist.py with a reason, and record it in "
        "docs/development/license.md.\nIf it comes from generated content that should not be "
        "scanned, add an --ignore pattern to .github/workflows/scancode.yml."
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
