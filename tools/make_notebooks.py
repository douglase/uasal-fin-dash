#!/usr/bin/env python3
"""Write the generic ledger-project report notebook (outputs empty; committed). Plan §2, M7.

``finrep/notebooks/ledger_cost_report.ipynb`` is one document for both audiences: it opens with a
one-page *at a glance* section for performer and customer leadership (headline tiles, the
S-curve, the estimate's trend and bridge, decisions requested, findings), then carries the full
NF 533-style detail (T1-T8, F1-F8, F11, F16-F19) for the customer's financial management office
and the project team.

``finrep/notebooks/ledger_budget_report.ipynb`` is the complete budget by WBS element (collapsible table, F9 and F10).

``ledger_risk_report`` is the cost-risk tab: a Monte Carlo on the estimate at completion with labor
by WBS element and hardware by spec (:mod:`finrep.risk`, on pdmbomgen's engine; F12-F15).

Both read only a project's ``out/`` (built by ``finrep build -c``) through :mod:`finrep.tables` and
:mod:`finrep.figures`, never the raw ledger. ``finrep report -c`` executes it and exports offline
HTML. Run: ``python3 tools/make_notebooks.py``
"""

from pathlib import Path

import nbformat as nbf

ROOT = Path(__file__).resolve().parents[1]


def params_cell(config):
    """Build the parameters cell; ``finrep report -c`` rewrites CONFIG to the project reported."""
    return (
        "# Parameters (papermill-compatible): `finrep report -c` rewrites CONFIG "
        "to the project being reported\n"
        f'CONFIG = "{config}"'
    )


def _cells():
    cells, nav = [], []

    def md(s):
        cells.append(nbf.v4.new_markdown_cell(s.strip()))

    def code(s):
        cells.append(nbf.v4.new_code_cell(s.strip()))

    def sec(anchor, label, text):
        """Emit a section heading with an anchor the sticky navigation bar links to."""
        nav.append([label, anchor])
        md(f'<a id="{anchor}" class="finrep-anchor"></a>\n\n' + text.strip())

    return cells, md, code, sec, nav


PRELUDE = """
import json, datetime as dt
from pathlib import Path
import pandas as pd, altair as alt
from IPython.display import HTML, Markdown, display
from finrep.config import load_project
from finrep.project import read_fact_cost
from finrep import tables as T, figures as G, history as H
pd.set_option("display.float_format", lambda v: f"{v:,.2f}")
project = load_project(CONFIG); OUT = project.out_dir
fact = read_fact_cost(OUT)
meta = json.load(open(OUT / "meta.json")); chk = json.load(open(OUT / "checks.json"))
hw = pd.read_csv(OUT / "hardware.csv", dtype={"wbs": str, "spec": str, "need_by": str, "uncertainty": str, "vendor": str, "note": str},
                 keep_default_na=False, na_values={"best": [""], "remaining": [""]})
MONTHS = [project.month_label(fy, fp) for fy, fp in project.months()]
display(HTML(G.vega_bundle_html()))               # offline charts: the vega-embed bundle is inlined once
def show(chart, name): display(HTML(G.embed_html(chart, name)))
def banner():
    if meta["draft"]:
        display(HTML('<div style="border:2px solid #ec4647;padding:8px 12px;margin:8px 0;color:#191919"><b>DRAFT</b>: '
                     'a failed control is covered by an <i>unapproved</i> waiver (see the data-quality ledger).</div>'))
    display(Markdown(f"**{project.name}** · {meta['performer']} → {meta['customer']}"
                     + (f" · {meta['agreement']}" if meta.get("agreement") else "")
                     + (f" · accounts {', '.join(meta['filter_accounts'])} only" if meta.get("filter_accounts") else "")
                     + (" · labor forecast: run rate of the last closed months (F32)"
                        if meta.get("labor_forecast") == "run_rate" else "") + "  \\n"
                     f"**As of {meta['asof']}** (FY{meta['asof_fy']} period {meta['asof_fp']}) · built {meta['built']} · "
                     f"finrep `{meta['git_commit']}`" + (f" · data `{meta['data_commit']}`" if meta.get("data_commit") else "")
                     + f" · {meta['currency_note']}"))
"""


def _report_intro(md, code):
    """Title, parameters and prelude cells of the cost report."""
    md("""
# Monthly cost report
_Produced by `finrep report` from a project's `out/`. **Section A** is the one-page view for performer and customer
leadership: the estimate at completion, where the variance is, whether it is funded, and the decisions needed.
**Sections B onward** are the NF 533-style detail for the customer's financial management office and the project team.
Columns 7 to 10 are NASA Form 533M's (SEP 11; NPR 9501.2E), with the form's definitions: **7a** month actual ·
**7b** month plan · **7c** cumulative actual · **7d** cumulative plan · **8a** estimate to complete, next month ·
**8b** the month after · **8c** the balance · **9a** estimate at completion = 7c + 8a + 8b + 8c · **9b** budget
(baseline + authorized changes, in the form's contract-value column) · **10** unfilled orders (open purchase orders;
never cost). **VAC** = 9b − 9a (negative = projected overrun) is not a form column: it is the 9a/9b difference the
form's narrative remarks explain (sections A and D). Every number is a sum over one fact table, so the WBS view and
the element-of-cost view always agree (check R1)._
""")
    code(params_cell("../../examples/carruthers/finrep.toml"))
    code(PRELUDE + "\nbanner()")


