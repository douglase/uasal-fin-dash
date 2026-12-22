# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Figures F1-F21 as Vega-Altair charts (plan §2.2), following the dataviz method.

Conventions (from the dataviz skill's reference palette, validated for colour-vision deficiency):
one axis per chart (never a dual axis); categorical hues assigned in **fixed slots** (an element
of cost keeps its colour whatever else is on screen); 2 px lines; ≥ 8 px markers with a surface
ring; bars ≤ 24 px with a 2 px surface gap; recessive hairline grid; a legend whenever two or
more series share a chart; and a table beside every chart in the notebooks (relief rule).

All functions return an :class:`altair.Chart` (or a layered/concatenated chart). The notebooks
render them offline through :func:`vega_bundle_html` and :func:`embed_html`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from finrep.tables import EOC_LABEL, EOC_ORDER, signed_usd

#: Reference categorical palette, light surface, fixed slot order (dataviz skill, validated).
PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
INK, INK2, GRID, MUTED = "#191919", "#666666", "#e6e8eb", "#b8bcc2"
EOC_COLOR = {e: PALETTE[i] for i, e in enumerate(EOC_ORDER)}
MATURITY_COLOR = {"Quote": PALETTE[0], "ROM": PALETTE[2], "WAG": PALETTE[3], "uncosted": MUTED}


def _alt():
    import altair as alt

    return alt


def theme(chart):
    """Apply the recessive chrome every figure shares (grid, axes, legend, title)."""
    return (
        chart.configure_axis(
            gridColor=GRID,
            gridWidth=1,
            domainColor=INK2,
            tickColor=INK2,
            labelColor=INK,
            titleColor=INK,
            labelFontSize=14,
            titleFontSize=14,
            titlePadding=8,
        )
        .configure_axisX(labelAngle=0)
        .configure_legend(
            labelColor=INK,
            titleColor=INK,
            orient="top",
            labelFontSize=14,
            titleFontSize=14,
            symbolSize=200,
            symbolStrokeWidth=2.5,
        )
        .configure_view(stroke=None)
        .configure_title(color=INK, fontSize=17, anchor="start", fontWeight="bold")
    )


#: The notice written into every report beside the chart libraries it carries
#: (``chart_bundle_notice.txt``, package data). The bundle that vl-convert builds has no notices
#: of its own, and a report is a copy of those libraries.
BUNDLE_NOTICE = Path(__file__).with_name("chart_bundle_notice.txt")


def vega_bundle_html() -> str:
    """``<script>`` tag inlining the vega-embed bundle so the exported HTML works offline.

    :data:`BUNDLE_NOTICE`, naming the libraries in the bundle and their licenses, comes first.
    """
    import vl_convert as vlc

    alt = _alt()
    vl = ".".join(alt.SCHEMA_VERSION.lstrip("v").split(".")[:2])
    notice = BUNDLE_NOTICE.read_text().format(
        vega=vlc.get_vega_version(), vegalite=vl, embed=vlc.get_vega_embed_version()
    )
    return (
        notice
        + '<script type="module">'
        + vlc.javascript_bundle(vl_version=vl)
        + "\nwindow.vegaEmbed = vegaEmbed;</script>"
    )


def embed_html(chart, name: str) -> str:
    """Return a ``<div>`` and a module script rendering ``chart`` as SVG via the inlined bundle."""
    spec = theme(chart).to_dict()
    return (
        f'<div id="v_{name}"></div><script type="module">window.vegaEmbed("#v_{name}", '
        f'{json.dumps(spec)}, {{"actions": false, "renderer": "svg"}});</script>'
    )


def month_axis(order: list[str], title=None):
    """Return an ordinal month axis labelling only quarter starts, so 27 months never collide."""
    alt = _alt()
    return alt.X(
        "month:O",
        sort=order,
        title=title,
        axis=alt.Axis(
            labelExpr="test(/^(Jan|Apr|Jul|Oct)/, datum.value) ? datum.value : ''",
            labelOverlap=True,
        ),
    )


def _asof_rule(project, order: list[str], color: str = INK2):
    """Return the dotted vertical rule at the as-of month of a month-axis chart."""
    return (
        _alt()
        .Chart(pd.DataFrame({"month": [project.as_of_label]}))
        .mark_rule(color=color, strokeDash=[2, 2])
        .encode(x=_alt().X("month:O", sort=order))
    )


def _phase_dash(title: str | None = None, **kwargs):
    """Return the stroke-dash encoding of ``phase``: history solid, forecast dashed."""
    alt = _alt()
    scale = alt.Scale(domain=["history", "forecast"], range=[[1, 0], [6, 4]])
    return alt.StrokeDash("phase:N", title=title, scale=scale, **kwargs)


def _eoc_scale(present: list[str]):
    alt = _alt()
    return alt.Scale(domain=present, range=[EOC_COLOR[e] for e in present])


def f1_scurve(
    monthly: pd.DataFrame,
    project,
    budget: float | None = None,
    title: str | None = None,
    initial: tuple[str, pd.DataFrame] | None = None,
):
    """F1: cumulative S-curve of the total, with its five parts beneath it.

    Series: plan (gray, baseline + authorized changes); total actual, continued by the EAC
    projection; and the five parts that add up to it: labor (direct labor + fringe), hardware
    (subcontracts, materials, equipment), indirect (overhead, G&A), travel, and other direct.
    Each cost series is solid through the as-of month and dashed for the forecast; the budget is a
    dashed rule and the as-of month a dotted rule. End labels give each series' value at
    completion.

    Parameters
    ----------
    monthly : pandas.DataFrame
        :func:`finrep.tables.monthly_series` output.
    project : Project
    budget : float, optional
        Current budget (planned at completion), drawn as a dashed rule.
    title : str, optional
    initial : tuple, optional
        :func:`finrep.history.initial_projection` output, ``(report, curve)``: the cumulative
        cost curve of the first report in the history, drawn as a dotted line of its own, named
        at its end with that report's month and estimate at completion.
    """
    alt = _alt()
    order = monthly["month"].tolist()
    asof = project.as_of_ord
    SERIES = [
        "Plan (baseline + changes)",
        "Total: actual, then EAC",
        "Labor (direct + fringe)",
        "Hardware (subcontracts, materials, equipment)",
        "Indirect (overhead, G&A)",
        "Travel",
        "Other direct",
    ]
    COLORS = [INK2, PALETTE[0], PALETTE[6], PALETTE[3], PALETTE[2], PALETTE[1], PALETTE[4]]
    frames = [
        monthly[["period_ord", "month", "cum_plan"]]
        .rename(columns={"cum_plan": "usd"})
        .assign(series=SERIES[0], phase="history")
    ]
    hist, fcst = (
        monthly["period_ord"] <= asof,
        monthly["period_ord"] >= asof,
    )  # the as-of point joins both halves
    frames.append(
        monthly.loc[hist, ["period_ord", "month", "cum_actual"]]
        .rename(columns={"cum_actual": "usd"})
        .assign(series=SERIES[1], phase="history")
    )
    frames.append(
        monthly.loc[fcst, ["period_ord", "month", "cum_eac"]]
        .rename(columns={"cum_eac": "usd"})
        .assign(series=SERIES[1], phase="forecast")
    )
    for name, col in (
        (SERIES[2], "cum_labor"),
        (SERIES[3], "cum_hardware"),
        (SERIES[4], "cum_indirect"),
        (SERIES[5], "cum_travel"),
        (SERIES[6], "cum_other"),
    ):
        frames.append(
            monthly.loc[hist, ["period_ord", "month", col]]
            .rename(columns={col: "usd"})
            .assign(series=name, phase="history")
        )
        frames.append(
            monthly.loc[fcst, ["period_ord", "month", col]]
            .rename(columns={col: "usd"})
            .assign(series=name, phase="forecast")
        )
    long = pd.concat(frames).dropna(subset=["usd"])
    color = alt.Color(
        "series:N",
        title=None,
        scale=alt.Scale(domain=SERIES, range=COLORS),
        legend=alt.Legend(columns=3, labelLimit=420),
    )
    dash = _phase_dash()
    base = alt.Chart(long).encode(
        x=month_axis(order),
        y=alt.Y("usd:Q", title="Cumulative cost (USD)", axis=alt.Axis(format="$,.2s")),
        color=color,
        detail="phase:N",
        tooltip=[
            alt.Tooltip("series:N"),
            alt.Tooltip("phase:N"),
            alt.Tooltip("month:O"),
            alt.Tooltip("usd:Q", title="cumulative", format="$,.0f"),
        ],
    )
    line = base.mark_line(strokeWidth=2, interpolate="monotone").encode(strokeDash=dash)
    pts = base.transform_filter(
        (alt.datum.series == SERIES[1]) & (alt.datum.phase == "history")
    ).mark_point(size=64, filled=True, stroke="#ffffff", strokeWidth=2)
    ends = long[
        long["period_ord"].eq(long["period_ord"].max()) & long["series"].ne(SERIES[0])
    ].copy()
    ends["label"] = ends["series"].str.split(" ").str[0].str.rstrip(":").str.replace(
        "Total", "EAC"
    ) + ends["usd"].map(lambda v: f" ${v:,.0f}")
    labels = (
        alt.Chart(ends)
        .mark_text(align="left", dx=6, fontSize=11, color=INK)
        .encode(x=month_axis(order), y="usd:Q", text="label:N")
    )
    rule = _asof_rule(project, order)
    layers = [line, pts, labels, rule]
    if initial is not None:
        report, curve = initial
        curve = curve[curve["period_ord"].isin(monthly["period_ord"])]
        end = curve.tail(1).assign(label=lambda d: f"Initial ({report}) ${d['cum'].iloc[0]:,.0f}")
        dotted = alt.Chart(curve).encode(x=month_axis(order), y="cum:Q")
        layers.append(dotted.mark_line(color=INK, strokeWidth=1.5, strokeDash=[2, 3]))
        layers.append(
            alt.Chart(end)
            .mark_text(align="left", dx=6, fontSize=11, color=INK)
            .encode(x=month_axis(order), y="cum:Q", text="label:N")
        )
    if budget:
        b = pd.DataFrame({"budget": [budget], "label": [f"budget ${budget:,.0f}"]})
        layers.append(alt.Chart(b).mark_rule(color=INK2, strokeDash=[4, 3]).encode(y="budget:Q"))
        layers.append(
            alt.Chart(b)
            .mark_text(align="left", dx=4, dy=-7, color=INK, fontSize=11)
            .encode(y="budget:Q", x=alt.value(0), text="label:N")
        )
    return alt.layer(*layers).properties(
        width=640,
        height=340,
        title=title or "Cumulative cost: plan, total (actual then EAC) and its five parts",
    )


def f2_monthly_eoc(fact: pd.DataFrame, project, title: str | None = None):
    """F2: monthly cost by element of cost.

    Actuals solid, forecast hatched (lower opacity), with an as-of rule.
    """
    alt = _alt()
    f = fact[fact["kind"].isin(["actual", "forecast"])].copy()
    f = f[
        (f["kind"].eq("actual") & (f["period_ord"] <= project.as_of_ord))
        | (f["kind"].eq("forecast") & (f["period_ord"] > project.as_of_ord))
    ]
    mo = (
        f.groupby(["period_ord", "month", "eoc", "kind"], as_index=False)["amount"]
        .sum()
        .sort_values("period_ord")
    )
    order = [project.month_label(fy, fp) for fy, fp in project.months()]
    present = [e for e in EOC_ORDER if e in set(mo["eoc"])]
    ch = (
        alt.Chart(mo)
        .mark_bar(size=16, stroke="#ffffff", strokeWidth=2, cornerRadiusEnd=3)
        .encode(
            x=month_axis(order),
            y=alt.Y("sum(amount):Q", title="Cost (USD)", axis=alt.Axis(format="$,.2s")),
            color=alt.Color(
                "eoc:N",
                title="Element of cost",
                scale=_eoc_scale(present),
                legend=alt.Legend(labelExpr=json.dumps(EOC_LABEL) + "[datum.label]"),
            ),
            opacity=alt.Opacity(
                "kind:N",
                scale=alt.Scale(domain=["actual", "forecast"], range=[1.0, 0.45]),
                title="Kind",
            ),
            order=alt.Order("eoc_rank:Q"),
            tooltip=[
                alt.Tooltip("month:O"),
                alt.Tooltip("eoc:N", title="EOC"),
                alt.Tooltip("kind:N"),
                alt.Tooltip("sum(amount):Q", title="USD", format="$,.0f"),
            ],
        )
        .transform_calculate(eoc_rank=f"indexof({json.dumps(EOC_ORDER)}, datum.eoc)")
    )
    asof = _asof_rule(project, order)
    return (ch + asof).properties(
        width=640,
        height=280,
        title=title
        or "Monthly cost by element of cost (forecast lighter, right of the as-of line)",
    )


def _team_long(workforce: pd.DataFrame, as_of_ord: int) -> pd.DataFrame:
    """Workforce rows with a ``phase`` column.

    The as-of month is repeated in the forecast phase so the lines join.
    """
    w = workforce.copy()
    w["phase"] = w["kind"].map({"actual": "history", "forecast": "forecast"})
    join = w[w["period_ord"].eq(as_of_ord) & w["phase"].eq("history")].assign(phase="forecast")
    return pd.concat([w, join], ignore_index=True)


def _highlight_params(field: str):
    """Click-to-highlight and hover-to-preview selections on one series field.

    ``pick`` is the sticky selection (click a line or legend entry; shift-click adds; double-click
    clears; nothing picked means every series shows). ``hover`` follows the pointer and is empty
    when the pointer is off the chart, so a hovered series lights up before anyone clicks.
    """
    import altair as alt

    pick = alt.selection_point(
        fields=[field], bind="legend", on="click", clear="dblclick", toggle="event.shiftKey"
    )
    hover = alt.selection_point(
        fields=[field], on="pointerover", clear="pointerout", empty=False, nearest=False
    )
    return pick, hover


def _highlight_opacity(pick, hover, normal):
    """Opacity: hovered series at full strength, picked series at ``normal``, the rest dimmed.

    ``normal`` is a value or an expression value (a ``when`` chain cannot take a field encoding),
    e.g. ``alt.value(alt.expr.if_(alt.datum.phase == "history", 1.0, 0.45))`` for a lighter
    forecast.
    """
    import altair as alt

    return alt.when(hover).then(alt.value(1.0)).when(pick).then(normal).otherwise(alt.value(0.12))


def _highlight_width(pick, hover):
    """Line width (the ``size`` channel of a line mark) by selection state.

    The hovered series is widest, the picked series wide, the rest regular.
    """
    import altair as alt

    return (
        alt.when(hover)
        .then(alt.value(4.5))
        .when(pick)
        .then(alt.value(3.5))
        .otherwise(alt.value(2))
    )


def f4_teams(workforce: pd.DataFrame, project, order: list[str]):
    """F4: FTE-months charged per team, every team on one full-width chart.

    Each team keeps a fixed colour **and** a fixed dash pattern, so the lines stay apart in print
    and for colour-blind readers. History runs to the as-of month at full opacity with point
    markers; the forecast continues at reduced opacity to the right of the dotted as-of rule.
    Clicking a line or a legend entry highlights that team (shift-click adds another, double-click
    clears); the chart is interactive in the exported HTML because the Vega runtime is inlined.
    """
    alt = _alt()
    w = _team_long(workforce, project.as_of_ord)
    teams = sorted(w["team"].unique())
    dashes = [[1, 0], [8, 4], [2, 3], [10, 3, 2, 3], [4, 2], [12, 4], [2, 2], [6, 2, 2, 2]]
    color = alt.Color(
        "team:N", title="Team", scale=alt.Scale(domain=teams, range=PALETTE[: len(teams)])
    )
    dash = alt.StrokeDash(
        "team:N", title="Team", scale=alt.Scale(domain=teams, range=dashes[: len(teams)])
    )
    base = alt.Chart(w).encode(
        x=month_axis(order, title="Month"),
        y=alt.Y("fte:Q", title="FTE-months charged (hours ÷ 173.33)", axis=alt.Axis(format=".1f")),
        color=color,
        strokeDash=dash,
        detail="phase:N",
        tooltip=[
            "team:N",
            "month:O",
            "phase:N",
            alt.Tooltip("fte:Q", title="FTE-months", format=",.2f"),
        ],
    )
    pick, hover = _highlight_params("team")
    phase_opacity = alt.value(
        alt.expr.if_(alt.datum.phase == "history", 1.0, 0.45)
    )  # forecast drawn lighter
    line = (
        base.mark_line(strokeWidth=2.5, interpolate="monotone", cursor="pointer")
        .encode(
            opacity=_highlight_opacity(pick, hover, phase_opacity),
            size=_highlight_width(pick, hover),
        )
        .add_params(pick, hover)
    )
    pts = (
        base.transform_filter(alt.datum.phase == "history")
        .mark_point(size=50, filled=True, stroke="#ffffff", strokeWidth=1.5, cursor="pointer")
        .encode(opacity=_highlight_opacity(pick, hover, alt.value(1.0)))
    )
    rule = _asof_rule(project, order)
    ends = w.sort_values("period_ord").groupby("team").tail(1).sort_values("fte")
    # end labels only where they cannot collide (within 0.25 FTE of a neighbour the legend does the
    # work)
    if len(ends) > 1:  # one team (no team_map yet): its label always shows
        ends = ends[
            [
                abs(v - o) >= 0.25
                for i, v in enumerate(ends["fte"])
                for o in [min((abs(v - u), u) for j, u in enumerate(ends["fte"]) if j != i)[1]]
            ]
        ]
    labels = (
        alt.Chart(ends)
        .mark_text(align="left", dx=8, fontSize=14, color=INK)
        .encode(x=month_axis(order), y="fte:Q", text="team:N")
    )
    return alt.layer(line, pts, labels, rule).properties(
        width=900,
        height=360,
        title=alt.Title(
            f"F4. FTE-months charged per team by month: history through "
            f"{project.as_of_label} (left of the dotted line), forecast after it",
            subtitle="Hover to preview a team; click a line or legend entry to keep it "
            "highlighted; shift-click to add another; double-click to clear.",
            subtitleColor=INK2,
            subtitleFontSize=13,
        ),
    )


def f3_overall(workforce: pd.DataFrame, project, order: list[str]):
    """F3: all teams together: FTE-months charged and headcount by month.

    History solid, forecast dashed.
    """
    alt = _alt()
    w = _team_long(workforce, project.as_of_ord)
    tot = w.groupby(["period_ord", "month", "phase"], as_index=False).agg(
        fte=("fte", "sum"), headcount=("headcount", "sum")
    )
    rule = _asof_rule(project, order)
    dash = _phase_dash(title="Phase")

    def panel(y, ytitle, fmt, title):
        b = alt.Chart(tot).encode(
            x=month_axis(order, title="Month"),
            y=alt.Y(f"{y}:Q", title=ytitle),
            detail="phase:N",
            tooltip=["month:O", "phase:N", alt.Tooltip(f"{y}:Q", format=fmt)],
        )
        line = b.mark_line(strokeWidth=2.5, color=PALETTE[0], interpolate="monotone").encode(
            strokeDash=dash
        )
        pts = b.transform_filter(alt.datum.phase == "history").mark_point(
            size=50, filled=True, color=PALETTE[0], stroke="#ffffff", strokeWidth=1.5
        )
        return alt.layer(line, pts, rule).properties(width=430, height=260, title=title)

    return alt.hconcat(
        panel(
            "fte",
            "FTE-months charged (hours ÷ 173.33)",
            ",.1f",
            "F3. All teams: FTE-months charged per month",
        ),
        panel(
            "headcount", "People with salary charges", ",d", "F3. All teams: headcount per month"
        ),
    )


def f5_hardware(t5_table: pd.DataFrame):
    """F5: hardware remaining estimate by spec, coloured by estimate maturity.

    Maturity is one of Quote / ROM / WAG / uncosted.
    """
    alt = _alt()
    t = t5_table.drop(index="TOTAL", errors="ignore").reset_index()
    t["remaining_plot"] = t["remaining"].fillna(0.0)
    t["label"] = t.apply(
        lambda r: "uncosted" if r["maturity"] == "uncosted" else f"${r['remaining']:,.0f}", axis=1
    )
    bars = (
        alt.Chart(t)
        .mark_bar(size=18, cornerRadiusEnd=4)
        .encode(
            y=alt.Y("spec:N", sort="-x", title=None),
            x=alt.X(
                "remaining_plot:Q",
                title="Remaining estimate to complete (USD)",
                axis=alt.Axis(format="$,.2s"),
            ),
            color=alt.Color(
                "maturity:N",
                title="Estimate maturity",
                scale=alt.Scale(domain=list(MATURITY_COLOR), range=list(MATURITY_COLOR.values())),
            ),
            tooltip=[
                "spec:N",
                "wbs:N",
                "maturity:N",
                alt.Tooltip("best:Q", format="$,.0f"),
                alt.Tooltip("actual:Q", format="$,.0f"),
                alt.Tooltip("encumbered:Q", format="$,.0f"),
                alt.Tooltip("remaining:Q", format="$,.0f"),
                "need_by:N",
            ],
        )
    )
    text = (
        alt.Chart(t)
        .mark_text(align="left", dx=4, color=INK, fontSize=11)
        .encode(y=alt.Y("spec:N", sort="-x"), x="remaining_plot:Q", text="label:N")
    )
    return (bars + text).properties(
        width=520,
        height=max(120, 26 * len(t)),
        title="Hardware remaining by pdmbomgen spec and estimate maturity",
    )


def f6_funding(fund: pd.DataFrame):
    """F6: EAC by fiscal year against funding available, as paired bars (one axis)."""
    alt = _alt()
    fund = fund.rename(columns={"report_fy": "fiscal_year"})
    long = fund.melt(
        id_vars=["fiscal_year"], value_vars=["eac", "funding"], var_name="series", value_name="usd"
    )
    long["series"] = long["series"].map(
        {"eac": "Estimate at completion", "funding": "Funding available"}
    )
    long["fy"] = "FY" + long["fiscal_year"].astype(int).astype(str)
    return (
        alt.Chart(long)
        .mark_bar(size=22, cornerRadiusEnd=4)
        .encode(
            x=alt.X("series:N", title=None, axis=alt.Axis(labels=False, ticks=False)),
            y=alt.Y("usd:Q", title="USD", axis=alt.Axis(format="$,.2s")),
            color=alt.Color(
                "series:N",
                title=None,
                scale=alt.Scale(
                    domain=["Estimate at completion", "Funding available"],
                    range=[PALETTE[0], INK2],
                ),
            ),
            column=alt.Column("fy:N", title=None),
            tooltip=["fy:N", "series:N", alt.Tooltip("usd:Q", format="$,.0f")],
        )
        .properties(
            width=90, height=220, title="Estimate at completion vs funding, by fiscal year"
        )
    )


def f7_encumbrances(fact: pd.DataFrame, project, order: list[str]):
    """F7: open purchase-order commitments over time.

    Cumulative encumbrance transactions: issued minus relieved.
    """
    alt = _alt()
    e = (
        fact[fact["kind"].eq("encumbrance")]
        .groupby(["period_ord", "month"], as_index=False)["amount"]
        .sum()
        .sort_values("period_ord")
    )
    e["open"] = e["amount"].cumsum().round(2)
    b = alt.Chart(e).encode(
        x=month_axis(order),
        y=alt.Y("open:Q", title="Open commitments (USD)", axis=alt.Axis(format="$,.2s")),
    )
    return (
        b.mark_area(color=PALETTE[0], opacity=0.1)
        + b.mark_line(strokeWidth=2, color=PALETTE[0])
        + b.mark_point(
            size=56, filled=True, color=PALETTE[0], stroke="#ffffff", strokeWidth=2
        ).encode(tooltip=["month:O", alt.Tooltip("open:Q", format="$,.0f")])
    ).properties(
        width=640,
        height=220,
        title="Open purchase-order commitments (management information, not cost)",
    )


def f8_variance_drivers(t2_table: pd.DataFrame, top: int = 8):
    """F8: the WBS rows with the largest variance at completion, in diverging colour.

    A leadership view; negative = overrun.
    """
    alt = _alt()
    t = t2_table.drop(index="TOTAL", errors="ignore").reset_index()
    t["vac"] = t["9b"] - t["9a"]
    t = t[t["vac"].abs() > 0].copy()
    t["abs"] = t["vac"].abs()
    t = t.sort_values("abs", ascending=False).head(top)
    t["label"] = t["wbs"] + " " + t["title"]
    t["sign"] = t["vac"].map(lambda v: "overrun" if v < 0 else "underrun")
    bars = (
        alt.Chart(t)
        .mark_bar(size=18, cornerRadiusEnd=4)
        .encode(
            y=alt.Y("label:N", sort=alt.EncodingSortField("abs", order="descending"), title=None),
            x=alt.X(
                "vac:Q",
                title="Variance at completion, 9b − 9a (USD; negative = projected overrun)",
                axis=alt.Axis(format="$,.2s"),
            ),
            color=alt.Color(
                "sign:N",
                title=None,
                scale=alt.Scale(domain=["overrun", "underrun"], range=[PALETTE[7], PALETTE[0]]),
            ),
            tooltip=[
                "wbs:N",
                "title:N",
                alt.Tooltip("9b:Q", title="9b budget", format="$,.0f"),
                alt.Tooltip("9a:Q", title="9a EAC", format="$,.0f"),
                alt.Tooltip("vac:Q", title="VAC (9b − 9a)", format="$,.0f"),
            ],
        )
    )
    return bars.properties(
        width=520,
        height=max(120, 26 * len(t)),
        title="Largest variances at completion by WBS element",
    )


def f11_wbs_cost(t2_table: pd.DataFrame):
    """F11: T2 as labelled bars, one per WBS element in code order.

    Each bar stacks spent to date (7c) and estimate to complete (8a + 8b + 8c), so its length is
    the EAC (9a), labelled at its end; a tick marks the budget (9b).

    Parameters
    ----------
    t2_table : pandas.DataFrame
        :func:`finrep.tables.t2` output (the ``TOTAL`` row is left out; elements with no cost and
        no budget are not drawn).
    """
    alt = _alt()
    t = t2_table.drop(index="TOTAL", errors="ignore").reset_index()
    t = t[(t[["7c", "8a", "8b", "8c", "9b"]].abs() > 0.005).any(axis=1)].copy()
    t["element"] = (t["wbs"] + " " + t["title"].fillna("")).str.strip().str.slice(0, 48)
    t["etc"] = t["8a"] + t["8b"] + t["8c"]
    order = t["element"].tolist()
    spent, etc_, bud = "Spent to date (7c)", "Estimate to complete (8a + 8b + 8c)", "Budget (9b)"
    long = pd.concat(
        [t.assign(part=spent, usd=t["7c"], seg=0), t.assign(part=etc_, usd=t["etc"], seg=1)]
    )
    tip = ["wbs:N", "title:N"] + [
        alt.Tooltip(f"{c}:Q", title=n, format="$,.0f")
        for c, n in (
            ("7a", "7a month actual"),
            ("7b", "7b month plan"),
            ("7c", "7c actual to date"),
            ("7d", "7d plan to date"),
            ("8a", "8a ETC next month"),
            ("8b", "8b ETC month after"),
            ("8c", "8c ETC balance of contract"),
            ("9a", "9a EAC"),
            ("9b", "9b budget"),
            ("10", "10 unfilled orders"),
        )
    ]
    color = alt.Color(
        "part:N",
        title=None,
        scale=alt.Scale(domain=[spent, etc_, bud], range=[PALETTE[0], PALETTE[1], INK]),
        legend=alt.Legend(labelLimit=400),
    )
    t["label_at"] = t[["9a", "9b"]].max(axis=1)  # past the budget tick when it is further out
    y = alt.Y("element:N", sort=order, title=None, axis=alt.Axis(labelLimit=320))
    bars = (
        alt.Chart(long)
        .mark_bar(size=18, cornerRadiusEnd=4, stroke="#ffffff", strokeWidth=2)
        .encode(
            y=y,
            x=alt.X(
                "usd:Q",
                stack="zero",
                title="USD (bar length = estimate at completion, 9a)",
                axis=alt.Axis(format="$,.2s"),
            ),
            color=color,
            order=alt.Order("seg:Q"),
            tooltip=tip,
        )
    )
    label = (
        alt.Chart(t)
        .mark_text(align="left", dx=6, color=INK, fontSize=12)
        .encode(y=y, x="label_at:Q", text=alt.Text("9a:Q", format="$,.3s"), tooltip=tip)
    )
    tick = (
        alt.Chart(t[t["9b"].abs() > 0.005].assign(part=bud))
        .mark_tick(thickness=2, size=26, opacity=1)
        .encode(y=y, x="9b:Q", color=color, tooltip=tip)
    )
    return (bars + tick + label).properties(
        width=560,
        height=max(120, 28 * len(t)),
        title="Cost by WBS element: spent to date and estimate to complete",
    )


def f9_top_wbs(cum: pd.DataFrame, top: list[str], project, order: list[str]):
    """F9: cumulative cost of the WBS elements that make up most of the EAC, one line each.

    Click a line to highlight it.

    Parameters
    ----------
    cum : pandas.DataFrame
        :func:`finrep.tables.cum_by_wbs` output.
    top : list of str
        Leaf codes from :func:`finrep.tables.top_wbs` (at most 8: the palette's fixed slots).
    """
    alt = _alt()
    d = cum[cum["wbs"].isin(top)].copy()
    d["label"] = d["wbs"] + " " + d["title"]
    labels = [f"{c} {d[d.wbs.eq(c)].title.iloc[0]}" for c in top]
    dashes = [[1, 0], [8, 4], [2, 3], [10, 3, 2, 3], [4, 2], [12, 4], [2, 2], [6, 2, 2, 2]]
    pick, hover = _highlight_params("label")
    phase_opacity = alt.value(
        alt.expr.if_(alt.datum.phase == "history", 1.0, 0.45)
    )  # forecast drawn lighter
    base = alt.Chart(d).encode(
        x=month_axis(order, title="Month"),
        y=alt.Y("cum:Q", title="Cumulative cost (USD)", axis=alt.Axis(format="$,.2s")),
        color=alt.Color(
            "label:N",
            title="WBS element",
            scale=alt.Scale(domain=labels, range=PALETTE[: len(labels)]),
            legend=alt.Legend(columns=2, labelLimit=420),
        ),
        strokeDash=alt.StrokeDash(
            "label:N",
            title="WBS element",
            scale=alt.Scale(domain=labels, range=dashes[: len(labels)]),
        ),
        detail="phase:N",
        tooltip=[
            "label:N",
            "month:O",
            "phase:N",
            alt.Tooltip("cum:Q", title="cumulative", format="$,.0f"),
        ],
    )
    line = (
        base.mark_line(strokeWidth=2.5, interpolate="monotone", cursor="pointer")
        .encode(
            opacity=_highlight_opacity(pick, hover, phase_opacity),
            size=_highlight_width(pick, hover),
        )
        .add_params(pick, hover)
    )
    rule = _asof_rule(project, order)
    share = (
        100
        * d[d.phase.eq("forecast")].groupby("wbs")["cum"].last().sum()
        / cum[cum.phase.eq("forecast")].groupby("wbs")["cum"].last().sum()
    )
    return alt.layer(line, rule).properties(
        width=900,
        height=380,
        title=alt.Title(
            f"F9. Cumulative cost of the "
            f"{len(top)} WBS elements that carry {share:.0f}% of the estimate at completion",
            subtitle="Solid = actual through the as-of month, lighter = forecast. Hover to "
            "preview; click a line or legend entry to keep it highlighted; shift-click adds; "
            "double-click clears.",
            subtitleColor=INK2,
            subtitleFontSize=13,
        ),
    )


def f10_spaghetti(cum: pd.DataFrame, project, order: list[str]):
    """F10: every leaf WBS element's cumulative cost as a thin, slightly transparent line.

    Hover for the name.
    """
    alt = _alt()
    d = cum.copy()
    d["label"] = d["wbs"] + " " + d["title"]
    base = alt.Chart(d).encode(
        x=month_axis(order, title="Month"),
        y=alt.Y("cum:Q", title="Cumulative cost (USD)", axis=alt.Axis(format="$,.2s")),
        detail=["label:N", "phase:N"],
        tooltip=[
            "label:N",
            "month:O",
            "phase:N",
            alt.Tooltip("cum:Q", title="cumulative", format="$,.0f"),
        ],
    )
    line = base.mark_line(strokeWidth=1.2, color=PALETTE[0], interpolate="monotone").encode(
        opacity=alt.Opacity(
            "phase:N",
            title="Phase",
            scale=alt.Scale(domain=["history", "forecast"], range=[0.45, 0.25]),
        )
    )
    rule = _asof_rule(project, order)
    n = d["wbs"].nunique()
    return alt.layer(line, rule).properties(
        width=900,
        height=380,
        title=alt.Title(
            f"F10. Cumulative cost of all {n} chargeable WBS elements",
            subtitle="One thin line per element; hover a line for its name and value. Lighter "
            "right of the as-of line = forecast.",
            subtitleColor=INK2,
            subtitleFontSize=13,
        ),
    )


#: Colours of the risk figures, the same slots as F1's parts (colour follows the entity).
RISK_COLOR = {"Labor": PALETTE[6], "Hardware": PALETTE[3], "Total": PALETTE[0]}


def _darker(hex_color: str, keep: float = 0.72) -> str:
    """Return ``hex_color`` with each channel scaled by ``keep``: the same hue, darker."""
    r, g, b = (int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    return "#{:02x}{:02x}{:02x}".format(*(max(0, min(255, round(c * keep))) for c in (r, g, b)))


#: The all-realized curve's colour per :data:`RISK_COLOR` entry: slightly darker than the trials.
REALIZED_COLOR = {c: _darker(v) for c, v in RISK_COLOR.items()}


def f12_risk_spaghetti(
    spag: pd.DataFrame,
    bands: dict[str, pd.DataFrame],
    months: list[str],
    as_of_month: str,
    rules: dict[str, float] | None = None,
    title: str = "",
    number: str = "F12",
):
    """F12/F13: cumulative cost per Monte Carlo trial, one thin line per trial and curve.

    The point estimate is drawn bold; the all-realized curve (every uncertainty at its stated
    upside, P78) is a dashed line slightly darker than the trials.

    Drawn twice in the cost-risk report: the labor and hardware curves (F12), then the total with
    the budget and funding as dashed rules (F13).

    Parameters
    ----------
    spag : pandas.DataFrame
        :meth:`finrep.risk.RiskResult.spaghetti` for the curves to draw.
    bands : dict of str to pandas.DataFrame
        :meth:`finrep.risk.RiskResult.bands` per curve; its ``point`` column is drawn bold and its
        ``realized`` column, when present, dashed and darker.
    months : list of str
        Month labels in order (the x axis).
    as_of_month : str
        Drawn as a dotted rule: the lines are one before it and fan out after it.
    rules : dict of str to float, optional
        Horizontal dashed rules with labels, e.g. ``{"budget (9b)": 1178042, "funding": 1150000}``.
    """
    alt = _alt()
    curves = [c for c in RISK_COLOR if c in bands]
    scale = alt.Scale(domain=curves, range=[RISK_COLOR[c] for c in curves])
    x, y = (
        month_axis(months),
        alt.Y("usd:Q", title="Cumulative cost (USD)", axis=alt.Axis(format="$,.2s")),
    )
    keep = (
        months[months.index(as_of_month) :] if as_of_month in months else months
    )  # before the as-of every trial is the same
    lines = (
        alt.Chart(spag[spag["month"].isin(keep)])
        .mark_line(strokeWidth=1, opacity=0.12, interpolate="monotone")
        .encode(
            x=x,
            y=y,
            color=alt.Color(
                "curve:N", title=None, scale=scale, legend=alt.Legend(symbolOpacity=1)
            ),
            detail="trial:N",
        )
    )
    pts = pd.concat([b.assign(curve=c) for c, b in bands.items()], ignore_index=True).rename(
        columns={"point": "usd"}
    )
    point = (
        alt.Chart(pts)
        .mark_line(strokeWidth=2.5, interpolate="monotone")
        .encode(
            x=x,
            y=y,
            color=alt.Color("curve:N", title=None, scale=scale),
            tooltip=[
                "curve:N",
                "month:O",
                alt.Tooltip("usd:Q", title="point estimate", format="$,.0f"),
                alt.Tooltip("P16:Q", format="$,.0f"),
                alt.Tooltip("P50:Q", format="$,.0f"),
                alt.Tooltip("P84:Q", format="$,.0f"),
            ],
        )
    )
    realized_layers, realized_labels = [], []
    if "realized" in pts.columns:
        rl = pts.rename(columns={"usd": "point_usd", "realized": "usd"})
        rl = rl[rl["month"].isin(keep)]
        rscale = alt.Scale(domain=curves, range=[REALIZED_COLOR[c] for c in curves])
        realized_layers.append(
            alt.Chart(rl)
            .mark_line(strokeWidth=1.6, strokeDash=[6, 3], opacity=0.9, interpolate="monotone")
            .encode(
                x=x,
                y=y,
                color=alt.Color("curve:N", scale=rscale, legend=None),
                tooltip=[
                    "curve:N",
                    "month:O",
                    alt.Tooltip("usd:Q", title="all uncertainties realized", format="$,.0f"),
                    alt.Tooltip("point_usd:Q", title="point estimate", format="$,.0f"),
                ],
            )
        )
        rend = rl.groupby("curve").tail(1)
        rend = rend.assign(label=rend["usd"].map("all realized ${:,.0f}".format))
        # Just above the end of its own dashed line. An offset counted in text lines from the
        # P50 label would put it a fixed number of pixels from that label, which on a tall
        # dollar axis is far from the line it names (millions of dollars off). A white halo
        # underneath keeps it legible where another curve's lines run through it (F12).
        text = dict(align="right", dx=-6, dy=-10, fontSize=12)
        enc = dict(x=alt.X("month:O", sort=months), y="usd:Q", text="label:N")
        realized_labels += [
            alt.Chart(rend)
            .mark_text(**text, stroke="white", strokeWidth=4, strokeJoin="round")
            .encode(**enc),
            alt.Chart(rend).mark_text(**text, color=INK2).encode(**enc),
        ]
    ends = (
        pts.groupby("curve")
        .tail(1)
        .assign(label=lambda d: d["curve"] + " P50 $" + d["P50"].map("{:,.0f}".format))
    )
    # Alternate above/below by curve so two curves' labels never touch.
    ends["dy"] = [-14 if curves.index(c) % 2 == 0 else 18 for c in ends["curve"]]
    labels = alt.layer(
        *[
            alt.Chart(ends[ends["dy"].eq(d)])
            .mark_text(align="right", dx=-6, dy=d, fontSize=14, color=INK)
            .encode(x=alt.X("month:O", sort=months), y="P50:Q", text="label:N")
            for d in sorted(set(ends["dy"]))
        ]
    )
    layers = [
        lines,
        *realized_layers,
        point,
        *realized_labels,  # above every line, so no curve strikes through them
        labels,
        alt.Chart(pd.DataFrame({"month": [as_of_month]}))
        .mark_rule(color=INK2, strokeDash=[2, 2])
        .encode(x=alt.X("month:O", sort=months)),
    ]
    if rules:
        r = pd.DataFrame(
            {"usd": list(rules.values()), "label": [f"{k} ${v:,.0f}" for k, v in rules.items()]}
        )
        r["dy"] = [
            -8 if v == r["usd"].max() else 14 for v in r["usd"]
        ]  # the higher label above its rule, the lower below
        layers.append(alt.Chart(r).mark_rule(color=INK2, strokeDash=[4, 3]).encode(y="usd:Q"))
        layers += [
            alt.Chart(r[r["dy"].eq(d)])
            .mark_text(align="left", dx=4, dy=d, color=INK, fontSize=14)
            .encode(y="usd:Q", x=alt.value(0), text="label:N")
            for d in sorted(set(r["dy"]))
        ]
    n = spag["trial"].nunique()
    return alt.layer(*layers).properties(
        width=900,
        height=380,
        title=alt.Title(
            f"{number}. {title or 'Cumulative cost in ' + str(n) + ' Monte Carlo trials'}",
            subtitle="One thin line per trial; bold: the point estimate; dashed, darker: every "
            "uncertainty realized at its stated upside. The lines agree to the as-of month "
            "(spent) and fan out after it.",
            subtitleColor=INK2,
            subtitleFontSize=13,
        ),
    )


def f14_eac_distribution(
    eac,
    point: float,
    budget: float,
    funding: float | None = None,
    realized: float | None = None,
    initial: tuple[str, float] | None = None,
    initial_curve: pd.DataFrame | None = None,
):
    """F14: the estimate at completion over all trials as a cumulative probability.

    The S-curve of confidence.

    Each vertical rule (point estimate, budget, funding, and the EAC with every uncertainty
    realized at its stated upside when ``realized`` is given) is labelled with the share of
    trials at or below it: the confidence that the project finishes within that amount.
    ``initial`` is ``(report, eac)``, the first report in the history and its estimate at
    completion (:func:`finrep.history.initial_projection`), drawn as one more rule.
    ``initial_curve`` is that report's own distribution, ``eac, p``
    (:func:`finrep.history.initial_distribution`), drawn as a dotted curve named at its top.
    """
    import numpy as np

    alt = _alt()
    eac = np.sort(np.asarray(eac, dtype=float))
    q = np.linspace(0.0, 1.0, 201)
    cdf = pd.DataFrame({"eac": np.quantile(eac, q), "p": q})
    line = (
        alt.Chart(cdf)
        .mark_line(strokeWidth=2.5, color=RISK_COLOR["Total"])
        .encode(
            x=alt.X(
                "eac:Q",
                title="Estimate at completion (USD)",
                axis=alt.Axis(format="$,.3s"),
                scale=alt.Scale(zero=False),
            ),
            y=alt.Y(
                "p:Q",
                title="Share of trials at or below",
                axis=alt.Axis(format="%"),
                scale=alt.Scale(domain=[0, 1]),
            ),
            tooltip=[
                alt.Tooltip("eac:Q", title="EAC", format="$,.0f"),
                alt.Tooltip("p:Q", title="confidence", format=".0%"),
            ],
        )
    )
    LOWEST, STEP = 0.03, 0.09  # the labels' heights on the share axis: stacked up from the foot
    marks = [("9a", "point estimate (9a)", point), ("9b", "budget (9b)", budget)]
    marks += [("funding", "funding", funding)] if funding else []
    marks += [("all realized", "all uncertainties realized", realized)] if realized else []
    if initial:
        marks.append(("initial", f"initial projection ({initial[0]} report)", initial[1]))
    r = pd.DataFrame(
        {
            "eac": [v for *_, v in marks],
            "tag": [t for t, *_ in marks],
            "label": [
                f"{n} ${v:,.0f}: {float((eac <= v + 0.005).mean()):.0%} of trials at or below"
                for _, n, v in marks
            ],
            "y": [LOWEST + STEP * (len(marks) - 1 - i) for i in range(len(marks))],
            "x": float(eac.max()),
            "ty": [0.99 - 0.07 * i for i in range(len(marks))],
        }
    )  # staggered, so close rules' tags never touch
    rules = alt.Chart(r).mark_rule(color=INK2, strokeDash=[4, 3]).encode(x="eac:Q")
    tag = (
        alt.Chart(r)
        .mark_text(align="left", dx=4, baseline="top", color=INK2, fontSize=14)
        .encode(x="eac:Q", y="ty:Q", text="tag:N")
    )
    text = (
        alt.Chart(r)
        .mark_text(align="right", color=INK, fontSize=14)
        .encode(x="x:Q", y="y:Q", text="label:N")
    )
    layers = [line, rules, tag, text]
    if initial_curve is not None and initial:
        first = alt.Chart(initial_curve).encode(x="eac:Q", y="p:Q")
        named = initial_curve.tail(1).assign(label=f"as projected in the {initial[0]} report")
        layers.append(first.mark_line(color=INK, strokeWidth=1.5, strokeDash=[2, 3]))
        layers.append(
            alt.Chart(named)
            .mark_text(align="right", dy=14, color=INK, fontSize=12)
            .encode(x="eac:Q", y="p:Q", text="label:N")
        )
    return alt.layer(*layers).properties(
        width=900,
        height=340,
        title="F14. Estimate at completion: confidence of finishing at or below each amount",
    )


def f15_risk_ranges(groups: pd.DataFrame):
    """F15: each labor WBS group and hardware spec's risk range, ordered by variance share.

    P16-P84 range (bar), P50 (tick), point estimate (dot) and, when ``groups`` has a
    ``realized`` column, the group with every uncertainty realized (hollow diamond).
    """
    alt = _alt()
    t = groups.assign(
        curve=groups["kind"].map({"labor": "Labor", "hardware": "Hardware"}),
        label=lambda d: d["group"] + d["share"].map("  ({:.0%} of the variance)".format),
    )
    order = t.sort_values("share", ascending=False)["label"].tolist()
    color = alt.Color(
        "curve:N",
        title=None,
        scale=alt.Scale(
            domain=["Labor", "Hardware"], range=[RISK_COLOR["Labor"], RISK_COLOR["Hardware"]]
        ),
    )
    y = alt.Y("label:N", sort=order, title=None, axis=alt.Axis(labelLimit=520))
    tip = [
        "group:N",
        "curve:N",
        alt.Tooltip("point:Q", title="point estimate", format="$,.0f"),
        alt.Tooltip("P16:Q", format="$,.0f"),
        alt.Tooltip("P50:Q", format="$,.0f"),
        alt.Tooltip("P84:Q", format="$,.0f"),
        alt.Tooltip("share:Q", title="share of variance", format=".1%"),
    ]
    bar = (
        alt.Chart(t)
        .mark_bar(size=12, cornerRadius=4, opacity=0.55)
        .encode(
            y=y,
            x=alt.X(
                "P16:Q",
                title="Remaining cost with its indirect (USD): P16 to P84",
                axis=alt.Axis(format="$,.2s"),
            ),
            x2="P84:Q",
            color=color,
            tooltip=tip,
        )
    )
    tick = (
        alt.Chart(t).mark_tick(thickness=2, size=18, color=INK).encode(y=y, x="P50:Q", tooltip=tip)
    )
    dot = (
        alt.Chart(t)
        .mark_point(size=70, filled=True, stroke="#ffffff", strokeWidth=2)
        .encode(y=y, x="point:Q", color=color, tooltip=tip)
    )
    layers = [bar, tick, dot]
    if "realized" in t.columns:
        layers.append(
            alt.Chart(t)
            .mark_point(shape="diamond", size=80, filled=False, strokeWidth=1.8)
            .encode(
                y=y,
                x="realized:Q",
                color=alt.Color(
                    "curve:N",
                    scale=alt.Scale(
                        domain=["Labor", "Hardware"],
                        range=[REALIZED_COLOR["Labor"], REALIZED_COLOR["Hardware"]],
                    ),
                    legend=None,
                ),
                tooltip=tip + [alt.Tooltip("realized:Q", title="all realized", format="$,.0f")],
            )
        )
    return alt.layer(*layers).properties(
        width=900,
        height=max(160, 30 * len(t)),
        title=alt.Title(
            "F15. Where the spread comes from: each item's P16 to P84, largest share of the "
            "variance first",
            subtitle="Bar: P16 to P84 · tick: P50 · dot: point estimate · hollow diamond: every "
            "uncertainty realized at its stated upside",
            subtitleColor=INK2,
            subtitleFontSize=13,
        ),
    )


def f16_eac_trend(trend: pd.DataFrame):
    """F16: the estimate at completion, the budget and the funding in every report so far.

    One point per report month (:func:`finrep.history.trend`). The scale does not start at zero:
    the chart is read for movement, and the three series sit close together.

    Parameters
    ----------
    trend : pandas.DataFrame
        ``report, eac, budget, funding`` per report, in report order.
    """
    alt = _alt()
    SERIES = ["Estimate at completion (9a)", "Budget (9b)", "Funding available"]
    order = trend["report"].tolist()
    long = trend.rename(
        columns={"eac": SERIES[0], "budget": SERIES[1], "funding": SERIES[2]}
    ).melt(id_vars=["report"], value_vars=SERIES, var_name="series", value_name="usd")
    base = alt.Chart(long).encode(
        x=alt.X("report:O", sort=order, title="Report month", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("usd:Q", title="USD", scale=alt.Scale(zero=False), axis=alt.Axis(format="$,.3s")),
        color=alt.Color(
            "series:N",
            title=None,
            scale=alt.Scale(domain=SERIES, range=[PALETTE[0], INK2, PALETTE[1]]),
            legend=alt.Legend(labelLimit=300),
        ),
        tooltip=["report:O", "series:N", alt.Tooltip("usd:Q", format="$,.0f")],
    )
    dash = alt.StrokeDash(
        "series:N",
        legend=None,
        scale=alt.Scale(domain=SERIES, range=[[1, 0], [1, 0], [6, 4]]),
    )
    ends = long[long["report"].eq(order[-1])].assign(
        label=lambda d: d["usd"].map(lambda v: f"${v:,.0f}")
    )
    labels = (
        alt.Chart(ends)
        .mark_text(align="left", dx=8, fontSize=11, color=INK)
        .encode(x=alt.X("report:O", sort=order), y="usd:Q", text="label:N")
    )
    return alt.layer(
        base.mark_line(strokeWidth=2).encode(strokeDash=dash),
        base.mark_point(size=64, filled=True, stroke="#ffffff", strokeWidth=2),
        labels,
    ).properties(
        width=640,
        height=260,
        title="Estimate at completion, budget and funding, report by report",
    )


def f17_eac_bridge(steps: pd.DataFrame):
    """F17: what moved the estimate at completion since the report before, as a waterfall.

    The first and last rows of :func:`finrep.history.bridge` are drawn as ticks (the two
    estimates) and each step between them as a floating bar from ``start`` to ``end``, an
    increase in the overrun colour and a decrease in the underrun colour, with its amount.
    The scale does not start at zero, so the steps stay legible beside the estimates.

    Parameters
    ----------
    steps : pandas.DataFrame
        :func:`finrep.history.bridge` output with at least two rows.
    """
    alt = _alt()
    s = steps.copy()
    s["direction"] = [
        "estimate" if c == "" else ("increase" if d > 0 else "decrease")
        for c, d in zip(s["cause"], s["delta"])
    ]
    s["text"] = [
        f"${e:,.0f}" if c == "" else signed_usd(d)
        for c, d, e in zip(s["cause"], s["delta"], s["end"])
    ]
    s["high"] = s[["start", "end"]].max(axis=1)
    order = s["label"].tolist()
    y = alt.Y("label:N", sort=order, title=None, axis=alt.Axis(labelLimit=360))
    x = alt.X(
        "start:Q",
        title="Estimate at completion (USD)",
        scale=alt.Scale(zero=False, padding=30),
        axis=alt.Axis(format="$,.0f", tickCount=5),
    )
    color = alt.Color(
        "direction:N",
        title=None,
        scale=alt.Scale(
            domain=["increase", "decrease", "estimate"], range=[PALETTE[7], PALETTE[0], INK]
        ),
    )
    tip = [
        "label:N",
        alt.Tooltip("delta:Q", title="change", format="$,.0f"),
        alt.Tooltip("end:Q", title="estimate after", format="$,.0f"),
    ]
    moves = (
        alt.Chart(s[s["cause"].ne("")])
        .mark_bar(size=16, cornerRadius=2)
        .encode(y=y, x=x, x2="end:Q", color=color, tooltip=tip)
    )
    marks = (
        alt.Chart(s[s["cause"].eq("")])
        .mark_tick(thickness=3, size=22)
        .encode(y=y, x=x, color=color, tooltip=tip)
    )
    text = (
        alt.Chart(s)
        .mark_text(align="left", dx=6, fontSize=11, color=INK)
        .encode(y=y, x=alt.X("high:Q"), text="text:N")
    )
    return alt.layer(moves, marks, text).properties(
        width=480,
        height=max(120, 28 * len(s)),
        title="What moved the estimate at completion since the report before",
    )


def f18_funding_runway(runway: pd.DataFrame, summary: dict, project):
    """F18: cumulative cost against cumulative funding by month, and where the funding runs out.

    Cost is solid through the as-of month and dashed for the forecast; the run rate of the last
    closed months is a second dashed line from the as-of month; the funding is a step line that
    rises in the month each increment becomes available. A ring marks the first month the
    forecast exceeds the funding.

    Parameters
    ----------
    runway : pandas.DataFrame
        The monthly frame of :func:`finrep.tables.funding_runway`.
    summary : dict
        Its summary (``short_month`` places the ring).
    project : Project
    """
    alt = _alt()
    SERIES = ["Cost: actual, then forecast", "Cost at the run rate", "Funding available"]
    order = runway["month"].tolist()
    asof = project.as_of_ord
    hist, fcst = runway["period_ord"] <= asof, runway["period_ord"] >= asof
    cols = ["period_ord", "month"]
    frames = [
        runway.loc[hist, [*cols, "cum_cost"]]
        .rename(columns={"cum_cost": "usd"})
        .assign(series=SERIES[0], phase="history"),
        runway.loc[fcst, [*cols, "cum_cost"]]
        .rename(columns={"cum_cost": "usd"})
        .assign(series=SERIES[0], phase="forecast"),
        runway.loc[fcst, [*cols, "cum_run_rate"]]
        .rename(columns={"cum_run_rate": "usd"})
        .assign(series=SERIES[1], phase="forecast"),
    ]
    long = pd.concat(frames).dropna(subset=["usd"])
    color = alt.Color(
        "series:N",
        title=None,
        scale=alt.Scale(domain=SERIES, range=[PALETTE[0], PALETTE[1], INK]),
        legend=alt.Legend(labelLimit=300),
    )
    yq = alt.Y("usd:Q", title="Cumulative (USD)", axis=alt.Axis(format="$,.2s"))
    tip = ["series:N", "month:O", alt.Tooltip("usd:Q", title="cumulative", format="$,.0f")]
    lines = (
        alt.Chart(long)
        .mark_line(strokeWidth=2, interpolate="monotone")
        .encode(
            x=month_axis(order),
            y=yq,
            color=color,
            detail="phase:N",
            strokeDash=_phase_dash(legend=None),
            tooltip=tip,
        )
    )
    fund = runway[[*cols, "cum_funding"]].rename(columns={"cum_funding": "usd"})
    steps = (
        alt.Chart(fund.assign(series=SERIES[2]))
        .mark_line(strokeWidth=2, interpolate="step-after")
        .encode(x=month_axis(order), y=yq, color=color, tooltip=tip)
    )
    rule = _asof_rule(project, order)
    layers = [steps, lines, rule]
    if summary["short_month"]:
        out = runway[runway["month"].eq(summary["short_month"])].assign(
            label=lambda d: "funding runs out: " + d["month"]
        )
        layers.append(
            alt.Chart(out)
            .mark_point(size=160, filled=False, stroke=PALETTE[7], strokeWidth=2.5)
            .encode(x=alt.X("month:O", sort=order), y=alt.Y("cum_cost:Q"))
        )
        layers.append(
            alt.Chart(out)
            .mark_text(align="left", dx=12, dy=14, fontSize=11, color=INK)
            .encode(x=alt.X("month:O", sort=order), y=alt.Y("cum_cost:Q"), text="label:N")
        )
    return alt.layer(*layers).properties(
        width=640,
        height=300,
        title="Funding runway: cumulative cost against the funding available, by month",
    )


def f19_variance_heatmap(variance: pd.DataFrame, project, cap: float = 25.0):
    """F19: cumulative variance against plan per work element and month, as a heat map.

    One cell per element and month, coloured on a diverging scale by the variance as a percentage
    of the element's budget: the overrun colour below zero, the underrun colour above, neutral
    at zero. The scale is symmetric and stops at ``cap`` percent (larger values take the end
    colour), so one extreme element does not wash out the rest. Cells of an element with no
    budget are grey. Months right of the as-of rule use the forecast.

    Parameters
    ----------
    variance : pandas.DataFrame
        :func:`finrep.tables.variance_by_month` output.
    project : Project
    cap : float, optional
        The percentage at which the colour scale saturates.
    """
    alt = _alt()
    order = variance.drop_duplicates("period_ord")["month"].tolist()
    rows = variance.drop_duplicates("wbs")["label"].tolist()
    x = month_axis(order)
    y = alt.Y("label:N", sort=rows, title=None, axis=alt.Axis(labelLimit=300))
    tip = [
        "label:N",
        "month:O",
        "phase:N",
        alt.Tooltip("cum_plan:Q", title="plan to date", format="$,.0f"),
        alt.Tooltip("cum_cost:Q", title="cost to date", format="$,.0f"),
        alt.Tooltip("variance:Q", title="variance (plan − cost)", format="$,.0f"),
        alt.Tooltip("variance_pct:Q", title="% of the element's budget", format=".1f"),
    ]
    cells = (
        alt.Chart(variance[variance["variance_pct"].notna()])
        .mark_rect(stroke="#ffffff", strokeWidth=1.5)
        .encode(
            x=x,
            y=y,
            color=alt.Color(
                "variance_pct:Q",
                title=["Variance to date,", "% of element budget", "(negative = over plan)"],
                scale=alt.Scale(
                    domain=[-cap, 0, cap],
                    range=[PALETTE[7], "#f1f2f4", PALETTE[0]],
                    interpolate="lab",
                    clamp=True,
                ),
                legend=alt.Legend(gradientLength=140, format="+.0f"),
            ),
            tooltip=tip,
        )
    )
    layers = [cells]
    blank = variance[variance["variance_pct"].isna()]
    if len(blank):
        layers.append(
            alt.Chart(blank)
            .mark_rect(stroke="#ffffff", strokeWidth=1.5, color=MUTED)
            .encode(x=x, y=y, tooltip=tip[:6])
        )
    layers.append(_asof_rule(project, order, INK))
    return alt.layer(*layers).properties(
        width=640,
        height=max(120, 24 * len(rows)),
        title="Cumulative variance against plan, by work element and month",
    )


RESERVE_PARTS = ["Reserve", "Lien, encumbered", "Lien, not encumbered", "Threat"]
RESERVE_COLORS = [PALETTE[0], PALETTE[6], PALETTE[3], PALETTE[1]]


def f20_reserve(status: dict):
    """F20: the reserve beside the open liens and threats, as three bars on one dollar axis.

    The liens bar is stacked: the part already encumbered (a hold placed against the reserve),
    then the rest. A lien bar longer than the reserve bar is a reserve that will not cover them.

    Parameters
    ----------
    status : dict
        :func:`finrep.reserve.status` output.
    """
    alt = _alt()
    rows = pd.DataFrame(
        [
            ("Reserve", RESERVE_PARTS[0], status["reserve"]),
            ("Liens", RESERVE_PARTS[1], status["encumbered"]),
            ("Liens", RESERVE_PARTS[2], status["liens"] - status["encumbered"]),
            ("Threats", RESERVE_PARTS[3], status["threats"]),
        ],
        columns=["bar", "part", "usd"],
    )
    rows["rank"] = rows["part"].map(RESERVE_PARTS.index)
    ends = rows.groupby("bar", as_index=False)["usd"].sum()
    ends["label"] = ends["usd"].map(lambda v: f"${v:,.0f}")
    y = alt.Y("bar:N", sort=["Reserve", "Liens", "Threats"], title=None)
    bars = (
        alt.Chart(rows)
        .mark_bar(size=22, cornerRadiusEnd=3, stroke="#ffffff", strokeWidth=2)
        .encode(
            y=y,
            x=alt.X("usd:Q", title="USD", axis=alt.Axis(format="$,.2s")),
            color=alt.Color(
                "part:N", title=None, scale=alt.Scale(domain=RESERVE_PARTS, range=RESERVE_COLORS)
            ),
            order="rank:Q",
            tooltip=["part:N", alt.Tooltip("usd:Q", format="$,.0f")],
        )
    )
    text = (
        alt.Chart(ends)
        .mark_text(align="left", dx=6, fontSize=11, color=INK)
        .encode(y=y, x="usd:Q", text="label:N")
    )
    return alt.layer(bars, text).properties(
        width=520, height=120, title="The reserve against the open liens and threats"
    )


def f21_reserve_trend(trend: pd.DataFrame):
    """F21: the reserve, what is left of it unencumbered, and the liens and threats, by report.

    Parameters
    ----------
    trend : pandas.DataFrame
        :func:`finrep.history.trend` output; reports with no reserve figures are left out.
    """
    alt = _alt()
    SERIES = {
        "reserve": "Reserve",
        "unencumbered": "Reserve, unencumbered",
        "liens": "Open liens",
        "threats": "Open threats",
    }
    t = trend.dropna(subset=["reserve"])
    order = t["report"].tolist()
    long = t.rename(columns=SERIES).melt(
        id_vars=["report"], value_vars=list(SERIES.values()), var_name="series", value_name="usd"
    )
    base = alt.Chart(long).encode(
        x=alt.X("report:O", sort=order, title="Report month", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("usd:Q", title="USD", axis=alt.Axis(format="$,.2s")),
        color=alt.Color(
            "series:N",
            title=None,
            scale=alt.Scale(
                domain=list(SERIES.values()),
                range=[PALETTE[0], PALETTE[2], PALETTE[6], PALETTE[1]],
            ),
            legend=alt.Legend(labelLimit=300),
        ),
        tooltip=["report:O", "series:N", alt.Tooltip("usd:Q", format="$,.0f")],
    )
    return alt.layer(
        base.mark_line(strokeWidth=2),
        base.mark_point(size=64, filled=True, stroke="#ffffff", strokeWidth=2),
    ).properties(width=640, height=240, title="Reserve, liens and threats, report by report")
