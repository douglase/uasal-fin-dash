"""Project configuration (``finrep.toml``) and fiscal-period helpers for the generic pipeline.

A *project* is one directory holding a ``finrep.toml`` and the human-maintained input
tables it names (WBS, cost elements, accounts, team map, rates, forecasts, baseline,
changes, funding, milestones, purchase-order map, waivers), plus the raw ledger
extracts under ``data/`` and the pdmbomgen budget tables under ``budget/``.

This module reads and validates that configuration (rule R7: every required table and
column is present, enumerations are valid). It never reads the raw ledger itself; see
:mod:`finrep.ledger`, or :mod:`finrep.ua_analytics` when ``[project] adapter = "ua_analytics"``.

Notes
-----
The University of Arizona workbook adapter (:mod:`finrep.workbook`, :mod:`finrep.actuals`,
:mod:`finrep.build`) does not use this module and is unchanged by it.

Examples
--------
>>> from finrep.config import load_project
>>> p = load_project("examples/carruthers/finrep.toml")
>>> p.as_of
(1972, 6)
>>> p.cal_to_period(1971, 12)
(1972, 6)
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

from finrep.periods import ua_period_to_calendar
from finrep.validate import Issue, check_wbs, read_wbs_csv, try_norm

#: Element-of-cost enumeration (NPR 9501.2 §2.4, adapted; same set as :mod:`finrep.seeds`).
EOC_ENUM = [
    "LABOR_DIRECT",
    "FRINGE",
    "MATERIALS",
    "SUBCONTRACT",
    "EQUIPMENT",
    "TRAVEL",
    "OTHER_DIRECT",
    "INDIRECT",
]

#: Required columns per input table (rule R7). Optional tables may be absent entirely.
REQUIRED_COLUMNS: dict[str, list[str]] = {
    "object_codes": ["object_code", "object_name", "eoc"],
    "accounts": ["account", "contract", "product", "default_wbs", "in_scope"],
    "team_map": ["person_id", "team", "wbs", "labor_category", "start", "end"],
    "rates": ["labor_category", "fiscal_year", "monthly_loaded_rate", "fringe_rate"],
    "labor_forecast": ["person_id", "team", "wbs", "labor_category", "period", "fte"],
    "nonlabor_forecast": ["wbs", "eoc", "period", "amount"],
    "baseline": ["wbs", "eoc", "period", "amount"],
    "changes": ["change_id", "date", "status", "wbs", "eoc", "period", "delta", "description"],
    "funding": ["fiscal_year", "source", "amount_available"],
    "milestones": ["milestone", "planned", "actual", "status"],
    "po_map": ["doc_number", "spec"],
    "waivers": [
        "check_id",
        "reason",
        "evidence",
        "proposed_by",
        "proposed_on",
        "approved_by",
        "approved_on",
    ],
    "narratives": ["wbs", "variance", "cause", "impact", "corrective_action"],
    "liens": ["id", "kind", "wbs", "task", "justification", "cost", "opened"],
}
OPTIONAL_TABLES = {
    "team_map",
    "rates",
    "labor_forecast",
    "nonlabor_forecast",
    "baseline",
    "changes",
    "funding",
    "milestones",
    "po_map",
    "waivers",
    "narratives",
    "liens",
}
CHANGE_STATUSES = {"authorized", "negotiated", "under_consideration"}
#: ``liens.csv`` ``kind`` values (:mod:`finrep.reserve`).
LIEN_KINDS = ("lien", "threat")
#: Ingestion adapters ``[project] adapter`` may name: the four flat CSV extracts
#: (:mod:`finrep.ledger`, the default) or the raw UA Analytics reports
#: (:mod:`finrep.ua_analytics`).
ADAPTERS = ("ledger", "ua_analytics")
#: ``[project] period_13`` values: in the UA Analytics adapter's search for pasted copies, count
#: period 13 (the year-end close) as period 12, or as a period of its own after it.
PERIOD_13 = ("merge", "split")
#: The top-level tables ``finrep.toml`` may hold; check CHK29 names any other key, which finrep
#: ignores.
TABLES = (
    "project",
    "paths",
    "budget",
    "checks",
    "thresholds",
    "pay_periods",
    "indirect",
    "filter",
    "forecast",
    "reserve",
    "risk",
    "notebooks",
    "nav",
)
#: Tables that change only how ``finrep report`` renders, not what ``finrep build`` computes.
RENDER_TABLES = ("notebooks", "nav", "risk")
#: ``[forecast] labor`` values: ``labor_forecast.csv`` (:func:`finrep.forecast.labor_etc`) or the
#: run rate of the last closed months (:func:`finrep.forecast.labor_run_rate`).
LABOR_FORECASTS = ("detailed", "run_rate")

#: Where the report notebooks shipped with finrep live (package data, installed with the code).
NOTEBOOK_DIR = Path(__file__).resolve().parent / "notebooks"

#: The shipped reports a ``[notebooks]`` entry may name instead of a path to a ``.ipynb`` file.
BUILTIN_NOTEBOOKS = (
    "ledger_cost_report",
    "ledger_budget_report",
    "ledger_expense_summary",
    "ledger_risk_report",
)


class ConfigError(ValueError):
    """Raised when ``finrep.toml`` or one of its tables fails rule R7."""


def parse_month(s: str) -> tuple[int, int]:
    """Parse ``'YYYY-MM'`` (or a full ISO date) into ``(year, month)``.

    Parameters
    ----------
    s : str
        A month such as ``'1971-12'`` or a date such as ``'1971-12-17'``.

    Returns
    -------
    tuple of int
        ``(calendar_year, calendar_month)``.

    Examples
    --------
    >>> parse_month("1971-12")
    (1971, 12)
    >>> parse_month("1972-02-15")
    (1972, 2)
    """
    s = str(s).strip()
    y, m = s.split("-")[:2]
    return int(y), int(m)


def cal_to_fiscal(year: int, month: int, fy_start_month: int = 7) -> tuple[int, int]:
    """Convert a calendar month to ``(fiscal_year, fiscal_period)``.

    The fiscal year is named by the calendar year in which it *ends*: with a July start,
    July 1970 is FY1971 period 1 (the inverse of :func:`finrep.periods.ua_period_to_calendar`).

    Parameters
    ----------
    year, month : int
        Calendar year and month (1-12).
    fy_start_month : int, optional
        First month of the fiscal year (7 for the pre-1976 federal year and for UA; 10 for
        the current federal year).

    Returns
    -------
    tuple of int
        ``(fiscal_year, fiscal_period)`` with ``fiscal_period`` in 1..12.

    Examples
    --------
    >>> cal_to_fiscal(1970, 7)
    (1971, 1)
    >>> cal_to_fiscal(1971, 6)
    (1971, 12)
    >>> cal_to_fiscal(2026, 11, fy_start_month=10)
    (2027, 2)
    """
    month, year = int(month), int(year)
    if not 1 <= month <= 12:
        raise ValueError(f"month out of range: {month}")
    fp = (month - fy_start_month) % 12 + 1
    fy = year + (1 if (month >= fy_start_month and fy_start_month > 1) else 0)
    return fy, fp


def period_ord(fy: int, fp: int) -> int:
    """Sortable period key ``fy * 100 + fp`` (decision P11)."""
    return int(fy) * 100 + int(fp)


def month_range(start: tuple[int, int], end: tuple[int, int]) -> list[tuple[int, int]]:
    """Inclusive list of ``(year, month)`` from ``start`` to ``end``.

    Examples
    --------
    >>> month_range((1971, 11), (1972, 2))
    [(1971, 11), (1971, 12), (1972, 1), (1972, 2)]
    """
    out, (y, m) = [], start
    while (y, m) <= end:
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


@dataclass
class Project:
    """A loaded ``finrep.toml`` with every input table read and validated.

    Attributes
    ----------
    root : pathlib.Path
        Directory holding ``finrep.toml``; all paths resolve against it.
    cfg : dict
        The raw TOML mapping.
    tables : dict of str to pandas.DataFrame
        Input tables keyed by name (``wbs``, ``object_codes``, ``accounts``, ...); every
        value is read as text (``dtype=str``) so codes are never mangled.
    issues : list of finrep.validate.Issue
        R7/R10 problems found while loading (hard errors raise :class:`ConfigError` instead).
    """

    root: Path
    cfg: dict
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)

    # ---- settings -------------------------------------------------------------------
    @property
    def unknown_tables(self) -> list[str]:
        """Top-level keys of ``finrep.toml`` that are not in :data:`TABLES`.

        finrep ignores them; check CHK29 names them.
        """
        return [k for k in self.cfg if k not in TABLES]

    @property
    def build_settings_sha256(self) -> str:
        """SHA-256 of every ``finrep.toml`` setting a build reads (all but :data:`RENDER_TABLES`).

        ``finrep build`` stores it in ``out/meta.json``; ``finrep report`` refuses an ``out/``
        built from other settings.
        """
        keep = {k: v for k, v in self.cfg.items() if k not in RENDER_TABLES}
        return hashlib.sha256(json.dumps(keep, sort_keys=True, default=str).encode()).hexdigest()

    @property
    def name(self) -> str:
        """``[project] name``."""
        return self.cfg["project"]["name"]

    @property
    def short(self) -> str:
        """``[project] short``, the name used in labels (default: ``name``)."""
        return self.cfg["project"].get("short", self.name)

    @property
    def adapter(self) -> str:
        """``[project] adapter``: ``"ledger"`` (default) or ``"ua_analytics"``.

        See :data:`ADAPTERS`.
        """
        return str(self.cfg["project"].get("adapter", "ledger"))

    @property
    def labor_forecast_method(self) -> str:
        """``[forecast] labor``: ``"detailed"`` (default) or ``"run_rate"``.

        ``"detailed"`` reads ``labor_forecast.csv``.
        """
        f = self.cfg.get("forecast")
        return str(f.get("labor", "detailed")) if isinstance(f, dict) else "detailed"

    @property
    def run_rate_months(self) -> int:
        """``[forecast] run_rate_months``: closed months the run rate averages (default 3)."""
        f = self.cfg.get("forecast")
        n = f.get("run_rate_months", 3) if isinstance(f, dict) else 3
        return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 3

    @property
    def period_13(self) -> str:
        """``[project] period_13``: ``"merge"`` (default) or ``"split"`` (:data:`PERIOD_13`).

        How the UA Analytics adapter counts the year-end close period when it looks for a report
        pasted again inside one export (:func:`finrep.ua_analytics.read_month`).
        """
        return str(self.cfg["project"].get("period_13", "merge"))

    @property
    def reserve(self) -> dict:
        """``[reserve]``: ``amount`` (the reserve held, USD; 0 unless set) and ``guideline_pct``.

        ``guideline_pct`` is the unencumbered reserve a project should hold, as a percentage of
        its cost to go (25 unless set).
        """
        r = self.cfg.get("reserve")
        r = r if isinstance(r, dict) else {}
        return dict(
            amount=float(r.get("amount", 0.0)), guideline_pct=float(r.get("guideline_pct", 25.0))
        )

    @property
    def fy_start_month(self) -> int:
        """``[project] fy_start_month``: the calendar month fiscal period 1 starts (default 7)."""
        return int(self.cfg["project"].get("fy_start_month", 7))

    @property
    def report_fy_start_month(self) -> int:
        """``[project] report_fy_start_month``: the sponsor's fiscal year start.

        Defaults to the project's own ``fy_start_month``.
        """
        return int(self.cfg["project"].get("report_fy_start_month", self.fy_start_month))

    @property
    def as_of(self) -> tuple[int, int]:
        """``(fiscal_year, fiscal_period)`` of the last closed month."""
        y, m = parse_month(self.cfg["project"]["as_of"])
        return cal_to_fiscal(y, m, self.fy_start_month)

    @property
    def as_of_ord(self) -> int:
        """The as-of month as ``fiscal_year * 100 + fiscal_period``."""
        return period_ord(*self.as_of)

    @property
    def pay_period_days(self) -> int:
        """``[pay_periods] days``: the length of a pay period in days (default 14).

        A payroll line with an earn date (the last day of its pay period) covers this many days
        ending on it (:func:`finrep.tables.earned_fte`, P90).
        """
        pp = self.cfg.get("pay_periods")
        return int(pp.get("days", 14)) if isinstance(pp, dict) else 14

    def pay_periods(self, count: int | None = None) -> list[tuple[dt.date, dt.date]]:
        """Return the last ``count`` pay periods ending on or before the end of the as-of month.

        Read from ``[pay_periods]``: ``end`` (any period's last day, ``YYYY-MM-DD``), ``days``
        (length, default 14) and ``count`` (default 4). Returns ``(first_day, last_day)`` pairs,
        oldest first, or ``[]`` when the section is absent.
        """
        pp = self.cfg.get("pay_periods")
        if not pp:
            return []
        days = int(pp.get("days", 14))
        count = int(count or pp.get("count", 4))
        y, m = parse_month(self.cfg["project"]["as_of"])
        month_end = dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)
        end = dt.date.fromisoformat(str(pp["end"]))
        step = dt.timedelta(days=days)
        while end > month_end:
            end -= step
        while end + step <= month_end:
            end += step
        ends = [end - step * k for k in range(count)][::-1]
        return [(e - dt.timedelta(days=days - 1), e) for e in ends]

    @property
    def as_of_label(self) -> str:
        """The as-of month as ``Mon YYYY``."""
        y, m = parse_month(self.cfg["project"]["as_of"])
        return dt.date(y, m, 1).strftime("%b %Y")

    @property
    def thresholds(self) -> dict:
        """``[thresholds]`` over the defaults.

        Variance percent and dollars, whether both are needed, and the minimum cell headcount.
        """
        t = dict(var_pct=10.0, var_usd=25000.0, require_both=True, min_cell_headcount=3)
        t.update(self.cfg.get("thresholds", {}))
        return t

    @property
    def filter_accounts(self) -> list[str] | None:
        """``[filter] accounts``: the Account Numbers a build reads, as text.

        None (no ``[filter]``) reads every account.
        """
        if "filter" not in self.cfg:
            return None
        return [str(a).strip() for a in self.cfg["filter"].get("accounts", [])]

    @property
    def waivers_enabled(self) -> bool:
        """``[checks] waivers`` (default False): whether waivers are applied.

        When True, waivers.csv is applied and uncovered waivable failures block the build.
        """
        return bool(self.cfg.get("checks", {}).get("waivers", False))

    @property
    def indirect(self) -> list[dict]:
        """The ``[[indirect]]`` rate entries, in file order."""
        return list(self.cfg.get("indirect", []))

    @property
    def notebooks(self) -> dict[str, Path]:
        """``[notebooks]`` entries as files.

        A name in :data:`BUILTIN_NOTEBOOKS` is a report shipped with finrep; anything else is a
        ``.ipynb`` path relative to the project root.
        """
        return {
            k: NOTEBOOK_DIR / f"{v}.ipynb" if v in BUILTIN_NOTEBOOKS else (self.root / v).resolve()
            for k, v in self.cfg.get("notebooks", {}).items()
        }

    @property
    def out_dir(self) -> Path:
        """``[paths] out`` resolved against the project root (default ``<root>/out``)."""
        return self.path("out") if "out" in self.cfg.get("paths", {}) else self.root / "out"

    # ---- paths and periods ----------------------------------------------------------
    def path(self, key: str) -> Path:
        """Resolve ``[paths].key`` (or ``[budget].key``) against the project root."""
        for section in ("paths", "budget"):
            if key in self.cfg.get(section, {}):
                return (self.root / self.cfg[section][key]).resolve()
        raise KeyError(key)

    def has(self, key: str) -> bool:
        """Tell whether ``[paths]`` or ``[budget]`` names ``key``."""
        return any(key in self.cfg.get(s, {}) for s in ("paths", "budget"))

    def cal_to_period(self, year: int, month: int) -> tuple[int, int]:
        """Calendar ``(year, month)`` -> ``(fiscal_year, fiscal_period)`` of this project."""
        return cal_to_fiscal(year, month, self.fy_start_month)

    def period_to_cal(self, fy: int, fp: int) -> tuple[int, int]:
        """``(fiscal_year, fiscal_period)`` -> calendar ``(year, month)`` of this project."""
        y, m, _ = ua_period_to_calendar(fy, fp, self.fy_start_month)
        return y, m

    def month_label(self, fy: int, fp: int) -> str:
        """Format a fiscal period as ``Mon YYYY``."""
        y, m = self.period_to_cal(fy, fp)
        return dt.date(y, m, 1).strftime("%b %Y")

    def months(self) -> list[tuple[int, int]]:
        """Every ``(fiscal_year, fiscal_period)`` from ``period_start`` to ``period_end``."""
        s = parse_month(self.cfg["project"]["period_start"])
        e = parse_month(self.cfg["project"]["period_end"])
        return [self.cal_to_period(y, m) for y, m in month_range(s, e)]

    def month_frame(self) -> pd.DataFrame:
        """Return every month of the project as ``period_ord, month`` (``Mon YYYY``), in order."""
        return pd.DataFrame(
            [(period_ord(fy, fp), self.month_label(fy, fp)) for fy, fp in self.months()],
            columns=["period_ord", "month"],
        )

    def report_fy(self, fy: int, fp: int) -> int:
        """Fiscal year of a period in the *reporting* calendar (``report_fy_start_month``)."""
        y, m = self.period_to_cal(fy, fp)
        return cal_to_fiscal(y, m, self.report_fy_start_month)[0]

    # ---- tables ---------------------------------------------------------------------
    def table(self, key: str) -> pd.DataFrame:
        """Return an input table; an absent optional table is an empty frame with its columns."""
        if key in self.tables:
            return self.tables[key]
        if key in OPTIONAL_TABLES:
            return pd.DataFrame(columns=REQUIRED_COLUMNS[key])
        raise ConfigError(f"required table missing: {key}")


def team_map_shares(tm: pd.DataFrame) -> tuple[pd.DataFrame, list[Issue]]:
    """Each person's share of their labor per ``team_map`` row (decision P69).

    A person with one row has share 1 there, whatever ``alloc_pct`` says (as before P69). A person
    with several rows is split across them in proportion to ``alloc_pct``, which must then be a
    positive number on each of those rows; the shares are normalized to sum to 1, so 50/50, 0.4/0.4
    and 25/25 all split evenly.

    Parameters
    ----------
    tm : pandas.DataFrame
        The ``team_map`` table, read as text.

    Returns
    -------
    shares : pandas.DataFrame
        ``person_id``, ``team``, ``wbs``, ``labor_category`` and ``share``, one row per
        ``team_map`` row.
    issues : list of Issue
        R7 for a repeated ``person_id`` without a positive ``alloc_pct`` on each of its rows (the
        ids are not printed: §9).
    """
    t = tm.copy()
    t["person_id"] = t["person_id"].astype(str)
    n = t.groupby("person_id")["person_id"].transform("size")
    pct = (
        pd.to_numeric(t["alloc_pct"], errors="coerce")
        if "alloc_pct" in t.columns
        else pd.Series(float("nan"), index=t.index)
    )
    bad = (n > 1) & ~(pct > 0)
    issues = []
    if bad.any():
        rows = [str(i + 2) for i in t.index[bad]]
        issues.append(
            Issue(
                "R7",
                "team_map",
                f"{t.loc[bad, 'person_id'].nunique()} person(s) have several rows but no "
                f"positive alloc_pct on file row(s) {', '.join(rows[:12])}"
                f"{' ...' if len(rows) > 12 else ''}: "
                "a person split across rows needs each row's share in alloc_pct",
            )
        )
    t["share"] = 1.0
    multi = n > 1
    t.loc[multi, "share"] = (
        pct[multi] / pct[multi].groupby(t.loc[multi, "person_id"]).transform("sum")
    ).fillna(0.0)
    return t[["person_id", "team", "wbs", "labor_category", "share"]].reset_index(
        drop=True
    ), issues


def _read_text_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def _check_sections(cfg: dict, toml_path: Path) -> None:
    """Require the ``[project]`` and ``[paths]`` sections and the ``[project]`` keys.

    Parameters
    ----------
    cfg : dict
        The parsed ``finrep.toml``.
    toml_path : pathlib.Path
        Its location, named in the message.

    Raises
    ------
    ConfigError
        A section or one of ``name``, ``as_of``, ``period_start``, ``period_end`` is missing.
        These are hard errors whatever ``strict`` says: nothing else can be checked without them.
    """
    for key in ("project", "paths"):
        if key not in cfg:
            raise ConfigError(f"[{key}] section missing in {toml_path}")
    for key in ("name", "as_of", "period_start", "period_end"):
        if key not in cfg["project"]:
            raise ConfigError(f"[project].{key} missing")


def _check_adapter(p: Project) -> None:
    """Check ``[project] adapter`` and ``period_13``, and the ``ua_reports`` folder if needed.

    Parameters
    ----------
    p : Project
        Receives R7 issues in :attr:`Project.issues`.
    """
    if p.period_13 not in PERIOD_13:
        p.issues.append(
            Issue(
                "R7",
                "project.period_13",
                f"period_13 = {p.period_13!r}; use one of {list(PERIOD_13)}",
            )
        )
    if p.adapter not in ADAPTERS:
        p.issues.append(
            Issue(
                "R7",
                "project.adapter",
                f"unknown adapter {p.adapter!r}; use one of {list(ADAPTERS)}",
            )
        )
    elif p.adapter == "ua_analytics":
        if not p.has("ua_reports"):
            p.issues.append(
                Issue(
                    "R7",
                    "ua_reports",
                    '[paths] ua_reports is required when adapter = "ua_analytics"',
                )
            )
        elif not p.path("ua_reports").is_dir():
            p.issues.append(Issue("R7", "ua_reports", f"folder not found: {p.path('ua_reports')}"))


def _check_filter(p: Project) -> None:
    """Check that a ``[filter]`` section lists at least one account number.

    Parameters
    ----------
    p : Project
        Receives an R7 issue in :attr:`Project.issues` when ``[filter]`` is present but
        ``accounts`` is not a non-empty list of non-blank strings or integers.
    """
    cfg = p.cfg
    if "filter" not in cfg:
        return
    acc = cfg["filter"].get("accounts") if isinstance(cfg["filter"], dict) else None
    if (
        not isinstance(acc, list)
        or not acc
        or any(
            isinstance(a, bool) or not isinstance(a, (str, int)) or not str(a).strip() for a in acc
        )
    ):
        p.issues.append(
            Issue(
                "R7",
                "filter.accounts",
                "[filter] accounts must list at least one account number, "
                'e.g. accounts = ["1000001", "1000003"]; remove [filter] to report every '
                "account",
            )
        )


def _check_forecast(p: Project) -> None:
    """Check the ``[forecast]`` section: ``labor`` and ``run_rate_months``.

    Parameters
    ----------
    p : Project
        Receives R7 issues in :attr:`Project.issues` when ``labor`` is outside
        :data:`LABOR_FORECASTS` or ``run_rate_months`` is not a whole number of 1 or more.
    """
    cfg = p.cfg
    if "forecast" not in cfg:
        return
    fc = cfg["forecast"] if isinstance(cfg["forecast"], dict) else {}
    if not isinstance(cfg["forecast"], dict) or fc.get("labor", "detailed") not in LABOR_FORECASTS:
        p.issues.append(
            Issue(
                "R7",
                "forecast.labor",
                f"[forecast] labor = {fc.get('labor')!r}; "
                'use "detailed" (labor_forecast.csv) or "run_rate"',
            )
        )
    n = fc.get("run_rate_months", 3)
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        p.issues.append(
            Issue(
                "R7",
                "forecast.run_rate_months",
                f"[forecast] run_rate_months = {n!r}; use a whole number of months, 1 or more",
            )
        )


def _check_notebooks(p: Project) -> None:
    """Check that every ``[notebooks]`` entry names a shipped report or an existing file.

    Parameters
    ----------
    p : Project
        Receives an R7 issue in :attr:`Project.issues` per notebook that is not found, with a
        hint naming :data:`BUILTIN_NOTEBOOKS`.
    """
    for key, nb in p.notebooks.items():
        if not nb.is_file():
            hint = (
                f'; the ledger reports ship with finrep: write {key} = "{nb.stem}"'
                if nb.stem in BUILTIN_NOTEBOOKS
                else f"; a report shipped with finrep is named one of {list(BUILTIN_NOTEBOOKS)}"
            )
            p.issues.append(Issue("R7", f"notebooks.{key}", f"notebook not found: {nb}{hint}"))


def _load_wbs(p: Project) -> pd.DataFrame:
    """Read the WBS table into ``p.tables["wbs"]`` and run its integrity checks (R10).

    Parameters
    ----------
    p : Project
        Receives the table and the issues from :func:`finrep.validate.check_wbs`.

    Returns
    -------
    pandas.DataFrame
        The WBS table, as :func:`finrep.validate.read_wbs_csv` reads it.
    """
    wbs = read_wbs_csv(p.path("wbs"))
    p.tables["wbs"] = wbs
    p.issues.extend(check_wbs(wbs))
    return wbs


def _load_tables(p: Project) -> None:
    """Read every table in :data:`REQUIRED_COLUMNS` into ``p.tables`` (rule R7).

    A table that is not configured or whose file is missing is an R7 issue unless it is in
    :data:`OPTIONAL_TABLES`; one with missing columns is an R7 issue and is not loaded.
    ``wbs`` and ``default_wbs`` columns are normalised with :func:`finrep.validate.try_norm`.

    Parameters
    ----------
    p : Project
        Receives the tables and the issues.
    """
    for key, cols in REQUIRED_COLUMNS.items():
        if not p.has(key):
            if key in OPTIONAL_TABLES:
                continue
            p.issues.append(Issue("R7", key, "required table not configured"))
            continue
        path = p.path(key)
        if not path.exists():
            if key in OPTIONAL_TABLES:
                continue
            p.issues.append(Issue("R7", key, f"file not found: {path}"))
            continue
        df = _read_text_csv(path)
        missing = [c for c in cols if c not in df.columns]
        if missing:
            p.issues.append(Issue("R7", key, f"missing columns {missing} in {path}"))
            continue
        if "wbs" in df.columns:
            df["wbs"] = df["wbs"].map(try_norm)
        if "default_wbs" in df.columns:
            df["default_wbs"] = df["default_wbs"].map(try_norm)
        p.tables[key] = df


def _is_month(value) -> bool:
    """Tell whether ``value`` is ``YYYY-MM`` (or an ISO date) with a month from 1 to 12."""
    try:
        return 1 <= parse_month(str(value).strip())[1] <= 12
    except (ValueError, ConfigError):
        return False


def _lien_issues(liens: pd.DataFrame, wbs: pd.DataFrame | None) -> list[str]:
    """Return what is wrong with ``liens.csv``, one message per problem (rule R7).

    Every row needs a unique ``id``, a ``kind`` in :data:`LIEN_KINDS`, a ``wbs`` code of
    ``wbs.csv``, a ``cost`` that is a number of at least 0 and an ``opened`` month; ``closed``,
    when given, is a month. A lien also needs a ``task`` and a ``justification``, and its
    ``encumbered`` amount cannot exceed its cost.
    """
    out = []
    cost = pd.to_numeric(liens["cost"], errors="coerce")
    held = pd.to_numeric(
        liens.get("encumbered", pd.Series("", index=liens.index)), errors="coerce"
    )
    closed = liens.get("closed", pd.Series("", index=liens.index)).str.strip()
    codes = set(wbs["wbs"]) if wbs is not None else set()
    lien = liens["kind"].eq("lien")
    for bad, message in (
        (liens["id"].duplicated() | liens["id"].eq(""), "id missing or repeated"),
        (~liens["kind"].isin(LIEN_KINDS), f"kind is not one of {list(LIEN_KINDS)}"),
        (~liens["wbs"].isin(codes), "wbs is not a code of wbs.csv"),
        (~(cost >= 0), "cost is not a number of at least 0"),
        (~liens["opened"].map(_is_month).astype(bool), "opened is not YYYY-MM"),
        (closed.ne("") & ~closed.map(_is_month).astype(bool), "closed is not YYYY-MM"),
        (
            lien & (liens["task"].str.strip().eq("") | liens["justification"].str.strip().eq("")),
            "a lien needs a task and a justification",
        ),
        (held.fillna(0.0) > cost.fillna(0.0), "encumbered exceeds cost"),
        (held.fillna(0.0).gt(0) & ~lien, "only a lien can be encumbered"),
    ):
        if bad.any():
            out.append(f"{message}: {sorted(liens.loc[bad, 'id'])}")
    return out


def _po_map_issues(po_map: pd.DataFrame, wbs: pd.DataFrame | None) -> list[str]:
    """Return what is wrong with ``po_map.csv``, one message per problem (rule R7, P89).

    Every row needs a ``doc_number`` (a document number or a purchase order number) and either a
    ``spec`` or a ``wbs`` of ``wbs.csv``, not both. The rows of one ``doc_number`` and ``account``
    (blank: every account) split it by ``pct``, which must be numbers above 0 adding to 100; a
    split row cannot name a spec, so a spec's actuals and open orders are never a share of a line.
    """
    out = []
    col = lambda c: po_map.get(c, pd.Series("", index=po_map.index)).astype(str).str.strip()  # noqa: E731
    doc, spec, code, acct, pct_raw = (
        col("doc_number"),
        col("spec"),
        col("wbs"),
        col("account"),
        col("pct"),
    )
    pct = pd.to_numeric(pct_raw.replace("", "100"), errors="coerce")
    codes = set(wbs["wbs"]) if wbs is not None else None
    known = code.map(try_norm).isin(codes) if codes is not None else code.ne("")
    group = doc + "\x1f" + acct
    split = group.duplicated(keep=False)
    total = pct.groupby(group).transform("sum")
    for bad, message in (
        (doc.eq(""), "doc_number missing"),
        (spec.eq("") & code.eq(""), "needs a spec or a wbs"),
        (spec.ne("") & code.ne(""), "has both a spec and a wbs"),
        (code.ne("") & ~known, "wbs is not a code of wbs.csv"),
        (~(pct > 0) | (pct > 100), "pct is not a number above 0 and at most 100"),
        (split & spec.ne(""), "a split row cannot name a spec"),
        ((total - 100).abs() > 1e-6, "pct of one doc_number and account does not add to 100"),
    ):
        if bad.any():
            out.append(f"{message}: {sorted(set(doc[bad]))}")
    return out


def _check_enumerations(p: Project) -> None:
    """Check ``object_codes.eoc``, ``changes.status``, ``team_map`` shares and funding months (R7).

    Parameters
    ----------
    p : Project
        Its loaded tables are checked; issues go to :attr:`Project.issues`. ``eoc`` must be in
        :data:`EOC_ENUM`, ``status`` in :data:`CHANGE_STATUSES`, and a person split across
        ``team_map`` rows needs ``alloc_pct`` (see :func:`team_map_shares`). The optional
        ``funding.available_from`` is ``YYYY-MM`` or blank.
    """
    oc = p.tables.get("object_codes")
    if oc is not None:
        bad = sorted(set(oc["eoc"]) - set(EOC_ENUM))
        if bad:
            p.issues.append(Issue("R7", "object_codes", f"eoc outside enumeration: {bad}"))
    ch = p.tables.get("changes")
    if ch is not None and len(ch):
        bad = sorted(set(ch["status"]) - CHANGE_STATUSES)
        if bad:
            p.issues.append(Issue("R7", "changes", f"status outside enumeration: {bad}"))
    tm = p.tables.get("team_map")
    if tm is not None and len(tm):
        p.issues.extend(team_map_shares(tm)[1])
    pm = p.tables.get("po_map")
    if pm is not None and len(pm):
        p.issues.extend(Issue("R7", "po_map", m) for m in _po_map_issues(pm, p.tables.get("wbs")))
    li = p.tables.get("liens")
    if li is not None and len(li):
        p.issues.extend(Issue("R7", "liens", m) for m in _lien_issues(li, p.tables.get("wbs")))
    fu = p.tables.get("funding")
    if fu is not None and "available_from" in fu.columns:
        given = fu["available_from"].str.strip()
        bad = sorted(given[given.ne("") & ~given.map(_is_month).astype(bool)])
        if bad:
            p.issues.append(Issue("R7", "funding", f"available_from is not YYYY-MM: {bad}"))


def _check_chargeable(p: Project, wbs: pd.DataFrame) -> None:
    """Check that forecast, baseline and change rows sit on chargeable WBS elements (R10).

    Parameters
    ----------
    p : Project
        Its ``labor_forecast``, ``nonlabor_forecast``, ``baseline`` and ``changes`` tables are
        checked; issues go to :attr:`Project.issues`.
    wbs : pandas.DataFrame
        The WBS table from :func:`_load_wbs`; ``chargeable == "Y"`` rows are allowed.
    """
    for key in ("labor_forecast", "nonlabor_forecast", "baseline", "changes"):
        t = p.tables.get(key)
        if t is not None and len(t):
            chargeable = set(wbs.loc[wbs["chargeable"].eq("Y"), "wbs"])
            bad = sorted(set(t["wbs"]) - chargeable)
            if bad:
                p.issues.append(Issue("R10", key, f"rows on non-chargeable WBS: {bad}"))


def load_project(toml_path: str | Path, strict: bool = True) -> Project:
    """Read ``finrep.toml`` and every table it names, applying rule R7.

    Parameters
    ----------
    toml_path : str or pathlib.Path
        The project configuration file.
    strict : bool, optional
        If True (default), raise :class:`ConfigError` on any hard error; otherwise collect
        them in :attr:`Project.issues` and return.

    Returns
    -------
    Project

    Raises
    ------
    ConfigError
        A required table or column is missing, a WBS integrity rule (R10) fails, a
        ``changes.status`` value is outside the enumeration, ``[project] adapter`` is not one of
        :data:`ADAPTERS`, ``adapter = "ua_analytics"`` without an existing ``[paths] ua_reports``
        folder (with that adapter the four ``[paths]`` extract keys are not used), ``[filter]``
        without a non-empty ``accounts`` list, or a ``[forecast]`` value that is not allowed
        (``labor`` other than ``"detailed"``/``"run_rate"``, ``run_rate_months`` not a whole number
        of 1 or more), or a ``[notebooks]`` entry that is neither a report
        shipped with finrep (:data:`BUILTIN_NOTEBOOKS`) nor an existing file.
    """
    toml_path = Path(toml_path).resolve()
    with open(toml_path, "rb") as f:
        cfg = tomllib.load(f)
    p = Project(root=toml_path.parent, cfg=cfg)
    _check_sections(cfg, toml_path)
    _check_adapter(p)
    _check_filter(p)
    _check_forecast(p)
    _check_notebooks(p)
    wbs = _load_wbs(p)
    _load_tables(p)
    _check_enumerations(p)
    _check_chargeable(p, wbs)
    if strict and p.issues:
        raise ConfigError("\n".join(map(str, p.issues)))
    return p
