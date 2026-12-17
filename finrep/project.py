"""Drive the generic pipeline: ``finrep build`` and ``finrep report`` with ``-c finrep.toml``.

:func:`build` reads a project (:mod:`finrep.config`), the ledger (:mod:`finrep.ledger`, or the raw
UA Analytics reports through :mod:`finrep.ua_analytics` when ``[project] adapter =
"ua_analytics"``) and the
pdmbomgen tables (:mod:`finrep.pdmbom`), adds the forecast and plan rows (:mod:`finrep.forecast`),
assembles ``fact_cost`` (:mod:`finrep.model`), runs the checks (:mod:`finrep.controls`) and writes
``out/``. :func:`render` executes the project's notebooks on ``out/`` and exports offline HTML.

Outputs under ``<project>/out/`` (git-ignored by default)

``fact_cost.csv``
    Every row, person-keyed labor included: **local only**.
``hardware.csv``
    T5 inputs per pdmbomgen spec.
``tables/T1.csv`` ... ``tables/T7_changes.csv``
    The report tables as CSV, for people who want the numbers without the notebook.
``checks.md`` / ``checks.json``
    Every check with its numbers (the receipts); safe to share (aggregates only).
``tables/history.csv``, ``tables/runway.csv``, ``tables/variance_by_month.csv``
    The headline numbers of every report in the history, cost against funding by month, and the
    cumulative variance per work element and month (F16, F18, F19).
``meta.json``
    Provenance: input hashes, as-of, finrep's version and commit (:func:`code_version`), the
    project repository's commit (:func:`data_commit`), pdmbomgen upstream commit, build time.

With ``[paths] history``, :func:`build` also writes the as-of month's snapshot into the project's
history folder, outside ``out/``, to be committed with the project's data (:mod:`finrep.history`).
"""

from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from finrep import controls as C
from finrep import diagnose as D
from finrep import forecast as F
from finrep import history as H
from finrep import pdmbom as B
from finrep import tables as T
from finrep.actuals import _salt, person_key
from finrep.config import NOTEBOOK_DIR, Project, load_project
from finrep.ledger import Ledger, build_fact_actuals, filter_accounts, read_ledger
from finrep.model import assemble, rollup

ROOT = Path(__file__).resolve().parents[1]


def _git(path: Path) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:
        return "unknown"


def code_version() -> tuple[str, str]:
    """Finrep's version and the commit of its code.

    Returns
    -------
    version : str
        The installed distribution's version, or ``"unknown"`` when finrep runs from a
        ``PYTHONPATH`` without being installed.
    commit : str
        A checkout's own ``git`` commit (``pip install -e .``); for a copy pip-installed from git
        (``finrep @ git+https://...``, as a data repository's CI does), the commit pip recorded
        in the distribution's ``direct_url.json`` (PEP 610); otherwise ``"unknown"``.
    """
    from importlib import metadata

    try:
        dist = metadata.distribution("finrep")
        version, direct = dist.version, json.loads(dist.read_text("direct_url.json") or "{}")
    except metadata.PackageNotFoundError:
        version, direct = "unknown", {}
    if (ROOT / ".git").exists():  # a checkout; never ask git about site-packages
        return version, _git(ROOT)
    return version, direct.get("vcs_info", {}).get("commit_id", "")[:7] or "unknown"


def data_commit(root: Path) -> str:
    """Return the commit of the repository holding the project.

    ``"<sha>"``, or ``"<sha> + uncommitted changes"`` when files under ``root`` differ from
    it; ``""`` outside git.
    """
    sha = _git(root)
    if sha == "unknown":
        return ""
    status = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain", "--", "."],
        capture_output=True,
        text=True,
    )
    return sha + (" + uncommitted changes" if status.stdout.strip() else "")


def _read_adapter(project: Project) -> tuple[Ledger, list]:
    """Read the ledger through the project's ``[project] adapter``, with that adapter's checks."""
    if project.adapter == "ua_analytics":
        from finrep.ua_analytics import read_ua_analytics

        return read_ua_analytics(project)
    return read_ledger(project), []


def read_accounting(project: Project) -> Ledger:
    """Return the accounting data as :func:`build` reads it.

    The project's adapter is applied first, then ``[filter] accounts``.

    Parameters
    ----------
    project : Project

    Returns
    -------
    Ledger
        Payroll rows carry the raw Employee Id in ``person_id`` (:func:`build` hashes it before
        anything is stored): for local tools such as ``tools/unmapped_staff.py``, never for output.
    """
    ledger, _ = _read_adapter(project)
    return (
        filter_accounts(ledger, project.filter_accounts)[0] if project.filter_accounts else ledger
    )


