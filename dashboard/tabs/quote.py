"""Reservation quote: mid to bid and offer, defensible line by line."""

from __future__ import annotations

import numpy as np
import plotly.graph_objects as go
from dash import Input, Output, dcc, html

from compute_markets import credit as CR
from compute_markets import quote as QT
from compute_markets import uq as UQ
from compute_markets.curve import strip_price

from .. import params as P
from .. import theme as T
from ..controls import group, inputs, panel, read
from ..engine import Timer, _mk, scenario, solve, solve_uq
from ..ui import assumptions, card, eq, grid, md, pill, stat, stat_row, table

TITLE = "Reservation quote"
TAB_ID = "quote"
KEYS = P.keys(P.COST, P.STRUCT, P.SPOT, P.ENGINE, P.CURVE, P.DELIVERY,
              P.CREDIT, P.QUOTE, P.UQ)
QUOTE_PATHS = 6_000


def layout() -> html.Div:
    return html.Div([
        grid([
            card("The model", [
                md("""
This is where the stack has to become one number that can be sent to a
counterparty and then defended in an internal review. The structure is
deliberately a **waterfall from an auditable mid**, not a spread off a screen —
so "why is your offer 2.89?" has an answer with six parts, each challengeable on
its own.
"""),
                eq(r"""\mathrm{Offer} = \underbrace{F^{[T_1,T_2]}}_{\text{mid}}
+ \underbrace{\mathrm{CVA}}_{\text{credit}}
+ \underbrace{\phi\,\mathrm{CVaR}_{\alpha}}_{\text{warehoused risk}}
+ \underbrace{\mathrm{FVA}}_{\text{funding}}
+ \underbrace{\eta\sqrt{Q/\mathrm{ADV}}}_{\text{liquidity}}
+ \underbrace{z\,\sigma_{\vartheta}}_{\text{model reserve}}"""),
                md("""
Three choices here are the ones a reviewer should push on, so they are stated
rather than buried.

**The risk charge is for warehoused risk, not hedging slippage.** There is no
liquid compute forward to hedge in — that is the premise of the business. So the
charge is on capital genuinely put at risk by holding to delivery, measured as
CVaR on unhedged P&L. CVaR rather than VaR because this distribution has jumps
in it: a quantile says where the tail starts and nothing about how far it runs.
"""),
                eq(r"""\mathrm{CVaR}_{\alpha} =
-\,\mathbb{E}\!\left[X \mid X \le q_{1-\alpha}(X)\right],
\qquad X = d\left(\bar{S}_{[T_1,T_2]} - F\right)"""),
                md("""
**The spread is asymmetric, and not by choice.** Credit risk depends on
direction: selling compute forward to a venture-funded buyer is wrong-way,
buying it from them is right-way. Same counterparty and same notional attract
materially different charges, so a symmetric quote around mid would be
systematically mispriced on one side.

**Size is charged twice, for two different reasons.** Liquidity impact grows
with $\\sqrt{Q/\\mathrm{ADV}}$ because the position must be worked into a thin
market. The risk charge grows separately and roughly linearly in $Q/\\text{limit}$,
because capital is finite. Charging size once understates large tickets, and the
ladder shows where the capital term overtakes the impact term — above that size
the ticket is a balance-sheet decision, not a trading one.

P&L settles against the **average** price over the delivery window, not terminal
spot. Averaging is strongly variance-reducing under mean reversion, so using
terminal spot would overstate the risk charge on a long window.
"""),
            ]),
            html.Div([
                html.Div(id="q-stats"),
                html.Div(style={"height": "16px"}),
                card("Quote sheet", [html.Div(id="q-sheet")]),
            ]),
        ], cols=2),
        html.Div(style={"height": "16px"}),
        html.Div([
            html.Div([
                panel("Request", [P.QUOTE[0]] + P.DELIVERY,
                      note="Delivery window and ticket size are the deal terms; "
                           "everything below is desk policy."),
                html.Div(style={"height": "16px"}),
                panel("Charge policy", P.QUOTE[1:],
                      note="This panel is the desk's risk appetite, not the "
                           "market. Everything here is a policy choice and is "
                           "quoted as such."),
            ]),
            html.Div([
                grid([
                    card(None, [dcc.Graph(id="q-waterfall", config=T.GRAPH_CONFIG,
                                          style={"height": "380px"})]),
                    card(None, [dcc.Graph(id="q-ladder", config=T.GRAPH_CONFIG,
                                          style={"height": "380px"})]),
                ], cols=2),
                html.Div(style={"height": "16px"}),
                card(None, [dcc.Graph(id="q-pnl", config=T.GRAPH_CONFIG,
                                      style={"height": "330px"})]),
                html.Div(style={"height": "16px"}),
                assumptions([
                    "**The spread is wide, and that is the finding.** At default "
                    "settings it is tens of percent of mid. That is not a bug to "
                    "tune away — it is the model saying this risk is close to "
                    "unquotable two-sided at size, which is precisely the "
                    "economic argument for doing structured and credit-linked "
                    "deals rather than market-making. Narrow it by narrowing the "
                    "*priors*, with evidence, not by lowering the charge.",
                    "**The charges are additive and independent.** They are not: "
                    "the same adverse scenario drives the credit charge and the "
                    "risk charge simultaneously, so adding them double-counts "
                    "part of the tail. A joint tail measure across both would be "
                    "the honest aggregation and would come out somewhat below "
                    "this sum.",
                    "**Observable daily volume is a stand-in.** There is no real "
                    "ADV for a market without listed liquidity, so the impact "
                    "term is a shape with a free scale rather than a calibrated "
                    "cost.",
                    "**No capital charge for the balance sheet itself**, and no "
                    "allowance for the operational cost of actually sourcing and "
                    "delivering the compute, which for a physical obligation is "
                    "not negligible.",
                ]),
            ]),
        ], className="row2"),
    ])


