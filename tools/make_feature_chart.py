"""Write the effect-against-complexity chart of ``docs/development/feature-matrix.md``.

The scores are the ones in that page's ranking table; change both together.

    python tools/make_feature_chart.py docs/development/img/feature-ranking.svg
"""

import sys

# rank, label, effect (1-5), complexity (1-5), adds a chart?, label dx, dy, text-anchor
ITEMS = [
    (1, "EAC trend and bridge", 5.0, 2.0, True, -16, 4, "end"),
    (2, "Reserve burn-down, liens and threats", 5.0, 3.0, True, 16, 4, "start"),
    (3, "Milestone trend, cost of a month of slip", 4.5, 2.5, True, 16, 4, "start"),
    (4, "Staffing against plan", 4.0, 2.0, True, -16, 4, "end"),
    (5, "Procurement timeline", 4.0, 2.5, True, 16, 4, "start"),
    (6, "Funding runway", 3.0, 1.0, True, 0, -16, "middle"),
    (7, "Variance heat map", 3.0, 1.5, True, 0, 24, "middle"),
    (8, "Milestone-weighted earned value", 4.0, 4.0, True, 16, 4, "start"),
    (9, "Discrete risks in the Monte Carlo", 3.5, 3.5, True, -16, 4, "end"),
    (10, "Rates by fiscal year", 3.0, 2.0, False, 16, 4, "start"),
    (11, "Forecast accuracy", 2.5, 1.5, True, 16, 4, "start"),
    (12, "Accrual estimates", 2.5, 3.0, False, 16, 4, "start"),
    (13, "Slip scenarios", 3.5, 4.0, True, 16, 4, "start"),
    (14, "Joint confidence level", 2.0, 5.0, True, -16, 4, "end"),
    (15, "Full earned value system", 1.5, 5.0, False, -16, 4, "end"),
]
W, H = 860, 560
L, R, T, B = 70, 30, 56, 64
BLUE, INK, INK2, GRID, BAND = "#257de0", "#191919", "#666666", "#e6e8eb", "#f3f6fa"
FONT = "system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif"
TITLE = "Proposed additions: effect on cost control against complexity added"
NOTE = "Numbers are the proposed rank. Scores are judgments on a 1 to 5 scale, not measurements."
X_TITLE = "Complexity added to finrep (1 = a chart on data it already has, 5 = a new system)"
Y_TITLE = "Effect on controlling cost (5 = largest)"


def _x(complexity: float) -> float:
    return L + (complexity - 0.5) / 5.0 * (W - L - R)


def _y(effect: float) -> float:
    return H - B - (effect - 1.0) / 4.5 * (H - T - B)


def _text(x, y, s, size=12, fill=INK, anchor="start", extra="") -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" '
        f'text-anchor="{anchor}"{extra}>{s}</text>'
    )


def _line(x1, y1, x2, y2) -> str:
    return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{GRID}"/>'


def _dot(cx, cy, filled: bool, r: float) -> str:
    fill, stroke = (BLUE, "#ffffff") if filled else ("#ffffff", BLUE)
    return (
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="2"/>'
    )


def svg() -> str:
    """Return the chart as an SVG document."""
    bold = ' font-weight="600"'
    o = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" '
        f'height="{H}" role="img" aria-labelledby="t d" font-family="{FONT}">',
        f'<title id="t">{TITLE}</title>',
        '<desc id="d">Scatter of the fifteen candidate additions ranked in the table below '
        "the figure. Effect is on the vertical axis and complexity on the horizontal axis, "
        "both scored 1 to 5.</desc>",
        f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
        # the "do first" corner: effect >= 4, complexity <= 3
        f'<rect x="{_x(0.5):.1f}" y="{_y(5.5):.1f}" width="{_x(3.25) - _x(0.5):.1f}" '
        f'height="{_y(3.75) - _y(5.5):.1f}" fill="{BAND}"/>',
        _text(_x(0.5) + 10, _y(5.5) + 20, "Do first: large effect, modest complexity", fill=INK2),
        _text(L, 24, TITLE, size=15, extra=bold),
        _text(L, 42, NOTE, fill=INK2),
    ]
    for v in range(1, 6):
        o.append(_line(_x(v), _y(5.5), _x(v), _y(1)))
        o.append(_text(_x(v), _y(1) + 18, v, fill=INK2, anchor="middle"))
        o.append(_line(_x(0.5), _y(v), _x(5.5), _y(v)))
        o.append(_text(L - 10, _y(v) + 4, v, fill=INK2, anchor="end"))
    o.append(_text((L + W - R) / 2, H - 22, X_TITLE, anchor="middle"))
    turn = f' transform="rotate(-90 20 {(T + H - B) / 2:.1f})"'
    o.append(_text(20, (T + H - B) / 2, Y_TITLE, anchor="middle", extra=turn))
    for rank, name, effect, complexity, chart, dx, dy, anchor in ITEMS:
        cx, cy = _x(complexity), _y(effect)
        o.append(_dot(cx, cy, chart, 11 if chart else 10))
        ink = "#ffffff" if chart else INK
        o.append(_text(cx, cy + 4, rank, size=11, fill=ink, anchor="middle", extra=bold))
        o.append(_text(cx + dx, cy + dy, name, anchor=anchor))
    lx, ly = _x(0.6), _y(1.4)
    o.append(_dot(lx, ly, True, 7))
    o.append(_text(lx + 14, ly + 4, "adds a chart"))
    o.append(_dot(lx + 110, ly, False, 6))
    o.append(_text(lx + 124, ly + 4, "a table or a calculation"))
    o.append("</svg>")
    return "\n".join(o) + "\n"


if __name__ == "__main__":
    with open(sys.argv[1], "w") as f:
        f.write(svg())
