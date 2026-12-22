# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""`finrep build`: monthly-report workbooks -> fact_cost + receipts (plan M3, §5, §7).

Offline by design: reads data/raw/*.xlsx, writes out/ (both git-ignored, §9).
Outputs
  out/fact_cost.csv        actuals + encumbrances (labor rows person-keyed: LOCAL ONLY)
  out/checks.md / .json    every check with its numbers (aggregates only; safe to share)
  out/controls.csv         UA control rows per snapshot
  data/team_map_template.csv   emplid + job attributes, no pay; Ed fills `team`, `wbs`
Exit code 2 if a non-waivable check (R1, R3, R4, R7, R10) fails, or, with waivers=True, if a
waivable
check fails without a covering row in inputs/waivers.csv. Waivers are off by default: waivable
failures are listed at the top of checks.md and do not stop the build.
"""

from __future__ import annotations

import datetime as dt
import json
import stat
import subprocess
import sys
from pathlib import Path

import pandas as pd

from finrep import checks as C
from finrep.actuals import _salt, assemble, load_snapshot, map_fact_cost, person_key
from finrep.validate import read_wbs_csv

ROOT = Path(__file__).resolve().parents[1]
SEEDS = ROOT / "inputs" / "seeds"


def _git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:
        return "unknown"


def _team_map(path: Path, salt: bytes) -> pd.DataFrame | None:
    if not path.exists():
        return None
    tm = pd.read_csv(path, dtype=str).fillna("")
    tm = tm[(tm.get("team", "") != "") | (tm.get("wbs", "") != "")]
    if not len(tm):
        return None
    tm["person_key"] = tm["emplid"].map(lambda v: person_key(v, salt))
    return tm[["person_key", "team", "wbs"]]


def build(
    raw_dir: str | Path = ROOT / "data" / "raw",
    out_dir: str | Path = ROOT / "out",
    fa_rate: float = 0.1111,
    quiet: bool = False,
    waivers: bool = False,
    inputs: str | Path | None = None,
) -> int:
    """Run the UA workbook pipeline: ``raw_dir/*.xlsx`` -> ``out_dir/fact_cost.csv`` and checks.

    Parameters
    ----------
    raw_dir, out_dir : path
        The monthly workbooks and where the outputs go.
    fa_rate : float
        The F&A rate the F&A checks expect.
    quiet : bool
        Print nothing but failures.
    waivers : bool
        Apply ``inputs/waivers.csv`` and treat uncovered waivable failures as blocking.
    inputs : path, optional
        The project's inputs folder (``seeds/`` and ``waivers.csv``); default: the checkout's.

    Returns
    -------
    int
        0, or 2 when a blocking failure stopped the build.
    """
    raw_dir, out_dir = Path(raw_dir), Path(out_dir)
    inputs = (
        Path(inputs) if inputs else SEEDS.parent
    )  # a project keeps its seeds/ and waivers.csv in its data repository
    seeds = inputs / "seeds"
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in raw_dir.glob("*.xlsx") if not p.name.startswith("~$"))
    if not files:
        raise SystemExit(f"no .xlsx in {raw_dir}")
    salt = _salt(ROOT / "data" / ".finrep_salt")
    snaps = [load_snapshot(p, i, salt) for i, p in enumerate(files)]
    asm = assemble(snaps, fa_rate=fa_rate)

    oc = pd.read_csv(
        (seeds if (seeds / "object_codes.csv").exists() else SEEDS) / "object_codes.csv", dtype=str
    )
    ac = pd.read_csv(seeds / "accounts.csv", dtype=str)
    wbs = read_wbs_csv(seeds / "wbs.csv")
    tm = _team_map(ROOT / "data" / "team_map.csv", salt)
    fc, warn = map_fact_cost(asm, oc, ac, tm)

    results: list[C.CheckResult] = []
    ro = [
        (p.name, not (p.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)))
        for p in files
    ]
    results.append(
        C.CheckResult(
            "RAW",
            "RAW",
            "Raw files are read-only snapshots (§5.2 step 1)",
            "PASS" if all(r for _, r in ro) else "WARN",
            "; ".join(f"{n[:30]}…: {'read-only' if r else 'WRITABLE (chmod a-w)'}" for n, r in ro),
        )
    )
    skipped = sorted({c for s in snaps for i in s.infos for c in i.skipped_cols})
    results.append(
        C.CheckResult(
            "PRIV",
            "PRIV",
            "Per-person pay rates, positions and names never read (§9)",
            "PASS",
            f"columns dropped at read time: {', '.join(skipped) or 'none present'}",
        )
    )
    ignored = [(s.path.name[:9], i.name) for s in snaps for i in s.infos if i.role == "other"]
    below = [(s.path.name[:9], i.name, i.n_below) for s in snaps for i in s.infos if i.n_below]
    results.append(
        C.CheckResult(
            "CHK08",
            "CHK08",
            "Presentation content not ingested (pivots, pasted tables)",
            "INFO",
            f"{len(ignored)} pivot/summary sheets used as cross-checks only; "
            + "; ".join(f"{n}: {k} rows below the data block" for _, n, k in below),
        )
    )
    for fn in (
        C.check_control_totals_row,
        C.check_control_vs_detail,
        C.check_windows,
        C.check_r9,
        C.check_f20,
        C.check_pivots,
    ):
        results += fn(asm)
    verified = {
        r.check_id.split(":")[1] for r in results if r.rule in ("R2", "R8") and r.status == "PASS"
    }
    results += C.check_encumbrances(asm, verified)
    results += C.check_fa(asm, oc, fa_rate)
    results += C.check_fact(fc, wbs)

    d = asm.dropped_post_asof
    results.append(
        C.CheckResult(
            "CHK19",
            "CHK19",
            "Rows after the report as-of dropped",
            "INFO" if len(d) else "PASS",
            "; ".join(
                f"{k}: {v['count']} rows, {v['sum']:,.2f}"
                for k, v in d.groupby("stream")["amount"]
                .agg(["count", "sum"])
                .round(2)
                .to_dict("index")
                .items()
            )
            if len(d)
            else "none",
        )
    )
    results.append(
        C.CheckResult(
            "CHK09",
            "CHK09",
            "Prior-period changes between snapshots",
            "WARN" if len(asm.adjustments) else "PASS",
            f"{len(asm.adjustments)} (account, object code, period) differences",
            asm.adjustments if len(asm.adjustments) else None,
        )
    )
    dv = asm.derived
    results.append(
        C.CheckResult(
            "CHK22",
            "CHK22",
            "Pre-window history derived from a verified control total",
            ("WARN" if len(dv) and dv["accepted"].all() else "FAIL") if len(dv) else "PASS",
            "accounts with no ITD GL detail: residual (control − detail) accepted only when it "
            "equals F&A on pre-window payroll within $0.05",
            dv.drop(columns=["snapshot"]) if len(dv) else None,
        )
    )
    f04 = warn["CHK04"]
    results.append(
        C.CheckResult(
            "CHK04",
            "CHK04",
            "People in payroll not in team_map",
            "WARN" if len(f04) else "PASS",
            f"{int(f04['people'].sum()) if len(f04) else 0} person-account pairs fall back to the "
            "account's default WBS; fill data/team_map.csv (template written)",
            f04,
        )
    )
    for code in ("CHK01", "CHK02"):
        w = warn[code]
        results.append(
            C.CheckResult(
                code,
                code,
                {"CHK01": "Unmapped object codes", "CHK02": "Unmapped accounts"}[code],
                "WARN" if len(w) else "PASS",
                f"{len(w)} unmapped",
                w if len(w) else None,
            )
        )

    wv_path = inputs / "waivers.csv"
    wv = pd.read_csv(wv_path, dtype=str) if (waivers and wv_path.exists()) else None
    results = C.apply_waivers(results, wv, enabled=waivers)

    # ---- outputs ----
    fc.to_csv(out_dir / "fact_cost.csv", index=False)
    ctl = pd.concat(
        [
            s.control.assign(
                snapshot=s.label,
                sha=s.sha256[:8],
                asof_ord=s.asof_ord,
                extract_date=s.extract_date.date() if s.extract_date is not None else None,
            )
            for s in snaps
            if s.control is not None
        ]
    )
    ctl.to_csv(out_dir / "controls.csv", index=False)
    if len(asm.derived):
        asm.derived.to_csv(out_dir / "derived.csv", index=False)
    people = pd.concat([s.people for s in snaps if s.people is not None]).drop_duplicates("emplid")
    tmpl = ROOT / "data" / "team_map_template.csv"
    people.drop(columns=["person_key"]).assign(team="", wbs="", note="").sort_values(
        ["org", "abor"]
    ).to_csv(tmpl, index=False)

    meta = {
        "built": dt.datetime.now().isoformat(timespec="seconds"),
        "git_commit": _git_commit(),
        "python": sys.version.split()[0],
        "pandas": pd.__version__,
        "asof": f"FY{asm.asof_ord // 100} P{asm.asof_ord % 100:02d}",
        "snapshots": [
            {
                "file": s.path.name,
                "sha256": s.sha256,
                "asof": f"FY{s.asof_fy} P{s.asof_fp:02d}",
                "extract_date": str(s.extract_date.date()) if s.extract_date is not None else None,
                "sheets": {i.name: f"{i.role}/{i.scope}" for i in s.infos},
            }
            for s in snaps
        ],
        "fa_rate": fa_rate,
        "counts": {"fact_rows": int(len(fc))},
    }
    meta["waivers_enabled"] = bool(waivers)
    meta["draft"] = any(r.status == "DRAFT" for r in results)
    meta["hard_fail"] = bool(C.blocking_failures(results, waivers))
    meta["waivable_failures"] = [r.check_id for r in results if r.status == "FAIL" and r.waivable]
    (out_dir / "checks.json").write_text(
        json.dumps(
            {
                "meta": meta,
                "checks": [
                    {k: v for k, v in r.__dict__.items() if k != "table"}
                    | {
                        "table": None
                        if r.table is None
                        else json.loads(r.table.to_json(orient="records", date_format="iso"))
                    }
                    for r in results
                ],
            },
            indent=1,
            default=str,
        )
    )
    (out_dir / "checks.md").write_text(render_checks_md(results, meta))
    if not quiet:
        for r in results:
            print(f"{r.status:7s} {r.check_id:22s} {r.title[:70]}")
        print(
            f"\nfact_cost rows {len(fc):,}; as-of {meta['asof']}; draft={meta['draft']}; "
            f"out -> {out_dir}"
        )
    return 2 if meta["hard_fail"] else 0


def render_checks_md(results, meta) -> str:
    """Render the check results and build metadata as the Markdown of ``out/checks.md``."""
    L = [
        f"# Build receipts: {meta['asof']}",
        "",
        f"- built {meta['built']} · git `{meta['git_commit']}` · python {meta['python']} · "
        f"pandas {meta['pandas']}",
        f"- F&A rate {meta['fa_rate']} · draft: **{meta['draft']}** · "
        f"build stopped: **{meta['hard_fail']}** · "
        f"waivers {'enabled' if meta.get('waivers_enabled') else 'off'}",
        "",
    ]
    for s in meta["snapshots"]:
        L.append(
            f"- `{s['file']}` sha256 `{s['sha256']}` · as-of {s['asof']} · "
            f"extract {s['extract_date']}"
        )
    L += [""] + C.findings_lines(results, bool(meta.get("waivers_enabled")))
    L += ["| status | check | rule | summary |", "|---|---|---|---|"]
    for r in C.findings_first(results):
        st = r.status + (" (waivable)" if r.status == "FAIL" and r.waivable else "")
        L.append(
            f"| {st} | `{r.check_id}` | {r.rule} | {r.title}: {r.summary.replace('|', '/')} |"
        )
    for r in results:
        if r.table is None and not r.waiver:
            continue
        L += ["", f"## `{r.check_id}`: {r.title}", "", f"**{r.status}**: {r.summary}", ""]
        if r.waiver:
            L += [
                f"Waiver: {r.waiver.get('reason', '')} "
                f"(approved_by: {r.waiver.get('approved_by') or '—, DRAFT'})",
                "",
            ]
        if r.table is not None and len(r.table):
            L.append(
                r.table.to_markdown(index=False, floatfmt=",.2f")
                if _has_tabulate()
                else "```\n" + r.table.to_string(index=False) + "\n```"
            )
    return "\n".join(L) + "\n"


def _has_tabulate() -> bool:
    try:
        import tabulate  # noqa: F401

        return True
    except ImportError:
        return False