def register(app) -> None:
    @app.callback(
        Output("q-stats", "children"),
        Output("q-sheet", "children"),
        Output("q-waterfall", "figure"),
        Output("q-ladder", "figure"),
        Output("q-pnl", "figure"),
        inputs(KEYS),
    )
    def _update(*vals):
        with Timer() as tm:
            v = read(KEYS, vals)
            sc = scenario(v)
            res = solve(sc)
            years, cv = res["years"], res["curve"]
            paths = res["paths"][:min(QUOTE_PATHS, res["paths"].shape[0])]
            pq = res["paths_q"][:min(QUOTE_PATHS, res["paths_q"].shape[0])]

            t1 = min(float(v["curve.strip_t1"]), float(years[-1]))
            t2 = min(max(float(v["curve.strip_t2"]), t1 + 1 / 12), float(years[-1]))
            mid = strip_price(years, cv["forward"], t1, t2)

            from .creditrisk import _credit_params
            cr = _credit_params(v)
            deliv = (years >= t1) & (years <= t2)
            rs = CR.cva(paths, res["eq"]["price"], years, mid, sc.sp.kappa, cr,
                        sc.s0, direction=-1, delivery=deliv)
            rb = CR.cva(paths, res["eq"]["price"], years, mid, sc.sp.kappa, cr,
                        sc.s0, direction=+1, delivery=deliv)

            ens = solve_uq(sc, int(v["uq.n_draws"]), int(v["uq.n_paths"]),
                           float(v["uq.prior_width"]))
            mr = UQ.model_reserve(ens, t1, t2, z=1.0)

            gq = group(v, "quote")
            req = QT.QuoteRequest(
                notional_hours=float(gq["notional_mhours"]) * 1e6, t1=t1, t2=t2)
            ch = QT.ChargeParams(
                risk_aversion=float(gq["risk_aversion"]),
                cvar_alpha=float(gq["cvar_alpha"]),
                funding_spread=float(gq["funding_spread"]),
                adv_hours=float(gq["adv_khours"]) * 1e3,
                impact_coef=float(gq["impact_coef"]),
                risk_limit_hours=float(gq["risk_limit_mhours"]) * 1e6,
                reserve_z=float(gq["reserve_z"]))
            q = QT.build_quote(pq, years, mid, req, ch, rs["cva"], rb["cva"],
                               rs["epe"], mr["sd"])
            sizes = np.geomspace(0.1e6, 20e6, 16)
            lad = QT.size_ladder(pq, years, mid, req, ch, rs["cva"], rb["cva"],
                                 rs["epe"], mr["sd"], sizes)

        stats = stat_row([
            stat("Bid", f"${q['bid']:,.3f}", "DRW buys compute forward",
                 T.C["bid"]),
            stat("Mid", f"${q['mid']:,.3f}", f"strip {t1:.2f}–{t2:.2f}y",
                 T.C["mid"]),
            stat("Offer", f"${q['offer']:,.3f}", "DRW sells compute forward",
                 T.C["offer"]),
            stat("Spread", f"${q['spread']:,.3f}",
                 f"{q['spread_pct']:.0f}% of mid", T.WARN),
            stat("Notional", f"${q['notional_usd'] / 1e6:,.1f}M",
                 f"{req.notional_hours / 1e6:.1f}M GPU-hours"),
            stat("Limit used", f"{100 * q['limit_use']:.0f}%",
                 "of the book risk limit",
                 T.BAD if q["limit_use"] > 1 else T.INK),
        ])

        rows = [["Mid — strip forward", f"{mid:+.4f}", f"{mid:+.4f}", "curve.py"]]
        for k_ in q["offer_parts"]:
            rows.append([k_, f"{-q['bid_parts'][k_]:+.4f}",
                         f"{q['offer_parts'][k_]:+.4f}",
                         {"Credit (CVA)": "credit.py",
                          "Warehoused risk (CVaR)": "quote.py",
                          "Funding (FVA)": "quote.py",
                          "Liquidity / impact": "quote.py",
                          "Model reserve": "uq.py"}[k_]])
        sheet = table(["Component", "Bid side", "Offer side", "Source"], rows,
                      total=["Quote", f"{q['bid']:.4f}", f"{q['offer']:.4f}", ""])

        # --- the walk from mid to offer.
        names = list(q["offer_parts"])
        f1 = go.Figure(go.Waterfall(
            orientation="v",
            measure=["absolute"] + ["relative"] * len(names) + ["total"],
            x=["Mid"] + [n.split(" (")[0] for n in names] + ["Offer"],
            y=[mid] + [q["offer_parts"][n] for n in names] + [None],
            # Four decimals: several charges are basis points on this
            # book, and a three-decimal label prints them as "+0.000".
            text=[f"{mid:.4f}"] + [f"+{q['offer_parts'][n]:.4f}" for n in names]
                 + [f"{q['offer']:.4f}"],
            textposition="outside", textfont=dict(size=10, color=T.INK),
            connector=dict(line=dict(color=T.BORDER, width=1)),
            increasing=dict(marker=dict(color=T.C["offer"])),
            decreasing=dict(marker=dict(color=T.C["bid"])),
            totals=dict(marker=dict(color=T.C["forward"])),
            hovertemplate="%{x}: %{y:+.4f}<extra></extra>"))
        f1.update_layout(
            title=f"Mid to offer, component by component  ·  {tm}",
            yaxis=dict(title="USD per GPU-hour", rangemode="tozero"),
            xaxis=dict(tickangle=-28, tickfont=dict(size=10)),
            height=380, showlegend=False, hovermode="closest",
            margin=dict(l=58, r=18, t=62, b=96))

        # --- spread vs size.
        f2 = go.Figure()
        f2.add_scatter(x=lad["sizes"] / 1e6, y=lad["offer"], name="Offer",
                       mode="lines", line=dict(color=T.C["offer"], width=2),
                       hovertemplate="offer $%{y:.3f}<extra></extra>")
        f2.add_scatter(x=lad["sizes"] / 1e6, y=lad["bid"], name="Bid",
                       mode="lines", line=dict(color=T.C["bid"], width=2),
                       fill="tonexty", fillcolor=T.band(T.C["forward"], 0.10),
                       hovertemplate="bid $%{y:.3f}<extra></extra>")
        f2.add_hline(y=mid, line=dict(color=T.C["mid"], width=2, dash="dash"),
                     annotation_text="mid", annotation_position="right",
                     annotation_font=dict(size=10, color=T.C["mid"]))
        f2.add_vline(x=req.notional_hours / 1e6,
                     line=dict(color=T.INK, width=2, dash="dot"),
                     annotation_text="this ticket", annotation_position="top",
                     annotation_font=dict(size=10, color=T.INK_SECONDARY))
        f2.update_layout(
            title="Bid-offer vs ticket size",
            xaxis=dict(title="Ticket size (M GPU-hours)", type="log"),
            yaxis=dict(title="USD per GPU-hour", rangemode="tozero"),
            height=380, hovermode="x unified")

        # --- the distribution the risk charge is defending against.
        f3 = go.Figure()
        f3.add_histogram(
            x=q["strip_dist"], nbinsx=70, name="Realised strip average",
            marker=dict(color=T.band(T.C["spot"], 0.5),
                        line=dict(color=T.C["spot"], width=1)),
            hovertemplate="$%{x:.2f}: %{y} paths<extra></extra>", showlegend=False)
        var_q = float(np.quantile(q["strip_dist"], 1 - ch.cvar_alpha))
        for x, col, lab in ((mid, T.C["mid"], "mid"),
                            (q["offer"], T.C["offer"], "offer"),
                            (q["bid"], T.C["bid"], "bid")):
            f3.add_vline(x=x, line=dict(color=col, width=2, dash="dot"),
                         annotation_text=lab, annotation_position="top",
                         annotation_font=dict(size=10, color=col))
        f3.add_vrect(
            x0=float(q["strip_dist"].min()), x1=var_q,
            fillcolor=T.band(T.BAD, 0.16), line_width=0, layer="below",
            annotation_text=f"{100 * (1 - ch.cvar_alpha):.1f}% tail · "
                            f"CVaR ${q['cvar_sell']:.2f}",
            annotation_position="bottom left",
            annotation_font=dict(size=10, color=T.BAD))
        f3.update_layout(
            title="What the risk charge is defending against: realised strip average",
            xaxis=dict(title="USD per GPU-hour"),
            yaxis=dict(title="paths"),
            height=330, hovermode="closest", bargap=0.02,
            margin=dict(l=58, r=18, t=86, b=44))
        return stats, sheet, f1, f2, f3
