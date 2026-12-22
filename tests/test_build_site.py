# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Site assembly keeps output paths valid across working-directory changes."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("absolute", [False, True])
def test_build_site_output_path(tmp_path, absolute):
    repo = tmp_path / "repo"
    scripts = repo / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(ROOT / "scripts" / "build_site.sh", scripts)
    (repo / "docs").mkdir()
    for name in ("CHANGES.md", "LICENSE"):
        (repo / name).write_text("example\n")
    example = repo / "examples" / "carruthers"
    (example / "budget").mkdir(parents=True)
    (example / "out" / "tables").mkdir(parents=True)
    for name in (
        "ledger_cost_report.html",
        "ledger_budget_report.html",
        "ledger_expense_summary.html",
        "ledger_risk_report.html",
        "checks.md",
        "WBS_DICTIONARY.md",
        "meta.json",
    ):
        (example / "out" / name).write_text("example\n")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for command in ("python3", "finrep"):
        executable = bin_dir / command
        executable.write_text("#!/usr/bin/env bash\nexit 0\n")
        executable.chmod(0o755)
    bomgen = bin_dir / "bomgen"
    bomgen.write_text(
        "#!/usr/bin/env bash\n"
        "set -eu\n"
        "while [[ $# -gt 0 ]]; do\n"
        '  if [[ "$1" == "-o" ]]; then outdir=$2; shift; fi\n'
        "  shift\n"
        "done\n"
        'mkdir -p "$outdir"\n'
        'printf "BOM\\n" > "$outdir/fuvc_pdmout_BOM.html"\n'
        'printf "Dashboard\\n" > "$outdir/fuvc_pdmout_Dashboard.html"\n'
        'printf "bomgen completed\\n"\n'
    )
    bomgen.chmod(0o755)

    out = repo / "site output"
    result = subprocess.run(
        ["bash", str(scripts / "build_site.sh"), str(out) if absolute else out.name],
        cwd=repo,
        env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    budget = out / "example" / "budget"
    assert (budget / "bomgen_build.log").read_text() == "bomgen completed\n"
    assert (budget / "index.html").read_text() == "BOM\n"
    assert (budget / "dashboard.html").read_text() == "Dashboard\n"
    assert not (example / "budget" / out.name).exists()
    assert not (out / "example" / "fact_cost.csv").exists()
