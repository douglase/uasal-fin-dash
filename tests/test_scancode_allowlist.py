# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""The license-scan allowlist checker (scripts/check_scancode_allowlist.py)."""

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_scancode_allowlist.py"
spec = importlib.util.spec_from_file_location("check_scancode_allowlist", SCRIPT)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)

HEADER = "# SPDX-License-Identifier: MIT"
HOLDER = "# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors"


def report(*files):
    return {
        "headers": [{}],
        "files": [{"path": "repo", "type": "directory"}]
        + [
            {"path": p, "type": "file", "license_detections": [{"license_expression": e}]}
            if e
            else {"path": p, "type": "file", "license_detections": []}
            for p, e in files
        ],
    }


def run(tmp_path, data, capsys):
    path = tmp_path / "scancode.json"
    path.write_text(json.dumps(data))
    code = checker.main(["check", str(path)])
    return code, capsys.readouterr().out


def test_expression_is_split_into_its_keys():
    assert checker.license_keys("(key-a AND key-b) OR mit") == {"key-a", "key-b", "mit"}
    assert checker.license_keys("key-c WITH key-d") == {"key-c", "key-d"}
    assert checker.license_keys("") == set()


def test_only_allowed_licenses_pass(tmp_path, capsys):
    code, out = run(tmp_path, report(("a.py", "mit"), ("data.csv", "")), capsys)
    assert code == 0 and out.startswith("OK: scanned 2 files")


def test_any_other_license_fails_and_is_named(tmp_path, capsys):
    data = report(("a.py", "mit"), ("vendor/x.js", "mit AND some-other-terms"))
    code, out = run(tmp_path, data, capsys)
    assert code == 1 and "1 detection(s) outside the allowlist" in out
    assert "vendor/x.js" in out and "'some-other-terms'" in out and "a.py" not in out


def test_an_empty_report_fails_and_a_missing_argument_is_a_usage_error(tmp_path, capsys):
    code, out = run(tmp_path, report(), capsys)
    assert code == 1 and "lists no files" in out
    assert checker.main(["check"]) == 2


def test_report_is_found_in_a_folder(tmp_path):
    (tmp_path / "other.json").write_text("[1, 2]")  # not a scancode report
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "scan.json").write_text(json.dumps(report(("a.py", "mit"))))
    assert checker.find_json(tmp_path).name == "scan.json"
    with pytest.raises(SystemExit, match="Not found"):
        checker.find_json(tmp_path / "missing")
    (tmp_path / "empty").mkdir()
    with pytest.raises(SystemExit, match="No scancode JSON report"):
        checker.find_json(tmp_path / "empty")


def test_every_source_file_carries_the_license_header():
    """Each tracked source file names its license and copyright holder in its first lines."""
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    source = [
        f
        for f in tracked
        if (f.endswith((".py", ".sh", ".yml")) or f == "pyproject.toml")
        and not f.startswith(("template-data-repo/", "docs/vendor/"))
    ]
    assert len(source) > 60
    missing = [
        f
        for f in source
        if HEADER not in (head := (ROOT / f).read_text().split("\n")[:4]) or HOLDER not in head
    ]
    assert not missing, missing


def test_vendored_files_have_their_license_texts():
    vendor = ROOT / "docs" / "vendor"
    assert "Docsify Contributors" in (vendor / "LICENSE-docsify.txt").read_text()
    assert "Lea Verou" in (vendor / "LICENSE-prism.txt").read_text()
