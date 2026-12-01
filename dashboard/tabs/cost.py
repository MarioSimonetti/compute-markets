"""Cost floor: the levelised cost of a GPU-hour, built bottom-up."""

from __future__ import annotations

import numpy as np
import plotly.graph_objects as go
from dash import Input, Output, dcc, html

from compute_markets.lcoc import (CostInputs, capital_recovery_factor,
                                  cash_cost, components, lcoc, lcoc_grid,
                                  sensitivity)

from .. import params as P
from .. import theme as T
from ..controls import group, inputs, panel, read
from ..engine import Timer, _mk
from ..ui import assumptions, card, eq, grid, md, note, stat, stat_row

TITLE = "Cost floor"
TAB_ID = "cost"
KEYS = P.keys(P.COST) + ["spot.s0"]

# Stack order is also the adjacent pairlist, so these five hues were run
# through the palette validator as a sequence.  Scarcity rent is pinned to
# yellow by cross-tab identity, and of the orderings tried only this one clears
# every gate against the dark surface: worst adjacent CVD dE 9.4, worst
# normal-vision dE 24.6.  The obvious assignment -- energy as yellow -- put two
# different quantities in the same hue in the same bar.
_COMP_COLORS = {
    "Accelerator capital": T.S1_BLUE,
    "Facility capital": T.S2_ORANGE,
    "Energy": T.S3_AQUA,
    "O&M": T.S7_VIOLET,
}


def layout() -> html.Div:
    return html.Div([
        grid([
            card("The model", [
                md("""
A GPU-hour is **manufactured**, so its cost can be built from the bottom up.
This is the one layer of the whole stack that can be checked against invoices
rather than argued about, which is why everything else hangs from it.
"""),
                eq(r"\mathrm{CRF}(r, L) = \frac{r(1+r)^L}{(1+r)^L - 1}"),
                md("Capital recovery turns an up-front cost into a level annual "
                   "charge. The $r \\to 0$ limit is straight-line depreciation, "
                   "$1/L$."),
                eq(r"""\mathrm{LCOC} =
\underbrace{\frac{C_{\mathrm{gpu}}\,\mathrm{CRF}(r, L_{\mathrm{gpu}})}{8760\,u}}_{\text{accelerator}}
+ \underbrace{\frac{C_{\mathrm{dc}}\,\mathrm{CRF}(r, L_{\mathrm{dc}})}{8760\,u}}_{\text{facility}}
+ \underbrace{\frac{P_{\mathrm{gpu}}\,\mathrm{PUE}\,p_e}{10^6}}_{\text{energy}}
+ \underbrace{\frac{\phi_{om} C_{\mathrm{gpu}}}{8760\,u}}_{\text{O\&M}}"""),
                md("""
**Only the energy term is independent of utilisation.** Power is burned when the
GPU works; every other term is a fixed annual charge spread over however many
hours get sold. That asymmetry is why utilisation $u$ is the most violent input
in the stack, and why a buyer who cannot keep a fleet busy faces a structurally
higher cost than an operator who pools demand — the mechanism behind the
self-build ceiling on the *Forward curve* tab.

Two floors matter and conflating them is a common error. **LCOC** includes
capital recovery, so no one *builds* below it: it floors the long end. **Cash
cost** is energy and O&M only — capital is sunk once the fleet exists, so a
distressed operator rationally sells down to it rather than idling. It floors
the front of the curve in a glut, and it sits far below LCOC.
"""),
            ]),
            html.Div([
                html.Div(id="cost-stats"),
                html.Div(style={"height": "16px"}),
                card(None, [dcc.Graph(id="cost-stack", config=T.GRAPH_CONFIG,
                                      style={"height": "230px"})]),
            ]),
        ], cols=2),
        html.Div(style={"height": "16px"}),
        html.Div([
            panel("Cost inputs", P.COST,
                  note="Every value here is in principle invoiceable. Nothing on "
                       "this tab is a model parameter in the sense the later tabs "
                       "mean it."),
            html.Div([
                grid([
                    card(None, [dcc.Graph(id="cost-heat", config=T.GRAPH_CONFIG,
                                          style={"height": "330px"})]),
                    card(None, [dcc.Graph(id="cost-tornado", config=T.GRAPH_CONFIG,
                                          style={"height": "330px"})]),
                ], cols=2),
                html.Div(style={"height": "16px"}),
                assumptions([
                    "**Utilisation is exogenous here.** It is the single most "
                    "powerful input and it is also the one an operator has least "
                    "control over. The *Supply & scarcity* tab makes it endogenous.",
                    "**One cost of capital for a four-year asset.** Real financing "
                    "is tranched and the residual value of a legacy accelerator is "
                    "genuinely uncertain; a single WACC with a hard retirement date "
                    "is a simplification that flatters the long end.",
                    "**Power is a flat price per MWh.** In practice it is a shaped, "
                    "regional, often curtailment-exposed contract — the one input "
                    "with a liquid forward curve of its own, and the natural first "
                    "hedge for a compute book.",
                    "**No congestion or interconnect cost**, and no allowance for "
                    "the fact that capacity is only worth the floor if it can "
                    "actually be reached by the workload that wants it.",
                ]),
            ]),
        ], className="row2"),
    ])


