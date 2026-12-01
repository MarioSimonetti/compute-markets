"""Model risk: how much of my own number do I actually know?"""

from __future__ import annotations

import numpy as np
import plotly.graph_objects as go
from dash import Input, Output, dcc, html

from compute_markets import uq as UQ
from compute_markets.curve import strip_price

from .. import params as P
from .. import theme as T
from ..controls import inputs, panel, read
from ..engine import Timer, scenario, solve, solve_uq
from ..ui import assumptions, card, eq, grid, md, stat, stat_row, table

TITLE = "Model risk"
TAB_ID = "uq"
KEYS = P.keys(P.COST, P.STRUCT, P.SPOT, P.ENGINE, P.CURVE, P.DELIVERY, P.UQ)


def layout() -> html.Div:
    return html.Div([
        grid([
            card("The model", [
                md("""
Everything upstream produces a number. This tab answers the only question that
matters before quoting it in size: **how much of it do I actually know?**

With eighteen months of thin spot history and no forward market, the honest
answer is that parameter uncertainty dominates diffusion uncertainty at every
tenor past the front. That is not a footnote — it is the largest single input
into the reserve the desk has to hold, and it is computable.

The total variance decomposes **exactly**:
"""),
                eq(r"""\mathrm{Var}[S_T] =
\underbrace{\mathbb{E}_{\vartheta}\!\left[\mathrm{Var}(S_T \mid \vartheta)\right]}
_{\text{stochastic: the market moves}}
+ \underbrace{\mathrm{Var}_{\vartheta}\!\left[\mathbb{E}(S_T \mid \vartheta)\right]}
_{\text{parameter: I do not know the model}}"""),
                md("""
The first term is what a single-calibration model shows you. The second is what
it hides. The ratio by tenor is the chart below, and the second term is exactly
where the model reserve on the *Reservation quote* tab comes from.
"""),
                eq(r"""p(F_T \mid \mathcal{D}) =
\int p(F_T \mid \vartheta)\, p(\vartheta \mid \mathcal{D})\, d\vartheta"""),
                md("""
The outer sample over $\\vartheta$ is drawn on a **scrambled Sobol sequence**,
not pseudo-randomly. The map from parameters to a forward price is smooth, so
quasi-Monte Carlo converges at close to $O(N^{-1})$ rather than $O(N^{-1/2})$,
which is what makes a 64-scenario nested Monte Carlo usable live at all.

Common random numbers are shared across the ensemble, so the spread between
scenarios is **entirely** parameter effect. Without that, the between-scenario
variance — the whole quantity of interest — would be contaminated by inner
Monte Carlo error and biased upward.

Variance shares come from standardised regression on the ensemble:
"""),
                eq(r"""S_i \approx \beta_i^{2}, \qquad
\textstyle\sum_i \beta_i^{2} \approx R^{2}"""),
                md("""
Exact for a linear response and approximate otherwise — and the approximation is
**checkable**, which is why $R^2$ is printed next to the chart rather than left
out. High $R^2$ means the shares read as first-order Sobol indices; low $R^2$
means interactions or curvature dominate and the ranking is indicative only.
The Sobol design keeps the parameter columns near-orthogonal, which is what
lets squared coefficients be read as shares in the first place.

Only parameters with **no market observable behind them** are included. Anything
invoice-checkable — capex, power price, PUE — belongs in the cost stack, not in
the model-risk budget.
"""),
            ]),
            html.Div([
                html.Div(id="uq-stats"),
                html.Div(style={"height": "16px"}),
                card(None, [dcc.Graph(id="uq-shares", config=T.GRAPH_CONFIG,
                                      style={"height": "360px"})]),
            ]),
        ], cols=2),
        html.Div(style={"height": "16px"}),
        html.Div([
            html.Div([
                panel("Nested Monte Carlo", P.UQ,
                      note="Draws and paths update on release, not on drag: this "
                           "tab runs a genuine nested Monte Carlo and is the most "
                           "expensive panel in the app."),
                html.Div(style={"height": "16px"}),
                card("Priors", [html.Div(id="uq-priors")]),
            ]),
            html.Div([
                card(None, [dcc.Graph(id="uq-fan", config=T.GRAPH_CONFIG,
                                      style={"height": "420px"})]),
                html.Div(style={"height": "16px"}),
                card(None, [dcc.Graph(id="uq-budget", config=T.GRAPH_CONFIG,
                                      style={"height": "340px"})]),
                html.Div(style={"height": "16px"}),
                assumptions([
                    "**The priors are judgement, not a posterior.** Nothing here "
                    "is conditioned on observed spot data — there is no "
                    "likelihood in this calculation. It is a sensitivity budget "
                    "over a stated prior, and calling it a posterior would be "
                    "overclaiming. With a real spot history the right object is "
                    "a Bayesian posterior and these intervals would tighten, "
                    "unevenly: volatility fast, demand growth barely at all.",
                    "**Parameters are drawn independently.** They are not "
                    "independent in reality — a world with fast demand growth is "
                    "a world with an aggressive capacity pipeline, and that "
                    "correlation is risk-reducing. Ignoring it overstates the "
                    "ensemble spread, which is the conservative direction for a "
                    "reserve but still wrong.",
                    "**Log-uniform priors have no tails.** A genuine regime break "
                    "— demand growth going negative, an export-control shock, a "
                    "step change in accelerator efficiency — sits outside every "
                    "prior range here, so the reserve covers parameter error and "
                    "not model error.",
                    "**One structural model.** The deepest uncertainty is whether "
                    "the scarcity-pricing form is right at all, and varying its "
                    "parameters cannot express that. Honest model risk would "
                    "average over competing structures.",
                ]),
            ]),
        ], className="row2"),
    ])