def _report_section_a(md, code, sec):
    """Section A: headline tiles, F1, F8, decisions requested and findings, for leadership."""
    sec("a", "A. At a glance", "## A. At a glance")
    code("""
t1 = T.t1(fact, project); tot = t1.loc["TOTAL"]
t2 = T.t2(fact, project); t6 = T.t6(t2, project); t5 = T.t5(hw)
pct_complete = tot["7c"] / tot["9a"] if tot["9a"] else 0
fund = pd.read_csv(OUT / "tables" / "eac_by_fy.csv")
fund["cumulative EAC"], fund["cumulative funding"] = fund.eac.cumsum(), fund.funding.cumsum()
fund["shortfall"] = (fund["cumulative EAC"] - fund["cumulative funding"]).clip(lower=0)
gap = max(0.0, fund.eac.sum() - fund.funding.sum())
def tile(label, value, note=""):
    return (f'<div style="flex:1;min-width:150px;border:1px solid #e6e8eb;border-radius:8px;padding:12px 14px">'
            f'<div style="font-size:11px;color:#666">{label}</div><div style="font-size:26px;font-weight:700;color:#191919">{value}</div>'
            f'<div style="font-size:11px;color:#666">{note}</div></div>')
vac = tot["9b"] - tot["9a"]
hist = H.read(project, H.snapshot(fact, project)); trend = H.trend(hist, project)     # earlier reports from [paths] history, then this one
eac_move = trend.eac_change.iloc[-1] if len(trend) > 1 else 0.0
runway, run = T.funding_runway(fact, project)
display(HTML('<div style="display:flex;gap:10px;flex-wrap:wrap;margin:8px 0">' +
    tile("Current budget (9b)", f"${tot['9b']:,.0f}", "baseline + authorized changes") +
    tile("Estimate at completion (9a)", f"${tot['9a']:,.0f}", f"spent ${tot['7c']:,.0f} · to go ${tot['9a'] - tot['7c']:,.0f}") +
    tile("Variance at completion (9b − 9a)", f"{'−' if vac < 0 else '+'}${abs(vac):,.0f}", f"{vac / tot['9b']:+.1%} of budget · {'overrun' if vac < 0 else 'underrun'}" if tot['9b'] else "no budget loaded (baseline.csv)") +
    tile("Percent complete (cost)", f"{pct_complete:.0%}", f"as of {meta['asof']}") +
    tile("Funding gap", f"${gap:,.0f}", "EAC above total funding available" if gap else "fully funded") +
    tile("Open commitments (10)", f"${tot['10']:,.0f}", "purchase orders issued, not yet invoiced") +
    (tile(f"EAC since the {trend.report.iloc[-2]} report", f"{'+' if eac_move > 0 else '−'}${abs(eac_move):,.0f}",
          f"was ${trend.eac.iloc[-2]:,.0f} · {len(trend)} reports in the history") if len(trend) > 1 else
     tile("EAC since the last report", "n/a", "no earlier report in the history")) +
    tile("Funded through", run["funded_through"] or "not funded", (f"cost passes funding in {run['short_month']}" if run["short_month"] else "the forecast stays within the funding")
         + (f" · {run['rr_short_month']} at the run rate" if run["rr_short_month"] else "")) + "</div>"))
""")
    md("### Will it cost more than planned?")
    code("""
monthly = T.monthly_series(fact, project)
first = H.initial_projection(hist, project)       # the first report in the history; empty when this is the first
show(G.f1_scurve(monthly, project, budget=float(tot["9b"]), initial=first, title="F1. Cumulative cost: plan (gray), total actual then EAC (blue), and its parts: labor, hardware, indirect, travel, other direct; dashed = forecast"), "f1")
if len(first):
    display(Markdown(f"The dotted line is the **initial projection**: the cumulative cost the {first.attrs['report']} report, the first in the history, held for every month, "
                     f"ending at its estimate at completion of ${first.attrs['eac']:,.0f}. The estimate is now ${abs(tot['9a'] - first.attrs['eac']):,.0f} {'above' if tot['9a'] > first.attrs['eac'] else 'below'} it."))
""")
    md("### Is the estimate moving?")
    code("""
if len(trend) > 1:
    show(G.f16_eac_trend(trend), "f16")
    steps = H.bridge(hist, project, small=max(100.0, 0.02 * abs(eac_move)))
    display(Markdown(f"F17 splits the change since the **{trend.report.iloc[-2]}** report, {'+' if eac_move > 0 else '−'}${abs(eac_move):,.0f}, by cause: what was spent in the months closed "
                     "since then against what that report forecast for them, and what changed in the forecast for the months still ahead. "
                     "The first means the month went differently than expected; the second means the plan for the future changed."))
    show(G.f17_eac_bridge(steps), "f17")
    wc = H.wbs_change(hist, project); wc = wc[wc.change.abs().ge(0.5) | wc.wbs.eq("TOTAL")]
    display(HTML("<details><summary>The change by WBS element, and every report in the history</summary>"
                 + wc.rename(columns={"eac_before": f"EAC, {trend.report.iloc[-2]}", "eac": f"EAC, {trend.report.iloc[-1]}"}).style.hide(axis="index")
                   .format({c: "{:,.0f}" for c in wc.columns if c not in ("wbs", "title")} | {f"EAC, {trend.report.iloc[-2]}": "{:,.0f}", f"EAC, {trend.report.iloc[-1]}": "{:,.0f}"}).to_html()
                 + trend[["report", "budget", "eac", "vac", "eac_change", "actual", "funding"]].rename(columns={"eac": "EAC (9a)", "budget": "budget (9b)", "vac": "VAC", "eac_change": "EAC change", "actual": "spent (7c)"})
                   .style.hide(axis="index").format({c: "{:,.0f}" for c in ["budget (9b)", "EAC (9a)", "VAC", "EAC change", "spent (7c)", "funding"]}, na_rep="").to_html()
                 + "</details>"))
elif H.history_dir(project) is None:
    display(Markdown("_This project keeps no report history, so the report cannot say how the estimate has moved. Set `history = \\"history\\"` under `[paths]` in "
                     "`finrep.toml`: each build then writes one small snapshot per report month into that folder, to be committed with the project's files._"))
else:
    display(Markdown(f"_This is the first report in the history (`{H.history_dir(project).name}/`). The trend (F16) and the bridge from the report before (F17) start with the next report._"))
""")
    md("### Where is the variance, and why?")
    code("""
show(G.f8_variance_drivers(t2), "f8")
ac = t6[t6.variance.eq("at completion")].sort_values("variance_usd")
display(Markdown("F8 above; the at-completion breaches with the project manager's remarks (every breach, including month and cumulative, is in section D):"))
display(ac[["wbs", "title", "variance_usd", "variance_pct", "cause", "corrective_action"]].style.hide(axis="index")
        .format({"variance_usd": "{:,.0f}", "variance_pct": "{:.1f}%"}).set_properties(**{"text-align": "left", "vertical-align": "top"}))
""")
    md("### Decisions requested")
    code("""
items = []
if gap:
    items.append(f"**Funding:** the estimate at completion exceeds total funding by ${gap:,.0f}; "
                 + "; ".join(f"FY{int(r['report_fy'])} cumulative shortfall ${r['shortfall']:,.0f}" for _, r in fund[fund.shortfall > 0].iterrows()) + ".")
if run["short_month"]:
    items.append(f"**Funding runway:** cumulative cost passes the funding available in **{run['short_month']}**"
                 + (f", {run['months_left']} month(s) after this report" if run["months_left"] is not None and run["short_ord"] > project.as_of_ord else "")
                 + f"; the largest gap is ${run['max_gap']:,.0f} in {run['max_gap_month']} (section E, F18).")
for c in chk["checks"]:
    if c["status"] == "DRAFT":
        items.append(f"**Approve or reject the waiver** for `{c['check_id']}`: {c['summary']} (the report is marked DRAFT until then).")
    if c["status"] == "FAIL" and c.get("waivable", True):
        items.append(f"**Resolve the finding** `{c['check_id']}`: {c['summary']}.")
    if c["check_id"] == "F23" and c["status"] == "WARN":
        items.append(f"**Update the hardware cost model:** {c['summary'].replace('row(s)', 'spec(s)')} already cost more than their estimate in `costs.csv`.")
owed = t6[t6.cause.eq("")]
if len(owed):
    items.append(f"**Variance remarks owed** for {len(owed)} threshold breach(es): " + ", ".join(f"{w} ({v})" for w, v in zip(owed.wbs, owed.variance)) + ".")
t7c = pd.read_csv(OUT / "tables" / "T7_changes.csv")
for _, r in t7c[t7c.status.ne("authorized")].iterrows():
    items.append(f"**Change request {r['change_id']}** ({r['status'].replace('_', ' ')}, ${r['amount']:,.0f}): {r['description']}.")
display(Markdown("\\n".join(f"- {i}" for i in items) if items else "- None this month."))
""")
    md("### Findings from the checks")
    code("""
rank = {"FAIL": 0, "DRAFT": 2, "WAIVED": 3, "WARN": 4}
label = lambda c: c["status"] + (" (waivable)" if c["status"] == "FAIL" and c.get("waivable", True) else "")
rows = sorted([c for c in chk["checks"] if c["status"] in rank],
              key=lambda c: (rank[c["status"]] + (1 if c["status"] == "FAIL" and c.get("waivable", True) else 0), c["check_id"]))
display(pd.DataFrame([{"status": label(c), "check": c["check_id"], "finding": c["title"], "detail": c["summary"]} for c in rows])
        .style.hide(axis="index").set_properties(**{"text-align": "left"}))
display(Markdown("Waivers are **off** for this project: a failing waivable check is listed here for action and does not stop the build. "
                 "Non-waivable checks (R1, R3, R4, R7, R10, R11, UA1) always stop it. Enable waivers with `[checks] waivers = true`."
                 if not meta.get("waivers_enabled") else
                 "Waivers are **enabled**: every waivable failure needs a documented waiver in `waivers.csv`; an unapproved one marks the report DRAFT."))
""")


