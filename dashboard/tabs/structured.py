"""Structured deal: take-or-pay with volume flex, valued as a swing option."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import plotly.graph_objects as go
from dash import Input, Output, dcc, html

from compute_markets import structured as ST

from .. import params as P
from .. import theme as T
from ..controls import group, inputs, panel, read
from ..engine import Timer, _mk, scenario, solve
from ..ui import assumptions, card, eq, grid, md, stat, stat_row

TITLE = "Structured deal"
TAB_ID = "structured"
KEYS = (P.keys(P.COST, P.STRUCT, P.SPOT, P.ENGINE, P.CURVE, P.DELIVERY,
               P.SWING) + ["credit.rate"])

#: Path subsamples. The lattice is exact, so accuracy here is limited by paths,
#: not by discretisation -- which makes the trade against latency a clean one.
SWING_PATHS = 2_500
FLEX_PATHS = 900
#: The flexibility sweep is 7 independent lattice solves, so it runs at a
#: coarser policy resolution than the headline valuation.  The lattice is exact
#: at any resolution -- resolution buys policy granularity, not correctness --
#: so this trades detail in the sweep for latency, and nothing else.
FLEX_RESOLUTION = 4


def layout() -> html.Div:
    return html.Div([
        grid([
            card("The model", [
                md("""
The deals actually negotiated here are not clean forwards. A buyer reserving a
cluster wants a **right to a band of capacity**, not an obligation to a point
quantity: a minimum and maximum draw per period, a contractual total, and a
deficiency payment if they take less than the minimum.

That instrument is a **swing option**, and it is the same object a gas or power
desk has priced for thirty years.
"""),
                eq(r"""V_0 = \sup_{q \in \mathcal{A}}
\mathbb{E}^{\mathbb{Q}}\left[\sum_{i=1}^{n} e^{-r t_i} q_i(S_{t_i} - K)
\;-\; e^{-r t_n} K\left(Q_{\min} - \textstyle\sum_i q_i\right)^{\!+}\right]"""),
                eq(r"""\mathcal{A} = \left\{\, q_i \in [\underline{q}, \overline{q}],
\quad \textstyle\sum_i q_i \le Q_{\max} \,\right\}"""),
                md("""
The final term is the "pay" half of take-or-pay: fall short of the contractual
minimum and the buyer pays the strike on the shortfall and receives nothing.

**Why this is not a strip of options.** The cumulative constraints couple the
periods — taking the maximum in month three changes what is available in month
nine. The decision depends on a second state variable, volume already taken, so
this is a stochastic control problem, not a sum of independent exercise
decisions. A strip of calls is an upper bound, and a loose one.

**Measuring the optionality needs care.** Differencing against a flat forward at
the take-or-pay minimum is *not* apples to apples: a contract that may draw
1.3× nominal per period against a cumulative cap of 1.0× can take more total
volume than the minimum obliges, so that difference mixes timing flexibility
with a larger volume entitlement — and at default terms it overstates the
optionality by more than twice over. The benchmark used here is instead the
**intrinsic value**: the best *deterministic* schedule under the same bounds,
the same cumulative cap and the same deficiency payment, evaluated on today's
forward curve. What is left over is genuinely extrinsic — the value of being
able to wait and look.

Because the objective is linear with box bounds and one knapsack constraint,
greedy allocation in order of discounted margin is exactly optimal, so the
intrinsic value needs no solver.

Solved by least-squares Monte Carlo: backward induction on $(S_t, v_t)$ with the
continuation value projected onto $[1, s, s^2, (s-K)^+]$. The hockey-stick basis
term does real work — the continuation value is kinked near the strike, and a
pure polynomial fits a kink worst exactly where the exercise decision is made.

**The accuracy of a swing valuation is decided by the volume grid, not the
regression.** A uniform grid with linear interpolation looks harmless and is
not: the per-period offtake does not land on a node, so every backward step
interpolates a value function kinked at the take-or-pay minimum, and twelve
interpolations of a kink bleed value downward. On a zero-flex contract — which
*must* reproduce the forward exactly — a 21-level uniform grid lost 40% of the
value, and recovering it needed 121 levels and ~700 ms.