class _Forecast(NamedTuple):
    """The forecast and plan rows :func:`build` adds to the actuals, and what making them found."""

    labor: pd.DataFrame
    nonlabor: pd.DataFrame
    hardware: pd.DataFrame
    indirect: pd.DataFrame
    plan: pd.DataFrame
    changes: pd.DataFrame
    warnings: dict
    checks: list


def _hardware_model(project: Project) -> tuple[pd.DataFrame, dict]:
    """Read the pdmbomgen hardware model and reconcile it with bomgen's own total (R6)."""
    hw = B.hardware_model(project)
    bomgen_total = B.bomgen_api_total(project)
    if bomgen_total is None and project.has("bomgen_log"):
        bomgen_total = B.bomgen_log_total(project.path("bomgen_log"))
    return hw, B.reconcile_r6(hw, bomgen_total)


def _read_accounting(
    project: Project, hw: pd.DataFrame, only: list[str], trace: D.Trace
) -> tuple[Ledger, list]:
    """Read the ledger through the adapter, apply ``[filter] accounts`` and trace what came in."""
    trace.step(
        f"hardware model: "
        f"{len(hw):,} spec(s) · reading accounting data ({project.adapter} adapter)",
        [],
    )
    ledger, adapter_checks = _read_adapter(project)
    trace.step(
        "accounting data read",
        lambda: (
            D.ledger_lines(ledger)
            + [f"adapter check {r.check_id}: {r.status} · {r.summary}" for r in adapter_checks]
        ),
    )
    if only:  # [filter] accounts: every check and table sees only these
        ledger, left_out = filter_accounts(ledger, only)
        adapter_checks = adapter_checks + [C.check_f28(left_out), C.check_r11(ledger, only)]
        trace.step(
            f"[filter] accounts {', '.join(only)} applied",
            lambda: D.filter_lines(left_out, ledger),
        )
    trace.step("repeated rows", lambda: D.duplicate_lines(ledger))
    trace.step(
        "purchase orders with more than one row",
        lambda: D.purchase_order_lines(ledger, project.as_of_ord),
    )
    trace.step("payroll -> team_map join", lambda: D.team_map_lines(project, ledger))
    return ledger, adapter_checks


def _place_actuals(
    project: Project, ledger: Ledger, hw: pd.DataFrame, trace: D.Trace
) -> tuple[pd.DataFrame, pd.Series, dict]:
    """Place the actuals on the WBS, keeping how each row got there apart from the fact rows."""
    fact_act, warn = build_fact_actuals(
        project, ledger, hw, salt_file=project.root / "data" / ".salt", explain=True
    )
    placed = fact_act.pop(
        "wbs_rule"
    )  # how each row got its WBS: F33 and --explain-wbs, not fact_cost.csv
    trace.step("actuals placed on the WBS", lambda: D.fact_lines(fact_act))
    return fact_act, placed, warn


