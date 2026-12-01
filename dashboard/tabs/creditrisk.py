"""Credit: CVA on a compute forward, and what wrong-way risk costs."""

from __future__ import annotations

import numpy as np
import plotly.graph_objects as go
from dash import Input, Output, dcc, html

from compute_markets import credit as CR
from compute_markets.curve import strip_price

from .. import params as P
from .. import theme as T
from ..controls import group, inputs, panel, read
from ..engine import Timer, _mk, scenario, solve
from ..ui import assumptions, card, eq, grid, md, stat, stat_row, table

TITLE = "Credit"
TAB_ID = "credit"
KEYS = P.keys(P.COST, P.STRUCT, P.SPOT, P.ENGINE, P.CURVE, P.DELIVERY,
              P.CREDIT)
CREDIT_PATHS = 6_000


def _credit_params(v: dict) -> CR.CreditParams:
    g = group(v, "credit")
    thr = g.get("collateral_threshold", P.CSA_UNCOLLATERALISED)
    g["collateral_threshold"] = (np.inf if thr >= P.CSA_UNCOLLATERALISED
                                 else float(thr))
    return _mk(CR.CreditParams, g)


def layout() -> html.Div:
    return html.Div([
        grid([
            card("The model", [
                md("""
The position is the one the desk actually takes: **DRW sells a fixed-price
forward strip of compute** to a counterparty at strike $K$. DRW delivers compute
and receives cash, so DRW is short the forward and its mark rises when compute
prices *fall*.

That sign is the whole story:

- DRW has **positive exposure** — the counterparty owes DRW — exactly when the
  forward has fallen below $K$.
- The counterparty is typically a venture-funded AI lab whose access to funding
  depends on the same sentiment that sets compute demand. When compute prices
  collapse, the next round does not close.
- So **default becomes more likely precisely where the claim is largest.**
  Textbook wrong-way risk.

The hazard rate is therefore a function of the spot path:
"""),
                eq(r"""\lambda_t = \lambda_0
\left(\frac{S_t}{S_0}\right)^{-b}
\exp\!\left(\sigma_\lambda Z^{\lambda} - \tfrac12\sigma_\lambda^2\right)"""),
                md("""
$b > 0$ is the elasticity of default intensity to the compute price;
$Z^\\lambda$ is a path-level frailty for idiosyncratic credit quality, so credit
is persistent rather than redrawn each step. **Setting $b = 0$ is exactly the
independence assumption** — the slider lets you price it both ways and read off
the error.

CVA is accumulated **pathwise**, which is the only way the correlation survives:
"""),
                eq(r"""\mathrm{CVA} = (1-R)\,
\mathbb{E}\!\left[\sum_k e^{-r t_k}\left(V_{t_k}\right)^{\!+}
\left(Q_{t_{k-1}} - Q_{t_k}\right)\right],
\quad Q_t = e^{-\int_0^t \lambda_s ds}"""),
                md("""
Averaging the exposure and the default probability *separately* — the standard
shortcut — discards the covariance term. At default settings that shortcut
understates the charge by roughly **40%**, and both numbers are shown side by
side so the size of the error is visible rather than assumed away.

**The remaining strip is marked off the conditional forward, not off spot.** With
mean reversion at a ~4.6-month half-life, a spot dislocation has largely decayed
by the time a two-year strip delivers, so marking off spot would overstate
exposure volatility on long strips badly:
"""),
                eq(r"""\mathbb{E}_t[S_u] = \exp\!\left(
e^{-\kappa(u-t)}\ln S_t
+ \left(1 - e^{-\kappa(u-t)}\right)\ln\theta_u\right)"""),
            ]),
            html.Div([
                html.Div(id="cr-stats"),
                html.Div(style={"height": "16px"}),
                card("Counterparty archetypes", [
                    md("No CDS curve exists on a Series-B lab. These are "
                       "judgement, which is why they sit in one visible table "
                       "rather than inside the code."),
                    html.Div(id="cr-arch"),
                ]),
            ]),
        ], cols=2),
        html.Div(style={"height": "16px"}),
        html.Div([
            panel("Counterparty", P.CREDIT,
                  note="Wrong-way elasticity at 0 reproduces the independence "
                       "assumption. CSA threshold at its maximum means the trade "
                       "is uncollateralised."),
            html.Div([
                grid([
                    card(None, [dcc.Graph(id="cr-profile", config=T.GRAPH_CONFIG,
                                          style={"height": "370px"})]),
                    card(None, [dcc.Graph(id="cr-sweep", config=T.GRAPH_CONFIG,
                                          style={"height": "370px"})]),
                ], cols=2),
                html.Div(style={"height": "16px"}),
                assumptions([
                    "**Margin period of risk is not modelled.** With a CSA "
                    "threshold the residual exposure is capped at the threshold "
                    "exactly, with no allowance for the gap between the last "
                    "margin call and close-out. The collateral mitigation shown "
                    "is therefore optimistic, and on a jumpy underlying the MPoR "
                    "add-on would not be small.",
                    "**One wrong-way channel, a power law in spot.** Real "
                    "correlation runs through funding markets and through "
                    "concentration in a handful of counterparties who would all "
                    "fail together. A single elasticity on the price is the "
                    "cleanest defensible first pass, not a complete account.",
                    "**No DVA and no own-default.** The charge is one-sided, "
                    "which is the conservative direction for a quote but not a "
                    "complete valuation.",
                    "**Recovery is a constant.** On an unsecured claim against a "
                    "company whose only real asset is depreciating hardware, "
                    "recovery is itself correlated with the compute price — "
                    "another wrong-way channel this model leaves out.",
                ]),
            ]),
        ], className="row2"),
    ])


