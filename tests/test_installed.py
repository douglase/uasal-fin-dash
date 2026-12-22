# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""finrep as an installed library outside any checkout, as a data repository's CI runs it.

The data-repository template (``template-data-repo/``) is checked here too: its CI file, and a
build
of the template itself, with a synthetic month of UA Analytics downloads, by the installed copy.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from finrep.config import BUILTIN_NOTEBOOKS

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "template-data-repo"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """finrep pip-installed (no dependencies) into a private folder, from a copy of the source."""
    tmp = tmp_path_factory.mktemp("installed")
    src = tmp / "src"
    shutil.copytree(ROOT / "finrep", src / "finrep", ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy(ROOT / name, src / name)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--quiet",
            "--no-deps",
            "--target",
            str(tmp / "site"),
            str(src),
        ],
        check=True,
    )  # pip fetches setuptools for the build, as a data repository's CI does
    return tmp / "site"


def finrep(site, *args, cwd):
    """Run a command with the installed copy first on the path (ahead of any editable install)."""
    env = {**os.environ, "PYTHONPATH": str(site)}
    return subprocess.run(
        [sys.executable, *args], cwd=cwd, env=env, capture_output=True, text=True
    )


def test_the_installed_copy_carries_the_reports(site):
    shipped = sorted(p.stem for p in (site / "finrep" / "notebooks").glob("*.ipynb"))
    assert shipped == sorted(BUILTIN_NOTEBOOKS)


def test_builds_and_reports_outside_the_checkout(site, tmp_path):
    proj = tmp_path / "project"
    shutil.copytree(
        ROOT / "examples" / "carruthers", proj, ignore=shutil.ignore_patterns("out", ".salt")
    )
    where = finrep(
        site, "-c", "import finrep; print(finrep.__file__, finrep.__version__)", cwd=proj
    )
    assert where.stdout.split() == [str(site / "finrep" / "__init__.py"), VERSION]

    r = finrep(site, "-m", "finrep.cli", "build", "-c", "finrep.toml", "--quiet", cwd=proj)
    assert r.returncode == 0, r.stdout + r.stderr
    meta = json.load(open(proj / "out" / "meta.json"))
    assert (meta["finrep_version"], meta["git_commit"], meta["data_commit"]) == (
        VERSION,
        "unknown",
        "",
    )
    assert f"finrep {VERSION} `unknown`" in (proj / "out" / "checks.md").read_text()

    r = finrep(
        site, "-m", "finrep.cli", "report", "-c", "finrep.toml", "--only", "expenses", cwd=proj
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Recent expenses" in (proj / "out" / "ledger_expense_summary.html").read_text()


def test_a_git_install_reports_the_commit_pip_recorded(site, tmp_path):
    """``pip install "finrep @ git+..."`` records the commit in direct_url.json (PEP 610)."""
    direct = next(site.glob("finrep-*.dist-info")) / "direct_url.json"
    saved = direct.read_text()
    direct.write_text(
        json.dumps(
            {
                "url": "https://github.com/douglase/uasal-fin-dash.git",
                "vcs_info": {
                    "vcs": "git",
                    "requested_revision": "main",
                    "commit_id": "0123456789abcdef",
                },
            }
        )
    )
    try:
        r = finrep(
            site,
            "-c",
            "from finrep.project import code_version; print(*code_version())",
            cwd=tmp_path,
        )
    finally:
        direct.write_text(saved)
    assert r.stdout.split() == [VERSION, "0123456"]


# ---------------------------------------------------------------- the data-repository template


def test_template_ci_builds_reports_for_members_only():
    import yaml

    ci = yaml.safe_load((TEMPLATE / ".gitlab-ci.yml").read_text())
    job = ci["reports"]
    assert job["script"] == ["bash scripts/build_reports.sh finrep.toml out"]
    assert (
        "pip install --quiet --root-user-action=ignore -r requirements.txt" in job["before_script"]
    )
    assert any(
        "FINREP_SALT" in line and "exit 1" in line for line in job["before_script"]
    )  # no silent random salt
    assert job["artifacts"]["paths"] == ["out/"] and job["artifacts"]["access"] == "developer"
    assert job["artifacts"]["when"] == "always"  # a failed build still leaves checks.md
    pages = ci["pages"]
    assert [r["if"] for r in pages["rules"]] == [
        '$PUBLISH_PAGES == "1" && $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH'
    ]
    assert not any(
        "fact_cost" in line for line in pages["script"]
    )  # person-keyed rows never published
    req = [
        line
        for line in (TEMPLATE / "requirements.txt").read_text().splitlines()
        if line and not line.startswith("#")
    ]
    assert req == ["finrep[pdmbomgen] @ git+https://github.com/douglase/uasal-fin-dash.git@main"]
    ignored = (TEMPLATE / ".gitignore").read_text().splitlines()
    assert {"out/", "data/.salt", "budget-src/", "vault-src/"} <= set(ignored)


def test_template_object_codes_are_the_ua_seed():
    assert (TEMPLATE / "object_codes.csv").read_bytes() == (
        ROOT / "inputs" / "seeds" / "object_codes.csv"
    ).read_bytes()


def test_template_builds_and_reports_with_the_installed_copy(site, tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "tests"))
    import ua_synth as S

    repo = tmp_path / "data-repo"
    shutil.copytree(TEMPLATE, repo)
    S.write_month(repo / "ua" / "2026-10", 4)  # FY2027 P4 = October 2026, the template's as_of
    monkeypatch.setenv("FINREP_SALT", "template-test")  # the CI/CD variable
    for command in ("build", "report"):
        r = finrep(site, "-m", "finrep.cli", command, "-c", "finrep.toml", cwd=repo)
        assert r.returncode == 0, r.stdout + r.stderr
    assert sorted(p.name for p in (repo / "out").glob("*.html")) == sorted(
        f"{n}.html" for n in BUILTIN_NOTEBOOKS
    )
    chk = json.load(open(repo / "out" / "checks.json"))
    status = {c["rule"]: c["status"] for c in chk["checks"]}
    assert (status["UA1"], status["BAL1"], status["R2"], status["R9"]) == ("PASS",) * 4
    assert not (repo / "data" / ".salt").exists()  # the CI variable, not a file, keyed the people