def _report_section_b(md, code, sec):
    """Section B: T1 cost by element of cost, open purchase orders (F7) and F2 by month."""
    sec("b", "B. T1 cost", "## B. T1: Cost by element of cost (NF 533M)")
    code("""
t1l = t1.copy(); t1l.index = [T.EOC_LABEL.get(i, i) for i in t1l.index]
display(t1l.style.format("{:,.0f}"))
display(Markdown(f"Column 10, unfilled orders outstanding, is the open purchase-order commitments at {meta['asof']}: "
                 f"**${tot['10']:,.0f}** (management information, never added to cost; NPR 9501.2E §3.3.2.4d). "
                 "VAC is 9b − 9a, the difference the form's narrative remarks explain (section D)."))
if meta.get("open_pos"):
    po = pd.read_csv(OUT / "tables" / "open_pos.csv", dtype={"account": str, "po_number": str, "object_codes": str},
                     keep_default_na=False)
    n_po = meta["open_pos"]["orders"]
    display(Markdown(f"**Open purchase orders** in UA's PO report (Encumbrance Flag open): {n_po} "
                     f"order{'s' if n_po != 1 else ''}, **${meta['open_pos']['available']:,.0f}** still available to spend, F&A included (`fa_available`). Check PO1 compares them "
                     "with the general ledger's external encumbrances. The largest, one row per order:"))
    display(po.head(15).style.hide(axis="index").format({"available": "{:,.0f}", "fa_available": "{:,.0f}", "liquidated": "{:,.0f}"}))
show(G.f7_encumbrances(fact, project, MONTHS), "f7")
eo = fact[fact.kind.eq("encumbrance")].groupby(["period_ord", "month"], as_index=False)["amount"].sum().sort_values("period_ord")
eo["open"] = eo["amount"].cumsum()
display(eo.set_index("month")[["amount", "open"]].rename(columns={"amount": "issued − relieved", "open": "open at month end"}).style.format("{:,.0f}"))
""")
    md("### F2: Monthly cost by element of cost")
    code("""
show(G.f2_monthly_eoc(fact, project), "f2")
f = fact[(fact.kind.eq("actual") & (fact.period_ord <= project.as_of_ord)) | (fact.kind.eq("forecast") & (fact.period_ord > project.as_of_ord))]
pv = f.pivot_table(index="month", columns="eoc", values="amount", aggfunc="sum").reindex(MONTHS).reindex(columns=[e for e in T.EOC_ORDER if e in f.eoc.unique()])
display(pv.dropna(how="all").fillna(0).style.format("{:,.0f}"))
display(Markdown("The cumulative series behind F1 (plan, actual, forecast, the EAC curve, and its five parts, actual through the as-of month and forecast after it; labor + hardware + indirect + travel + other = EAC):"))
display(monthly.set_index("month")[["plan", "actual", "forecast", "cum_plan", "cum_actual", "cum_eac", "cum_labor", "cum_hardware", "cum_indirect", "cum_travel", "cum_other"]].style.format("{:,.0f}", na_rep=""))
""")


