"""Spot dynamics: the distribution around the structural clearing path."""

from __future__ import annotations

import numpy as np
import plotly.graph_objects as go
from dash import Input, Output, dcc, html

from compute_markets.spot import half_life, quantile_bands

from .. import params as P
from .. import theme as T
from ..controls import inputs, panel, read
from ..engine import Timer, scenario, solve
from ..ui import assumptions, card, eq, grid, md, stat, stat_row

TITLE = "Spot dynamics"
TAB_ID = "spot"
KEYS = P.keys(P.COST, P.STRUCT, P.SPOT, P.ENGINE) + ["curve.deflation"]


def layout() -> html.Div:
    return html.Div([
        grid([
            card("The model", [
                md("""
The structural layer supplies the **level**. This layer supplies the
**distribution around it**. The separation is the point: a time-series model
fitted to eighteen months of thin spot history will happily extrapolate a trend
the capacity pipeline makes impossible, and a purely structural model quotes a
forward with no uncertainty attached. Neither survives contact with a risk
committee.

So the log price mean-reverts **to the structural clearing path**, not to a
fitted constant:
"""),
                eq(r"""d\ln S_t = \kappa\left(\ln\theta_t - \ln S_t\right)dt
+ \sigma\,dW_t + \ln(1+J)\,dN_t - \delta_g\,dN^{g}_t"""),
                md("""
- $\\theta_t$ — the clearing path from *Supply & scarcity*. So $\\kappa$ is the
  speed at which a dislocation is arbitraged away by reallocating workloads, a
  quantity with a physical meaning, rather than a free fitted constant.
- $\\sigma$ — utilisation wobble, workload mix, regional power, preemption.
- $N_t$ — compound Poisson shocks: a frontier model launch, an export control,
  a cluster outage. **Jumps are why a reservation offer needs a tail charge
  rather than a volatility charge.**
- $N^{g}_t$ — generational obsolescence, and the term most specific to compute.
  A contract on *this* generation steps down in value when the next one ships.
  It is one-sided and does not mean-revert, so folding it into $\\sigma$ would
  price a symmetric risk where the real one is strictly downward.

The diffusion uses the **exact** Ornstein–Uhlenbeck transition, not an Euler step:
"""),
                eq(r"""X_{t+\Delta} = X_t e^{-\kappa\Delta}
+ \ln\theta_{t+\Delta}\left(1 - e^{-\kappa\Delta}\right)
+ \sigma\sqrt{\frac{1 - e^{-2\kappa\Delta}}{2\kappa}}\;Z"""),
                md("""
At $\\kappa = 1.8$ with monthly steps, $\\kappa\\Delta = 0.15$ and an Euler step
misstates the stationary variance by several percent — a bias that lands
directly in a forward quote, in the same direction every time, for no saving:
the exact transition costs the same two multiplications.

**Note the gap between the mean and the median path.** The forward prices the
mean; intuition anchors on the median. That gap is convexity, and it is real
money on a long strip.
"""),
            ]),
            html.Div([
                html.Div(id="spot-stats"),
                html.Div(style={"height": "16px"}),
                card(None, [dcc.Graph(id="spot-terminal", config=T.GRAPH_CONFIG,
                                      style={"height": "320px"})]),
            ]),
        ], cols=2),
        html.Div(style={"height": "16px"}),
        html.Div([
            panel("Spot process", P.SPOT + P.ENGINE,
                  note="Paths and horizon update on release rather than on drag. "
                       "Everything else is live: the noise is held fixed across "
                       "parameter changes, so the fan slides rather than "
                       "re-randomising."),
            html.Div([
                card(None, [dcc.Graph(id="spot-fan", config=T.GRAPH_CONFIG,
                                      style={"height": "480px"})]),
                html.Div(style={"height": "16px"}),
                assumptions([
                    "**Jump sizes are Gaussian in logs with a constant mean.** "
                    "The real shock distribution is asymmetric and regime-"
                    "dependent — an export control and a model launch are not "
                    "draws from one urn.",
                    "**Obsolescence arrives as a Poisson event with fixed depth.** "
                    "Generational transitions are in fact scheduled and partly "
                    "announced, so a deterministic step on a known roadmap date "
                    "would be more honest for the front of the curve, and this "
                    "Poisson treatment is better read as covering the *timing "
                    "slippage* around that roadmap.",
                    "**Constant $\\kappa$ and $\\sigma$.** Volatility in this "
                    "market is plainly state-dependent — it rises with "
                    "utilisation, because the scarcity function is convex there. "
                    "The structural layer captures part of that through "
                    "$\\theta_t$; the residual is assumed homoscedastic, which "
                    "understates risk in a tight market.",
                    "**Obsolescence and cost deflation overlap.** Both express "
                    "the frontier moving. Defaults are set so the combined drag "
                    "is plausible, but the split between them is judgement.",
                ]),
            ]),
        ], className="row2"),
    ])


