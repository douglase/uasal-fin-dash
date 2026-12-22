# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""``finrep`` command line.

Two pipelines share one command:

* **UA Analytics monthly workbooks** (unchanged): ``finrep init-inputs``, ``finrep build``,
  ``finrep report`` with no ``-c`` read ``data/raw/*.xlsx`` exactly as before.
* **Generic ledger projects**: the same verbs with ``-c path/to/finrep.toml`` run
  :mod:`finrep.project` on that project, plus ``finrep check -c`` (load and validate only) and
  ``finrep wbs-doc -c`` (the generated WBS dictionary).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _parser() -> argparse.ArgumentParser:
    """Build the ``finrep`` argument parser with its five subcommands."""
    ap = argparse.ArgumentParser(
        prog="finrep", description="NF 533-traceable financial reporting for instrument projects"
    )
    from finrep import __version__
    from finrep.project import code_version

    ap.add_argument(
        "--version", action="version", version=f"finrep {__version__} ({code_version()[1]})"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    p0 = sub.add_parser(
        "init-inputs",
        help="build the UA control workbook (inputs/report_inputs.xlsx) from the seeds",
    )
    p0.add_argument(
        "--inputs",
        default=None,
        metavar="DIR",
        help="folder holding seeds/ (accounts, wbs, splits, object codes) and waivers.csv "
        "(default: inputs/ in the checkout)",
    )
    p = sub.add_parser(
        "build",
        help="ingest -> out/fact_cost.csv + checks (UA workbooks in data/raw, or -c for a ledger "
        "project)",
    )
    p.add_argument(
        "raw_dir",
        nargs="?",
        default=None,
        help="UA mode: directory of monthly workbooks (default data/raw)",
    )
    p.add_argument("-c", "--config", default=None, help="ledger mode: a project's finrep.toml")
    p.add_argument("--out", default=None, help="UA mode: output directory (default out)")
    p.add_argument(
        "--inputs",
        default=None,
        metavar="DIR",
        help="UA mode: folder holding seeds/ and waivers.csv (default: inputs/ in the checkout; a "
        "project keeps "
        "its own copy in its data repository)",
    )
    p.add_argument("--fa-rate", type=float, default=0.1111, help="UA mode: F&A rate")
    p.add_argument("--quiet", action="store_true")
    p.add_argument(
        "--waivers",
        action="store_true",
        help="apply waivers.csv and require a waiver for every waivable failure (default: off; "
        "ledger mode also reads [checks] waivers from finrep.toml)",
    )
    p.add_argument(
        "--explain-wbs",
        action="append",
        default=None,
        metavar="CODE",
        help="ledger mode: list every row on this WBS element and below it, by account and how it "
        "got "
        "there (repeatable; to standard error)",
    )
    p.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="ledger mode: print each build step's diagnostics to stderr (counts and id formats, "
        "never names or Employee Ids)",
    )
    p = sub.add_parser("report", help="execute the notebook(s) on out/ and export offline HTML")
    p.add_argument("-c", "--config", default=None)
    p.add_argument("--out", default=None)
    p.add_argument(
        "--only", nargs="*", default=None, help="ledger mode: notebook keys from [notebooks]"
    )
    p = sub.add_parser(
        "check", help="load a ledger project and report R7/R10 issues without building"
    )
    p.add_argument("-c", "--config", required=True)
    p = sub.add_parser("wbs-doc", help="write out/WBS_DICTIONARY.md for a ledger project")
    p.add_argument("-c", "--config", required=True)
    return ap


def _cmd_init_inputs(a: argparse.Namespace) -> int:
    """Run ``finrep init-inputs``: build the UA control workbook from the seeds."""
    from finrep.init_inputs import main as init

    try:
        print(init(inputs=a.inputs))
    except FileNotFoundError as e:
        return _missing_input(e)
    return 0


def _cmd_build(a: argparse.Namespace) -> int:
    """Run ``finrep build``: the ledger pipeline with ``-c``, the UA workbook pipeline without."""
    if a.config:
        from finrep.config import ConfigError
        from finrep.project import build

        try:
            return build(
                a.config,
                quiet=a.quiet,
                waivers=True if a.waivers else None,
                verbose=a.verbose,
                explain_wbs=a.explain_wbs,
            )
        except ConfigError as e:
            print(f"finrep build: {a.config} has problems, nothing was built:\n{e}")
            return 2
    from finrep.build import ROOT, build as ua_build

    try:
        return ua_build(
            a.raw_dir or ROOT / "data" / "raw",
            a.out or ROOT / "out",
            fa_rate=a.fa_rate,
            quiet=a.quiet,
            waivers=a.waivers,
            inputs=a.inputs,
        )
    except FileNotFoundError as e:
        if "inputs" not in Path(e.filename or "").parts:
            raise
        return _missing_input(e)


def _cmd_report(a: argparse.Namespace) -> int:
    """Run ``finrep report``: execute the notebooks on ``out/`` and export offline HTML."""
    if a.config:
        from finrep.project import StaleBuild, render

        try:
            for path in render(a.config, which=a.only):
                print(f"wrote {path}")
        except StaleBuild as e:
            print(f"finrep report: {e}")
            return 2
        except ModuleNotFoundError as e:
            print(
                f"finrep report needs "
                f"{e.name}, which is not installed for {sys.executable}. From the repository "
                f"folder run:\n  "
                f"{sys.executable} -m pip install -e .\nor, in a project's data repository:\n"
                f"  {sys.executable} -m pip install -r requirements.txt"
            )
            return 2
        return 0
    from finrep.report import render as ua_render

    print(f"wrote {ua_render(a.out)}")
    return 0


def _cmd_check(a: argparse.Namespace) -> int:
    """Run ``finrep check``: load a ledger project and validate it without building."""
    from finrep.config import ConfigError, load_project

    try:
        p = load_project(a.config)
    except ConfigError as e:
        print(e)
        return 2
    w = p.table("wbs")
    print(
        f"{p.short}: OK · "
        f"{len(w)} WBS elements, {(w.chargeable == 'Y').sum()} chargeable · "
        f"as of {p.as_of_label}"
    )
    return 0


def _cmd_wbs_doc(a: argparse.Namespace) -> int:
    """Run ``finrep wbs-doc``: write ``out/WBS_DICTIONARY.md`` for a ledger project."""
    from finrep.project import wbs_dictionary

    print(f"wrote {wbs_dictionary(a.config)}")
    return 0


_COMMANDS = {
    "init-inputs": _cmd_init_inputs,
    "build": _cmd_build,
    "report": _cmd_report,
    "check": _cmd_check,
    "wbs-doc": _cmd_wbs_doc,
}


def main(argv=None) -> int:
    """Run the ``finrep`` command line; return the exit status."""
    a = _parser().parse_args(argv)
    cmd = _COMMANDS.get(a.cmd)
    return cmd(a) if cmd else 1


def _missing_input(e: FileNotFoundError) -> int:
    """Say where the UA workbook pipeline's project inputs come from when they are missing."""
    print(
        f"{e.filename} is missing. The UA workbook pipeline reads the project's own inputs "
        f"(inputs/seeds/accounts.csv, "
        "wbs.csv, splits.csv and inputs/waivers.csv), which are kept with the project's data, not "
        "in the public "
        "code repository: copy them into this checkout's inputs/ folder."
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
