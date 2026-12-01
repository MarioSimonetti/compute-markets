r"""The single source of truth for every model parameter in the dashboard.

Each parameter is declared **once**, here, and rendered on exactly one tab --
its "home" -- but may be *read* by any tab's callback.  Dash keeps every tab's
children in the layout, so a control rendered on the cost tab is addressable
from the forward-curve tab's callback.

That design choice is what makes the dashboard a model *stack* rather than nine
disconnected toys: raise the GPU capex slider on the cost tab and the cost
floor, the structural clearing price, the forward curve, the swing value, the
CVA and the quote all move, because they are all downstream of the same number.
Being able to walk that chain live, in one direction, is the whole point.
"""

from __future__ import annotations

from .controls import Ctl

# ---------------------------------------------------------------- cost stack
COST = [
    Ctl("cost.gpu_capex", "Accelerator capex", 5_000, 60_000, 500, 35_000,
        "USD/GPU", "Landed cost of one accelerator, including its server share. "
        "An 8-GPU HGX H100 system is quoted around $285k, so $35.6k per GPU "
        "once NVLink and networking are in; a bare card is $25-31k."),
    Ctl("cost.gpu_life", "Economic life", 2, 8, 0.25, 6.0, "years",
        "Years before the unit is retired or repriced as legacy. Six is what "
        "Alphabet, Oracle and CoreWeave disclose; Burry argues for three, and "
        "that argument is one drag of this slider."),
    Ctl("cost.wacc", "Cost of capital", 0.03, 0.35, 0.005, 0.13, "/yr",
        "Drives the capital recovery factor. CoreWeave's GPU term loans price "
        "around 9.4% dollar-weighted and its unsecured paper near 18%, so a "
        "70/30 structure blends to roughly 13%."),
    Ctl("cost.utilisation", "Billable utilisation", 0.40, 1.00, 0.01, 0.85,
        "fraction", "Fixed costs spread over hours actually sold -- the most "
        "violent input in the stack. Meta's Research SuperCluster reports "
        "83-85%; typical enterprise Kubernetes GPU fleets report far less."),
    Ctl("cost.gpu_power_w", "Board power", 300, 1_600, 25, 700, "W",
        "H100 SXM board power. A B200 is nearer 1,000 W."),
    Ctl("cost.pue", "PUE", 1.02, 2.20, 0.01, 1.20, "x",
        "Facility overhead on every IT watt. Uptime's 2026 industry average is "
        "1.52 and has barely moved in seven years, but new builds report 1.3 "
        "or lower and Goldman's AI-datacentre baseline assumes 1.2."),
    Ctl("cost.power_price", "Power price", 15, 250, 5, 65, "USD/MWh",
        "The link to energy markets, and the one input with a liquid curve. "
        "EIA industrial average is ~$87/MWh; an ERCOT sleeved PPA is $45-58; "
        "LevelTen's North American solar PPA index is ~$64."),
    Ctl("cost.om_rate", "O&M", 0.0, 0.18, 0.005, 0.04, "frac capex/yr",
        "Data-centre maintenance benchmarks run 1.8-4% of capex a year, with "
        "critical-equipment contracts alone quoted at 5-8% of that equipment."),
    Ctl("cost.dc_capex", "Facility capex", 0, 25_000, 500, 12_500, "USD/GPU",
        "Shell, power, cooling and network, per accelerator. Goldman puts "
        "next-generation AI facilities at $15-20M per MW; at 0.84 kW of grid "
        "draw per GPU that is $12.6k. JLL's shell-only $11.3M/MW gives $9.5k."),
    Ctl("cost.dc_life", "Facility life", 5, 25, 1, 15, "years",
        "Power and cooling plant stays productive 10-15 years, which is what "
        "this capex is mostly made of. Microsoft is extending the *shell* to "
        "25 years from FY27."),
]