So the grid and the decision set share a quantum $q_0 = \\overline{q}/R$. Every
offtake is an integer number of quanta, $v_j + q_i$ is exactly node $j+i$, and
the continuation lookup is an index shift with **no interpolation at all** —
exact on the lattice, and faster than the interpolating version.
"""),
            ]),
            html.Div([
                html.Div(id="sw-stats"),
                html.Div(style={"height": "16px"}),
                card(None, [dcc.Graph(id="sw-flex", config=T.GRAPH_CONFIG,
                                      style={"height": "340px"})]),
            ]),
        ], cols=2),
        html.Div(style={"height": "16px"}),
        html.Div([
            panel("Contract terms", P.SWING,
                  note="These update on release, not on drag — a full backward "
                       "induction plus the flexibility sweep is the most "
                       "expensive panel after the nested Monte Carlo. Set max "
                       "offtake = min offtake = the take-or-pay minimum and the "
                       "contract becomes a plain forward with zero optionality, "
                       "by construction: that identity is the built-in "
                       "correctness check on the lattice."),
            html.Div([
                grid([
                    card(None, [dcc.Graph(id="sw-boundary", config=T.GRAPH_CONFIG,
                                          style={"height": "380px"})]),
                    card(None, [dcc.Graph(id="sw-policy", config=T.GRAPH_CONFIG,
                                          style={"height": "380px"})]),
                ], cols=2),
                html.Div(style={"height": "16px"}),
                assumptions([
                    "**The zero-flex contract is reproduced exactly, and that "
                    "is the test this panel rests on.** Pin the offtake and "
                    "the contract becomes a forward whose value is known in "
                    "closed form; the lattice returns it to 9e-15 at every "
                    "resolution. Until recently it returned 1.34% high, which "
                    "was read as Longstaff–Schwartz in-sample bias because a "
                    "constant offset is also resolution-independent. It was a "
                    "missing discount factor across the stub from today to the "
                    "first decision date. Fixed, and the test is now an "
                    "equality rather than a tolerance.",
                    "**The valuation is still in-sample.** Longstaff–Schwartz "
                    "reuses the paths that set the policy to value it, which "
                    "biases the estimate high once there are decisions to make "
                    "— the zero-flex test cannot measure that bias, because "
                    "with no decisions there is no regression to overfit. A "
                    "two-pass out-of-sample valuation removes it; this keeps "
                    "one pass for latency.",
                    "**Optionality is priced off an unobservable distribution "
                    "shape.** The measure change fixes the mean to the forward "
                    "curve, but with no liquid compute options nothing pins the "
                    "shape — and a swing value is far more sensitive to the shape "
                    "than a forward is. This is the largest single model risk in "
                    "the structured book.",
                    "**Offtake is continuous and costless to vary.** Real "
                    "contracts have notice periods, ramp constraints and minimum "
                    "block sizes, all of which reduce the flexibility value below "
                    "what this prints.",
                    "**No delivery-failure option for the seller.** A real "
                    "operator who cannot deliver pays a penalty rather than the "
                    "spot difference, which is a short option the seller holds "
                    "and this model ignores — so it overstates what the seller "
                    "should pay away.",
                ]),
            ]),
        ], className="row2"),
    ])


def register(app) -> None:
    @app.callback(
        Output("sw-stats", "children"),
        Output("sw-flex", "figure"),
        Output("sw-boundary", "figure"),
        Output("sw-policy", "figure"),
        inputs(KEYS),
    )
    def _update(*vals):
        with Timer() as tm:
            v = read(KEYS, vals)
            sc = scenario(v)
            res = solve(sc)
            years_all, pq_all = res["years"], res["paths_q"]
            # The contract delivers over the window set on the Reservation quote
            # tab, not over the whole model horizon.  Pricing it across the full
            # horizon silently turns a one-year strip into a three-year one, and
            # the strike then sits far out of the money for reasons that have
            # nothing to do with the contract.
            t1 = min(float(v["curve.strip_t1"]), float(years_all[-1]))
            t2 = min(max(float(v["curve.strip_t2"]), t1 + 2 / 12),
                     float(years_all[-1]))
            win = (years_all >= t1) & (years_all <= t2)
            years, pq = years_all[win], pq_all[:, win]
            g = group(v, "swing")
            terms = _mk(ST.SwingTerms, g | {"n_periods": int(g["n_periods"]),
                                            "resolution": int(g["resolution"]),
                                            "rate": float(v["credit.rate"])})
            sub = pq[:min(SWING_PATHS, pq.shape[0])]
            r = ST.price(sub, years, terms, want_policy=True)
            flexsub = pq[:min(FLEX_PATHS, pq.shape[0])]
            qs = np.linspace(max(terms.q_min, 0.05),
                             max(terms.q_max * 1.45, 0.3), 7)
            fc = ST.flex_value_curve(
                flexsub, years, replace(terms, resolution=FLEX_RESOLUTION), qs)
            es = ST.exercise_surface(sub, years, terms, solved=r)

        nominal = terms.total_min if terms.total_min > 0 else 1.0
        stats = stat_row([
            stat("Swing value", f"${r['swing_value']:,.3f}",
                 "to the buyer, per nominal GPU-hour", T.C["forward"]),
            stat("Intrinsic", f"${r['intrinsic']:,.3f}",
                 "best fixed schedule on the curve", T.C["expected"]),
            stat("Extrinsic", f"${r['optionality']:,.3f}",
                 f"{100 * r['optionality'] / max(abs(r['swing_value']), 1e-9):.0f}%"
                 " of value — the right to react", T.C["scarcity"]),
            stat("Delivery", f"{t1:.2f}–{t2:.2f}y",
                 f"lattice {r['n_levels']}×{r['n_decisions']}, exact"),
        ])

        # --- value vs flexibility granted.
        f1 = go.Figure()
        f1.add_scatter(x=fc["q_max"], y=fc["value"], name="Contract value",
                       mode="lines+markers",
                       line=dict(color=T.C["forward"], width=2),
                       marker=dict(size=8),
                       hovertemplate="q̄ %{x:.2f} → $%{y:.3f}<extra></extra>")
        f1.add_scatter(x=fc["q_max"], y=fc["intrinsic"], name="Intrinsic",
                       mode="lines+markers",
                       line=dict(color=T.C["expected"], width=2, dash="dash"),
                       marker=dict(size=7),
                       hovertemplate="q̄ %{x:.2f} → $%{y:.3f}<extra></extra>")
        f1.add_scatter(x=fc["q_max"], y=fc["optionality"],
                       name="Extrinsic (optionality)", mode="lines+markers",
                       line=dict(color=T.C["scarcity"], width=2),
                       marker=dict(size=8),
                       hovertemplate="q̄ %{x:.2f} → $%{y:.3f}<extra></extra>")
        f1.add_hline(y=0, line=dict(color=T.INK_MUTED, width=1))
        f1.add_vline(x=terms.q_max, line=dict(color=T.INK, width=2, dash="dot"),
                     annotation_text="current", annotation_position="top",
                     annotation_font=dict(size=10, color=T.INK_SECONDARY))
        f1.add_vline(x=terms.q_min, line=dict(color=T.INK_MUTED, width=1,
                                              dash="dash"),
                     annotation_text="zero flex", annotation_position="bottom",
                     annotation_font=dict(size=10, color=T.INK_MUTED))
        f1.update_layout(
            title=f"Every unit of flexibility granted is value handed over  ·  {tm}",
            xaxis=dict(title="Max offtake per period (× nominal)"),
            yaxis=dict(title="USD per nominal GPU-hour"),
            height=340, hovermode="x unified")

        # --- the exercise boundary.
        f2 = go.Figure(go.Heatmap(
            x=es["spot"], y=es["volume"], z=es["offtake"],
            colorscale=[[i / (len(T.SEQ_BLUE) - 1), c]
                        for i, c in enumerate(T.SEQ_BLUE)],
            colorbar=dict(title=dict(text="offtake", side="right"), thickness=10,
                          outlinewidth=0,
                          tickfont=dict(size=10, color=T.INK_SECONDARY)),
            hovertemplate="spot $%{x:.2f}<br>taken %{y:.2f}"
                          "<br><b>draw %{z:.2f}×</b><extra></extra>"))
        f2.add_vline(x=terms.strike, line=dict(color=T.INK, width=2, dash="dot"),
                     annotation_text="strike", annotation_position="top",
                     annotation_font=dict(size=10, color=T.INK))
        f2.add_hline(y=terms.total_min * r["n_decisions"],
                     line=dict(color=T.C["scarcity"], width=2, dash="dash"),
                     annotation_text="take-or-pay minimum",
                     annotation_position="bottom right",
                     annotation_font=dict(size=10, color=T.C["scarcity"]))
        f2.update_layout(
            title=f"Optimal draw at t = {es['period_year']:.2f}y",
            xaxis=dict(title="Spot (USD/GPU-hour)", showgrid=False),
            yaxis=dict(title="Cumulative volume taken (period-nominals)",
                       showgrid=False),
            height=380, hovermode="closest")

        # --- realised policy through the contract.
        f3 = go.Figure()
        f3.add_scatter(x=r["decision_years"], y=r["policy"].mean(axis=1),
                       name="Mean optimal draw", mode="lines+markers",
                       line=dict(color=T.C["forward"], width=2),
                       marker=dict(size=7),
                       hovertemplate="t %{x:.2f}y → %{y:.2f}×<extra></extra>")
        f3.add_hline(y=terms.q_max, line=dict(color=T.C["scarcity"], width=1.5,
                                              dash="dash"),
                     annotation_text="max", annotation_position="top right",
                     annotation_font=dict(size=10, color=T.C["scarcity"]))
        f3.add_hline(y=terms.q_min, line=dict(color=T.C["cash_floor"], width=1.5,
                                              dash="dash"),
                     annotation_text="min", annotation_position="bottom right",
                     annotation_font=dict(size=10, color=T.C["cash_floor"]))
        f3.update_layout(
            title="Offtake policy through the delivery window",
            xaxis=dict(title="Years forward"),
            yaxis=dict(title="Draw (× nominal)", rangemode="tozero"),
            height=380, hovermode="x unified", showlegend=False)
        return stats, f1, f2, f3
