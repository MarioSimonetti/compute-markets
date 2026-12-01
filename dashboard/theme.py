"""Visual system for the dashboard: one palette, one template, semantic colours.

The categorical palette is the validated dark-mode set from the house data-viz
reference.  It was checked with the palette validator before any chart code was
written -- all eight slots pass the lightness band, chroma floor, adjacent-pair
CVD separation, normal-vision floor and 3:1 contrast against the dark surface;
the first three also clear the stricter all-pairs gate used for overlays.

The important rule enforced here is that **colour follows the entity, not its
rank in a series list**.  The forward curve is blue on every tab it appears on;
the cost floor is aqua everywhere.  Filtering a chart or adding a series never
repaints the others, so the reader's colour memory carries across tabs.
"""

from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio

# --- surfaces and ink -----------------------------------------------------
SURFACE = "#1a1a19"
SURFACE_RAISED = "#232322"
SURFACE_SUNK = "#121211"
BORDER = "#36352f"
INK = "#f0efec"
INK_SECONDARY = "#c3c2b7"
INK_MUTED = "#8a8980"

# --- validated categorical slots (dark) -----------------------------------
S1_BLUE = "#3987e5"
S2_ORANGE = "#d95926"
S3_AQUA = "#199e70"
S4_YELLOW = "#c98500"
S5_MAGENTA = "#d55181"
S6_GREEN = "#0ca30c"
S7_VIOLET = "#9085e9"
S8_RED = "#e66767"

CATEGORICAL = [S1_BLUE, S2_ORANGE, S3_AQUA, S4_YELLOW,
               S5_MAGENTA, S6_GREEN, S7_VIOLET, S8_RED]

# --- semantic assignments: an entity keeps its colour across every tab ----
C = {
    "forward": S1_BLUE,        # F(0,T) -- the quote
    "expected": S2_ORANGE,     # E^P[S_T] -- physical expectation
    "cost_floor": S3_AQUA,     # full levelised cost of new capacity
    "scarcity": S4_YELLOW,     # scarcity rent above cost
    "premium": S5_MAGENTA,     # risk premium
    "cash_floor": S6_GREEN,    # incumbent cash cost
    "self_build": S7_VIOLET,   # buyer walk-away ceiling
    "spot": S8_RED,            # realised / simulated spot
    "capacity": S1_BLUE,
    "demand": S2_ORANGE,
    "utilisation": S4_YELLOW,
    "offer": S8_RED,
    "bid": S3_AQUA,
    "mid": S1_BLUE,
    "stochastic": S1_BLUE,     # diffusion share of variance
    "parameter": S5_MAGENTA,   # model-risk share of variance
    "wrong_way": S8_RED,
    "independent": S1_BLUE,
}

# Sequential blue ramp (100 -> 700) for magnitude encodings: heatmaps only.
SEQ_BLUE = ["#cde2fb", "#b7d3f6", "#9ec5f4", "#86b6ef", "#6da7ec", "#5598e7",
            "#3987e5", "#2a78d6", "#256abf", "#1c5cab", "#184f95", "#104281",
            "#0d366b"]
# Diverging: two poles, neutral grey midpoint -- never a hue at the middle.
DIVERGING = [[0.0, "#1c5cab"], [0.5, "#4a4a46"], [1.0, "#c0431f"]]

GOOD, WARN, BAD = "#0ca30c", "#c98500", "#e34948"

FONT = ("ui-sans-serif, -apple-system, 'Segoe UI', Roboto, "
        "'Helvetica Neue', Arial, sans-serif")
MONO = "ui-monospace, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace"


def install() -> None:
    """Register and activate the dashboard's plotly template.

    Grid and axis lines are deliberately recessive -- a faint grid on the sunk
    surface, no axis spines, no zero line unless a chart asks for one.  The data
    marks are the only high-contrast thing in the plot area.
    """
    axis = dict(
        gridcolor=BORDER,
        gridwidth=1,
        zeroline=False,
        showline=False,
        ticks="outside",
        ticklen=4,
        tickcolor=BORDER,
        tickfont=dict(size=11, color=INK_SECONDARY),
        title=dict(font=dict(size=12, color=INK_SECONDARY)),
        automargin=True,
    )
    tpl = go.layout.Template(
        layout=dict(
            colorway=CATEGORICAL,
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(family=FONT, size=12, color=INK),
            # The title is pinned to the figure container and the legend to the
            # top of the plot area, with enough top margin for both.  Anchoring
            # the title in paper coordinates instead puts it in the same band as
            # the legend, and a chart with six or seven series then draws its
            # legend straight through the title.
            title=dict(font=dict(size=14, color=INK), x=0, xanchor="left",
                       y=0.985, yanchor="top", yref="container"),
            margin=dict(l=58, r=18, t=78, b=44),
            xaxis=axis,
            yaxis=axis,
            legend=dict(
                orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0,
                yref="paper", traceorder="normal",
                bgcolor="rgba(0,0,0,0)", borderwidth=0,
                font=dict(size=11, color=INK_SECONDARY),
            ),
            hoverlabel=dict(
                bgcolor=SURFACE_RAISED, bordercolor=BORDER,
                font=dict(family=MONO, size=11, color=INK),
            ),
            hovermode="x unified",
            colorscale=dict(sequential=[[i / (len(SEQ_BLUE) - 1), c]
                                        for i, c in enumerate(SEQ_BLUE)],
                            diverging=DIVERGING),
            transition=dict(duration=0),
        )
    )
    pio.templates["compute"] = tpl
    pio.templates.default = "compute"


def band(color: str, alpha: float = 0.16) -> str:
    """Translucent fill of a palette colour, for confidence bands."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r},{g},{b},{alpha})"


# Default plotly config: no modebar clutter, responsive, no logo.
GRAPH_CONFIG = {
    "displayModeBar": False,
    "responsive": True,
    "doubleClick": "reset",
    "scrollZoom": False,
}