# --------------------------------------------------------- market structure
STRUCT = [
    Ctl("struct.capacity0", "Installed fleet", 0.5, 30, 0.1, 11.0, "M GPU",
        "Epoch AI counts ~4M Hopper and ~3M Blackwell shipped through October "
        "2025, matching NVIDIA's own statement; 2026 adds roughly 6.5M units "
        "across all vendors, against ~18%/yr retirement."),
    Ctl("struct.demand0", "Demand at ref price", 0.5, 30, 0.1, 10.1, "M GPU",
        "Set so utilisation starts at 0.92 -- the market is physically tight: "
        "HBM is allocated out through 2026 and CoWoS is booked past mid-2027."),
    Ctl("struct.demand_cagr", "Demand growth (initial)", -0.20, 1.20, 0.01, 0.42,
        "/yr", "Not taken from a demand forecast -- those range from 2.4x to "
        "30x a year. Identified off the supply side instead: net fleet growth "
        "is 6.5/11.0 - 0.18 = 0.41/yr and the rental index has been "
        "range-bound for 2.5 years, so demand must be growing at about that."),
    Ctl("struct.demand_growth_terminal", "Demand growth (terminal)", -0.10, 0.50,
        0.01, 0.15, "/yr", "What growth decays toward once adoption matures. "
        "Counterpoint has the AI-ASIC market compounding at 34% to 2027; this "
        "is the slower world on the far side of that."),
    Ctl("struct.demand_growth_halflife", "Growth decay half-life", 0.25, 8.0,
        0.25, 2.0, "years",
        "The assumption the market disagrees about most, and the one that "
        "carries the most risk premium. Nothing observable pins it."),
    Ctl("struct.demand_elasticity", "Demand price elasticity", 0.0, 2.0, 0.05,
        0.35, "", "Price response that damps a scarcity spike. Short-run only: "
        "within a quarter the workloads are already committed."),
    Ctl("struct.pipeline", "Baseline additions", 0.0, 16.0, 0.1, 6.5, "M GPU/yr",
        "The 2026 shipment run-rate: ~6.5M data-centre AI accelerators across "
        "NVIDIA, AMD, Intel and hyperscaler custom silicon."),
    Ctl("struct.pipeline_cap", "Supply-chain ceiling", 0.5, 30.0, 0.5, 14.0,
        "M GPU/yr", "HBM and advanced packaging cap how fast anyone can build. "
        "The four largest designers took over 90% of global CoWoS and HBM in "
        "2025; an upside 2027 model implies ~34M units of all silicon types. "
        "This slider is the single most consequential number in the model."),
    Ctl("struct.invest_elasticity", "Investment response", 0.0, 5.0, 0.1, 1.4,
        "", "Additions per unit of margin over cost. At the calibrated "
        "defaults the supply-chain ceiling binds first, so this saturates "
        "above ~1.4 -- raising it changes nothing until the ceiling lifts."),
    Ctl("struct.build_lag_months", "Build lag", 0, 36, 1, 18, "months",
        "Order to energised. JLL puts a 50 MW facility at ~18 months and "
        "hyperscale builds at 18-24; GPU servers themselves ship in weeks, so "
        "the lag is concrete and switchgear, not silicon."),
    Ctl("struct.obsolescence", "Obsolescence", 0.0, 0.60, 0.01, 0.18, "/yr",
        "Effective fleet decay -- set by the next generation, not by wear. "
        "1/5.5 years, matching the server lives hyperscalers disclose "
        "(Alphabet 6, Oracle 6, Meta 5.5, Amazon 5)."),
    Ctl("struct.scarcity_alpha", "Scarcity rent scale", 0.0, 2.0, 0.05, 1.10,
        "", "The one parameter fitted to market rather than built bottom-up: "
        "solved so the structural clearing price reproduces the observed "
        "index at $3.05. Everything else in this tab is independent."),
    Ctl("struct.scarcity_beta", "Scarcity convexity", 0.5, 3.0, 0.05, 1.60,
        "", "Borrowed from power-market supply stacks. Judgement, not fitted."),
    Ctl("struct.util_threshold", "Rent threshold", 0.40, 0.99, 0.01, 0.85,
        "utilisation", "Below this there is slack and price sits at cost. "
        "0.85 is the ~15% reserve margin at which power markets start pricing "
        "scarcity."),
]

# ---------------------------------------------------------- spot dynamics
SPOT = [
    Ctl("spot.s0", "Spot now", 0.30, 8.0, 0.05, 3.05, "USD/GPU-hr",
        "Silicon Data's H100 rental index (SDH100RT, neo-cloud) printed $3.04 "
        "on 30 November 2026, inside a $2.93-3.13 range for the month."),
    Ctl("spot.kappa", "Mean reversion", 0.1, 8.0, 0.1, 1.4, "/yr",
        "Speed a dislocation is arbitraged away by reallocating workloads. "
        "A ~6-month half-life: on-demand reallocates in days, but the level "
        "that matters re-anchors only as 1-year reserved contracts roll."),
    Ctl("spot.sigma", "Diffusive vol", 0.05, 1.50, 0.05, 0.40, "/yr",
        "Set so total 1-year log-vol comes out at 0.31. The published index "
        "realises 0.20, but it is heavily smoothed (lag-1 autocorrelation of "
        "daily returns is -0.33); the unsmoothed hyperscaler series realises "
        "0.31 and that is the number used."),
    Ctl("spot.jump_intensity", "Shock frequency", 0.0, 6.0, 0.1, 2.0, "/yr",
        "Model launches, export controls, cluster outages. 2023-2026 supplies "
        "roughly two named repricing events a year -- AWS cutting H100 ~30% in "
        "June 2025, a documented +10% index spike, each export-control round."),
    Ctl("spot.jump_mean", "Mean jump", -0.40, 0.40, 0.01, -0.06, "log",
        "Slightly negative: the documented down-moves are larger than the up."),
    Ctl("spot.jump_vol", "Jump dispersion", 0.0, 0.80, 0.01, 0.20, "log"),
    Ctl("spot.obs_intensity", "Generation frequency", 0.0, 3.0, 0.1, 1.00, "/yr",
        "How often a new accelerator generation ships. NVIDIA is now on an "
        "annual cadence: Hopper 2022, Blackwell 2024, Blackwell Ultra 2025, "
        "Vera Rubin shipping November 2026."),
    Ctl("spot.obs_depth", "Generation step-down", 0.0, 0.50, 0.01, 0.15, "frac",
        "One-sided loss of level on legacy capacity -- never fold this into "
        "volatility, the real risk is strictly downward. A100 rents eroded "
        "~15-18%/yr on the Ornn index, and a vendor retention curve puts the "
        "A100 at 95/85/70/55/40% of launch value in years one to five."),
]