def register(app) -> None:
    @app.callback(
        Output("cr-stats", "children"),
        Output("cr-arch", "children"),
        Output("cr-profile", "figure"),
        Output("cr-sweep", "figure"),
        inputs(KEYS),
    )
    def _update(*vals):
        with Timer() as tm:
            v = read(KEYS, vals)
            sc = scenario(v)
            res = solve(sc)
            years, cv = res["years"], res["curve"]
            paths = res["paths"][:min(CREDIT_PATHS, res["paths"].shape[0])]
            theta = res["eq"]["price"]
            t1 = min(float(v["curve.strip_t1"]), float(years[-1]))
            t2 = min(max(float(v["curve.strip_t2"]), t1 + 1 / 12), float(years[-1]))
            k = strip_price(years, cv["forward"], t1, t2)
            cr = _credit_params(v)
            deliv = (years >= t1) & (years <= t2)
            rs = CR.cva(paths, theta, years, k, sc.sp.kappa, cr, sc.s0,
                        direction=-1, delivery=deliv)
            rb = CR.cva(paths, theta, years, k, sc.sp.kappa, cr, sc.s0,
                        direction=+1, delivery=deliv)
            bs = np.linspace(0.0, 4.0, 9)
            sw = CR.wrong_way_sweep(paths, theta, years, k, sc.sp.kappa, cr,
                                    sc.s0, bs, direction=-1, delivery=deliv)
            prof = rs["profile"]

        ratio = rs["wrong_way_ratio"]
        stats = stat_row([
            stat("CVA (sell forward)", f"${rs['cva']:,.4f}",
                 "per GPU-hour, wrong-way", T.C["wrong_way"]),
            stat("CVA (independence)", f"${rs['cva_independent']:,.4f}",
                 "the standard shortcut", T.C["independent"]),
            stat("Understatement", f"{ratio:,.2f}×",
                 f"{100 * (ratio - 1):+.0f}% vs pathwise",
                 T.BAD if ratio > 1.15 else T.INK),
            stat("CVA (buy forward)", f"${rb['cva']:,.4f}",
                 f"right-way, {rb['wrong_way_ratio']:.2f}×", T.C["bid"]),
            stat("Cumulative PD", f"{100 * rs['cum_pd']:.1f}%",
                 f"to {years[-1]:.1f}y"),
            stat("Peak PFE 97.5%", f"${rs['peak_pfe975']:,.2f}",
                 f"EPE ${rs['epe']:.2f}", T.WARN),
        ])

        # One exposure profile for the whole archetype table: the profile
        # depends on the market and the strike, not on the counterparty.
        with Timer() as ta:
            arch_res = CR.hazard_sweep(paths, theta, years, k, sc.sp.kappa, cr,
                                       sc.s0, CR.ARCHETYPES, direction=-1,
                                       delivery=deliv)
        arch_rows = [[name, f"{100 * CR.ARCHETYPES[name]:.1f}%",
                      f"${rr['cva']:.4f}", f"{rr['implied_spread_bp']:.0f} bp"]
                     for name, rr in arch_res.items()]
        arch = table(["Archetype", "Hazard", "CVA (sell)", "Spread"], arch_rows)

        # --- exposure profile.
        f1 = go.Figure()
        f1.add_scatter(x=prof["dates"], y=prof["pfe975"], name="PFE 97.5%",
                       mode="lines", line=dict(color=T.C["wrong_way"], width=2),
                       hovertemplate="PFE $%{y:.2f}<extra></extra>")
        f1.add_scatter(x=prof["dates"], y=prof["pfe95"], name="PFE 95%",
                       mode="lines", line=dict(color=T.C["scarcity"], width=2),
                       hovertemplate="PFE95 $%{y:.2f}<extra></extra>")
        f1.add_scatter(x=prof["dates"], y=prof["ee"], name="Expected exposure",
                       mode="lines", line=dict(color=T.C["forward"], width=2.5),
                       fill="tozeroy", fillcolor=T.band(T.C["forward"], 0.18),
                       hovertemplate="EE $%{y:.2f}<extra></extra>")
        f1.add_hline(y=rs["epe"], line=dict(color=T.INK_MUTED, width=1, dash="dot"),
                     annotation_text="EPE", annotation_position="right",
                     annotation_font=dict(size=10, color=T.INK_MUTED))
        f1.update_layout(
            title=f"Exposure on the short forward strip  ·  {tm}",
            xaxis=dict(title="Years forward"),
            yaxis=dict(title="USD per GPU-hour", rangemode="tozero"),
            height=370, hovermode="x unified")

        # --- cost of the independence assumption.
        f2 = go.Figure()
        f2.add_scatter(x=sw["b"], y=sw["cva"], name="Pathwise CVA",
                       mode="lines+markers", line=dict(color=T.C["wrong_way"],
                                                       width=2),
                       marker=dict(size=8),
                       hovertemplate="b %{x:.1f} → $%{y:.4f}<extra></extra>")
        f2.add_hline(y=rs["cva_independent"],
                     line=dict(color=T.C["independent"], width=2, dash="dash"),
                     annotation_text="independence approximation",
                     annotation_position="bottom right",
                     annotation_font=dict(size=10, color=T.C["independent"]))
        f2.add_vline(x=cr.wrong_way, line=dict(color=T.INK, width=2, dash="dot"),
                     annotation_text="current", annotation_position="top",
                     annotation_font=dict(size=10, color=T.INK_SECONDARY))
        f2.update_layout(
            title="CVA vs wrong-way elasticity b",
            xaxis=dict(title="Wrong-way elasticity b"),
            yaxis=dict(title="CVA (USD per GPU-hour)", rangemode="tozero"),
            height=370, hovermode="x unified")
        return stats, arch, f1, f2