def _report_section_c(code, sec):
    """Section C: T2 cost by WBS element (F11) and the NASA Form 533M layout."""
    sec(
        "c",
        "C. T2 WBS",
        """
## C. T2: Cost by WBS (reporting depth set per element in `wbs.csv`)

Each bar is one reporting element: spent to date (7c) plus the estimate to complete (8a + 8b + 8c), so its length is the estimate at completion (9a), labelled at its end; the black tick is the budget (9b). Hover a bar for its figures; under the chart, the same elements laid out as NASA Form 533M (columns 6 to 10, whole dollars).
""",
    )
    code("""
show(G.f11_wbs_cost(t2), "f11")
nf, per = T.nf533m(fact, project)
note = (f"Columns 8a and 8b are {per['8a']} and {per['8b']} (the month after the report month and the one after it, the "
        "form's default); 8c is the balance of the contract. 9b is the budget (baseline plan plus authorized changes) "
        "distributed to the reporting categories; 10 is the open encumbrances (unfilled orders). "
        f"Baseline Plan Identification (Col. 7b & 7d): Revision No. —, Dated {project.cfg['project'].get('baseline_date', '—')}.")
display(HTML("<details><summary>NASA Form 533M (columns 6 to 10)</summary>"
             + nf.style.format("{:,.0f}").to_html() + f"<p style='font-size:12px;color:#666'>{note}</p></details>"))
""")


def _report_section_d(code, sec):
    """Section D: T6 variances above the thresholds, with the project manager's remarks."""
    sec(
        "d",
        "D. T6 variances",
        "## D. T6: Variances above the thresholds, with the project manager's remarks",
    )
    code("""
show(G.f19_variance_heatmap(T.variance_by_month(fact, project), project), "f19")
display(Markdown("F19 shows where each element's cost stands against its plan, month by month: plan to date less cost to date, as a share of the element's budget. "
                 "A row turning red is running over its plan; read along it to see when that started and whether it is growing. "
                 "Right of the dotted as-of line the cost is the forecast, so the last column is the variance at completion."))
th = project.thresholds
display(Markdown(f"Thresholds: |variance| ≥ ${th['var_usd']:,.0f} **and** ≥ {th['var_pct']}% of plan. Blank remarks are still owed."))
display(t6.style.hide(axis="index").format({"plan": "{:,.0f}", "variance_usd": "{:,.0f}", "variance_pct": "{:.1f}%"}).set_properties(**{"text-align": "left", "vertical-align": "top"}))
""")


def _report_section_e(md, code, sec):
    """Section E: T3 time-phased estimate to complete and F6 funding by fiscal year."""
    sec(
        "e",
        "E. T3 time-phased",
        "## E. T3: Time-phased estimate to complete (NF 533Q analog: finrep's period buckets)",
    )
    code("""
t3 = T.t3(fact, project); t3.index = [T.EOC_LABEL.get(i, i) for i in t3.index]
display(t3.style.format("{:,.0f}"))
""")
    md("### F18: Funding runway, by month")
    code("""
show(G.f18_funding_runway(runway, run, project), "f18")
display(Markdown((f"At the forecast, cumulative cost passes the funding available in **{run['short_month']}**; the project is funded through {run['funded_through'] or 'no month'}. "
                  if run["short_month"] else f"At the forecast, the funding available covers the cost through {run['funded_through']}, the last month of the project. ")
                 + f"At the run rate (${run['run_rate']:,.0f} a month, the average of the last {run['run_rate_months']} closed months), "
                 + (f"it passes the funding in **{run['rr_short_month']}**. " if run["rr_short_month"] else "it stays within the funding. ")
                 + "Each `funding.csv` row is counted from its `available_from` month, or from the first month of its fiscal year. Open purchase orders are not cost and are not counted"
                 + (f"; ${run['funding_later']:,.0f} of funding becomes available only after the last month of the project." if run["funding_later"] else ".")))
""")
    md("### F6: Funding against the estimate at completion, by fiscal year")
    code("""
show(G.f6_funding(fund), "f6")
ft = fund.rename(columns={"report_fy": "fiscal year", "eac": "EAC in year", "funding": "funding in year"})
display(ft.style.hide(axis="index").format({c: "{:,.0f}" for c in ft.columns if c != "fiscal year"}))
""")


def _report_section_f(code, sec):
    """Section F: T5 hardware by specification, F5 and the Monte Carlo on the remainder."""
    sec(
        "f",
        "F. T5 hardware",
        """
## F. T5: Hardware by pdmbomgen specification
Best = Quote, else ROM, else WAG (recomputed from the budget repository's `costs.csv`; check R6 ties it to pdmbomgen's own
total). Remaining = max(Best − actual, open orders): never less than what is already on order. Specs not in the BOM are
cost-only rows planned ahead of CAD.
""",
    )
    code("""
display(t5.style.format({c: "{:,.0f}" for c in ["best", "actual", "encumbered", "remaining"]}, na_rep=""))
show(G.f5_hardware(t5), "f5")
open_specs = t5.drop(index="TOTAL"); open_specs = open_specs[open_specs.remaining.fillna(0) > 0]
try:                                   # pdmbomgen's Monte Carlo on the REMAINING hardware (installed with pdmbomgen[mc])
    from bomgen.mc import parse_uncertainty, simulate
    items = []
    for spec, r in open_specs.iterrows():
        lo, hi = parse_uncertainty(str(r.get("uncertainty", "") or "20%"), float(r.remaining))
        items.append({"spec": spec, "best": float(r.remaining), "sigma_minus": lo, "sigma_plus": hi})
    mc = simulate(items, n=50_000, rho=0.3, rng=0)["total"]
    point = sum(i["best"] for i in items)
    display(HTML(f"<p><b>Cost risk on the remaining hardware</b> (pdmbomgen Monte Carlo, 1σ uncertainties from <code>costs.csv</code>, ρ = 0.3): "
                 f"point ${point:,.0f} · P50 ${mc['p50']:,.0f} · <b>P70 ${mc['p70']:,.0f}</b> · P84 ${mc['p84']:,.0f}. "
                 f"Budgeting the remainder at P70 adds ${mc['p70'] - point:,.0f} to the EAC.</p>"))
except Exception as e:
    display(Markdown(f"_pdmbomgen Monte Carlo not available ({type(e).__name__}: {e}); install `pdmbomgen[mc]` to add P50/P70 on the remaining hardware._"))
""")