ENGINE = [
    Ctl("engine.n_paths", "Monte Carlo paths", 1_000, 24_000, 1_000, 6_000, "",
        "", live=False),
    Ctl("engine.horizon_months", "Horizon", 12, 60, 3, 36, "months", "",
        live=False),
]

# ------------------------------------------------------------ forward curve
CURVE = [
    Ctl("curve.sharpe", "Market price of risk", -0.50, 1.00, 0.05, 0.35,
        "Sharpe", "Positive means capacity owners dominate hedging flow and "
        "sell forward below expected spot. 0.35 is the commodity futures "
        "Sharpe ratio measured over 1959-2004 (0.40) and 1871-2018 (0.36)."),
    Ctl("curve.deflation", "Cost deflation", 0.0, 0.50, 0.01, 0.30, "/yr",
        "Annual decline in cost per unit of delivered compute. Epoch AI puts "
        "hardware performance per dollar at +30%/yr for leading data-centre "
        "GPUs, and +49%/yr purchase-weighted since 2023."),
    Ctl("curve.buyer_wacc_spread", "Buyer capital premium", 0.0, 0.25, 0.01,
        0.10, "/yr", "How much dearer the buyer's capital is than an "
        "operator's. Unsecured AI-infrastructure paper has traded near 18% "
        "against secured GPU loans at 7-9%."),
    Ctl("curve.buyer_utilisation", "Buyer utilisation", 0.20, 1.00, 0.05, 0.50,
        "fraction", "A single buyer cannot pool demand the way an operator "
        "can -- this is why renting beats building. Surveys put 81-86% of "
        "enterprises running AI workloads at 50% utilisation or less."),
    Ctl("curve.buyer_build_lag", "Self-build lead time", 0.0, 3.0, 0.25, 1.50,
        "years", "The same ~18-month facility build the operator faces, which "
        "is why the self-build ceiling does not bind at the front of the "
        "curve: there is nothing to build into for six quarters."),
]

#: The delivery window is a *deal term*, not a curve-construction parameter, so
#: it is owned by the quote tab.  The forward-curve tab reads it to highlight
#: the strip.
DELIVERY = [
    Ctl("curve.strip_t1", "Delivery start", 0.0, 4.0, 0.25, 0.25, "years"),
    Ctl("curve.strip_t2", "Delivery end", 0.25, 5.0, 0.25, 1.25, "years"),
]

# ------------------------------------------------------------------- credit
CREDIT = [
    Ctl("credit.hazard0", "Base hazard rate", 0.001, 0.50, 0.001, 0.035, "/yr",
        "No CDS curve exists on a Series-B lab; this is judgement, exposed. "
        "The anchor is Moody's Q1-2026 forward-looking 1-year PD for US "
        "high-yield, 3.2%. S&P's 1981-2024 one-year averages are 0.08% "
        "investment grade, 2.93% single-B and 26.1% CCC/C."),
    Ctl("credit.wrong_way", "Wrong-way elasticity", 0.0, 4.0, 0.1, 1.5, "",
        "Sensitivity of default intensity to the compute price. Zero is the "
        "independence assumption. Nothing observable pins this -- it is the "
        "assumption this tab exists to stress."),
    Ctl("credit.frailty_vol", "Credit dispersion", 0.0, 1.20, 0.05, 0.45),
    Ctl("credit.recovery", "Recovery", 0.0, 0.80, 0.05, 0.40, "fraction",
        "An unsecured trade claim. Moody's ultimate-recovery data puts senior "
        "unsecured bonds at 38%, and 40% is the standard CDS convention."),
    Ctl("credit.rate", "Discount rate", 0.0, 0.12, 0.005, 0.040, "/yr",
        "SOFR, as implied by 2026 GPU-loan pricing: SOFR+225bp printed at "
        "~5.9% and SOFR+325bp at 7-7.5%."),
    Ctl("credit.collateral_threshold", "CSA threshold", 0.0, 8.0, 0.25, 8.0,
        "USD/GPU-hr", "Exposure above this is collateralised. At the maximum "
        "the trade is uncollateralised."),
]
#: Slider value at which the CSA threshold means "no collateral agreement".
CSA_UNCOLLATERALISED = 8.0