def _hardware_rows(
    project: Project, hw: pd.DataFrame, fact_act: pd.DataFrame, only: list[str]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Set each hardware spec's status against its actuals and make the hardware ETC rows."""
    hw_status = B.hardware_status(hw, fact_act, project.as_of_ord)
    accounts = project.table("accounts")["account"].tolist()
    hw_account = next(
        (a for a in accounts if not only or a in only), only[0] if only else accounts[0]
    )
    return hw_status, B.hardware_etc_rows(hw_status, project, hw_account)


def _labor_rows(
    project: Project, fact_act: pd.DataFrame, salt: bytes
) -> tuple[pd.DataFrame, dict, list]:
    """Make the labor forecast rows: detailed (``labor_forecast.csv``) or the run rate (F32)."""

    def salt_fn(pid):
        return person_key(pid, salt)

    if (
        project.labor_forecast_method == "run_rate"
    ):  # [forecast] labor: labor_forecast.csv is not read
        labor_rows, receipt = F.labor_run_rate(project, fact_act)
        try:  # the detailed forecast's total, for comparison in F32
            detailed = float(F.labor_etc(project, fact_act, salt_fn=salt_fn)[0]["amount"].sum())
        except (
            KeyError,
            ValueError,
            TypeError,
        ):  # labor_forecast.csv or rates.csv not usable: nothing to compare
            detailed = None
        if not len(project.table("labor_forecast")):
            detailed = None
        return labor_rows, {}, [C.check_f32(project, labor_rows, receipt, detailed)]
    labor_rows, w2 = F.labor_etc(project, fact_act, salt_fn=salt_fn)
    return labor_rows, w2, []


def _forecast_rows(
    project: Project, fact_act: pd.DataFrame, hw_rows: pd.DataFrame, salt: bytes, trace: D.Trace
) -> _Forecast:
    """Make the forecast rows (labor, non-labor, hardware, indirect) and the plan rows."""
    labor_rows, w2, checks = _labor_rows(project, fact_act, salt)
    nonlabor_rows, w3 = F.nonlabor_etc(project)
    etc = [f for f in (labor_rows, nonlabor_rows, hw_rows) if len(f)]
    direct = (
        pd.concat(etc, ignore_index=True) if etc else labor_rows.iloc[:0]
    )  # no forecast yet: no ETC rows
    indirect_rows = F.indirect_etc(project, direct)
    plan, changes = F.plan_rows(project)
    trace.step(
        "forecast and plan",
        lambda: [
            f"labor forecast {len(labor_rows):,} rows · non-labor {len(nonlabor_rows):,} · "
            f"hardware {len(hw_rows):,} · indirect {len(indirect_rows):,} · plan {len(plan):,}"
        ],
    )
    return _Forecast(
        labor_rows, nonlabor_rows, hw_rows, indirect_rows, plan, changes, {**w2, **w3}, checks
    )


def _assemble_fact(
    project: Project,
    fact_act: pd.DataFrame,
    forecast: _Forecast,
    wbs: pd.DataFrame,
    placed: pd.Series,
    explain_wbs: list[str] | None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Assemble ``fact_cost`` from the actuals and the forecast, roll it up, explain WBS codes."""
    fact = rollup(
        assemble(
            fact_act,
            project,
            forecast.labor,
            forecast.nonlabor,
            forecast.hardware,
            forecast.indirect,
            forecast.plan,
        ),
        wbs,
    )
    placement = D.wbs_placement(
        fact, placed
    )  # actual rows come first in fact, in fact_act's order
    for code in explain_wbs or []:
        D.emit(
            f"why money is on WBS {code} (as of {project.as_of_label})",
            D.wbs_lines(code, project, fact, placement),
        )
    return fact, placement


def _collect_warnings(
    warn: dict, forecast_warnings: dict, hw_status: pd.DataFrame, fact: pd.DataFrame
) -> dict:
    """Add the forecast's and the hardware model's warnings (F14, F15, F23, F17) to ``warn``."""
    warn.update(forecast_warnings)
    warn["F14"] = hw_status[hw_status["maturity"].eq("uncosted")][["spec", "wbs", "note"]]
    warn["F15"] = hw_status[hw_status["wbs"].eq("")][["spec", "maturity", "best"]]
    warn["F23"] = hw_status[hw_status["over_best"]][
        ["spec", "maturity", "best", "actual", "encumbered"]
    ]
    neg = fact[fact["kind"].eq("actual") & (fact["amount"] < 0)]
    warn["F17"] = neg.groupby("wbs")["amount"].agg(["count", "sum"]).reset_index()
    return warn


def _report_tables(
    fact: pd.DataFrame, hw_status: pd.DataFrame, changes: pd.DataFrame, project: Project
) -> tuple[dict, pd.DataFrame, pd.Series]:
    """Make the report tables T1 to T7, the funding by fiscal year and the EAC by fiscal year."""
    t1 = T.t1(fact, project)
    t2 = T.t2(fact, project)
    t3 = T.t3(fact, project)
    t4 = T.t4(fact, project)
    t5 = T.t5(hw_status)
    t6 = T.t6(t2, project)
    t7, t7c = T.t7(fact, changes, project)
    fund = F.funding_by_fy(project)
    eac_fy = T.eac_by_fy(fact, project)
    tables = {
        "T1": t1,
        "T2": t2,
        "T3": t3,
        "T4": t4,
        "T5": t5,
        "T6": t6,
        "T7": t7,
        "T7_changes": t7c,
    }
    return tables, fund, eac_fy


def _run_checks(
    project: Project,
    wbs: pd.DataFrame,
    fact: pd.DataFrame,
    ledger: Ledger,
    t1: pd.DataFrame,
    r6: dict,
    eac_fy: pd.Series,
    fund: pd.DataFrame,
    warn: dict,
    adapter_checks: list,
    placement: pd.DataFrame,
    waivers_enabled: bool,
    trace: D.Trace,
) -> list:
    """Run every check, apply the waivers and trace the findings."""
    results = [C.check_r10(wbs), C.check_r4(fact, wbs), C.check_r1(fact)]
    results += C.check_r2(fact, ledger.control_totals, project)
    results += [C.check_r3(t1), C.check_r6(r6), C.check_f16(eac_fy, fund)]
    results += C.warnings_to_results(warn)
    results += adapter_checks
    results.append(C.check_f33(fact, placement, project.as_of_ord))
    if project.unknown_tables:
        results.append(C.check_f29(project))
    wv = project.table("waivers") if len(project.table("waivers")) else None
    results = C.apply_waivers(results, wv, enabled=waivers_enabled)
    trace.step(
        "checks",
        lambda: (
            [f"{r.check_id}: {r.status} · {r.summary}" for r in results if r.status != "PASS"]
            or ["every check passed"]
        ),
    )
    return results


def _meta(
    project: Project,
    config: str | Path,
    ledger: Ledger,
    results: list,
    provenance: tuple[str, str, str],
    waivers_enabled: bool,
    r6: dict,
    fact: pd.DataFrame,
    only: list[str],
    open_pos: pd.DataFrame | None,
) -> dict:
    """Assemble ``meta.json``: provenance, the build's verdict and the open purchase orders."""
    version, commit, data = provenance
    draft = any(r.status == "DRAFT" for r in results)
    failed = bool(C.blocking_failures(results, waivers_enabled))
    meta = dict(
        project=project.name,
        short=project.short,
        asof=project.as_of_label,
        asof_fy=project.as_of[0],
        asof_fp=project.as_of[1],
        asof_ord=project.as_of_ord,
        built=dt.datetime.now().isoformat(timespec="seconds"),
        git_commit=commit,
        finrep_version=version,
        data_commit=data,
        config=str(Path(config).resolve()),
        inputs=ledger.files,
        draft=draft,
        failed=failed,
        waivers_enabled=waivers_enabled,
        waivable_failures=[r.check_id for r in results if r.status == "FAIL" and r.waivable],
        pdmbomgen_upstream=(project.root / "budget" / "UPSTREAM_COMMIT.txt").read_text().strip()
        if (project.root / "budget" / "UPSTREAM_COMMIT.txt").exists()
        else "",
        python=sys.version.split()[0],
        pandas=pd.__version__,
        r6=r6,
        open_encumbrances=T.open_encumbrances(fact, project),
        performer=project.cfg["project"].get("performer", ""),
        customer=project.cfg["project"].get("customer", ""),
        agreement=project.cfg["project"].get("agreement", ""),
        filter_accounts=only or [],
        build_settings_sha256=project.build_settings_sha256,
        open_pos=None
        if open_pos is None
        else dict(
            orders=len(open_pos),
            lines=int(open_pos["lines"].sum()),
            available=round(float(open_pos["available"].sum()), 2),
        ),
        currency_note=project.cfg["project"].get("currency_note", ""),
    )
    if (
        project.labor_forecast_method != "detailed"
    ):  # [forecast] labor; absent means labor_forecast.csv
        meta["labor_forecast"] = project.labor_forecast_method
    return meta


def _write_outputs(
    project: Project,
    fact: pd.DataFrame,
    open_pos: pd.DataFrame | None,
    hw_status: pd.DataFrame,
    tables: dict,
    fund: pd.DataFrame,
    eac_fy: pd.Series,
    results: list,
    meta: dict,
    trace: D.Trace,
) -> None:
    """Write ``fact_cost.csv``, ``hardware.csv``, ``tables/``, the checks and ``meta.json``.

    With ``[paths] history``, also write this month's snapshot into the project's history folder
    (:mod:`finrep.history`), unless a non-waivable check failed.
    """
    out = project.out_dir
    fact.to_csv(out / "fact_cost.csv", index=False)
    if open_pos is not None:
        open_pos.to_csv(out / "tables" / "open_pos.csv", index=False)
    else:
        (out / "tables" / "open_pos.csv").unlink(missing_ok=True)  # from an earlier build
    hw_status.to_csv(out / "hardware.csv", index=False)
    for name, df in {
        **tables,
        "workforce": T.workforce(fact, project),
        "monthly": T.monthly_series(fact, project),
        "eac_by_fy": pd.DataFrame({"eac": eac_fy})
        .join(fund.set_index("fiscal_year"), how="outer")
        .rename(columns={"amount_available": "funding"})
        .fillna(0.0)
        .reset_index()
        .rename(columns={"index": "fiscal_year"}),
    }.items():
        df.to_csv(
            out / "tables" / f"{name}.csv",
            index=name not in ("T6", "T7", "T7_changes", "workforce", "monthly", "eac_by_fy"),
        )
    runway, _ = T.funding_runway(fact, project)
    runway.to_csv(out / "tables" / "runway.csv", index=False)
    T.variance_by_month(fact, project).to_csv(
        out / "tables" / "variance_by_month.csv", index=False
    )
    snap = H.snapshot(fact, project)
    if not meta["failed"]:  # a report that would be wrong is not remembered
        H.write(project, snap)
    H.trend(H.read(project, snap), project).to_csv(out / "tables" / "history.csv", index=False)
    C.write_checks(results, meta, out)
    (out / "meta.json").write_text(json.dumps(meta, indent=1, default=str))
    trace.step(f"wrote {out}", [])


def _print_summary(
    project: Project,
    fact: pd.DataFrame,
    only: list[str],
    t1: pd.DataFrame,
    results: list,
    meta: dict,
) -> None:
    """Print the totals line, each finding and where the build went, with its verdict."""
    print(
        f"{project.short}: {len(fact):,} fact rows · as of {project.as_of_label} · "
        + (f"accounts {', '.join(only)} · " if only else "")
        + f"7c "
        f"${t1.loc['TOTAL', '7c']:,.2f} · EAC ${t1.loc['TOTAL', '9a']:,.2f} · "
        f"budget (9b) ${t1.loc['TOTAL', '9b']:,.2f}"
    )
    for r in C.findings_first(results):
        if r.status not in ("PASS", "INFO"):
            tag = r.status + (
                "" if r.status != "FAIL" else (" (waivable)" if r.waivable else " (NOT waivable)")
            )
            print(f"  {tag:20} {r.check_id}: {r.summary}")
    print(
        f"wrote {project.out_dir}/ ({'DRAFT' if meta['draft'] else 'release'}; "
        f"waivers {'enabled' if meta['waivers_enabled'] else 'off'}"
        f"{'; BUILD FAILED' if meta['failed'] else ''})"
    )


def build(
    config: str | Path,
    quiet: bool = False,
    waivers: bool | None = None,
    verbose: bool = False,
    explain_wbs: list[str] | None = None,
) -> int:
    """Run the whole generic pipeline for one project and write ``out/``.

    Parameters
    ----------
    config : str or pathlib.Path
        Path to ``finrep.toml``.
    quiet : bool, optional
        Suppress the console summary.
    waivers : bool, optional
        Apply ``waivers.csv`` and require a waiver for every waivable failure. ``None`` (default)
        takes ``[checks] waivers`` from ``finrep.toml``, itself False by default.
    verbose : bool, optional
        Print each step's diagnostics to standard error (:mod:`finrep.diagnose`): the settings as
        resolved, what the adapter read, the account filter, the payroll's join to ``team_map``
        and the labor by team. Counts, accounts, WBS codes and dollars by account only, never a
        name or an Employee Id. Outputs are the same with or without it.
    explain_wbs : list of str, optional
        WBS codes to explain on standard error (:func:`finrep.diagnose.wbs_lines`): every actual,
        open order, forecast and budget row on each code or below it, grouped by account and by
        how the row got its WBS. Outputs are the same with or without it.

    Returns
    -------
    int
        0 on success; 2 when a **non-waivable** check fails (R1, R3, R4, R7, R10: the report's own
        arithmetic or structure; R11: an account in ``[filter] accounts`` with no data; UA1: the UA
        Analytics as-of), or, with waivers enabled, when a waivable check fails without a
        covering waiver. Outputs are still written so the failure can be inspected. With waivers
        off, waivable failures are listed at the top of the report and do not block.
    """
    trace = D.Trace(verbose)
    trace.step(f"reading settings {config}", [])
    project = load_project(config)
    trace.step("settings loaded", lambda: D.settings_lines(project, config))
    version, commit = code_version()
    data = data_commit(project.root)  # before anything is written
    waivers_enabled = project.waivers_enabled if waivers is None else bool(waivers)
    (project.out_dir / "tables").mkdir(parents=True, exist_ok=True)
    wbs = project.table("wbs")
    salt = _salt(project.root / "data" / ".salt")
    only = project.filter_accounts

    hw, r6 = _hardware_model(project)
    ledger, adapter_checks = _read_accounting(project, hw, only, trace)
    fact_act, placed, warn = _place_actuals(project, ledger, hw, trace)
    hw_status, hw_rows = _hardware_rows(project, hw, fact_act, only)
    forecast = _forecast_rows(project, fact_act, hw_rows, salt, trace)
    fact, placement = _assemble_fact(project, fact_act, forecast, wbs, placed, explain_wbs)
    warn = _collect_warnings(warn, forecast.warnings, hw_status, fact)
    tables, fund, eac_fy = _report_tables(fact, hw_status, forecast.changes, project)
    results = _run_checks(
        project,
        wbs,
        fact,
        ledger,
        tables["T1"],
        r6,
        eac_fy,
        fund,
        warn,
        adapter_checks + forecast.checks,
        placement,
        waivers_enabled,
        trace,
    )
    open_pos = (
        None
        if ledger.purchase_orders is None
        else T.open_purchase_orders(ledger.purchase_orders, project)
    )
    meta = _meta(
        project,
        config,
        ledger,
        results,
        (version, commit, data),
        waivers_enabled,
        r6,
        fact,
        only,
        open_pos,
    )
    _write_outputs(project, fact, open_pos, hw_status, tables, fund, eac_fy, results, meta, trace)
    if not quiet:
        _print_summary(project, fact, only, tables["T1"], results, meta)
    return 2 if meta["failed"] else 0


def read_fact_cost(out_dir: str | Path) -> pd.DataFrame:
    """Read ``out/fact_cost.csv`` back with the right dtypes (codes as text, money as float)."""
    text = [
        "account",
        "contract",
        "product",
        "object_code",
        "eoc",
        "wbs",
        "team",
        "person_key",
        "labor_category",
        "salary_or_ere",
        "source",
        "kind",
        "spec",
        "doc_number",
        "vendor",
        "description",
        "post_date",
        "src_file",
        "src_sheet",
        "src_sha256",
        "t2_wbs",
        "t2_title",
        "wbs_title",
        "nasa_l2",
        "l2",
        "l3",
        "l4",
        "month",
    ]
    fc = pd.read_csv(
        Path(out_dir) / "fact_cost.csv",
        dtype={c: str for c in text},
        keep_default_na=False,
        na_values={c: [] for c in text},
    )
    for c in ("amount", "fte", "hours"):
        fc[c] = pd.to_numeric(fc[c].replace("", "0")).astype(float)
    for c in ("fiscal_year", "fiscal_period", "period_ord", "cal_year", "cal_month", "report_fy"):
        fc[c] = fc[c].astype(int)
    fc["in_scope"] = fc["in_scope"].astype(str).str.lower().eq("true")
    return fc


class StaleBuild(RuntimeError):
    """Raised by :func:`render` when ``out/`` was not built from the current ``finrep.toml``."""


def check_built(project, config: str | Path) -> None:
    """Refuse to report on an ``out/`` that ``finrep build`` did not make from these settings.

    ``finrep report`` only renders ``out/``; after an edit to ``finrep.toml`` (a new
    ``[filter] accounts``, say) the old build would be reported as if it were the new one.
    Edits to ``[notebooks]`` and ``[nav]`` change only the rendering and are allowed.

    Raises
    ------
    StaleBuild
        ``out/meta.json`` is missing, predates the settings fingerprint, or records other
        settings; the message names the ``[filter] accounts`` change when there is one.
    """
    cmd = f"finrep build -c {config}"
    meta_path = project.out_dir / "meta.json"
    if not meta_path.exists():
        raise StaleBuild(f"nothing built in {project.out_dir}: run `{cmd}` first")
    meta = json.loads(meta_path.read_text())
    if meta.get("build_settings_sha256") == project.build_settings_sha256:
        return
    was, now = meta.get("filter_accounts") or [], project.filter_accounts or []
    why = (
        f"[filter] accounts is now {', '.join(now) or 'not set (every account)'} "
        f"but {project.out_dir} was built for {', '.join(was) or 'every account'}"
        if was != now
        else f"{Path(config).name} has changed since {project.out_dir} was built "
        f"({meta.get('built', 'date unknown')})"
    )
    raise StaleBuild(f"{why}: run `{cmd}`, then `finrep report -c {config}` again")


def render(
    config: str | Path, kernel: str = "python3", which: list[str] | None = None
) -> list[Path]:
    """Execute each ``[notebooks]`` entry on the project's ``out/`` and export offline HTML.

    The first code cell of every notebook is a parameters cell; its ``CONFIG = ...`` line is
    rewritten to the absolute path of ``finrep.toml`` before execution (papermill-compatible).

    Returns
    -------
    list of pathlib.Path
        The HTML files written to ``out/``.

    Raises
    ------
    StaleBuild
        See :func:`check_built`: ``out/`` was not built from the current ``finrep.toml``.
    """
    project = load_project(config)
    out = project.out_dir
    check_built(project, config)
    import nbformat
    from nbclient import NotebookClient
    from nbconvert import HTMLExporter

    written = []
    entries = project.notebooks
    for key, nb_path in entries.items():
        if which and key not in which:
            continue
        nb = nbformat.read(nb_path, as_version=4)
        for cell in nb.cells:
            if cell.cell_type == "code" and "CONFIG =" in cell.source:
                cell.source = re.sub(
                    r"CONFIG = .*",
                    f'CONFIG = "{Path(config).resolve().as_posix()}"',
                    cell.source,
                    count=1,
                )
                break
        cwd = (
            project.root if nb_path.parent == NOTEBOOK_DIR else nb_path.parent
        )  # never run inside site-packages
        NotebookClient(
            nb, timeout=900, kernel_name=kernel, resources={"metadata": {"path": str(cwd)}}
        ).execute()
        nbformat.write(nb, out / f"{nb_path.stem}.executed.ipynb")
        exp = HTMLExporter(template_name="lab")
        exp.exclude_input = exp.exclude_input_prompt = exp.exclude_output_prompt = True
        html, _ = exp.from_notebook_node(nb)
        html = re.sub(
            r'<script[^>]*\ssrc="https?://[^"]+"[^>]*>\s*</script>', "", html
        )  # offline: no CDN scripts
        reports = [
            (e.metadata.get("finrep_title", k2), f"{p2.stem}.html")
            for k2, p2 in entries.items()
            for e in [nbformat.read(p2, as_version=4)]
        ]
        reports += [
            (link["title"], link["href"]) + (("right",) if link.get("side") == "right" else ())
            for link in project.cfg.get("nav", {}).get("links", [])
        ]
        html = inject_nav(
            html, nb.metadata.get("finrep_nav", []), reports, nb.metadata.get("finrep_title", key)
        )
        path = out / f"{nb_path.stem}.html"
        path.write_text(html)
        written.append(path)
    return written


NAV_CSS = """<style>
#finrep-nav{position:sticky;top:0;z-index:1000;background:#14213D;color:#FBFBF8;
font:13px/1.4 Inter,system-ui,sans-serif;
padding:6px 16px 7px;box-shadow:0 2px 6px rgba(0,0,0,.25)}
#finrep-nav .row{display:flex;flex-wrap:wrap;gap:3px 12px;align-items:center}
#finrep-nav .reports{padding-bottom:5px;margin-bottom:4px;border-bottom:1px solid
rgba(255,255,255,.18)}
#finrep-nav .reports
.label{color:#8FA6BF;font-size:11px;text-transform:uppercase;letter-spacing:.06em;margin-right:2px}
#finrep-nav .reports a{color:#BFD8E8;padding:2px 10px;border-radius:12px;border:1px solid
transparent}
#finrep-nav .reports a:hover{color:#fff;background:rgba(255,255,255,.08);text-decoration:none}
#finrep-nav .reports a.current{background:#257de0;color:#fff;font-weight:600}
#finrep-nav .reports a.right{margin-left:auto;border-color:rgba(255,255,255,.35)}#finrep-nav
.reports a.right::before{content:"? ";opacity:.7}
#finrep-nav .sections{font-size:12px}#finrep-nav .sections
.label{color:#8FA6BF;font-size:11px;margin-right:2px}
#finrep-nav a{color:#BFD8E8;text-decoration:none;white-space:nowrap}#finrep-nav
a:hover{color:#fff;text-decoration:underline}
.finrep-anchor{scroll-margin-top:72px}</style>"""


def inject_nav(html: str, sections: list, reports: list, current: str) -> str:
    """Add a sticky two-row navigation bar after ``<body>``.

    The top row lists every report of the project (``reports``: ``(title, href)`` pairs in
    ``[notebooks]`` order followed by the ``[nav] links`` entries, such as pdmbomgen's budget
    dashboard and bill of materials; the one whose title is ``current`` is marked; a third tuple
    element ``"right"`` floats the entry to the far end, as the example does with its link to the
    documentation site); the second, smaller row
    holds this report's section links. ``sections`` is a list of ``[label, anchor_id]`` pairs
    (notebook metadata ``finrep_nav``); the notebook writes
    ``<a id="anchor" class="finrep-anchor"></a>`` before each section heading.
    """
    tabs = " ".join(
        f'<a href="{r[1]}"{cls}>{r[0]}</a>'
        for r in reports
        for cls in [
            ' class="'
            + " ".join(
                c
                for c in ["current" if r[0] == current else "", "right" if len(r) > 2 else ""]
                if c
            )
            + '"'
            if r[0] == current or len(r) > 2
            else ""
        ]
    )
    links = " ".join(f'<a href="#{a}">{lbl}</a>' for lbl, a in sections)
    nav = (
        f'{NAV_CSS}<nav id="finrep-nav"><div class="row reports"><span '
        f'class="label">Reports</span>{tabs}</div>'
        f'<div class="row sections"><span class="label">Sections</span>{links}</div></nav>'
    )
    return re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + nav, html, count=1)


def wbs_anchor(code: str) -> str:
    """Return the heading id of a WBS element's entry in ``WBS_DICTIONARY.md``.

    For example ``5.1.7.1`` -> ``wbs-5-1-7-1``.

    The dictionary writes it as a docsify ``:id=`` suffix, so the published site answers
    ``WBS_DICTIONARY?id=wbs-5-1-7-1``; the budget report links each row to it through the
    ``[nav] wbs_dictionary`` URL template (``{code}`` is replaced by this anchor).
    """
    return "wbs-" + str(code).replace(".", "-")


def wbs_dictionary(config: str | Path) -> Path:
    """Write ``out/WBS_DICTIONARY.md``: an indented tree and one section per element.

    Plan step 7.
    """
    from finrep.ledger import sha256
    from finrep.model import ancestors
    from finrep.validate import code_key

    project = load_project(config)
    wbs = project.table("wbs")
    out = project.out_dir
    out.mkdir(parents=True, exist_ok=True)
    rows = sorted(wbs.to_dict("records"), key=lambda r: code_key(r["wbs"]))
    depth = {k: len(v) for k, v in ancestors(wbs).items()}
    lines = [
        f"# WBS dictionary: {project.name}",
        "",
        f"_Generated by `finrep wbs-doc` from `{project.path('wbs').name}` "
        f"(sha256 `{sha256(project.path('wbs'))[:16]}…`) "
        f"on {dt.date.today().isoformat()}. Do not edit; edit the CSV._",
        "",
        "```",
    ]
    for r in rows:
        mark = "●" if r["chargeable"] == "Y" else "○"
        flag = " (inactive)" if r["active"] != "Y" else (" ?" if r["status"] == "confirm" else "")
        lines.append(f"{'  ' * depth[r['wbs']]}{mark} {r['wbs']} {r['title']}{flag}")
    lines += [
        "```",
        "",
        "● = chargeable leaf · ○ = summary or inactive · ? = status `confirm` (awaiting the PI)",
        "",
    ]
    for r in rows:
        lines += [
            f"## {r['wbs']} {r['title']} :id={wbs_anchor(r['wbs'])}",
            "",
            f"- parent "
            f"`{r['parent'] or '—'}` · level {r['level']} · {r['element_type']} · "
            f"NASA L2 {r['nasa_l2'] or '—'} · "
            f"MIL-STD-881 {r['mil881_ref'] or '—'} · chargeable {r['chargeable']} · "
            f"active {r['active']} · status {r['status']}",
            f"- institution: {r['institution'] or '—'} · CAM: {r['cam'] or '—'}"
            + (f" · risk: {r['risk']}" if r["risk"] else ""),
            f"- {r['description']}",
        ]
        if r["hw_deliverables"]:
            lines.append(f"- hardware deliverables: {r['hw_deliverables']}")
        if r["data_deliverables"]:
            lines.append(f"- data deliverables: {r['data_deliverables']}")
        lines += [f"- basis: {r['basis']}", ""]
    conf = [r for r in rows if r["status"] == "confirm"]
    lines += [
        "## Elements awaiting confirmation",
        "",
        ("none" if not conf else "\n".join(f"- {r['wbs']} {r['title']}" for r in conf)),
        "",
    ]
    path = out / "WBS_DICTIONARY.md"
    path.write_text("\n".join(lines))
    return path