def _report_section_g(code, sec):
    """Section G: T4 workforce by team, F4 (every team) and F3 (the total)."""
    sec(
        "g",
        "G. T4 workforce",
        """
## G. T4: Workforce by team
Headcount = people with salary charges in the month; FTE-month = charged hours ÷ 173.33. Labor dollars are published
only for teams of at least `min_cell_headcount` people, with complementary suppression so a hidden team's pay cannot be
recovered by subtraction from the total (plan §9; FCSM SPWP 22). F4 shows every team on one chart (a fixed colour and dash
pattern per team; the forecast from `labor_forecast.csv` × rates is the lighter part right of the as-of line); F3 sums the teams.
""",
    )
    code("""
t4 = T.t4(fact, project)
display(t4.style.format({c: "{:,.1f}" for c in t4.columns if "FTE" in c} | {c: "{:,.0f}" for c in t4.columns if "$" in c}, na_rep="suppressed"))
wf = T.workforce(fact, project)
show(G.f4_teams(wf, project, MONTHS), "f4")
show(G.f3_overall(wf, project, MONTHS), "f3")
""")


def _report_section_h(code, sec):
    """Section H: T7 reconciliation of changes and the change requests."""
    sec(
        "h",
        "H. T7 changes",
        "## H. T7: Reconciliation of changes (baseline → authorized changes → budget → EAC)",
    )
    code("""
t7 = pd.read_csv(OUT / "tables" / "T7.csv")
display(t7.style.hide(axis="index").format({"amount": "{:,.0f}"}))
display(Markdown("Change requests (only `authorized` changes are in the budget; negotiated and under-consideration changes are listed for visibility):"))
display(t7c.style.hide(axis="index").format({"amount": "{:,.0f}"}))
""")


def _report_section_i(code, sec):
    """Section I: the schedule milestones."""
    sec("i", "I. Schedule", "## I. Schedule")
    code("""
ms = project.table("milestones")
display(ms.style.hide(axis="index").set_properties(**{"text-align": "left"}))
""")


def _report_section_j(code, sec):
    """Section J: T8 data-quality ledger."""
    sec(
        "j",
        "J. T8 data quality",
        "## J. T8: Data-quality ledger (every check, with its numbers in `out/checks.md`)",
    )
    code("""
display(T.t8(chk["checks"]).style.hide(axis="index").set_properties(**{"text-align": "left"}))
""")


def _report_provenance(code, sec):
    """Provenance: input files and hashes, the pdmbomgen commit, versions and render time."""
    sec("prov", "Provenance", "## Provenance")
    code("""
for k, v in meta["inputs"].items():
    display(Markdown(f"- `{v['file']}` · sha256 `{v['sha256']}` · {v['rows']:,} rows"))
display(Markdown(f"- pdmbomgen budget tables: upstream commit `{meta['pdmbomgen_upstream'] or 'n/a'}` · R6 {meta['r6']['status']}"))
display(Markdown(f"- finrep {meta.get('finrep_version', '')} git `{meta['git_commit']}`"
                 + (f" · data `{meta['data_commit']}`" if meta.get("data_commit") else "") + f" · python {meta['python']} · pandas {meta['pandas']} · altair {alt.__version__} · rendered {dt.datetime.now().isoformat(timespec='seconds')}"))
""")


def report():
    """Build the NF 533 cost report notebook (``ledger_cost_report``)."""
    cells, md, code, sec, nav = _cells()
    _report_intro(md, code)
    _report_section_a(md, code, sec)
    _report_section_b(md, code, sec)
    _report_section_c(code, sec)
    _report_section_d(code, sec)
    _report_section_e(md, code, sec)
    _report_section_f(code, sec)
    _report_section_g(code, sec)
    _report_section_h(code, sec)
    _report_section_i(code, sec)
    _report_section_j(code, sec)
    _report_provenance(code, sec)
    return cells, nav, "Monthly cost report"