def test_build_script_clones_the_budget_repository_and_builds(site, tmp_path, monkeypatch):
    """scripts/build_reports.sh fills budget/ from BUDGET_REPO_URL and runs both steps.

    BUDGET_REPO_URL names a pdmbomgen budget repository.
    """
    proj = tmp_path / "project"
    shutil.copytree(
        ROOT / "examples" / "carruthers", proj, ignore=shutil.ignore_patterns("out", ".salt")
    )
    shutil.copytree(TEMPLATE / "scripts", proj / "scripts")
    budget_repo = (
        tmp_path / "budget-repo"
    )  # the example's own tables, as a bare-bones budget repository
    shutil.copytree(proj / "budget", budget_repo)
    shutil.rmtree(proj / "budget")

    def git(*a):
        return subprocess.run(
            ["git", "-C", str(budget_repo), *a], capture_output=True, text=True, check=True
        )

    git("init", "-q")
    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "budget")
    monkeypatch.setenv("FINREP_SALT", "script-test")
    monkeypatch.setenv("BUDGET_REPO_URL", str(budget_repo))
    # the BOM comes from a vault repo in CI; here the budget repo holds it too
    monkeypatch.setenv("VAULT_REPO_URL", str(budget_repo))
    monkeypatch.setenv("VAULT_BOM_PATH", "fuvc_pdmout.csv")
    monkeypatch.setenv("FINREP", f"{sys.executable} -m finrep.cli")
    monkeypatch.setenv("PYTHONPATH", str(site))
    r = subprocess.run(
        ["bash", "scripts/build_reports.sh", "finrep.toml", "out"],
        cwd=proj,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert (
        r.stdout.startswith("compiler: finrep ")
        and "hardware budget:" in r.stdout
        and "BOM export:" in r.stdout
    )
    assert sorted(p.name for p in (proj / "budget").iterdir()) == [
        "bomgen.toml",
        "costs.csv",
        "fuvc_pdmout.csv",
        "specs.csv",
    ]
    assert (proj / "out" / "ledger_risk_report.html").exists() and not (
        proj / "data" / ".salt"
    ).exists()


def test_build_script_commits_the_months_history_from_the_default_branch(tmp_path, monkeypatch):
    """scripts/build_reports.sh keeps ``[paths] history`` with the artifacts and commits it back.

    A stand-in for ``finrep`` writes the files a build and a report would; the repository's
    GitLab URL is rewritten to a local bare repository.
    """
    proj, remote = tmp_path / "project", tmp_path / "data-repo.git"
    shutil.copytree(TEMPLATE / "scripts", proj / "scripts")
    (proj / "finrep.toml").write_text('[paths]\nhistory = "kept"\n')
    (proj / ".gitignore").write_text("out/\n")
    stub = tmp_path / "finrep"
    stub.write_text(
        "#!/bin/sh\n"
        '[ "$1" = build ] && mkdir -p kept && echo "$SNAPSHOT" > kept/2026-11.csv\n'
        '[ "$1" = report ] && mkdir -p out && touch out/r.html out/checks.md\n'
        "exit 0\n"
    )
    stub.chmod(0o755)

    def git(where, *a):
        return subprocess.run(
            ["git", "-C", str(where), *a], capture_output=True, text=True, check=True
        ).stdout

    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    git(proj, "init", "-q", "-b", "main")
    git(proj, "add", "-A")
    git(proj, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "data")
    git(proj, "push", "-q", str(remote), "main")
    for key, value in {
        "FINREP": str(stub),
        "FINREP_SALT": "x",
        "SNAPSHOT": "november",
        "HISTORY_PUSH_TOKEN": "tok",
        "CI_SERVER_HOST": "gitlab.test",
        "CI_PROJECT_PATH": "group/data",
        "CI_DEFAULT_BRANCH": "main",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": f"url.{remote}.insteadOf",
        "GIT_CONFIG_VALUE_0": "https://finrep:tok@gitlab.test/group/data.git",
    }.items():
        monkeypatch.setenv(key, value)

    def run():
        r = subprocess.run(
            ["bash", "scripts/build_reports.sh"], cwd=proj, capture_output=True, text=True
        )
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout

    # a merge request (no branch variable): kept with the artifacts, not committed
    assert "kept/ changed and was NOT committed" in run()
    assert (proj / "out" / "history" / "2026-11.csv").read_text() == "november\n"
    assert git(remote, "log", "--format=%s", "main").splitlines() == ["data"]
    # the default branch: the month's file, and nothing else, is committed back
    monkeypatch.setenv("CI_COMMIT_BRANCH", "main")
    assert "report history: committed kept/ to main" in run()
    log = git(remote, "log", "-1", "--format=%s", "--name-only", "main").split("\n")
    assert log[0].startswith("Report history") and "[skip ci]" in log[0]
    assert [x for x in log[1:] if x] == ["kept/2026-11.csv"]
    assert "report history: kept/ is as committed" in run()  # an unchanged rebuild
