# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""The UA workbook pipeline end to end: ``finrep build RAW --out --inputs`` on synthetic data."""

import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from finrep import build as B
from finrep import cli

from .test_monthly_workbook import ADMIN, MAIN
from .test_monthly_workbook import pair as pair  # noqa: PLC0414  (re-exported fixture)

pytest.importorskip("openpyxl")

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "carruthers"


@pytest.fixture
def inputs(tmp_path):
    """A project's inputs folder: seeds/ for the synthetic exports and an empty waivers.csv."""
    seeds = tmp_path / "inputs" / "seeds"
    seeds.mkdir(parents=True)
    shutil.copy(ROOT / "inputs" / "seeds" / "object_codes.csv", seeds)
    shutil.copy(EXAMPLE / "wbs.csv", seeds)
    (seeds / "accounts.csv").write_text(
        "account,sub_account,contract,product,default_wbs,fund_source,in_scope,note\n"
        f"{MAIN},,AWARD-1,INSTRUMENT,5.1.1.1,Sponsor,True,main\n"
        f"{ADMIN},,AWARD-1,INSTRUMENT,1,Sponsor,True,admin\n"
    )
    (seeds / "splits.csv").write_text(
        "split_id,wbs,pct,note\nS-50,5.1.1.1,50,\nS-50,5.1.1.2,50,\n"
    )
    (tmp_path / "inputs" / "waivers.csv").write_text(
        "check_id,reason,evidence,proposed_by,proposed_on,approved_by,approved_on\n"
    )
    return tmp_path / "inputs"


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Point the module's checkout root (salt, team_map, git) at a scratch folder."""
    monkeypatch.setattr(B, "ROOT", tmp_path / "checkout")
    monkeypatch.delenv("FINREP_SALT", raising=False)
    return tmp_path / "checkout"


def test_build_writes_fact_cost_checks_and_meta(pair, inputs, sandbox, tmp_path):
    may, jun = pair
    raw = may.parent
    out = tmp_path / "out"
    rc = B.build(raw, out, quiet=True, inputs=inputs)
    assert rc in (0, 2)
    fc = pd.read_csv(out / "fact_cost.csv", dtype=str)
    assert {"account", "wbs", "eoc", "person_key"} <= set(fc.columns)
    keys = fc["person_key"].dropna()
    assert len(keys) and keys.str.startswith("p_").all()  # salted keys, never Employee Ids
    assert "NAME" not in (out / "fact_cost.csv").read_text()
    chk = json.load(open(out / "checks.json"))
    ids = {c["check_id"] for c in chk["checks"]}
    assert {"RAW", "PRIV", "CHK08"} <= ids
    meta = chk["meta"]
    assert meta["hard_fail"] == (rc == 2) and meta["waivers_enabled"] is False
    assert (out / "checks.md").exists() and (out / "controls.csv").exists()
    # the salt was created under the sandboxed checkout, never in the repository
    assert (sandbox / "data" / ".finrep_salt").exists()
    # the team_map template names people only by their salted key
    tmpl = pd.read_csv(sandbox / "data" / "team_map_template.csv", dtype=str)
    assert {"emplid", "team", "wbs"} <= set(tmpl.columns) and "NAME" not in tmpl.to_csv()
    md = (out / "checks.md").read_text()
    assert "RAW" in md and "PRIV" in md


def test_build_with_a_team_map_and_waivers(pair, inputs, sandbox, tmp_path):
    may, _ = pair
    out = tmp_path / "out"
    assert B.build(may.parent, out, quiet=True, inputs=inputs) in (0, 2)
    tmpl = pd.read_csv(sandbox / "data" / "team_map_template.csv", dtype=str)
    # fill the template in as a project would: every person on one team and WBS
    tmpl["team"], tmpl["wbs"] = "Science", "5.1.1.2"
    tmpl.to_csv(sandbox / "data" / "team_map.csv", index=False)
    rc = B.build(may.parent, out, quiet=True, waivers=True, inputs=inputs)
    assert rc in (0, 2)
    meta = json.load(open(out / "checks.json"))["meta"]
    assert meta["waivers_enabled"] is True
    fc = pd.read_csv(out / "fact_cost.csv", dtype=str)
    assert (fc["wbs"] == "5.1.1.2").any()


def test_build_needs_exports(inputs, sandbox, tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(SystemExit, match="no .xlsx"):
        B.build(tmp_path / "empty", tmp_path / "out", quiet=True, inputs=inputs)


def test_cli_build_and_init_inputs(pair, inputs, sandbox, tmp_path, capsys):
    may, _ = pair
    rc = cli.main(
        [
            "build",
            str(may.parent),
            "--out",
            str(tmp_path / "o"),
            "--inputs",
            str(inputs),
            "--quiet",
        ]
    )
    assert rc in (0, 2) and (tmp_path / "o" / "fact_cost.csv").exists()
    rc = cli.main(["init-inputs", "--inputs", str(inputs)])
    assert rc == 0 and (inputs / "report_inputs.xlsx").exists()
    assert "report_inputs.xlsx" in capsys.readouterr().out


def test_cli_build_without_inputs_explains(pair, sandbox, tmp_path, capsys):
    may, _ = pair
    missing = tmp_path / "inputs"  # a project's inputs folder that does not exist
    rc = cli.main(
        ["build", str(may.parent), "--out", str(tmp_path / "o"), "--inputs", str(missing)]
    )
    assert rc == 2
    assert "inputs" in capsys.readouterr().out


def test_cli_version_and_check(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--version"])
    assert e.value.code == 0
    assert capsys.readouterr().out.startswith("finrep ")
    assert cli.main(["check", "-c", str(EXAMPLE / "finrep.toml")]) == 0
    assert "WBS elements" in capsys.readouterr().out


def test_ua_report_renders_offline_html(pair, inputs, sandbox, tmp_path):
    """``finrep report`` in UA mode executes the workbook notebook on out/ and writes HTML."""
    pytest.importorskip("nbclient")
    may, _ = pair
    out = tmp_path / "out"
    assert B.build(may.parent, out, quiet=True, inputs=inputs) in (0, 2)
    from finrep.report import render

    html = render(out)
    assert html.exists() and html.suffix == ".html"
    text = html.read_text()
    assert "<html" in text.lower() and "Traceback" not in text