def budget():
    """Build the budget-by-WBS notebook (``ledger_budget_report``)."""
    cells, md, code, sec, nav = _cells()
    md("""
# Budget by work breakdown structure
_The complete budget by WBS element: every element of `wbs.csv`, with leaf costs rolled up to each ancestor, so every
level adds to the project total. Budget = 9b (baseline + authorized changes); actual = 7c; ETC = 8a + 8b + 8c;
EAC = 9a; VAC = 9b − 9a. The table opens on the elements that carry most of the estimate at completion; one click shows all.
Each WBS code links to the element's entry in the WBS dictionary._
""")
    code(params_cell("../../examples/carruthers/finrep.toml"))
    code(PRELUDE + "\nbanner()")
    sec("table", "Budget table", "## Budget by WBS element")
    code('''
bt = T.wbs_budget(fact, project)
top = T.top_wbs(bt, share=0.8, cap=8)
from finrep.model import ancestors
anc = ancestors(project.table("wbs"))
keep = set(top) | {a for c in top for a in anc[c]} | {"0"}
shown = bt[bt.wbs.isin(keep)]
hidden = bt[~bt.wbs.isin(keep) & bt.leaf]
display(Markdown(f"The **{len(top)} elements** shown carry **{100 * bt[bt.wbs.isin(top)].eac.sum() / bt[bt.wbs.eq('0')].eac.iloc[0]:.0f}%** of the "
                 f"estimate at completion (${bt[bt.wbs.isin(top)].eac.sum():,.0f} of ${bt[bt.wbs.eq('0')].eac.iloc[0]:,.0f}); "
                 f"**{len(hidden)} more leaf elements** (${hidden.eac.sum():,.0f}) and their summaries are collapsed."))
fmt = lambda v: f"{v:,.0f}" if v == v else ""
from finrep.project import wbs_anchor
dict_url = project.cfg.get("nav", {}).get("wbs_dictionary", "")   # e.g. "../#/example/WBS_DICTIONARY?id={code}"
link = (lambda c: f'<a href="{dict_url.replace("{code}", wbs_anchor(c))}" title="WBS dictionary entry">{c}</a>') if dict_url else (lambda c: c)
rows = []
for _, r in bt.iterrows():
    cls = "" if r.wbs in keep else ' class="collapsed"'
    indent = "&nbsp;" * 4 * (int(r.level) - 1)
    bold = ' style="font-weight:600"' if not r.leaf else ""
    red = ' style="color:#ec4647"' if r.vac < 0 else ""
    rows.append(f"<tr{cls}{bold}><td>{link(r.wbs)}</td><td>{indent}{r.title}</td><td>{fmt(r.budget)}</td><td>{fmt(r.actual)}</td>"
                f"<td>{fmt(r.etc)}</td><td>{fmt(r.eac)}</td><td{red}>{fmt(r.vac)}</td><td>{r.share:.1%}</td></tr>")
display(HTML("""<style>#bt table{border-collapse:collapse;font-size:14px}#bt th,#bt td{padding:4px 10px;text-align:right;border-bottom:1px solid #e6e8eb}
#bt td:nth-child(1),#bt td:nth-child(2),#bt th:nth-child(1),#bt th:nth-child(2){text-align:left}#bt tr.collapsed{display:none}
#bt.expanded tr.collapsed{display:table-row}#bt button{font:14px Inter,system-ui,sans-serif;padding:6px 14px;border-radius:14px;border:1px solid #257de0;background:#fff;color:#257de0;cursor:pointer;margin:6px 0}
#bt button:hover{background:#257de0;color:#fff}#bt td a{color:#257de0;text-decoration:none;border-bottom:1px dotted #257de0}#bt td a:hover{text-decoration:underline}</style>
<div id="bt"><button onclick="var t=document.getElementById('bt');t.classList.toggle('expanded');this.textContent=t.classList.contains('expanded')?'Collapse to the largest elements':'Expand all elements'">Expand all elements</button>
<table><tr><th>WBS</th><th>Element</th><th>Budget</th><th>Actual (7c)</th><th>ETC</th><th>EAC (9a)</th><th>VAC</th><th>Share of EAC</th></tr>""" + "".join(rows) + "</table></div>"))
''')
    sec("f9", "F9 top elements", "## F9: Cumulative cost of the largest WBS elements")
    code("""
cum = T.cum_by_wbs(fact, project)
show(G.f9_top_wbs(cum, top, project, MONTHS), "f9")
""")
    sec("f10", "F10 all elements", "## F10: Cumulative cost of every chargeable WBS element")
    code("""
show(G.f10_spaghetti(cum, project, MONTHS), "f10")
""")
    sec("prov", "Provenance", "## Provenance")
    code("""
display(Markdown(f"Same inputs as the monthly cost report: " + " · ".join(f"`{v['file']}` {v['sha256'][:12]}…" for v in meta["inputs"].values())
                 + f" · finrep `{meta['git_commit']}`" + (f" · data `{meta['data_commit']}`" if meta.get("data_commit") else "")
                 + f" · rendered {dt.datetime.now().isoformat(timespec='seconds')}"))
""")
    return cells, nav, "Budget by WBS"