def register(app) -> None:
    @app.callback(
        Output("spot-stats", "children"),
        Output("spot-fan", "figure"),
        Output("spot-terminal", "figure"),
        inputs(KEYS),
    )
    def _update(*vals):
        with Timer() as tm:
            v = read(KEYS, vals)
            sc = scenario(v)
            res = solve(sc)
            years, paths = res["years"], res["paths"]
            b = quantile_bands(paths)
            term = paths[:, -1]
            cash = res["cash_cost"]
            hl = half_life(sc.sp.kappa)
            lv = float(np.std(np.log(np.maximum(paths[:, -1], 1e-12))))
            conv = float(b["mean"][-1] / max(b["q50"][-1], 1e-9) - 1.0)
            p_below = float((term < res["floor"][-1]).mean())

        stats = stat_row([
            stat("Reversion half-life", f"{12 * hl:.1f} mo",
                 f"κ = {sc.sp.kappa:.1f}/yr"),
            stat(f"Log-vol to {years[-1]:.1f}y", f"{100 * lv:.0f}%",
                 "total, incl. jumps", T.C["spot"]),
            stat("Mean / median gap", f"{100 * conv:+.1f}%",
                 "convexity the forward carries", T.C["expected"]),
            stat("P(spot < cost floor)", f"{100 * p_below:.0f}%",
                 f"at {years[-1]:.1f}y", T.WARN),
            stat("P(spot < cash cost)", f"{100 * (term < cash).mean():.1f}%",
                 "distressed-seller floor", T.C["cash_floor"]),
        ])

        # --- fan chart.
        f1 = go.Figure()
        for lo, hi, a, lab in (("q05", "q95", 0.13, "5–95%"),
                               ("q25", "q75", 0.20, "25–75%")):
            f1.add_scatter(x=years, y=b[hi], mode="lines",
                           line=dict(width=0), showlegend=False, hoverinfo="skip")
            f1.add_scatter(x=years, y=b[lo], mode="lines", line=dict(width=0),
                           fill="tonexty", fillcolor=T.band(T.C["spot"], a),
                           name=lab, hoverinfo="skip")
        # A few sample paths for texture -- enough to show the jumps are real,
        # few and faint enough that they do not bury the quantile bands, which
        # are the actual content.  Twenty-four at a third opacity did.
        rng = np.random.default_rng(7)
        for i in rng.choice(paths.shape[0], size=min(10, paths.shape[0]),
                            replace=False):
            f1.add_scatter(x=years, y=paths[i], mode="lines",
                           line=dict(color=T.band(T.C["spot"], 0.22), width=1),
                           showlegend=False, hoverinfo="skip")
        f1.add_scatter(x=years, y=b["q50"], name="Median", mode="lines",
                       line=dict(color=T.C["spot"], width=2),
                       hovertemplate="median $%{y:.2f}<extra></extra>")
        f1.add_scatter(x=years, y=b["mean"], name="Mean  (what a forward prices)",
                       mode="lines", line=dict(color=T.C["expected"], width=2,
                                               dash="dash"),
                       hovertemplate="mean $%{y:.2f}<extra></extra>")
        f1.add_scatter(x=years, y=res["eq"]["price"],
                       name="θ: structural clearing path", mode="lines",
                       line=dict(color=T.C["scarcity"], width=2, dash="dot"),
                       hovertemplate="θ $%{y:.2f}<extra></extra>")
        f1.add_scatter(x=years, y=res["floor"], name="Cost floor", mode="lines",
                       line=dict(color=T.C["cost_floor"], width=1.5, dash="dash"),
                       hovertemplate="floor $%{y:.2f}<extra></extra>")
        f1.update_layout(
            title=f"Simulated spot, {sc.n_paths:,} paths  ·  {tm}",
            xaxis=dict(title="Years forward"),
            yaxis=dict(title="USD per GPU-hour", rangemode="tozero"),
            height=480, hovermode="x unified")

        # --- terminal distribution.
        f2 = go.Figure()
        f2.add_histogram(
            x=term, nbinsx=70, name=f"S at {years[-1]:.1f}y",
            marker=dict(color=T.band(T.C["spot"], 0.55),
                        line=dict(color=T.C["spot"], width=1)),
            hovertemplate="$%{x:.2f}: %{y} paths<extra></extra>", showlegend=False)
        for x, col, lab in ((float(b["q50"][-1]), T.C["spot"], "median"),
                            (float(b["mean"][-1]), T.C["expected"], "mean"),
                            (float(res["floor"][-1]), T.C["cost_floor"], "cost floor"),
                            (float(res["curve"]["forward"][-1]), T.C["forward"],
                             "forward")):
            f2.add_vline(x=x, line=dict(color=col, width=2, dash="dot"),
                         annotation_text=lab, annotation_position="top",
                         annotation_font=dict(size=10, color=col))
        f2.update_layout(
            title=f"Distribution at {years[-1]:.1f} years",
            xaxis=dict(title="USD per GPU-hour"),
            yaxis=dict(title="paths", showgrid=True),
            height=320, hovermode="closest", bargap=0.02,
            margin=dict(l=58, r=18, t=86, b=44))
        return stats, f1, f2
