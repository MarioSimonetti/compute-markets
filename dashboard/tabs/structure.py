"""Supply and scarcity: where compute clears above its cost floor."""

from __future__ import annotations

import numpy as np
import plotly.graph_objects as go
from dash import Input, Output, dcc, html
from plotly.subplots import make_subplots

from compute_markets.structure import potential_demand, supply_stack

from .. import params as P
from .. import theme as T
from ..controls import inputs, panel, read
from ..engine import Timer, scenario, solve
from ..ui import assumptions, card, eq, grid, md, stat, stat_row

TITLE = "Supply & scarcity"
TAB_ID = "structure"
KEYS = P.keys(P.COST, P.STRUCT) + ["spot.s0", "curve.deflation",
                                   "engine.horizon_months"]


def layout() -> html.Div:
    return html.Div([
        grid([
            card("The model", [
                md("""
The cost floor says what a GPU-hour costs. It does not say what it clears at.
Compute is non-storable and delivered off a fleet that is fixed in the short
run, so the clearing price is a **scarcity price**: flat near cost while there
is slack, convex and violent as utilisation approaches one. Same shape as a
power market supply stack, and for the same reason.
"""),
                eq(r"""m(u) = 1 + \alpha
\left(\frac{\max(u - u^{*},\,0)}{\max(1 - u,\ \epsilon)}\right)^{\beta},
\qquad S_t = c_t \, m(u_t)"""),
                md("""
Below $u^{*}$ there is enough slack that competition holds price at cost. Above
it, the numerator measures how far into the tight regime the market is and the
denominator measures remaining headroom, so the ratio diverges as the fleet
saturates. The $\\epsilon$ floor caps the multiplier — without it the model
prints infinite prices, which is both numerically useless and economically
wrong, since demand destruction binds first.

Demand is an adoption process, not a perpetual exponential:
"""),
                eq(r"""D^{\mathrm{pot}}(t) = D_0 \exp\!\left[
g_\infty t + (g_0 - g_\infty)\tau\left(1 - e^{-t/\tau}\right)\right],
\quad \tau = \frac{t_{1/2}}{\ln 2}"""),
                md("""
Holding a 45% CAGR flat for five years instead saturates the fleet, pins
utilisation at the cap and prints a curve that never comes back — the single
most consequential modelling error available on this tab.

Supply responds to margin, but **late**:
"""),
                eq(r"""K_{t+1} = K_t e^{-\delta\Delta} + I_{t-\ell}\,\Delta,
\qquad I_t = \mathrm{clip}\!\left(
I_{\mathrm{base}}\left[1 + \psi\left(\tfrac{S_t}{c_t} - 1\right)\right],
0,\ \bar I\right)"""),
                md("""
**The build lag is what makes the cycle.** A price signal today becomes capacity
in $\\ell$ months, by which time the signal has changed — classic overshoot.
Set the investment response $\\psi$ to zero and the cycle disappears: it is
endogenous, not an input. This is the semiconductor cycle, and it is the reason
a compute forward curve is not monotone.

Note $\\delta$ is **obsolescence**, not wear. An H100-hour competes with a
B200-hour, so the effective fleet shrinks far faster than the hardware breaks.
"""),
            ]),
            html.Div([
                html.Div(id="struct-stats"),
                html.Div(style={"height": "16px"}),
                card(None, [dcc.Graph(id="struct-stack", config=T.GRAPH_CONFIG,
                                      style={"height": "320px"})]),
            ]),
        ], cols=2),
        html.Div(style={"height": "16px"}),
        html.Div([
            panel("Market structure", P.STRUCT,
                  note="Set 'Investment response' to 0 to switch the capacity "
                       "cycle off, and 'Build lag' to 0 to see why the lag is "
                       "what creates it."),
            html.Div([
                card(None, [dcc.Graph(id="struct-paths", config=T.GRAPH_CONFIG,
                                      style={"height": "560px"})]),
                html.Div(style={"height": "16px"}),
                assumptions([
                    "**One homogeneous unit of compute.** Real capacity is "
                    "segmented by generation, interconnect, region and "
                    "contract form, and those segments do not substitute "
                    "freely. A single utilisation number hides the fact that "
                    "the binding constraint is often power or networking "
                    "rather than accelerators.",
                    "**The scarcity function is a shape, not a calibration.** "
                    "$\\alpha$, $\\beta$ and $u^{*}$ are chosen to reproduce a "
                    "plausible rent at today's utilisation. They are not "
                    "identified from data, and the *Model risk* tab shows the "
                    "rent scale is a modest contributor to curve uncertainty "
                    "compared with demand growth.",
                    "**Investment responds to current margin only.** A real "
                    "developer responds to the forward curve and to financing "
                    "availability, which would damp the cycle relative to this "
                    "naive adaptive rule.",
                    "**No strategic behaviour.** Capacity is treated as "
                    "competitive. A market this concentrated at the supplier "
                    "level plausibly withholds, which would raise rent above "
                    "what this model prints.",
                ]),
            ]),
        ], className="row2"),
    ])