def expenses():
    """Build the recent-expenses notebook (``ledger_expense_summary``)."""
    cells, md, code, sec, nav = _cells()
    md("""
# Recent expenses
_What the project spent in the last closed month and in the last pay periods, by the five parts of cost drawn on the
S-curve (F1), with the largest expense lines of each window. The month table is the accounting view (fiscal period);
the pay-period table is the payroll view (transaction date). The two are meant to differ at the edges, so a reader can
reconcile this report against a system that closes by pay period._
""")
    code(params_cell("../../examples/carruthers/finrep.toml"))
    code(PRELUDE + "\nbanner()")
    sec("month", "This month", "## The S-curve as a table: the as-of month")
    md("""
Each row is one curve of F1, in NASA Form 533M's columns. **7a** is what that part cost this month, **7c** is where
its curve stands at the as-of month, **9a** is where it ends (the estimate at completion), and **7b**, **7d** and
**9b** (budget) are the plan's values at the same three points; **8a**, **8b** and **8c** split the estimate to
complete (next month, the month after, the balance) and **10** is the part's open purchase orders. The **TOTAL** row
is T1's.
""")
    code("""
pm = T.parts_month(fact, project)
display(pm.style.format("{:,.0f}").set_caption(f"Cost by part, {project.as_of_label} (USD)"))
display(Markdown(f"**{project.as_of_label}:** ${pm.loc['TOTAL', '7a']:,.0f} spent against a plan of ${pm.loc['TOTAL', '7b']:,.0f}; "
                 f"cumulative ${pm.loc['TOTAL', '7c']:,.0f} against ${pm.loc['TOTAL', '7d']:,.0f} planned to date."))
""")
    sec("top-month", "Top 5 this month", "## The five largest expense lines this month")
    md("""
Non-labor lines are listed as posted. Payroll is never shown per person: each team's salary and fringe for the window
competes as one line, and teams under the privacy floor are merged into one.
""")
    code("""
cols = {"date": "Date", "item": "Expense", "eoc": "Element of cost", "wbs": "WBS", "amount": "Amount (USD)"}
display(T.top_expenses(fact, project, period_ord=project.as_of_ord).rename(columns=cols).style.format({"Amount (USD)": "{:,.2f}"}).set_properties(subset=["Expense"], **{"text-align": "left"}).hide(axis="index"))
""")
    sec("periods", "Pay periods", "## The last pay periods")
    md("""
Every actual line is placed in the pay period that contains its transaction date (for payroll, the pay date).
A pay period can start in one month and end in the next, so a period column and a month column are not expected to
agree; the **all periods** column is the figure to set against a payroll system's own report for the same dates.
Lines with no date fall in **undated in window** so the table still accounts for everything in those months.
""")
    code("""
periods = project.pay_periods()
if periods:
    pp = T.parts_by_pay_period(fact, project, periods)
    display(pp.style.format("{:,.0f}").set_caption(f"Cost by part and pay period, {len(periods)} periods ending {periods[-1][1]:%b %-d, %Y} (USD)"))
else:
    display(Markdown("_No `[pay_periods]` calendar in the configuration: add `end`, `days` and `count` to see this table._"))
""")
    sec("top-periods", "Top 5 per period", "## The five largest expense lines in each pay period")
    code("""
for start, end in periods:
    display(Markdown(f"**{T.pay_period_label(start, end)}**"))
    display(T.top_expenses(fact, project, start, end).rename(columns=cols).style.format({"Amount (USD)": "{:,.2f}"}).set_properties(subset=["Expense"], **{"text-align": "left"}).hide(axis="index"))
""")
    sec("prov", "Provenance", "## Provenance")
    code("""
display(Markdown(f"Built from `{OUT / 'fact_cost.csv'}` on {meta['built']}; "
                 f"finrep `{meta['git_commit']}`" + (f", data `{meta['data_commit']}`" if meta.get("data_commit") else "")
                 + ". Dates are the ledger's posting dates and the payroll extract's pay dates."))
""")
    return cells, nav, "Recent expenses"


def _risk_intro(md, code):
    """Title, parameters and the prelude that runs the Monte Carlo (:mod:`finrep.risk`)."""
    md("""
# Cost risk
_How far the estimate at completion could move. Each remaining piece of work is drawn 50,000 times by pdmbomgen's
Monte Carlo: the labor of each WBS element with the uncertainty in `labor_risk.csv`, and each hardware spec with the
`Uncertainty` of `costs.csv` (the point estimate is the median; the uncertainty is the 1-sigma distance to the 16th
and 84th percentiles, possibly different above and below; every pair of items is correlated, rho = 0.3). Each draw
scales its item's month-by-month forecast, and its indirect cost moves with it in the total. What is already spent,
and the non-labor forecast, are the same in every trial. **P50** is the amount half the trials stay under; **P70** is
a common level to budget at; **P84** is one sigma above the median. The dashed, darker line on each chart is
**all uncertainties realized**: every item at its point estimate plus its stated upside, added up; it is a bound to read
the spread against, not a percentile._
""")
    code(params_cell("../examples/carruthers/finrep.toml"))
    code(
        PRELUDE
        + """
from finrep import risk as R
r = R.eac_risk(fact, project, hw)
summ = r.summary(); eac = summ.loc["estimate at completion"]
groups = r.groups(R.published_labor_groups(r.items, project))
spag = r.spaghetti()
bands = {c: r.bands(c) for c in R.CURVES}
banner()"""
    )


def _risk_section_a(code, sec):
    """Section A: tiles for the point estimate, P50, P70, P84 and the confidence levels."""
    sec("a", "A. At a glance", "## A. At a glance")
    code("""
def tile(label, value, note=""):
    return (f'<div style="flex:1;min-width:150px;border:1px solid #e6e8eb;border-radius:8px;padding:12px 14px">'
            f'<div style="font-size:11px;color:#666">{label}</div><div style="font-size:26px;font-weight:700;color:#191919">{value}</div>'
            f'<div style="font-size:11px;color:#666">{note}</div></div>')
display(HTML('<div style="display:flex;gap:10px;flex-wrap:wrap;margin:8px 0">' +
    tile("Estimate at completion (9a)", f"${r.eac_point:,.0f}", "the point estimate") +
    tile("P50", f"${eac['P50']:,.0f}", "half the trials finish below") +
    tile("P70", f"${eac['P70']:,.0f}", f"{eac['P70'] - r.eac_point:+,.0f} on the point estimate") +
    tile("P84", f"${eac['P84']:,.0f}", "one sigma above the median") +
    tile("All uncertainties realized", f"${r.eac_realized:,.0f}", f"{r.confidence(r.eac_realized):.0%} of trials at or below") +
    tile("Within budget (9b)", f"{r.confidence(r.budget):.0%}", f"of trials finish at or below ${r.budget:,.0f}") +
    (tile("Within funding", f"{r.confidence(r.funding):.0%}", f"of trials finish at or below ${r.funding:,.0f}") if r.funding else "")
    + "</div>"))
""")


def _risk_section_b(md, code, sec):
    """Section B: labor and hardware trials (F12) and their cost at completion."""
    sec("b", "B. Labor and hardware", "## B. Labor and hardware")
    md("""
One thin line per trial (100 of the 50,000 are drawn), the point estimate in bold, and every uncertainty realized at
its stated upside as the dashed, darker line. Labor is direct labor and fringe, hardware is subcontracts, materials
and equipment, as in F1; their indirect cost is in the total (section C).
""")
    code("""
show(G.f12_risk_spaghetti(spag[spag.curve.ne("Total")], {c: bands[c] for c in ("Labor", "Hardware")}, r.months, r.as_of_month,
                          title="Labor and hardware: cumulative cost in 100 Monte Carlo trials"), "f12")
at_end = pd.DataFrame({c: bands[c].iloc[-1][["point", "P16", "P50", "P84", "realized"]] for c in ("Labor", "Hardware")}).T
display(at_end.style.format("{:,.0f}").set_caption("Cumulative cost at completion, labor and hardware (USD)"))
""")


