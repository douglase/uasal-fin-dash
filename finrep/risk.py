# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Monte Carlo cost risk on the estimate at completion (P77).

Labor is drawn by WBS element and hardware by spec.

The estimate at completion (9a) is the actuals to date (7c) plus the estimate to complete
(8a + 8b + 8c). This module draws the uncertain part of the estimate to complete many times and
reports the spread of the EAC that results:

- **labor**: each WBS leaf's remaining labor (the salary and fringe forecast rows after the
  as-of month) with a 1σ uncertainty from ``labor_risk.csv`` (``[risk] labor``) for that element
  or its nearest listed ancestor, else ``[risk] labor_uncertainty`` (default 20%);
- **hardware**: each pdmbomgen spec's remaining estimate with the ``Uncertainty`` of
  ``costs.csv``, else ``[risk] hardware_uncertainty`` (default 20%);
- each item carries the indirect cost the ``[[indirect]]`` rates put on it, so indirect moves
  with its base: in the project total only, since F1's labor and hardware parts are direct cost;
- everything else is held at its point value: actuals, the non-labor forecast and its indirect.

Beside the trials, every curve and table carries the **all-realized** value: each item at its
point plus its stated upside σ+ (the ``+`` side of its uncertainty), summed with the fixed part. It
is a deterministic bound to read the spread against, not a percentile (P78).

The engine is pdmbomgen's (:mod:`bomgen.mc`, design D15): its uncertainty grammar
(``20%``, ``+40%/-15%``, ``2000``, ``+3000/-1000``), its split-normal draws with Best as the
median and 1σ to the 16th and 84th percentiles, its Gaussian copula with one correlation
``rho`` (default 0.3), its clipping of draws below zero, its seed. Install it with
``pip install -e ".[pdmbomgen]"``. The same items, seed and number of trials give pdmbomgen's
own numbers.

A dollar uncertainty is allowed only on a WBS leaf; a summary element takes a percentage, which
applies to each leaf under it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from finrep.tables import HARDWARE_EOCS, LABOR_EOCS

#: ``[risk]`` defaults (pdmbomgen's: ρ = 0.3, seed 0, 20% when in doubt; 50,000 trials).
RISK_DEFAULTS = {
    "labor": "",
    "labor_uncertainty": "20%",
    "hardware_uncertainty": "20%",
    "rho": 0.3,
    "trials": 50_000,
    "seed": 0,
}

#: Percentiles reported, as fractions.
LEVELS = {"P16": 0.16, "P50": 0.50, "P70": 0.70, "P84": 0.84}

#: The curves :meth:`RiskResult.cumulative` draws: F1's direct labor and hardware parts, and the
#: whole project.
CURVES = {"Labor": LABOR_EOCS, "Hardware": HARDWARE_EOCS, "Total": None}

ITEM_COLUMNS = [
    "kind",
    "key",
    "wbs",
    "title",
    "direct",
    "point",
    "uncertainty",
    "source",
    "people",
    "person_keys",
]


def _mc():
    try:
        from bomgen import mc
    except ImportError:
        raise ImportError(
            "the cost-risk report needs pdmbomgen's Monte Carlo (bomgen.mc): "
            'pip install -e ".[pdmbomgen]"'
        ) from None
    return mc


def parse_uncertainty(text: str, best: float) -> tuple[float, float]:
    """``(sigma_minus, sigma_plus)`` in dollars: :func:`bomgen.mc.parse_uncertainty` on ``text``.

    ``text`` is never blank here.

    Raises
    ------
    ValueError
        ``text`` is empty or outside pdmbomgen's grammar (:class:`bomgen.mc.UncertaintyError` is a
        ``ValueError``).
    """
    return _mc().parse_uncertainty(str(text or ""), float(best))


# ---------------------------------------------------------------- settings and labor_risk.csv


def settings(project) -> dict:
    """``[risk]`` with defaults filled in (see :data:`RISK_DEFAULTS`)."""
    s = dict(RISK_DEFAULTS)
    r = project.cfg.get("risk", {})
    s.update(r if isinstance(r, dict) else {})
    return s


