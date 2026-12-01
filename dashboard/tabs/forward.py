"""Forward curve: constructing a quote where no forward market exists."""

from __future__ import annotations

import numpy as np
import plotly.graph_objects as go
from dash import Input, Output, dcc, html

from compute_markets.curve import strip_curve, strip_price

from .. import params as P
from .. import theme as T
from ..controls import inputs, panel, read
from ..engine import Timer, scenario, solve
from ..ui import assumptions, card, eq, grid, md, pill, stat, stat_row, table

TITLE = "Forward curve"
TAB_ID = "forward"
KEYS = P.keys(P.COST, P.STRUCT, P.SPOT, P.ENGINE, P.CURVE, P.DELIVERY)


def layout() -> html.Div:
    return html.Div([
        grid([
            card("The model", [
                md("""
For a storable commodity the forward is pinned to spot by cash-and-carry: buy
the physical, finance it, store it, deliver it. Any gap is an arbitrage.

**That argument does not exist for compute.** An unsold GPU-hour is destroyed,
not inventoried. There is no trade that forces $F(0,T)$ into a band around
$S_0$. So the curve has to be built from three statements, each defensible on
its own.

**1 — Expectation.** With no traded forward there is no market-implied
$\\mathbb{Q}$, so the expectation is taken under the structural model.

**2 — Risk premium.** The physical-to-risk-neutral wedge is a price for risk
transfer, written as a Sharpe ratio on the risk actually transferred:
"""),
                eq(r"""F(0,T) = \mathbb{E}^{\mathbb{P}}[S_T]\,
e^{-\lambda\, v(T)}, \qquad v(T) = \mathrm{sd}\!\left[\ln S_T\right]"""),
                md("""
Writing it this way matters. $\\lambda$ is a **Sharpe ratio**, so its plausible
range is knowable a priori — roughly 0.1 to 0.5 — in a way that an unexplained
discount rate is not, and the premium automatically scales with the risk being
laid off. Positive $\\lambda$ means capacity owners, who are structurally long
physical compute, dominate hedging flow and will sell forward below expected
spot. Flip the sign and you are asserting that buyers dominate.

**3 — Bounds.** Production economics replace the arbitrage band:
"""),
                eq(r"""\underbrace{c_{\mathrm{cash}}(T)}_{\text{sunk-capex seller}}
\;\le\; F(0,T) \;\le\;
\underbrace{\mathrm{LCOC}\big(r + s_b,\ u_b\big)(T)}_{\text{buyer self-build}}"""),
                md("""
The floor: capital is sunk once the fleet exists, so a distressed operator sells
down to cash cost rather than idling. The ceiling: a buyer with capital can
build. **The utilisation haircut $u_b$ in that ceiling is the substantive
assumption** — an operator pools demand across tenants and holds ~90%, while one
lab's cluster follows that lab's research calendar. Since every fixed cost is
spread over billable hours, the buyer's levelised cost is materially higher,
which is the actual economic reason renting beats building.

A quote outside those bounds is not aggressive, it is wrong, and the band is
shaded so that is visible. **When it does violate, that is information** — it
means the structural model and the production economics disagree, and the right
response is to find out which is wrong, not to clip the curve and quote it.

**4 — Delivery convention.** Compute is bought as a strip of hours over a
window, like power, so the tradeable object is the average:
"""),
                eq(r"""F^{[T_1,T_2]} = \frac{1}{T_2 - T_1}
\int_{T_1}^{T_2} F(0,u)\,du"""),
            ]),
            html.Div([
                html.Div(id="fwd-stats"),
                html.Div(style={"height": "16px"}),
                card("Curve diagnostics", [html.Div(id="fwd-table")]),
            ]),
        ], cols=2),
        html.Div(style={"height": "16px"}),
        html.Div([
            html.Div([
                panel("Curve construction", P.CURVE,
                      note="The highlighted strip and the strip price follow the "
                           "delivery window, which is a deal term and is set on "
                           "the Reservation quote tab. Monte Carlo paths and "
                           "horizon are set on Spot dynamics."),
            ]),
            html.Div([
                card(None, [dcc.Graph(id="fwd-curve", config=T.GRAPH_CONFIG,
                                      style={"height": "470px"})]),
                html.Div(style={"height": "16px"}),
                grid([
                    card(None, [dcc.Graph(id="fwd-decomp", config=T.GRAPH_CONFIG,
                                          style={"height": "330px"})]),
                    card(None, [dcc.Graph(id="fwd-strip", config=T.GRAPH_CONFIG,
                                          style={"height": "330px"})]),
                ], cols=2),
                html.Div(style={"height": "16px"}),
                assumptions([
                    "**The risk premium is a single constant Sharpe ratio.** Real "
                    "hedging pressure is tenor-dependent: it concentrates where "
                    "counterparties actually have exposure, which is the front, "
                    "and vanishes where there is no flow at all. A flat $\\lambda$ "
                    "therefore over-charges the long end relative to a saturating "
                    "term structure.",
                    "**$\\mathbb{Q}$ fixes the drift only.** The measure change "
                    "rescales each tenor so the mean reproduces the curve, and "
                    "takes the distribution's *shape* from the physical model. "
                    "With no liquid compute options, nothing observable pins that "
                    "shape — which matters most for the swing valuation, since "
                    "optionality is priced off the shape, not the mean.",
                    "**The long end violates its own ceiling** at default "
                    "settings beyond roughly three years: the structural scarcity "
                    "rent persists while the deflating cost floor drags the "
                    "self-build ceiling down past it. Either the rent should "
                    "decay faster under competitive entry, or the ceiling's "
                    "deflation rate is too aggressive. The model does not resolve "
                    "this, and the violation is flagged rather than hidden.",
                    "**The cost floor deflates at a constant rate.** Cost per unit "
                    "of delivered compute has fallen fast and lumpily, per "
                    "generation rather than smoothly, and extrapolating a smooth "
                    "rate out five years is the weakest link in the long end.",
                ]),
            ]),
        ], className="row2"),
    ])


