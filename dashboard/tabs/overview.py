"""Overview: the thesis, the model stack, and how to drive the dashboard."""

from __future__ import annotations

from dash import html

from .. import theme as T
from ..ui import card, grid, md, note, stat, stat_row

TITLE = "Overview"
TAB_ID = "overview"
KEYS: list[str] = []

_STACK = [
    ("Cost floor", "lcoc.py", "What a GPU-hour costs to make",
     "Capital recovery, energy, O&amp;M. Checkable against invoices.", T.C["cost_floor"]),
    ("Equilibrium", "structure.py", "Where it clears above that floor",
     "Scarcity pricing on utilisation; build lag makes the cycle.", T.C["scarcity"]),
    ("Spot dynamics", "spot.py", "How the clearing price moves",
     "Mean reversion to fundamentals, jumps, obsolescence.", T.C["spot"]),
    ("Forward curve", "curve.py", "The quote",
     "Risk-neutral expectation, risk premium, production bounds.", T.C["forward"]),
    ("Credit &amp; structure", "credit.py / structured.py", "What the deal actually is",
     "Wrong-way CVA; take-or-pay flex as a swing option.", T.C["premium"]),
    ("Reservation quote", "quote.py / uq.py", "Bid and offer, defensible line by line",
     "Charge waterfall plus a model reserve from parameter risk.", T.C["offer"]),
]


def _diagram() -> html.Div:
    """Inline SVG of the model stack: one column, strictly downstream."""
    rows = []
    y = 8
    h, gap = 62, 12
    for i, (name, mod, what, how, col) in enumerate(_STACK):
        rows.append(f'''
  <rect x="2" y="{y}" width="516" height="{h}" rx="8"
        fill="{T.SURFACE_SUNK}" stroke="{T.BORDER}"/>
  <rect x="2" y="{y}" width="4" height="{h}" rx="2" fill="{col}"/>
  <text x="20" y="{y + 21}" fill="{T.INK}" font-size="13" font-weight="600">{name}</text>
  <text x="20" y="{y + 38}" fill="{T.INK_SECONDARY}" font-size="11.5">{what}</text>
  <text x="20" y="{y + 54}" fill="{T.INK_MUTED}" font-size="10.5">{how}</text>
  <text x="508" y="{y + 21}" fill="{T.INK_MUTED}" font-size="10"
        text-anchor="end" font-family="{T.MONO}">{mod}</text>''')
        if i < len(_STACK) - 1:
            ay = y + h
            rows.append(f'''
  <path d="M 260 {ay + 1} L 260 {ay + gap - 2}" stroke="{T.BORDER}"
        stroke-width="2" marker-end="url(#ar)"/>''')
        y += h + gap

    svg = f'''<svg viewBox="0 0 520 {y}" width="100%" style="max-width:520px"
     xmlns="http://www.w3.org/2000/svg" role="img"
     aria-label="The model stack, from cost floor down to reservation quote.">
  <defs>
    <marker id="ar" viewBox="0 0 8 8" refX="4" refY="4" markerWidth="5"
            markerHeight="5" orient="auto">
      <path d="M 1 1 L 7 4 L 1 7 z" fill="{T.BORDER}"/>
    </marker>
  </defs>
  {''.join(rows)}
</svg>'''
    return html.Div(html.Iframe(
        srcDoc=f'<body style="margin:0;background:transparent">{svg}</body>',
        style={"width": "100%", "height": f"{y + 10}px", "border": "none"},
    ))


def layout() -> html.Div:
    return html.Div([
        grid([
            card("The problem", [
                md("""
Spot indices for compute capacity exist. Listed futures are in development.
Bilateral forwards and structured deals are already being negotiated. What is
missing is the ability to **price the underlying risk**.

A GPU-hour is not storable. An unsold hour is destroyed, not inventoried, so
the cash-and-carry argument that pins a commodity forward to spot is simply
unavailable. Quoting a compute forward as "spot plus carry" is not a
simplification — it is a category error.

What replaces it is production economics. This dashboard builds a forward curve
from the cost of manufacturing a GPU-hour, the utilisation at which supply and
demand clear, and an explicit price for the risk being transferred — then turns
that curve into a two-sided reservation quote with credit, capital, liquidity
and model-risk charges broken out line by line.
"""),
            ]),
            card("How to drive it", [
                md("""
**Every parameter is declared once and shared across tabs.** Move the
accelerator capex slider on *Cost floor* and the structural clearing price, the
forward curve, the swing value, the CVA and the quoted spread all move, because
they are all downstream of that one number. The stack runs in one direction
only.

**Each tab carries its equations, its sliders, and its own assumptions block.**
The sliders are a slider and a number box — two views of one value, synced in
the browser, so a drag costs one model evaluation and no round-trip.

**Latency is displayed, not asserted.** Each panel prints its own recompute time
in the corner. Cheap panels update continuously while you drag; the swing
lattice and the nested Monte Carlo update on release, which is noted on those
tabs.

Monte Carlo noise is drawn once and reused across parameter changes — common
random numbers — so a curve *slides* when you move a parameter instead of
jittering. That is also what makes a finite-difference sensitivity meaningful.
"""),
            ]),
        ], cols=2),
        html.Div(style={"height": "16px"}),
        grid([
            card("The model stack", [
                note("Read top to bottom. Each layer consumes the one above it "
                     "and nothing downstream invents a price level the layer "
                     "above it cannot account for.",
                     className="card-note"),
                html.Div(style={"height": "10px"}),
                _diagram(),
            ]),
            html.Div([
                card("What each tab is for", [
                    md("""
| Tab | The question it answers |
|---|---|
| **Cost floor** | What does a GPU-hour cost to produce, and which invoice line dominates? |
| **Supply & scarcity** | Where does it clear above cost, and why is there a capacity cycle? |
| **Spot dynamics** | What is the distribution around the clearing path? |
| **Forward curve** | What do I quote, and what bounds must the quote respect? |
| **Structured deal** | What is the volume flexibility in a take-or-pay actually worth? |
| **Credit** | What does wrong-way risk do to the charge, and to the two sides? |
| **Reservation quote** | What is my bid and offer, and can I defend every term? |
| **Model risk** | How much of my own number do I actually know? |
"""),
                ]),
                html.Div(style={"height": "16px"}),
                card("Known limitations", [
                    md("""
Stated here rather than discovered in review:

- **No calibration to observed data.** Parameters are judgement with explicit
  priors. The *Model risk* tab quantifies what that costs; it does not remove it.
- **One risk-neutral shape, not an implied one.** With no liquid compute
  options, the measure change fixes the drift to the curve and takes the shape
  from the physical model. Nothing observable pins that shape.
- **Obsolescence and cost deflation overlap.** Both express the frontier moving.
  Defaults are set so they do not double-count badly, but the split is a
  judgement call, not an identity.
- **The swing valuation is in-sample.** The Longstaff–Schwartz estimator reuses
  the paths that set the policy, which biases it high. A two-pass out-of-sample
  valuation removes it; the live version keeps one pass for latency. The
  zero-flex contract now reproduces its closed-form value to 9e-15, so that
  test bounds the lattice and the discounting but *not* this bias.
- **Margin period of risk is not modelled** in the collateralised CVA, so the
  mitigation shown is optimistic.
"""),
                ]),
            ]),
        ], cols=2),
    ])


def register(app) -> None:  # no callbacks: this tab is static
    return None