def risk_issues(project) -> list[tuple[str, str]]:
    """Problems with ``[risk]`` and ``labor_risk.csv``, as ``(field, message)``.

    ``[risk]`` only changes the report, so these are checked when the report runs
    (:func:`eac_risk` raises on them), never by ``finrep build``.
    """
    r = project.cfg.get("risk", {})
    if not isinstance(r, dict):
        return [("risk", "[risk] must be a table")]
    s = settings(project)
    issues = []
    rho = s["rho"]
    if isinstance(rho, bool) or not isinstance(rho, (int, float)) or not 0 <= rho < 1:
        issues.append(
            ("risk.rho", f"[risk] rho = {rho!r}; use a number from 0 up to (not including) 1")
        )
    for k, lo in (("trials", 1000), ("seed", 0)):
        v = s[k]
        if isinstance(v, bool) or not isinstance(v, int) or v < lo:
            issues.append(
                (f"risk.{k}", f"[risk] {k} = {v!r}; use a whole number of at least {lo}")
            )
    for k in ("labor_uncertainty", "hardware_uncertainty"):
        try:
            parse_uncertainty(s[k], 100.0)
            if "%" not in str(s[k]):
                issues.append(
                    (
                        f"risk.{k}",
                        f'[risk] {k} = {s[k]!r}; a default must be a percentage, e.g. "20%"',
                    )
                )
        except ValueError as e:
            issues.append((f"risk.{k}", f"[risk] {k}: {e}"))
    if s["labor"]:
        issues += read_labor_risk(project)[1]
    return issues


def read_labor_risk(project) -> tuple[pd.DataFrame, list[tuple[str, str]]]:
    """``labor_risk.csv`` (``[risk] labor``): ``wbs, uncertainty[, note]``, checked.

    Returns
    -------
    table : pandas.DataFrame
        ``wbs`` (normalized), ``uncertainty``, ``note``; empty when ``[risk] labor`` is not set.
    issues : list of (str, str)
        A missing file or column, a WBS code not in ``wbs.csv``, a code listed twice, an
        uncertainty outside the grammar, or a dollar uncertainty on a summary element.
    """
    from finrep.validate import norm_code

    s = settings(project)
    empty = pd.DataFrame(columns=["wbs", "uncertainty", "note"])
    if not s["labor"]:
        return empty, []
    path = project.root / s["labor"]
    if not path.exists():
        return empty, [("risk.labor", f"file not found: {path}")]
    t = pd.read_csv(path, dtype=str, keep_default_na=False)
    t.columns = [c.strip() for c in t.columns]
    miss = [c for c in ("wbs", "uncertainty") if c not in t.columns]
    if miss:
        return empty, [("risk.labor", f"missing columns {miss} in {path}")]
    if "note" not in t.columns:
        t["note"] = ""
    t["wbs"] = t["wbs"].map(lambda c: norm_code(str(c)) if str(c).strip() else "")
    t = t[t["wbs"].ne("") | t["uncertainty"].str.strip().ne("")]
    issues = []
    wbs = project.table("wbs")
    known, leaves = set(wbs["wbs"]), set(wbs["wbs"]) - set(wbs["parent"])
    if bad := sorted(set(t["wbs"]) - known):
        issues.append(("risk.labor", f"WBS code(s) not in wbs.csv: {bad}"))
    if dup := sorted(t.loc[t["wbs"].duplicated(), "wbs"].unique()):
        issues.append(("risk.labor", f"WBS code(s) listed more than once: {dup}"))
    for _, r in t.iterrows():
        try:
            parse_uncertainty(r["uncertainty"], 100.0)
        except ValueError as e:
            issues.append(("risk.labor", f"{r['wbs']}: {e}"))
            continue
        if "%" not in r["uncertainty"] and r["wbs"] in known and r["wbs"] not in leaves:
            issues.append(
                (
                    "risk.labor",
                    (
                        f"{r['wbs']}: a dollar uncertainty ({r['uncertainty']}) on a summary "
                        "element; give a percentage, which applies to each element under it"
                    ),
                )
            )
    return t[["wbs", "uncertainty", "note"]].reset_index(drop=True), issues


# ---------------------------------------------------------------- the items