def register(app) -> None:
    @app.callback(
        Output("struct-stats", "children"),
        Output("struct-stack", "figure"),
        Output("struct-paths", "figure"),
        inputs(KEYS),
    )
    def _update(*vals):
        with Timer() as tm:
            v = read(KEYS, vals)
            sc = scenario(v)
            res = solve(sc)
            eqm, years, floor = res["eq"], res["years"], res["floor"]
            u_now = float(eqm["utilisation"][0])
            p = eqm["price"]
            i_pk, i_tr = int(np.argmax(p)), int(np.argmin(p))

        stats = stat_row([
            stat("Utilisation now", f"{100 * u_now:.1f}%",
                 f"rent starts at {100 * sc.ms.util_threshold:.0f}%",
                 T.C["utilisation"]),
            stat("Clearing price", f"${p[0]:,.2f}",
                 f"{p[0] / max(floor[0], 1e-9):.2f}× cost floor", T.C["spot"]),
            stat("Cycle peak", f"${p[i_pk]:,.2f}", f"month {i_pk}", T.C["scarcity"]),
            stat("Cycle trough", f"${p[i_tr]:,.2f}", f"month {i_tr}",
                 T.C["cash_floor"]),
            stat("Peak-to-trough", f"{100 * (p[i_pk] / max(p[i_tr], 1e-9) - 1):.0f}%",
                 "amplitude of the capacity cycle"),
        ])

        # --- the supply curve itself.
        ss = supply_stack(sc.ms, float(floor[0]))
        f1 = go.Figure()
        f1.add_scatter(
            x=ss["utilisation"] * 100, y=ss["price"], name="Clearing price",
            mode="lines", line=dict(color=T.C["spot"], width=2),
            hovertemplate="u %{x:.0f}% → $%{y:.2f}<extra></extra>")
        f1.add_scatter(
            x=ss["utilisation"] * 100, y=ss["floor"], name="Cost floor",
            mode="lines", line=dict(color=T.C["cost_floor"], width=2, dash="dash"),
            hovertemplate="cost floor $%{y:.2f}<extra></extra>")
        f1.add_scatter(
            x=ss["utilisation"] * 100, y=ss["price"], fill="tonexty",
            fillcolor=T.band(T.C["scarcity"], 0.18), mode="none",
            name="Scarcity rent", hoverinfo="skip")
        f1.add_vline(x=sc.ms.util_threshold * 100,
                     line=dict(color=T.INK_MUTED, width=1, dash="dot"),
                     annotation_text="rent threshold", annotation_position="top left",
                     annotation_font=dict(size=10, color=T.INK_MUTED))
        f1.add_scatter(
            x=[u_now * 100], y=[p[0]], mode="markers+text",
            marker=dict(color=T.INK, size=11, symbol="circle",
                        line=dict(color=T.SURFACE, width=2)),
            text=[f"  now: {100 * u_now:.0f}%, ${p[0]:.2f}"], textposition="middle right",
            textfont=dict(size=11, color=T.INK), name="Today", showlegend=False,
            hovertemplate="today<extra></extra>")
        f1.update_layout(
            title=f"The supply curve: price as a function of utilisation  ·  {tm}",
            xaxis=dict(title="Utilisation (%)"),
            yaxis=dict(title="USD per GPU-hour", rangemode="tozero"),
            height=320, hovermode="x unified")

        # --- the cycle, as three panels on a shared time axis.
        f2 = make_subplots(
            rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.07,
            subplot_titles=("Fleet vs demand (millions of GPU-equivalents)",
                            "Utilisation", "Equilibrium clearing price"))
        f2.add_scatter(x=years, y=eqm["capacity"], name="Installed fleet",
                       mode="lines", line=dict(color=T.C["capacity"], width=2),
                       row=1, col=1,
                       hovertemplate="fleet %{y:.2f}M<extra></extra>")
        f2.add_scatter(x=years, y=eqm["demand"], name="Demand (cleared)",
                       mode="lines", line=dict(color=T.C["demand"], width=2),
                       row=1, col=1,
                       hovertemplate="demand %{y:.2f}M<extra></extra>")
        f2.add_scatter(x=years, y=potential_demand(sc.ms, years),
                       name="Demand (at reference price)", mode="lines",
                       line=dict(color=T.C["demand"], width=1.5, dash="dot"),
                       row=1, col=1,
                       hovertemplate="potential %{y:.2f}M<extra></extra>")

        f2.add_scatter(x=years, y=eqm["utilisation"] * 100, name="Utilisation",
                       mode="lines", line=dict(color=T.C["utilisation"], width=2),
                       row=2, col=1, showlegend=False,
                       hovertemplate="u %{y:.1f}%<extra></extra>")
        f2.add_hline(y=sc.ms.util_threshold * 100, row=2, col=1,
                     line=dict(color=T.INK_MUTED, width=1, dash="dot"))

        f2.add_scatter(x=years, y=p, name="Clearing price", mode="lines",
                       line=dict(color=T.C["spot"], width=2), row=3, col=1,
                       showlegend=False,
                       hovertemplate="price $%{y:.2f}<extra></extra>")
        f2.add_scatter(x=years, y=floor, name="Cost floor", mode="lines",
                       line=dict(color=T.C["cost_floor"], width=2, dash="dash"),
                       row=3, col=1, showlegend=False,
                       hovertemplate="floor $%{y:.2f}<extra></extra>")
        f2.add_annotation(
            x=years[i_pk], y=p[i_pk], row=3, col=1, text="peak", showarrow=True,
            arrowhead=0, arrowsize=1, arrowwidth=1, arrowcolor=T.INK_MUTED,
            ay=-22, font=dict(size=10, color=T.INK_SECONDARY))
        f2.add_annotation(
            x=years[i_tr], y=p[i_tr], row=3, col=1, text="trough", showarrow=True,
            arrowhead=0, arrowsize=1, arrowwidth=1, arrowcolor=T.INK_MUTED,
            ay=24, font=dict(size=10, color=T.INK_SECONDARY))

        f2.update_xaxes(title_text="Years forward", row=3, col=1)
        f2.update_yaxes(title_text="M GPU", row=1, col=1)
        f2.update_yaxes(title_text="%", row=2, col=1)
        f2.update_yaxes(title_text="USD/GPU-hr", rangemode="tozero", row=3, col=1)
        f2.update_layout(height=560, hovermode="x unified",
                         title=f"Capacity cycle  ·  build lag "
                               f"{sc.ms.build_lag_months:.0f} months, "
                               f"investment response {sc.ms.invest_elasticity:.1f}",
                         # Subplot titles are annotations pinned to the top of
                         # each panel, so the default legend position lands on
                         # top of the first one.  Lift it clear of both.
                         legend=dict(y=1.075),
                         margin=dict(l=58, r=18, t=104, b=44))
        for a in f2.layout.annotations[:3]:
            a.font.size = 11
            a.font.color = T.INK_SECONDARY
            a.x = 0
            a.xanchor = "left"
        return stats, f1, f2