# --------------------------------------------------------- structured deal
# The swing panel is the one place where a drag is not worth it: a full
# backward induction plus the flexibility sweep runs ~200 ms, and a request per
# pixel of slider travel makes the whole app feel slower than a clean redraw on
# release.  These therefore use `live=False`.
SWING = [
    Ctl("swing.strike", "Strike", 0.50, 5.0, 0.05, 2.55, "USD/GPU-hr",
        "Defaults to the money on the one-year strip, so the panel's "
        "opening read is pure optionality.", live=False),
    Ctl("swing.q_min", "Min offtake / period", 0.0, 1.50, 0.05, 0.0, "x nominal",
        live=False),
    Ctl("swing.q_max", "Max offtake / period", 0.10, 2.00, 0.05, 1.30,
        "x nominal", "Set equal to the minimum and the contract is a forward.",
        live=False),
    Ctl("swing.total_min", "Take-or-pay minimum", 0.0, 1.50, 0.05, 0.70,
        "x nominal", "Shortfall below this is paid at the strike, with no "
        "compute received.", live=False),
    Ctl("swing.total_max", "Contract maximum", 0.20, 2.00, 0.05, 1.00,
        "x nominal", live=False),
    Ctl("swing.n_periods", "Decision periods", 4, 24, 1, 12, "", "", live=False),
    Ctl("swing.resolution", "Lattice resolution", 3, 10, 1, 5, "",
        "Offtake quanta per maximum draw. The lattice is exact at any "
        "resolution -- this trades run time for policy granularity.", live=False),
]

# -------------------------------------------------------------- quote policy
QUOTE = [
    Ctl("quote.notional_mhours", "Ticket size", 0.1, 20.0, 0.1, 2.0,
        "M GPU-hours"),
    Ctl("quote.risk_aversion", "Risk aversion", 0.0, 0.50, 0.01, 0.12,
        "per unit CVaR", "Charge per unit of warehoused tail risk."),
    Ctl("quote.cvar_alpha", "CVaR level", 0.90, 0.999, 0.005, 0.975, ""),
    Ctl("quote.funding_spread", "Funding spread", 0.0, 0.08, 0.0025, 0.015,
        "/yr"),
    Ctl("quote.adv_khours", "Observable daily volume", 10, 5_000, 10, 500,
        "k GPU-hr/day", "Thin by construction -- this is a market without "
        "listed liquidity yet."),
    Ctl("quote.impact_coef", "Impact coefficient", 0.0, 0.50, 0.01, 0.08,
        "USD/GPU-hr"),
    Ctl("quote.risk_limit_mhours", "Book risk limit", 0.5, 40.0, 0.5, 5.0,
        "M GPU-hours"),
    Ctl("quote.reserve_z", "Model reserve", 0.0, 3.0, 0.25, 0.75, "sigma",
        "Sigmas of the parameter ensemble held back as reserve."),
]

# ---------------------------------------------------------------- model risk
UQ = [
    Ctl("uq.prior_width", "Prior width", 0.25, 2.50, 0.25, 1.0, "x",
        "Scales every prior range at once. The honest setting depends on how "
        "much spot history you believe."),
    Ctl("uq.n_draws", "Parameter draws", 16, 256, 16, 64, "",
        "Snapped up to a power of two: a Sobol sequence only has its balance "
        "property at 2^m, and an arbitrary prefix forfeits the convergence "
        "advantage it was chosen for.", live=False),
    Ctl("uq.n_paths", "Paths per draw", 500, 4_000, 250, 1_500, "", "",
        live=False),
]


def keys(*groups: list[Ctl]) -> list[str]:
    """Flatten groups of controls into an ordered key list for a callback."""
    return [c.key for g in groups for c in g]


ALL_GROUPS = [COST, STRUCT, SPOT, ENGINE, CURVE, DELIVERY, CREDIT,
              SWING, QUOTE, UQ]
ALL_KEYS = keys(*ALL_GROUPS)
#: Keys that feed the shared market solve -- the common upstream of every tab.
CORE_KEYS = keys(COST, STRUCT, SPOT, ENGINE, CURVE, DELIVERY)
