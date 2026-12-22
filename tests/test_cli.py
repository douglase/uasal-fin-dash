# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""``finrep`` subcommands in ledger mode, in process (the UA mode is in test_ua_build.py)."""

import pytest

from finrep import cli

from .test_ledger_pipeline import example_toml


@pytest.fixture(scope="module")
def toml(tmp_path_factory):
    return example_toml(tmp_path_factory.mktemp("cli"))


def test_build_then_wbs_doc_and_report(toml, capsys):
    pytest.importorskip("nbclient")
    assert cli.main(["build", "-c", str(toml), "--quiet", "--explain-wbs", "5.1.1.1"]) == 0
    assert cli.main(["wbs-doc", "-c", str(toml)]) == 0
    assert "WBS_DICTIONARY.md" in capsys.readouterr().out
    assert cli.main(["report", "-c", str(toml), "--only", "expenses"]) == 0
    out = capsys.readouterr().out
    assert "wrote " in out and "ledger_expense_summary.html" in out
    html = (toml.parent / "ledger_expense_summary.html").read_text()
    assert "<nav" in html and "ledger_cost_report.html" in html  # the nav bar links every report


def test_build_refuses_bad_settings(tmp_path, capsys):
    bad = tmp_path / "finrep.toml"
    bad.write_text('[project]\nname = "x"\n')
    assert cli.main(["build", "-c", str(bad), "--quiet"]) == 2
    assert "has problems, nothing was built" in capsys.readouterr().out
    assert cli.main(["check", "-c", str(bad)]) == 2


def test_report_before_build_is_refused(tmp_path, capsys):
    toml = example_toml(tmp_path)
    assert cli.main(["report", "-c", str(toml)]) == 2
    assert "nothing built" in capsys.readouterr().out