def register(app) -> None:
    @app.callback(
        Output("fwd-stats", "children"),
        Output("fwd-table", "children"),
        Output("fwd-curve", "figure"),
        Output("fwd-decomp", "figure"),
        Output("fwd-strip", "figure"),
        inputs(KEYS),
    )
    def _update(*vals):
        with Timer() as tm:
            v = read(KEYS, vals)
            sc = scenario(v)
            res = solve(sc)
            years, cv, sh = res["years"], res["curve"], res["shape"]
            t1 = min(float(v["curve.strip_t1"]), float(years[-1]))
            t2 = min(max(float(v["curve.strip_t2"]), t1 + 1 / 12), float(years[-1]))
            strip = strip_price(years, cv["forward"], t1, t2)
            viol = res["violations"]
            ceil_fin = np.where(np.isfinite(cv["self_build"]), cv["self_build"],
                                np.nan)

        n_v = int(viol.sum())
        stats = stat_row([
            stat("Spot", f"${sc.s0:,.2f}", "today", T.C["spot"]),
            stat(f"Strip {t1:.2f}–{t2:.2f}y", f"${strip:,.3f}",
                 "the tradeable price", T.C["forward"]),
            stat("F(1y)", f"${sh['f_1y']:,.2f}",
                 f"{100 * sh['slope_1y']:+.0f}% vs spot", T.C["forward"]),
            stat("F(2y)", f"${sh['f_2y']:,.2f}",
                 f"{100 * sh['slope_1y2y']:+.0f}% vs 1y", T.C["forward"]),
            stat("Shape",
                 "Backwardation" if sh["f_1y"] < sc.s0 else "Contango",
                 "front of curve"),
            stat("Bound breaches", f"{n_v}",
                 f"of {len(viol)} tenors" if n_v else "curve inside the band",
                 T.BAD if n_v else T.GOOD),
        ])

        rows = []
        for yr in (0.25, 0.5, 1.0, 2.0, 3.0, 5.0):
            if yr > years[-1]:
                continue
            f = float(np.interp(yr, years, cv["forward"]))
            e = float(np.interp(yr, years, cv["expected"]))
            c = float(np.interp(yr, years, cv["cost_floor"]))
            sb = float(np.interp(yr, years, ceil_fin))
            ok = (f >= float(np.interp(yr, years, cv["cash_floor"]))
                  and (not np.isfinite(sb) or f <= sb))
            rows.append([f"{yr:g}y", f"{e:.3f}", f"{f:.3f}",
                         f"{e - f:+.3f}", f"{c:.3f}", f"{f - c:+.3f}",
                         pill("in", "good") if ok else pill("out", "bad")])
        tbl = table(["Tenor", "E[S]", "F(0,T)", "Premium", "Cost", "Rent", "Band"],
                    rows)

        # --- the curve, inside its production band.
        f1 = go.Figure()
        # Shade the production band only where the ceiling actually binds.  A
        # "tonexty" fill between the floor and a ceiling that is infinite at the
        # front draws a wedge from the first finite point back to the origin --
        # an artefact that reads as a model feature.  An explicit closed polygon
        # over the finite region says exactly what is meant.
        fin = np.isfinite(cv["self_build"])
        if fin.any():
            xs = np.concatenate([years[fin], years[fin][::-1]])
            ys = np.concatenate([cv["self_build"][fin], cv["cash_floor"][fin][::-1]])
            f1.add_scatter(x=xs, y=ys, fill="toself",
                           fillcolor="rgba(144,133,233,0.07)",
                           line=dict(width=0), mode="lines",
                           name="Production band", hoverinfo="skip")
        f1.add_scatter(x=years, y=ceil_fin, name="Self-build ceiling", mode="lines",
                       line=dict(color=T.C["self_build"], width=1.5, dash="dash"),
                       connectgaps=False,
                       hovertemplate="ceiling $%{y:.2f}<extra></extra>")
        f1.add_scatter(x=years, y=cv["cash_floor"], name="Cash-cost floor",
                       mode="lines", line=dict(color=T.C["cash_floor"], width=1.5,
                                               dash="dash"),
                       hovertemplate="cash floor $%{y:.2f}<extra></extra>")
        f1.add_scatter(x=years, y=cv["cost_floor"], name="Cost floor (new build)",
                       mode="lines", line=dict(color=T.C["cost_floor"], width=2,
                                               dash="dot"),
                       hovertemplate="cost floor $%{y:.2f}<extra></extra>")
        f1.add_scatter(x=years, y=cv["expected"], name="E[S_T] physical",
                       mode="lines", line=dict(color=T.C["expected"], width=2,
                                               dash="dash"),
                       hovertemplate="E[S] $%{y:.2f}<extra></extra>")
        f1.add_scatter(x=years, y=cv["forward"], name="F(0,T) — the quote",
                       mode="lines", line=dict(color=T.C["forward"], width=2.5),
                       hovertemplate="<b>F $%{y:.2f}</b><extra></extra>")
        if n_v:
            f1.add_scatter(x=years[viol], y=cv["forward"][viol], mode="markers",
                           marker=dict(color=T.BAD, size=6, symbol="circle-open",
                                       line=dict(width=2)),
                           name="outside band", hoverinfo="skip")
        f1.add_vrect(x0=t1, x1=t2, fillcolor=T.band(T.C["forward"], 0.10),
                     line_width=0, layer="below")
        f1.add_scatter(x=[t1, t2], y=[strip, strip], mode="lines+text",
                       line=dict(color=T.INK, width=2.5),
                       text=["", f"  strip ${strip:.3f}"], textposition="middle right",
                       textfont=dict(size=11, color=T.INK),
                       name=f"Strip {t1:.2f}–{t2:.2f}y",
                       hovertemplate=f"strip ${strip:.3f}<extra></extra>")
        f1.add_scatter(x=[0], y=[sc.s0], mode="markers",
                       marker=dict(color=T.C["spot"], size=10,
                                   line=dict(color=T.SURFACE, width=2)),
                       name="Spot", hovertemplate=f"spot ${sc.s0:.2f}<extra></extra>")
        f1.update_layout(
            title=f"Forward curve and the production band  ·  {tm}",
            xaxis=dict(title="Years forward"),
            yaxis=dict(title="USD per GPU-hour", rangemode="tozero"),
            height=470, hovermode="x unified")

        # --- what the quote is made of.
        f2 = go.Figure()
        f2.add_scatter(x=years, y=cv["cost_floor"], name="Cost floor", mode="lines",
                       line=dict(color=T.C["cost_floor"], width=2),
                       fill="tozeroy", fillcolor=T.band(T.C["cost_floor"], 0.30),
                       hovertemplate="cost $%{y:.2f}<extra></extra>")
        f2.add_scatter(x=years, y=cv["forward"], name="+ scarcity rent",
                       mode="lines", line=dict(color=T.C["forward"], width=2),
                       fill="tonexty", fillcolor=T.band(T.C["scarcity"], 0.30),
                       hovertemplate="F $%{y:.2f}<extra></extra>")
        f2.add_scatter(x=years, y=cv["expected"], name="+ risk premium → E[S]",
                       mode="lines", line=dict(color=T.C["expected"], width=2,
                                               dash="dash"),
                       fill="tonexty", fillcolor=T.band(T.C["premium"], 0.26),
                       hovertemplate="E[S] $%{y:.2f}<extra></extra>")
        f2.update_layout(
            title="Decomposition: cost, rent, and the premium we keep",
            xaxis=dict(title="Years forward"),
            yaxis=dict(title="USD per GPU-hour", rangemode="tozero"),
            height=330, hovermode="x unified")

        # --- instantaneous forward vs what a listed contract would print.
        f3 = go.Figure()
        f3.add_scatter(x=years, y=cv["forward"], name="Instantaneous F(0,T)",
                       mode="lines", line=dict(color=T.C["forward"], width=2,
                                               dash="dot"),
                       hovertemplate="F $%{y:.2f}<extra></extra>")
        for tenor, col, lab in ((0.25, T.C["scarcity"], "Quarterly strip"),
                                (1.0, T.C["expected"], "Annual strip")):
            if years[-1] > tenor:
                sc_ = strip_curve(years, cv["forward"], tenor)
                m = years <= years[-1] - tenor
                f3.add_scatter(x=years[m], y=sc_[m], name=lab, mode="lines",
                               line=dict(color=col, width=2),
                               hovertemplate=f"{lab} $%{{y:.2f}}<extra></extra>")
        f3.update_layout(
            title="Strip prices: what a listed contract would actually quote",
            xaxis=dict(title="Delivery start (years forward)"),
            yaxis=dict(title="USD per GPU-hour", rangemode="tozero"),
            height=330, hovermode="x unified")
        return stats, tbl, f1, f2, f3