def risk_items(
    fact: pd.DataFrame, project, hw: pd.DataFrame | None = None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the uncertain items (:data:`ITEM_COLUMNS`) and the forecast rows behind them.

    Each forecast row is tagged with its item.

    One labor item per WBS leaf with labor forecast rows after the as-of month, one hardware
    item per pdmbomgen spec with a remainder. ``direct`` is the item's forecast before indirect;
    ``point`` adds the ``[[indirect]]`` rows its base attracts, computed once for all items.
    """
    from finrep.forecast import indirect_etc
    from finrep.model import ancestors

    s = settings(project)
    after = fact["period_ord"].gt(project.as_of_ord)
    lab = fact[fact["source"].eq("labor_fcst") & after].assign(
        kind="labor", key=lambda d: d["wbs"]
    )
    hwr = fact[fact["source"].eq("hw_fcst") & after].assign(
        kind="hardware", key=lambda d: d["spec"]
    )
    rows = pd.concat([lab, hwr], ignore_index=True)
    if not len(rows):
        return pd.DataFrame(columns=ITEM_COLUMNS), rows
    table, _ = read_labor_risk(project)
    given = dict(zip(table["wbs"], table["uncertainty"]))
    anc = ancestors(project.table("wbs"))
    title = dict(zip(project.table("wbs")["wbs"], project.table("wbs")["title"]))
    hw_unc = {}
    if hw is not None and len(hw) and "uncertainty" in hw.columns:
        hw_unc = {str(k): str(v).strip() for k, v in zip(hw["spec"], hw["uncertainty"].fillna(""))}
    items, indirect = [], []
    for (kind, key), g in rows.groupby(["kind", "key"], sort=False):
        ind = indirect_etc(project, g)
        indirect.append(ind.assign(kind=kind, key=key, eoc="INDIRECT"))
        direct = float(g["amount"].sum())
        if kind == "labor":
            hit = next((c for c in [key] + anc.get(key, [])[::-1] if c in given), None)
            unc, src = (
                (given[hit], f"labor_risk.csv {hit}")
                if hit is not None
                else (s["labor_uncertainty"], "[risk] labor_uncertainty (default)")
            )
            people = tuple(sorted(set(g.loc[g["person_key"].astype(str).ne(""), "person_key"])))
        else:
            u = hw_unc.get(str(key), "")
            unc, src = (
                (u, "costs.csv Uncertainty")
                if u
                else (s["hardware_uncertainty"], "[risk] hardware_uncertainty (default)")
            )
            people = ()
        items.append(
            {
                "kind": kind,
                "key": key,
                "wbs": g["wbs"].iloc[0],
                "title": title.get(g["wbs"].iloc[0], ""),
                "direct": round(direct, 2),
                "point": round(direct + float(ind["amount"].sum()), 2),
                "uncertainty": unc,
                "source": src,
                "people": len(people),
                "person_keys": people,
            }
        )
    rows = pd.concat([rows] + [i for i in indirect if len(i)], ignore_index=True)
    return pd.DataFrame(items, columns=ITEM_COLUMNS), rows


# ---------------------------------------------------------------- the result


@dataclass
class RiskResult:
    """What :func:`eac_risk` returns.

    Attributes
    ----------
    items : pandas.DataFrame
        :data:`ITEM_COLUMNS` plus ``sigma_minus``, ``sigma_plus`` (dollars, on ``point``) and
        ``share`` (the item's share of the EAC's variance, pdmbomgen's measure; shares sum to 1).
        ``person_keys`` is for :func:`published_labor_groups` and is never published.
    draws : numpy.ndarray
        ``(trials, items)`` draws of each item's ``point``, from :func:`bomgen.mc.simulate`.
    fixed : float
        The part of the EAC held at its point value.
    eac_point, budget : float
        9a and 9b.
    funding : float or None
        Total of ``funding.csv``; None when there is none.
    settings : dict
        ``trials``, ``rho``, ``seed`` and the default uncertainties used.
    months : list of str
        The project's months, the columns of the profiles.
    as_of_month : str
        The as-of month's label.
    profile, direct_profile : numpy.ndarray
        ``(items, months)``: each item's point forecast by month, with and without its indirect.
    fixed_curve : dict of str to numpy.ndarray
        Per :data:`CURVES` entry, by month: what every trial has in common (the actuals to the
        as-of month and the forecast not drawn).
    """

    items: pd.DataFrame
    draws: np.ndarray
    fixed: float
    eac_point: float
    budget: float
    funding: float | None
    settings: dict = field(default_factory=dict)
    months: list = field(default_factory=list)
    as_of_month: str = ""
    profile: np.ndarray | None = None
    direct_profile: np.ndarray | None = None
    fixed_curve: dict = field(default_factory=dict)

    @property
    def eac(self) -> np.ndarray:
        """The EAC in each trial."""
        return self.fixed + self.draws.sum(axis=1)

    @property
    def realized_factor(self) -> np.ndarray:
        """Per item, ``(point + sigma_plus) / point``: its cost with its stated upside realized.

        An item with a zero point value keeps the factor 1 (nothing to scale).
        """
        pt = self.items["point"].to_numpy(float)
        up = pt + self.items["sigma_plus"].to_numpy(float)
        return np.divide(up, pt, out=np.ones_like(pt), where=pt != 0)

    @property
    def eac_realized(self) -> float:
        """The EAC with every uncertainty realized at its stated upside (P78).

        ``fixed + Σ (point + sigma_plus)``; a bound to read the trials against, not a percentile.
        """
        return round(float(self.fixed + (self.items["point"] + self.items["sigma_plus"]).sum()), 2)

    def realized(self, curve: str = "Total") -> np.ndarray:
        """By month: the cumulative cost of one :data:`CURVES` entry with every upside realized.

        Each item's monthly profile is scaled by :attr:`realized_factor`, as a trial scales it by
        its draw; ``Total`` ends at :attr:`eac_realized`.
        """
        f = self.realized_factor
        if curve == "Total":
            return np.cumsum(self.fixed_curve[curve] + f @ self.profile)
        mask = self.items["kind"].eq(curve.lower()).to_numpy()
        return np.cumsum(self.fixed_curve[curve] + f[mask] @ self.direct_profile[mask])

    def cumulative(
        self, curve: str = "Total", trials: np.ndarray | slice = slice(None)
    ) -> np.ndarray:
        """``(trials, months)`` cumulative cost per trial of one :data:`CURVES` entry.

        Each item's draw scales its whole monthly profile (a labor element drawn 20% high costs
        20% more in every remaining month). ``Labor`` and ``Hardware`` scale the direct profiles
        of their items; ``Total`` scales every item with its indirect, and ends at :attr:`eac`.
        """
        pt = self.items["point"].to_numpy(float)
        factors = np.divide(
            self.draws[trials], pt, out=np.ones_like(self.draws[trials]), where=pt != 0
        )
        if curve == "Total":
            return np.cumsum(self.fixed_curve[curve] + factors @ self.profile, axis=1)
        mask = self.items["kind"].eq(curve.lower()).to_numpy()
        return np.cumsum(
            self.fixed_curve[curve] + factors[:, mask] @ self.direct_profile[mask], axis=1
        )

    def bands(self, curve: str = "Total") -> pd.DataFrame:
        """By month: a curve's point cumulative cost, its P16, P50, P84 and all-realized cost.

        The percentiles are over all trials; ``realized`` is :meth:`realized` (P78).
        """
        cum = self.cumulative(curve)
        prof = (
            self.profile
            if curve == "Total"
            else self.direct_profile[self.items["kind"].eq(curve.lower()).to_numpy()]
        )
        out = pd.DataFrame(
            {"month": self.months, "point": np.cumsum(self.fixed_curve[curve] + prof.sum(axis=0))}
        )
        for lab in ("P16", "P50", "P84"):
            out[lab] = np.quantile(cum, LEVELS[lab], axis=0)
        out["realized"] = self.realized(curve)
        return out.round(2)

    def spaghetti(
        self, curves: list[str] = ("Labor", "Hardware", "Total"), n: int = 100, seed: int = 1
    ) -> pd.DataFrame:
        """Long table (``curve, trial, month, usd``) of ``n`` trials' cumulative curves.

        The same trials are picked for every curve.
        """
        pick = np.sort(
            np.random.default_rng(seed).choice(
                len(self.draws), size=min(n, len(self.draws)), replace=False
            )
        )
        return pd.concat(
            [
                pd.DataFrame(
                    {
                        "curve": c,
                        "trial": np.repeat(pick, len(self.months)),
                        "month": self.months * len(pick),
                        "usd": self.cumulative(c, pick).ravel().round(2),
                    }
                )
                for c in curves
            ],
            ignore_index=True,
        )

    def summary(self) -> pd.DataFrame:
        """Point value, percentiles, mean and all-realized value of the ETCs and of the EAC.

        Rows: the labor and hardware ETCs (the uncertain items), the part held at its point
        value, and the estimate at completion. ``realized`` is each row with every upside
        realized (P78).
        """
        up = self.items["point"] + self.items["sigma_plus"]
        rows = [
            (
                f"{k} ETC (uncertain)",
                self.items.loc[m, "point"].sum(),
                self.draws[:, m].sum(axis=1),
                up[m].sum(),
            )
            for k in ("labor", "hardware")
            for m in [self.items["kind"].eq(k).to_numpy()]
        ]
        rows += [
            ("held at point value", self.fixed, np.full(len(self.draws), self.fixed), self.fixed),
            ("estimate at completion", self.eac_point, self.eac, self.eac_realized),
        ]
        out = pd.DataFrame(
            [
                {
                    "point": p,
                    **{lab: np.quantile(d, q) for lab, q in LEVELS.items()},
                    "mean": d.mean(),
                    "realized": r,
                }
                for _, p, d, r in rows
            ],
            index=[name for name, *_ in rows],
        )
        return out.round(2)

    def confidence(self, amount: float) -> float:
        """Share of trials in which the EAC is at or below ``amount``."""
        return float((self.eac <= amount + 0.005).mean())

    def groups(self, by: pd.Series) -> pd.DataFrame:
        """Point, percentiles, all-realized value and variance share of the items by a grouping.

        ``by`` holds one label per item; ``realized`` is the group's ``Σ (point + sigma_plus)``.
        """
        out = []
        for g, idx in self.items.groupby(by.to_numpy(), sort=False).indices.items():
            d, sub = self.draws[:, idx].sum(axis=1), self.items.iloc[idx]
            out.append(
                {
                    "group": g,
                    "kind": sub["kind"].iloc[0],
                    "items": len(idx),
                    "point": round(sub["point"].sum(), 2),
                    **{lab: round(float(np.quantile(d, q)), 2) for lab, q in LEVELS.items()},
                    "realized": round(float((sub["point"] + sub["sigma_plus"]).sum()), 2),
                    "share": round(float(sub["share"].sum()), 4),
                }
            )
        return pd.DataFrame(
            out, columns=["group", "kind", "items", "point", *LEVELS, "realized", "share"]
        )


def eac_risk(fact: pd.DataFrame, project, hw: pd.DataFrame | None = None) -> RiskResult:
    """Monte Carlo on the estimate at completion, with each draw phased over the months.

    Parameters
    ----------
    fact : pandas.DataFrame
        ``fact_cost`` (:func:`finrep.project.read_fact_cost`); labor is person-keyed, so run
        locally.
    project : Project
        ``[risk]`` settings, ``labor_risk.csv``, ``[[indirect]]``, ``funding.csv``.
    hw : pandas.DataFrame, optional
        ``out/hardware.csv`` (spec ``uncertainty``); without it every spec takes the default.

    Raises
    ------
    ValueError
        A ``[risk]`` setting or ``labor_risk.csv`` problem (:func:`risk_issues`), or an
        uncertainty outside pdmbomgen's grammar.
    """
    from finrep.config import period_ord
    from finrep.model import columns_533

    if issues := risk_issues(project):
        raise ValueError("\n".join(f"{f}: {m}" for f, m in issues))
    s = settings(project)
    items, rows = risk_items(fact, project, hw)
    load = (items["point"] / items["direct"].where(items["direct"].ne(0))).fillna(1.0)
    sig = [parse_uncertainty(u, d) for u, d in zip(items["uncertainty"], items["direct"])]
    items["sigma_minus"] = (pd.Series([a for a, _ in sig], dtype=float) * load).round(2)
    items["sigma_plus"] = (pd.Series([b for _, b in sig], dtype=float) * load).round(2)
    trials = int(s["trials"])
    if len(items):
        mc = _mc().simulate(
            [
                {"spec": k, "best": p, "sigma_minus": a, "sigma_plus": b}
                for k, p, a, b in zip(
                    items["key"], items["point"], items["sigma_minus"], items["sigma_plus"]
                )
            ],
            n=trials,
            rho=float(s["rho"]),
            rng=int(s["seed"]),
        )
        draws, items["share"] = mc["spec_samples"], [sp["share"] for sp in mc["specs"]]
    else:
        draws, items["share"] = np.zeros((trials, 0)), pd.Series(dtype=float)

    # monthly profiles: actuals to the as-of month and forecast after it, as T1 and F1 count them
    ords = [period_ord(*m) for m in project.months()]
    asof = project.as_of_ord

    def by_month(r: pd.DataFrame) -> np.ndarray:
        v = np.zeros(len(ords))
        if len(r):
            o = (
                pd.to_numeric(r["fiscal_year"]) * 100 + pd.to_numeric(r["fiscal_period"])
            ).to_numpy()
            np.add.at(
                v,
                np.clip(np.searchsorted(ords, o), 0, len(ords) - 1),
                pd.to_numeric(r["amount"]).to_numpy(float),
            )
        return v

    keys = list(zip(items["kind"], items["key"]))
    per_item = {k: g for k, g in rows.groupby(["kind", "key"], sort=False)} if len(rows) else {}
    profile = np.array([by_month(per_item[k]) for k in keys]).reshape(len(keys), len(ords))
    direct_profile = np.array(
        [by_month(per_item[k][per_item[k]["eoc"].ne("INDIRECT")]) for k in keys]
    ).reshape(len(keys), len(ords))
    curve = fact[
        (fact["kind"].eq("actual") & fact["period_ord"].le(asof))
        | (fact["kind"].eq("forecast") & fact["period_ord"].gt(asof))
    ]
    fixed_curve = {"Total": by_month(curve) - profile.sum(axis=0)}
    for name, eocs in CURVES.items():
        if eocs:
            mask = items["kind"].eq(name.lower()).to_numpy()
            fixed_curve[name] = by_month(curve[curve["eoc"].isin(eocs)]) - direct_profile[
                mask
            ].sum(axis=0)

    tot = columns_533(fact, project, "eoc").loc["TOTAL"]
    fund = project.table("funding")
    return RiskResult(
        items=items,
        draws=draws,
        fixed=round(float(tot["9a"]) - float(items["point"].sum()), 2),
        eac_point=float(tot["9a"]),
        budget=float(tot["9b"]),
        funding=float(pd.to_numeric(fund["amount_available"]).sum()) if len(fund) else None,
        settings={
            k: s[k] for k in ("trials", "rho", "seed", "labor_uncertainty", "hardware_uncertainty")
        },
        months=[project.month_label(*m) for m in project.months()],
        as_of_month=project.month_label(*project.as_of),
        profile=profile,
        direct_profile=direct_profile,
        fixed_curve=fixed_curve,
    )


def published_labor_groups(items: pd.DataFrame, project, floor: int | None = None) -> pd.Series:
    """Map each item to the WBS code it is shown under, so no group has under ``floor`` people.

    A labor leaf with fewer people in its forecast than ``[thresholds] min_cell_headcount`` is
    shown with its parent, and so on up, until each shown group has enough people (or is the
    root). Hardware items keep their spec. Labels are ``"<code> <title>"`` for labor, and
    ``"Other labor (<codes>)"`` for leaves pooled at the root.
    """
    floor = int(project.thresholds["min_cell_headcount"]) if floor is None else floor
    wbs = project.table("wbs")
    parent = dict(zip(wbs["wbs"], wbs["parent"]))
    title = dict(zip(wbs["wbs"], wbs["title"]))
    lab = items["kind"].eq("labor")
    group = items["wbs"].where(lab, items["key"]).astype(str).copy()
    keys = items["person_keys"]
    while True:  # distinct people per group: one person on two leaves counts once
        counts = {g: len(set().union(*keys[lab & group.eq(g)])) for g in group[lab].unique()}
        small = [g for g, n in counts.items() if n < floor and parent.get(g, "")]
        if not small:
            break
        for g in small:
            group[lab & group.eq(g)] = parent[g]
    pooled = {
        g: sorted(items.loc[lab & group.eq(g), "wbs"])
        for g in group[lab].unique()
        if not parent.get(g, "")
    }

    def name(c):
        if c in pooled:
            return f"Other labor ({', '.join(pooled[c])})"
        return f"{c} {title.get(c, '')}".strip()

    return group.where(~lab, group.map(name))