def register(app) -> None:
    @app.callback(
        Output("cost-stats", "children"),
        Output("cost-stack", "figure"),
        Output("cost-heat", "figure"),
        Output("cost-tornado", "figure"),
        inputs(KEYS),
    )
    def _update(*vals):
        with Timer() as tm:
            v = read(KEYS, vals)
            ci = _mk(CostInputs, group(v, "cost"))
            s0 = float(v["spot.s0"])
            comp = components(ci)
            total, cash = lcoc(ci), cash_cost(ci)
            rent = s0 - total

        stats = stat_row([
            stat("Levelised cost", f"${total:,.3f}", "per GPU-hour, all-in",
                 T.C["cost_floor"]),
            stat("Cash cost", f"${cash:,.3f}", "energy + O&M only",
                 T.C["cash_floor"]),
            stat("Spot", f"${s0:,.2f}", "market clearing now", T.C["spot"]),
            stat("Implied scarcity rent", f"${rent:,.3f}",
                 f"{100 * rent / max(s0, 1e-9):.0f}% of spot",
                 T.C["scarcity"] if rent >= 0 else T.BAD),
            stat("Capital share", f"{100 * (comp['Accelerator capital'] + comp['Facility capital']) / max(total, 1e-9):.0f}%",
                 f"CRF {capital_recovery_factor(ci.wacc, ci.gpu_life):.3f}"),
        ])

        # --- what a GPU-hour is made of: one stacked bar, cost then rent.
        f1 = go.Figure()
        for name, val in comp.items():
            f1.add_bar(
                y=["Spot price"], x=[val], name=name, orientation="h",
                marker=dict(color=_COMP_COLORS[name], line=dict(color=T.SURFACE,
                                                                width=2)),
                hovertemplate=f"{name}: $%{{x:.4f}}/GPU-hr<extra></extra>",
                text=[f"${val:.2f}" if val / max(s0, 1e-9) > 0.07 else ""],
                textposition="inside", insidetextanchor="middle",
                textfont=dict(color=T.SURFACE_SUNK, size=11),
            )
        if rent > 0:
            f1.add_bar(
                y=["Spot price"], x=[rent], name="Scarcity rent", orientation="h",
                # Solid, not patterned: a hatch fill on this segment did not
                # render at all in static export, which silently removed the
                # one quantity the chart exists to show.  Identity is already
                # carried by the legend and the direct label.
                marker=dict(color=T.C["scarcity"],
                            line=dict(color=T.SURFACE, width=2)),
                hovertemplate=f"Scarcity rent: ${rent:.4f}/GPU-hr<extra></extra>",
                text=[f"${rent:.2f}"], textposition="inside",
                insidetextanchor="middle", textfont=dict(color=T.SURFACE_SUNK, size=11),
            )
        f1.update_layout(
            barmode="stack", title=f"What a ${s0:.2f} GPU-hour is made of  ·  {tm}",
            showlegend=True, hovermode="closest",
            xaxis=dict(title="USD per GPU-hour", rangemode="tozero"),
            yaxis=dict(showgrid=False, tickfont=dict(size=11)),
            margin=dict(l=80, r=18, t=86, b=40), height=250,
        )
        if rent < 0:
            f1.add_annotation(
                x=total, y=0, yshift=-34, showarrow=False,
                text=f"<b>Cost exceeds spot by ${-rent:.2f}</b> — no one builds here",
                font=dict(color=T.BAD, size=11), xanchor="right")

        # --- LCOC over the two inputs that dominate it.
        u = np.linspace(0.45, 1.0, 42)
        pp = np.linspace(15, 220, 42)
        z = lcoc_grid(ci, "utilisation", u, "power_price", pp)
        f2 = go.Figure(go.Heatmap(
            x=u * 100, y=pp, z=z,
            colorscale=[[i / (len(T.SEQ_BLUE) - 1), c]
                        for i, c in enumerate(T.SEQ_BLUE)],
            colorbar=dict(title=dict(text="$/GPU-hr", side="right"),
                          thickness=10, outlinewidth=0,
                          tickfont=dict(size=10, color=T.INK_SECONDARY)),
            hovertemplate="utilisation %{x:.0f}%<br>power $%{y:.0f}/MWh"
                          "<br><b>$%{z:.3f}/GPU-hr</b><extra></extra>",
        ))
        f2.add_contour(
            x=u * 100, y=pp, z=z, showscale=False, contours=dict(
                start=float(np.nanmin(z)), end=float(np.nanmax(z)),
                size=max((np.nanmax(z) - np.nanmin(z)) / 7, 1e-6),
                coloring="none", showlabels=True,
                labelfont=dict(size=9, color=T.INK)),
            line=dict(color="rgba(240,239,236,0.35)", width=1), hoverinfo="skip")
        f2.add_scatter(
            x=[ci.utilisation * 100], y=[ci.power_price], mode="markers",
            marker=dict(symbol="x-thin", size=13, line=dict(color=T.INK, width=2.5)),
            name="current", hovertemplate="current setting<extra></extra>",
            showlegend=False)
        f2.update_layout(
            title="Cost floor vs utilisation and power price",
            xaxis=dict(title="Billable utilisation (%)", showgrid=False),
            yaxis=dict(title="Power price (USD/MWh)", showgrid=False),
            hovermode="closest", height=330)

        # --- which input do I need to get right?
        sens = sensitivity(ci, 0.20)[:7][::-1]
        labels = {"gpu_capex": "Accelerator capex", "gpu_life": "Economic life",
                  "wacc": "Cost of capital", "gpu_power_w": "Board power",
                  "pue": "PUE", "power_price": "Power price", "om_rate": "O&M",
                  "utilisation": "Utilisation", "dc_capex": "Facility capex"}
        f3 = go.Figure()
        for d in sens:
            lo, hi, base = d["low"], d["high"], d["base"]
            f3.add_scatter(
                x=[min(lo, hi), max(lo, hi)], y=[labels[d["field"]]] * 2,
                mode="lines", line=dict(color=T.S1_BLUE, width=9),
                showlegend=False,
                hovertemplate=(f"{labels[d['field']]}<br>-20%: ${lo:.3f}"
                               f"<br>+20%: ${hi:.3f}<extra></extra>"))
        f3.add_vline(x=sens[0]["base"], line=dict(color=T.INK, width=2, dash="dot"),
                     annotation_text=f"base ${sens[0]['base']:.3f}",
                     annotation_position="top",
                     annotation_font=dict(size=10, color=T.INK_SECONDARY))
        f3.update_layout(
            title="Sensitivity of the cost floor to a ±20% move",
            xaxis=dict(title="Levelised cost (USD/GPU-hour)"),
            yaxis=dict(showgrid=False, tickfont=dict(size=11)),
            hovermode="closest", height=330, margin=dict(l=128, r=18, t=78, b=44))
        return stats, f1, f2, f3