def register(app) -> None:
    @app.callback(
        Output("uq-stats", "children"),
        Output("uq-priors", "children"),
        Output("uq-fan", "figure"),
        Output("uq-budget", "figure"),
        Output("uq-shares", "figure"),
        inputs(KEYS),
    )
    def _update(*vals):
        with Timer() as tm:
            v = read(KEYS, vals)
            sc = scenario(v)
            res = solve(sc)
            years, cv = res["years"], res["curve"]
            t1 = min(float(v["curve.strip_t1"]), float(years[-1]))
            t2 = min(max(float(v["curve.strip_t2"]), t1 + 1 / 12), float(years[-1]))

            n_draws, n_paths = int(v["uq.n_draws"]), int(v["uq.n_paths"])
            ens = solve_uq(sc, n_draws, n_paths, float(v["uq.prior_width"]))
            mr = UQ.model_reserve(ens, t1, t2, z=1.0)
            sens = UQ.regression_sensitivity(ens, t1, t2)
            base_strip = strip_price(years, cv["forward"], t1, t2)
            share_end = float(ens["parameter_share"][-1])

        stats = stat_row([
            stat(f"Strip {t1:.2f}–{t2:.2f}y", f"${base_strip:,.3f}",
                 "base-case quote", T.C["forward"]),
            stat("Ensemble 5–95%", f"${mr['p05']:,.2f}–{mr['p95']:,.2f}",
                 "across plausible models", T.C["parameter"]),
            stat("1σ model reserve", f"${mr['reserve']:,.3f}",
                 f"{100 * mr['rel_reserve']:.0f}% of mid", T.WARN),
            stat(f"Parameter share at {years[-1]:.1f}y",
                 f"{100 * share_end:.0f}%", "of total variance",
                 T.BAD if share_end > 0.5 else T.C["parameter"]),
            stat("Dominant driver", sens["names"][0],
                 f"{100 * sens['share'][0]:.0f}% of variance"),
            stat("Surrogate R²", f"{sens['r2']:.2f}",
                 "shares valid if near 1",
                 T.GOOD if sens["r2"] > 0.85 else T.WARN),
        ])

        priors = table(
            ["Parameter", "Low", "Base", "High"],
            [[UQ.PARAM_SPEC[n][3],
              f"{np.min(ens['draws'][n]):.3g}",
              f"{np.median(ens['draws'][n]):.3g}",
              f"{np.max(ens['draws'][n]):.3g}"]
             for n in UQ.PARAM_SPEC])

        # --- the two bands: diffusion only, vs diffusion plus model.
        f1 = go.Figure()
        f1.add_scatter(x=years, y=ens["forward_q95"], mode="lines",
                       line=dict(width=0), showlegend=False, hoverinfo="skip")
        f1.add_scatter(x=years, y=ens["forward_q05"], mode="lines",
                       line=dict(width=0), fill="tonexty",
                       fillcolor=T.band(T.C["parameter"], 0.20),
                       name="5–95% across models", hoverinfo="skip")
        sd = np.sqrt(ens["stochastic_var"])
        f1.add_scatter(x=years, y=cv["forward"] + 1.645 * sd, mode="lines",
                       line=dict(color=T.C["stochastic"], width=1, dash="dot"),
                       showlegend=False, hoverinfo="skip")
        f1.add_scatter(x=years, y=np.maximum(cv["forward"] - 1.645 * sd, 0),
                       mode="lines", line=dict(color=T.C["stochastic"], width=1,
                                               dash="dot"),
                       name="5–95% within one model", hoverinfo="skip")
        for i in range(0, ens["forward_ensemble"].shape[0],
                       max(ens["forward_ensemble"].shape[0] // 28, 1)):
            f1.add_scatter(x=years, y=ens["forward_ensemble"][i], mode="lines",
                           line=dict(color=T.band(T.C["parameter"], 0.30), width=1),
                           showlegend=False, hoverinfo="skip")
        f1.add_scatter(x=years, y=ens["forward_median"], name="Ensemble median",
                       mode="lines", line=dict(color=T.C["parameter"], width=2),
                       hovertemplate="median $%{y:.2f}<extra></extra>")
        f1.add_scatter(x=years, y=cv["forward"], name="Base-case curve",
                       mode="lines", line=dict(color=T.C["forward"], width=2.5),
                       hovertemplate="<b>base $%{y:.2f}</b><extra></extra>")
        f1.update_layout(
            title=f"Forward curve across {ens['n_draws']} plausible models  ·  {tm}",
            xaxis=dict(title="Years forward"),
            yaxis=dict(title="USD per GPU-hour", rangemode="tozero"),
            height=420, hovermode="x unified")

        # --- the variance budget.
        f2 = go.Figure()
        f2.add_scatter(x=years, y=ens["stochastic_var"], name="Stochastic (market)",
                       mode="lines", line=dict(color=T.C["stochastic"], width=2),
                       stackgroup="v",
                       hovertemplate="stochastic %{y:.3f}<extra></extra>")
        f2.add_scatter(x=years, y=ens["parameter_var"],
                       name="Parameter (model risk)", mode="lines",
                       line=dict(color=T.C["parameter"], width=2), stackgroup="v",
                       hovertemplate="parameter %{y:.3f}<extra></extra>")
        cross = np.where(ens["parameter_share"] >= 0.5)[0]
        if cross.size:
            xc = float(years[cross[0]])
            f2.add_vline(x=xc, line=dict(color=T.INK, width=2, dash="dot"),
                         annotation_text=f"model risk takes over at {xc:.1f}y",
                         annotation_position="top left",
                         annotation_font=dict(size=10, color=T.INK))
        f2.update_layout(
            title="Variance budget: where does my uncertainty come from?",
            xaxis=dict(title="Years forward"),
            yaxis=dict(title="Variance of S_T", rangemode="tozero"),
            height=340, hovermode="x unified")

        # --- which unknown parameter matters.
        n = min(8, len(sens["names"]))
        f3 = go.Figure(go.Bar(
            x=sens["share"][:n][::-1] * 100, y=sens["names"][:n][::-1],
            orientation="h",
            marker=dict(color=T.C["parameter"],
                        line=dict(color=T.SURFACE, width=2)),
            text=[f"{100 * s:.0f}%" for s in sens["share"][:n][::-1]],
            textposition="outside", textfont=dict(size=10, color=T.INK),
            hovertemplate="%{y}: %{x:.1f}% of variance<extra></extra>"))
        f3.update_layout(
            title=f"What drives the strip price (R² = {sens['r2']:.2f})",
            xaxis=dict(title="Share of variance (%)"),
            yaxis=dict(showgrid=False, tickfont=dict(size=11)),
            height=360, showlegend=False, hovermode="closest",
            margin=dict(l=160, r=44, t=62, b=44))
        return stats, priors, f1, f2, f3