def _risk_section_c(md, code, sec):
    """Section C: the total project's trials (F13), the EAC distribution (F14) and the summary."""
    sec("c", "C. Total project", "## C. Total project")
    md("""
The same trials, with labor and hardware drawn together and everything else added: the total project's cost. A trial
where labor runs high is not, on its own, one where hardware does too, so the total spreads less than its parts added
up; the correlation (rho) sets how much they move together. F14 reads off the confidence of finishing within the
budget or the funding.
""")
    code("""
rules = {"budget (9b)": r.budget} | ({"funding": r.funding} if r.funding else {})
show(G.f12_risk_spaghetti(spag[spag.curve.eq("Total")], {"Total": bands["Total"]}, r.months, r.as_of_month, rules,
                          title="Total project: cumulative cost in the same 100 trials", number="F13"), "f13")
first = H.initial_projection(H.read(project, H.snapshot(fact, project)), project)   # the first report in the history, if any
show(G.f14_eac_distribution(r.eac, r.eac_point, r.budget, r.funding, realized=r.eac_realized,
                            initial=(first.attrs["report"], first.attrs["eac"]) if len(first) else None), "f14")
display(summ.style.format("{:,.0f}").set_caption("Estimate to complete and at completion: point and percentiles (USD)"))
""")


def _risk_section_d(md, code, sec):
    """Section D: each labor element's and hardware spec's range and share of the variance."""
    sec("d", "D. Where the spread comes from", "## D. Where the spread comes from")
    md("""
Each labor WBS element and each hardware spec: the range from P16 to P84 of its remaining cost (with its indirect),
the median, the point estimate, its cost with every uncertainty realized (hollow diamond), and its share of the EAC's
variance (pdmbomgen's measure; the shares add to one).
Labor is shown at the deepest WBS level that has at least `min_cell_headcount` people in its forecast, so no one's pay
can be read from a row.
""")
    code("""
if len(groups):
    show(G.f15_risk_ranges(groups), "f15")
    display(groups.sort_values("share", ascending=False).style.hide(axis="index")
            .format({c: "{:,.0f}" for c in ["point", "P16", "P50", "P70", "P84", "realized"]} | {"share": "{:.1%}"}))
else:
    display(Markdown("_Nothing to draw yet: no labor forecast after the as-of month and no hardware remainder. "
                     "The estimate at completion is its actuals, with no uncertainty to simulate._"))
""")


def _risk_section_e(code, sec):
    """Section E: the settings, the uncertainties applied, ``labor_risk.csv`` and the tie-out."""
    sec("e", "E. Inputs and method", "## E. Inputs and method")
    code("""
lr, _ = R.read_labor_risk(project)
st = r.settings
display(Markdown(f"**Settings** (`[risk]` in `finrep.toml`; engine pdmbomgen `bomgen.mc`): {st['trials']:,} trials · rho = {st['rho']} · seed {st['seed']} · "
                 f"labor elements not in `labor_risk.csv`: {st['labor_uncertainty']} · hardware specs with no `Uncertainty`: {st['hardware_uncertainty']}."))
used = r.items.groupby(["kind", "source", "uncertainty"]).size().rename("items").reset_index()
display(used.style.hide(axis="index").set_caption("Uncertainties applied, by where they came from"))
if len(lr):
    display(lr.style.hide(axis="index").set_properties(**{"text-align": "left"}).set_caption("labor_risk.csv: a code covers every element under it unless one under it is listed"))
ok = abs(r.fixed + r.items.point.sum() - r.eac_point) < 0.01 and abs(r.bands().point.iloc[-1] - r.eac_point) < 0.01
display(Markdown(f"**Ties:** point values of the drawn items ${r.items.point.sum():,.0f} + held fixed ${r.fixed:,.0f} = "
                 f"${r.fixed + r.items.point.sum():,.0f}; 9a = ${r.eac_point:,.0f} ({'ties' if ok else 'DOES NOT TIE'}). "
                 "Draws below zero are set to zero. Rerunning gives the same numbers (fixed seed)."))
""")


def _risk_provenance(code, sec):
    """Provenance: the fact table, finrep and numpy versions and render time."""
    sec("prov", "Provenance", "## Provenance")
    code("""
display(Markdown(f"Built from `{OUT / 'fact_cost.csv'}` on {meta['built']}; finrep `{meta['git_commit']}` · "
                 f"numpy {R.np.__version__} · rendered {dt.datetime.now().isoformat(timespec='seconds')}"))
""")


def risk():
    """Build the Monte Carlo cost-risk notebook (``ledger_risk_report``)."""
    cells, md, code, sec, nav = _cells()
    _risk_intro(md, code)
    _risk_section_a(code, sec)
    _risk_section_b(md, code, sec)
    _risk_section_c(md, code, sec)
    _risk_section_d(md, code, sec)
    _risk_section_e(code, sec)
    _risk_provenance(code, sec)
    return cells, nav, "Cost risk"


def write(name, built):
    """Write the cells ``built`` as ``finrep/notebooks/<name>.ipynb`` with stable cell ids."""
    cells, nav, title = built
    for i, cell in enumerate(cells):  # stable ids: regeneration must be byte-identical (CI checks)
        cell["id"] = f"{name.split('.')[0].replace('_', '-')}-{i:02d}"
    nb = nbf.v4.new_notebook(
        cells=cells,
        metadata={
            "kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
            "finrep_nav": nav,
            "finrep_title": title,
        },
    )
    out = ROOT / "finrep" / "notebooks" / name  # package data: installed with finrep
    nbf.write(nb, out)
    print(f"wrote {out}")


if __name__ == "__main__":
    write("ledger_cost_report.ipynb", report())
    write("ledger_budget_report.ipynb", budget())
    write("ledger_expense_summary.ipynb", expenses())
    write("ledger_risk_report.ipynb", risk())
