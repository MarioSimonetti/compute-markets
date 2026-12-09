r"""Every model parameter, declared once, with its evidence tier attached.

This is the single source of truth the front end reads at start-up: the API
hands over the schema, the UI renders whatever is in it, and no parameter is
hard-coded in JavaScript.  Adding a slider is a one-line change here.

Two fields exist for the interview rather than for the model:

``tier``
    Where the default comes from -- ``measured`` (read off a published series or
    filing), ``derived`` (arithmetic on measured quantities), ``fitted`` (solved
    so the model reproduces an observed price) or ``judgement`` (nothing
    observable pins it).  The UI colours the control by tier, so a viewer can
    see at a glance which numbers are evidence and which are opinion.  Only two
    parameters in the whole stack are fitted.

``views``
    Which screen puts the control on its rail.  A parameter has one home but is
    read by every endpoint; the full set is always reachable from the parameter
    drawer.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True, slots=True)
class Param:
    """One model parameter."""

    key: str
    label: str
    lo: float
    hi: float
    step: float
    default: float
    unit: str = ""
    tier: str = "judgement"
    group: str = ""
    note: str = ""
    views: tuple[str, ...] = ()

    @property
    def decimals(self) -> int:
        """Decimal places implied by the step -- used to stabilise cache keys."""
        s = f"{self.step:.10f}".rstrip("0")
        return len(s.split(".")[1]) if "." in s else 0


P = Param

PARAMS: list[Param] = [
    # ------------------------------------------------------------ cost floor
    P("cost.gpu_capex", "Accelerator capex", 5_000, 60_000, 500, 35_000,
      "USD/GPU", "derived", "Cost floor",
      "8-GPU HGX H100 ~$285k, so $35.6k per GPU with server, NVLink and "
      "networking. A bare card is $25-31k.", ("thesis", "markets")),
    P("cost.gpu_life", "Economic life", 2, 8, 0.25, 6.0, "years", "measured",
      "Cost floor",
      "The life hyperscalers disclose: Alphabet 6, Oracle 6, Meta 5.5, "
      "Amazon 5. Burry argues for three, and that argument is one drag.",
      ("markets",)),
    P("cost.wacc", "Cost of capital", 0.03, 0.35, 0.005, 0.13, "/yr",
      "derived", "Cost floor",
      "CoreWeave GPU term loans ~9.4% dollar-weighted, unsecured paper near "
      "18%; a 70/30 structure blends to ~13%.", ("thesis", "markets")),
    P("cost.utilisation", "Billable utilisation", 0.40, 1.00, 0.01, 0.85,
      "fraction", "measured", "Cost floor",
      "Fixed costs spread over hours actually sold -- the most violent input "
      "in the stack. Meta's Research SuperCluster reports 83-85%.",
      ("thesis", "markets")),
    P("cost.gpu_power_w", "Board power", 300, 1_600, 25, 700, "W", "measured",
      "Cost floor", "H100 SXM board power. A B200 is nearer 1,000 W."),
    P("cost.pue", "PUE", 1.02, 2.20, 0.01, 1.20, "x", "measured", "Cost floor",
      "Uptime's 2026 industry average is 1.52; new builds report 1.3 or "
      "lower and Goldman's AI-datacentre baseline assumes 1.2."),
    P("cost.power_price", "Power price", 15, 250, 5, 65, "USD/MWh", "measured",
      "Cost floor",
      "The one input with a liquid curve. EIA industrial average ~$87/MWh, "
      "ERCOT sleeved PPA $45-58, LevelTen solar index ~$64."),
    P("cost.om_rate", "O&M", 0.0, 0.18, 0.005, 0.04, "frac capex/yr",
      "measured", "Cost floor",
      "Data-centre maintenance benchmarks run 1.8-4% of capex a year."),
    P("cost.dc_capex", "Facility capex", 0, 25_000, 500, 12_500, "USD/GPU",
      "derived", "Cost floor",
      "Goldman: $15-20M per MW for next-generation AI facilities. At 0.84 kW "
      "of grid draw per GPU that is $12.6k; JLL shell-only gives $9.5k."),
    P("cost.dc_life", "Facility life", 5, 25, 1, 15, "years", "measured",
      "Cost floor",
      "Power and cooling plant stays productive 10-15 years, and that is "
      "what this capex mostly is."),

    # ------------------------------------------------------ market structure
    P("struct.capacity0", "Installed fleet", 0.5, 30, 0.1, 11.0, "M GPU",
      "derived", "Supply & demand",
      "Epoch AI counts ~4M Hopper and ~3M Blackwell shipped through October "
      "2025, matching NVIDIA's own statement."),
    P("struct.demand0", "Demand at ref price", 0.5, 30, 0.1, 10.1, "M GPU",
      "derived", "Supply & demand",
      "Set so utilisation starts at 0.92 -- physically tight: HBM is "
      "allocated out through 2026, CoWoS booked past mid-2027."),
    P("struct.demand_cagr", "Demand growth (initial)", -0.20, 1.20, 0.01, 0.42,
      "/yr", "derived", "Supply & demand",
      "Not a demand forecast -- those span 2.4x to 30x a year. Identified off "
      "supply: net fleet growth 6.5/11.0 - 0.18 = 0.41/yr, and the index has "
      "been range-bound for 2.5 years, so demand grows at about that.",
      ("thesis", "curve")),
    P("struct.demand_growth_terminal", "Demand growth (terminal)", -0.10, 0.50,
      0.01, 0.15, "/yr", "judgement", "Supply & demand",
      "What growth decays toward once adoption matures."),
    P("struct.demand_growth_halflife", "Growth decay half-life", 0.25, 8.0,
      0.25, 2.0, "years", "judgement", "Supply & demand",
      "The assumption the market disagrees about most, and the one that "
      "carries the most risk premium. Nothing observable pins it.",
      ("curve", "risk")),
    P("struct.demand_elasticity", "Demand price elasticity", 0.0, 2.0, 0.05,
      0.35, "", "judgement", "Supply & demand",
      "Short-run only: within a quarter the workloads are already committed."),
    P("struct.pipeline", "Baseline additions", 0.0, 16.0, 0.1, 6.5, "M GPU/yr",
      "measured", "Supply & demand",
      "The 2026 shipment run-rate across NVIDIA, AMD, Intel and hyperscaler "
      "custom silicon."),
    P("struct.pipeline_cap", "Supply-chain ceiling", 0.5, 30.0, 0.5, 14.0,
      "M GPU/yr", "judgement", "Supply & demand",
      "HBM and advanced packaging cap how fast anyone can build. The four "
      "largest designers took over 90% of global CoWoS and HBM in 2025. This "
      "is the single most consequential number in the model.",
      ("thesis", "curve", "risk")),
    P("struct.invest_elasticity", "Investment response", 0.0, 5.0, 0.1, 1.4,
      "", "judgement", "Supply & demand",
      "Additions per unit of margin over cost. At the calibrated defaults the "
      "supply ceiling binds first, so this saturates above ~1.4."),
    P("struct.build_lag_months", "Build lag", 0, 36, 1, 18, "months",
      "measured", "Supply & demand",
      "Order to energised. JLL puts a 50 MW facility at ~18 months. GPU "
      "servers ship in weeks -- the lag is concrete and switchgear."),
    P("struct.obsolescence", "Obsolescence", 0.0, 0.60, 0.01, 0.18, "/yr",
      "derived", "Supply & demand",
      "1/5.5 years, matching the server lives hyperscalers disclose."),
    P("struct.scarcity_alpha", "Scarcity rent scale", 0.0, 2.0, 0.05, 1.10,
      "", "fitted", "Supply & demand",
      "The ONE parameter fitted to price: solved so the structural clearing "
      "price reproduces the observed index at $3.05. One degree of freedom, "
      "on one observable.", ("curve",)),
    P("struct.scarcity_beta", "Scarcity convexity", 0.5, 3.0, 0.05, 1.60,
      "", "judgement", "Supply & demand",
      "Borrowed from power-market supply stacks. The difference between a "
      "market that grinds and one that spikes."),
    P("struct.util_threshold", "Rent threshold", 0.40, 0.99, 0.01, 0.85,
      "utilisation", "judgement", "Supply & demand",
      "Below this there is slack and price sits at cost. 0.85 is the ~15% "
      "reserve margin at which power markets start pricing scarcity."),

    # -------------------------------------------------------- spot dynamics
    P("spot.s0", "Spot now", 0.30, 8.0, 0.05, 3.05, "USD/GPU-hr", "measured",
      "Spot dynamics",
      "Silicon Data's H100 rental index printed $3.04 on 30 November 2026, "
      "inside a $2.93-3.13 range for the month.",
      ("markets",)),
    P("spot.kappa", "Mean reversion", 0.1, 8.0, 0.1, 1.4, "/yr", "judgement",
      "Spot dynamics",
      "~6-month half-life. On-demand reallocates in days, but the level that "
      "matters re-anchors only as 1-year reserved contracts roll.",
      ("curve",)),
    P("spot.sigma", "Diffusive vol", 0.05, 1.50, 0.05, 0.40, "/yr", "derived",
      "Spot dynamics",
      "Set so total 1-year log-vol is 0.31. The published index realises 0.20 "
      "but is heavily smoothed (lag-1 autocorrelation -0.33); the unsmoothed "
      "hyperscaler series realises 0.31.", ("curve",)),
    P("spot.jump_intensity", "Shock frequency", 0.0, 6.0, 0.1, 2.0, "/yr",
      "derived", "Spot dynamics",
      "2023-2026 supplies ~two named repricing events a year: AWS cutting "
      "H100 ~30% in June 2025, a documented +10% spike, export-control rounds."),
    P("spot.jump_mean", "Mean jump", -0.40, 0.40, 0.01, -0.06, "log",
      "judgement", "Spot dynamics",
      "Slightly negative: the documented down-moves are larger than the up."),
    P("spot.jump_vol", "Jump dispersion", 0.0, 0.80, 0.01, 0.20, "log",
      "judgement", "Spot dynamics"),
    P("spot.obs_intensity", "Generation frequency", 0.0, 3.0, 0.1, 1.00, "/yr",
      "measured", "Spot dynamics",
      "NVIDIA is on an annual cadence: Hopper 2022, Blackwell 2024, Blackwell "
      "Ultra 2025, Vera Rubin shipping November 2026.",
      ("markets",)),
    P("spot.obs_depth", "Generation step-down", 0.0, 0.50, 0.01, 0.15, "frac",
      "measured", "Spot dynamics",
      "One-sided loss of level on legacy capacity -- never fold this into "
      "volatility, the real risk is strictly downward. A100 rents eroded "
      "~15-18%/yr, and the four traded chip curves imply more.",
      ("curve", "markets")),

    # ------------------------------------------------------- forward curve
    P("curve.sharpe", "Market price of risk", -0.50, 1.00, 0.05, 0.35,
      "Sharpe", "measured", "Forward curve",
      "Positive means capacity owners dominate hedging flow and sell forward "
      "below expected spot. 0.35 is the measured commodity futures Sharpe "
      "ratio: 0.40 over 1959-2004, 0.36 over 1871-2018.", ("curve", "markets")),
    P("curve.deflation", "Cost deflation", 0.0, 0.50, 0.01, 0.30, "/yr",
      "measured", "Forward curve",
      "Epoch AI: hardware performance per dollar improves ~30%/yr for leading "
      "data-centre GPUs; purchase-weighted since 2023 it is 49%/yr.",
      ("thesis", "curve", "markets")),
    P("curve.buyer_wacc_spread", "Buyer capital premium", 0.0, 0.25, 0.01,
      0.10, "/yr", "derived", "Forward curve",
      "Unsecured AI-infrastructure paper near 18% against secured GPU loans "
      "at 7-9%."),
    P("curve.buyer_utilisation", "Buyer utilisation", 0.20, 1.00, 0.05, 0.50,
      "fraction", "measured", "Forward curve",
      "A single buyer cannot pool demand the way an operator can -- this is "
      "why renting beats building. 81-86% of enterprises run AI workloads at "
      "50% utilisation or less.", ("curve",)),
    P("curve.buyer_build_lag", "Self-build lead time", 0.0, 3.0, 0.25, 1.50,
      "years", "measured", "Forward curve",
      "The same ~18-month facility build the operator faces, which is why the "
      "ceiling does not bind at the front: there is nothing to build into for "
      "six quarters.", ("curve",)),

    # ----------------------------------------------------- delivery window
    P("curve.strip_t1", "Delivery start", 0.0, 4.0, 0.25, 0.25, "years",
      "measured", "Delivery window",
      "A deal term, not a model parameter. Compute trades as a strip, so the "
      "tradeable object is the average forward over the window.",
      ("curve", "quote")),
    P("curve.strip_t2", "Delivery end", 0.25, 5.0, 0.25, 1.25, "years",
      "measured", "Delivery window", "", ("curve", "quote")),

    # ------------------------------------------------------------- credit
    P("credit.hazard0", "Base hazard rate", 0.001, 0.50, 0.001, 0.035, "/yr",
      "measured", "Credit",
      "No CDS curve exists on a Series-B lab. The anchor is Moody's Q1-2026 "
      "forward-looking 1-year PD for US high-yield, 3.2%.", ("quote",)),
    P("credit.wrong_way", "Wrong-way elasticity", 0.0, 4.0, 0.1, 1.5, "",
      "judgement", "Credit",
      "Sensitivity of default intensity to the compute price. Zero IS the "
      "independence assumption. Nothing observable pins this -- it is the "
      "assumption this panel exists to stress.", ("quote",)),
    P("credit.frailty_vol", "Credit dispersion", 0.0, 1.20, 0.05, 0.45, "",
      "judgement", "Credit"),
    P("credit.recovery", "Recovery", 0.0, 0.80, 0.05, 0.40, "fraction",
      "measured", "Credit",
      "An unsecured trade claim. Moody's ultimate-recovery data puts senior "
      "unsecured bonds at 38%; 40% is the CDS convention.", ("quote",)),
    P("credit.rate", "Discount rate", 0.0, 0.12, 0.005, 0.040, "/yr",
      "derived", "Credit",
      "SOFR implied by 2026 GPU-loan pricing: SOFR+225bp printed ~5.9%, "
      "SOFR+325bp at 7-7.5%."),
    P("credit.collateral_threshold", "CSA threshold", 0.0, 8.0, 0.25, 8.0,
      "USD/GPU-hr", "judgement", "Credit",
      "Exposure above this is collateralised; at the maximum the trade is "
      "uncollateralised. Margin period of risk is NOT modelled, so the "
      "mitigation shown is optimistic.", ("quote",)),

    # ------------------------------------------------- chip cross-section
    # The base cost stack above *is* the H100, so only the other three
    # generations need declaring.  Capex, board power and own obsolescence are
    # the only per-chip inputs: cost of capital, PUE, power price, O&M and
    # utilisation belong to the operator rather than to the silicon, and are
    # shared on purpose.
    P("chip.h200_capex", "H200 capex", 10_000, 120_000, 1_000, 40_000,
      "USD/GPU", "judgement", "Chip cross-section",
      "Same die as the H100 with HBM3e, and it has traded at a modest premium. "
      "No public invoice pins it, which is why it is on a slider.",
      ("markets",)),
    P("chip.h200_power", "H200 board power", 300, 2_000, 50, 700, "W",
      "measured", "Chip cross-section", "SXM board power, as the H100.",
      ("markets",)),
    P("chip.b200_capex", "B200 capex", 10_000, 200_000, 1_000, 70_000,
      "USD/GPU", "judgement", "Chip cross-section",
      "An 8-GPU HGX B200 system has been quoted around half a million dollars, "
      "which is roughly $65-70k a GPU once networking is in.",
      ("markets",)),
    P("chip.b200_power", "B200 board power", 300, 2_000, 50, 1_000, "W",
      "measured", "Chip cross-section", "~1 kW per Blackwell board.",
      ("markets",)),
    P("chip.b300_capex", "B300 capex", 10_000, 250_000, 1_000, 85_000,
      "USD/GPU", "judgement", "Chip cross-section",
      "Blackwell Ultra: more HBM and a higher TDP again. The traded curve is "
      "the better evidence here -- this input exists so the panel can say what "
      "the market implies it would have to be.",
      ("markets",)),
    P("chip.b300_power", "B300 board power", 300, 2_500, 50, 1_200, "W",
      "measured", "Chip cross-section", views=("markets",)),

    # Each generation's own obsolescence: the rate at which its clearing price
    # declines beyond what the shared cost floor and the shared scarcity cycle
    # already explain.  An H100 and a B300 do not depreciate at the same rate,
    # which is the whole reason four contracts trade rather than one, and
    # nothing published measures them separately -- so these four defaults come
    # off the traded ladders instead.
    #
    # They are a *conditional* fit and the distinction matters: each is the
    # decay that minimises that generation's own basis with the shared cycle
    # held at its derived and measured values.  The four are exactly separable,
    # because a chip's anchor is its own cost floor times the shared multiplier
    # and neither depends on any decay, so scanning them one at a time is the
    # joint minimum rather than an approximation to it.  The markets tab's
    # calibration panel then re-fits the cycle *as well*, which is a different
    # and looser question -- it is free to trade cycle against decay, and it
    # does, which is why its per-generation numbers differ from these.
    #
    # Zero for all four is still the null that makes the four curves exactly
    # parallel.  It is one drag away and two tests pin it; it is no longer the
    # default, because "assume no generational decay" was never a measurement
    # and the traded board has something to say about it.
    P("chip.h100_decay", "H100 own obsolescence", -0.10, 0.40, 0.01, 0.15,
      "/yr", "fitted", "Chip cross-section",
      "Read off the H100's own eight traded months, not assumed: the decay "
      "that minimises its basis against the ladder. Its likelihood is the "
      "flattest of the four (+8 to +22%/yr within a tenth of the optimum), "
      "because this is the generation whose level is pinned to the index.",
      ("markets",)),
    P("chip.h200_decay", "H200 own obsolescence", -0.10, 0.40, 0.01, 0.18,
      "/yr", "fitted", "Chip cross-section",
      "Same die as the H100 with faster memory, and the traded ladder puts it "
      "three points steeper -- close enough to be the same retirement path, "
      "which is the a priori expectation confirmed rather than assumed.",
      ("markets",)),
    P("chip.b200_decay", "B200 own obsolescence", -0.10, 0.40, 0.01, 0.27,
      "/yr", "fitted", "Chip cross-section",
      "The steepest of the four, by a wide margin, and the generation with a "
      "direct successor already shipping -- the textbook case. The ladder "
      "says so on its own: +23 to +30%/yr within a tenth of the optimum.",
      ("markets",)),
    P("chip.b300_decay", "B300 own obsolescence", -0.10, 0.40, 0.01, 0.09,
      "/yr", "fitted", "Chip cross-section",
      "The flattest of the four in every fit, on both books and at every "
      "prior weight. Current frontier: nothing displaces it inside the traded "
      "horizon, and the market pays for that.",
      ("markets",)),

    # --------------------------------------------------- structured (swing)
    P("swing.strike", "Strike", 0.50, 5.0, 0.05, 2.55, "USD/GPU-hr",
      "judgement", "Structured deal",
      "Defaults to the money on the one-year strip, so the opening read is "
      "pure optionality.", ("quote",)),
    P("swing.q_min", "Min offtake / period", 0.0, 1.50, 0.05, 0.0,
      "x nominal", "judgement", "Structured deal"),
    P("swing.q_max", "Max offtake / period", 0.10, 2.00, 0.05, 1.30,
      "x nominal", "judgement", "Structured deal",
      "Set equal to the minimum and the contract is a forward -- optionality "
      "collapses to zero by construction, and that identity is a test.",
      ("quote",)),
    P("swing.total_min", "Take-or-pay minimum", 0.0, 1.50, 0.05, 0.70,
      "x nominal", "judgement", "Structured deal",
      "Shortfall below this is paid at the strike, with no compute received.",
      ("quote",)),
    P("swing.total_max", "Contract maximum", 0.20, 2.00, 0.05, 1.00,
      "x nominal", "judgement", "Structured deal"),
    P("swing.n_periods", "Decision periods", 4, 24, 1, 12, "", "judgement",
      "Structured deal"),
    P("swing.resolution", "Lattice resolution", 3, 10, 1, 5, "", "judgement",
      "Structured deal",
      "Offtake quanta per maximum draw. The lattice is exact at any "
      "resolution -- this trades run time for policy granularity."),

    # -------------------------------------------------------- quote policy
    P("quote.notional_mhours", "Ticket size", 0.1, 20.0, 0.1, 2.0,
      "M GPU-hours", "judgement", "Quote policy", "", ("quote",)),
    P("quote.risk_aversion", "Risk aversion", 0.0, 0.50, 0.01, 0.12,
      "per unit CVaR", "judgement", "Quote policy",
      "Charge per unit of warehoused tail risk. There is no liquid forward to "
      "hedge in -- that is the premise of the business -- so the charge is on "
      "capital genuinely at risk to delivery.", ("quote",)),
    P("quote.cvar_alpha", "CVaR level", 0.90, 0.999, 0.005, 0.975, "",
      "judgement", "Quote policy",
      "CVaR, not VaR: a quantile says where the tail starts and nothing about "
      "how far it runs.", ("quote",)),
    P("quote.funding_spread", "Funding spread", 0.0, 0.08, 0.0025, 0.015,
      "/yr", "derived", "Quote policy"),
    P("quote.adv_khours", "Observable daily volume", 10, 5_000, 10, 500,
      "k GPU-hr/day", "judgement", "Quote policy",
      "Thin by construction -- this is a market without listed liquidity yet."),
    P("quote.impact_coef", "Impact coefficient", 0.0, 0.50, 0.01, 0.08,
      "USD/GPU-hr", "judgement", "Quote policy"),
    P("quote.risk_limit_mhours", "Book risk limit", 0.5, 40.0, 0.5, 5.0,
      "M GPU-hours", "judgement", "Quote policy"),
    P("quote.reserve_z", "Model reserve", 0.0, 3.0, 0.25, 0.75, "sigma",
      "judgement", "Quote policy",
      "Sigmas of the parameter ensemble held back as reserve. The route to a "
      "tighter spread is evidence, not optimism.", ("quote", "risk")),

    # ----------------------------------------------------------- model risk
    P("uq.prior_width", "Prior width", 0.25, 2.50, 0.25, 1.0, "x",
      "judgement", "Model risk",
      "Scales every prior range at once. The honest setting depends on how "
      "much spot history you believe.", ("risk",)),
    P("uq.n_draws", "Parameter draws", 16, 256, 16, 64, "", "judgement",
      "Model risk",
      "Snapped up to a power of two: a Sobol sequence only has its balance "
      "property at 2^m.", ("risk",)),
    P("uq.n_paths", "Paths per draw", 500, 4_000, 250, 1_500, "", "judgement",
      "Model risk"),

    # -------------------------------------------- monte carlo (standalone GBM)
    # Self-contained on purpose: nothing above reads these and they read
    # nothing above, so the tab is a modelling exhibit in its own right.  Spot
    # and volatility merely default to numbers the rest of the app uses.
    P("mc.s0", "Initial price S0", 0.30, 8.0, 0.05, 3.05, "USD/GPU-hr",
      "measured", "GBM model",
      "Defaults to the same H100 index print the rest of the dashboard uses.",
      ("mc",)),
    P("mc.mu", "Drift mu", -0.50, 1.00, 0.01, 0.0, "/yr", "judgement",
      "GBM model",
      "Mean growth rate of the price: E[S_T] = S0 exp(mu T). Under a "
      "risk-neutral measure this would be the funding rate, not a view.",
      ("mc",)),
    P("mc.sigma", "Volatility sigma", 0.01, 1.50, 0.01, 0.31, "/yr", "derived",
      "GBM model",
      "Defaults to the 0.31 one-year log-vol the structural model produces. "
      "Constant for all time and all price levels -- the model's central "
      "simplification.", ("mc",)),
    P("mc.horizon", "Horizon T", 0.25, 5.0, 0.25, 1.0, "years", "judgement",
      "Simulation", "", ("mc",)),
    P("mc.n_paths", "Paths N", 500, 50_000, 500, 10_000, "", "judgement",
      "Simulation",
      "Standard error falls as 1/sqrt(N): 4x the paths for half the error.",
      ("mc",)),
    P("mc.n_steps", "Time steps", 4, 365, 1, 52, "", "judgement", "Simulation",
      "Exact log-step scheme, so this changes how finely each path is "
      "observed, not the accuracy of the terminal distribution.", ("mc",)),
    P("mc.seed", "Random seed", 0, 9_999, 1, 42, "", "judgement", "Simulation",
      "Same seed, same paths. Change it to see sampling error move.", ("mc",)),

    # ------------------------------------------- annex (the cover-letter model)
    # Self-contained, like the Monte Carlo tab: nothing above reads these and
    # they read nothing above.  Defaults are the annex's own illustrative
    # inputs, so the screen reproduces the figures in the letter.
    P("annex.capex", "Capital cost C0", 5_000, 60_000, 500, 35_000, "USD/GPU",
      "measured", "Full-cost anchor",
      "All-in cost of a delivered GPU. The annex's illustrative figure.",
      ("annex",)),
    P("annex.life", "Useful life n", 2, 8, 0.5, 5.0, "years", "measured",
      "Full-cost anchor",
      "Physical retirement and obsolescence together -- the weakest input.",
      ("annex",)),
    P("annex.wacc", "Cost of capital r", 0.03, 0.30, 0.005, 0.12, "/yr",
      "measured", "Full-cost anchor",
      "Enters only through the annuity factor a(r,n) = r/(1-(1+r)^-n).",
      ("annex",)),
    P("annex.util", "Utilisation u", 0.40, 1.00, 0.01, 0.85, "fraction",
      "measured", "Full-cost anchor",
      "Capital recovery scales as 1/u. The most violent input in (1).",
      ("annex",)),

    P("annex.power_kw", "Board power P", 0.2, 2.0, 0.05, 1.0, "kW", "measured",
      "Cash cost", "Draw at the board, before data-centre overhead.",
      ("annex",)),
    P("annex.pue", "PUE", 1.0, 2.0, 0.05, 1.3, "", "measured", "Cash cost",
      "Data-centre efficiency multiplier on board power.", ("annex",)),
    P("annex.p_elec", "Electricity price", 0.02, 0.40, 0.01, 0.10, "USD/kWh",
      "measured", "Cash cost",
      "The cash floor is power plus opex -- sunk capex does not enter it.",
      ("annex",)),
    P("annex.c_op", "Operating cost", 0.0, 0.60, 0.01, 0.15, "USD/GPU-hr",
      "measured", "Cash cost", "Everything cash that is not electricity.",
      ("annex",)),

    P("annex.spot", "Spot index S0", 0.30, 8.0, 0.05, 2.15, "USD/GPU-hr",
      "measured", "Two-factor dynamics",
      "Today's print. The synthetic history is shifted to land on it.",
      ("annex",)),
    P("annex.kappa", "Reversion kappa", 0.05, 4.0, 0.05, 1.2, "/yr",
      "judgement", "Two-factor dynamics",
      "Short-term factor chi; half-life ln2/kappa.", ("annex",)),
    P("annex.sigma_chi", "Short-term vol", 0.02, 1.20, 0.01, 0.35, "/yr",
      "derived", "Two-factor dynamics",
      "Vol of the transient supply/demand factor, equation (4).", ("annex",)),
    P("annex.mu_xi", "Equilibrium drift", -0.40, 0.30, 0.01, -0.02, "/yr",
      "judgement", "Two-factor dynamics",
      "Drift of the long-run level, equation (5). Separate from obsolescence.",
      ("annex",)),
    P("annex.sigma_xi", "Equilibrium vol", 0.02, 0.80, 0.01, 0.18, "/yr",
      "derived", "Two-factor dynamics",
      "Vol of the long-run level -- this is what dominates long tenors.",
      ("annex",)),
    P("annex.rho", "Factor correlation", -0.95, 0.95, 0.05, 0.30, "",
      "judgement", "Two-factor dynamics",
      "Correlation of the two Brownians; enters A(tau) directly.",
      ("annex",)),

    P("annex.delta", "Smooth erosion delta", 0.0, 0.50, 0.01, 0.10, "/yr",
      "derived", "Obsolescence",
      "Continuous decay: software efficiency and falling demand for the old "
      "part.", ("annex",)),
    P("annex.lam", "Launch intensity", 0.0, 4.0, 0.1, 1.0, "/yr", "measured",
      "Obsolescence",
      "Successor launches per year, read off published roadmaps.",
      ("annex",)),
    P("annex.jump", "Step-down J", 0.0, 0.60, 0.01, 0.10, "fraction",
      "derived", "Obsolescence",
      "Fractional repricing per launch, implied by the parity ratio in (2).",
      ("annex",)),

    P("annex.n_ind", "Bilateral indications", 0, 12, 1, 5, "", "judgement",
      "Calibration",
      "Observations in the likelihood of (9). Zero leaves the prior band.",
      ("annex",)),
    P("annex.prior_width", "Prior width", 0.25, 3.0, 0.25, 1.0, "x",
      "judgement", "Calibration",
      "Scales every structural prior at once -- the width before any quote.",
      ("annex",)),

    # --- annex, drawer only -------------------------------------------------
    P("annex.chi0", "Short-term deviation", -0.60, 0.60, 0.01, 0.0, "",
      "derived", "Two-factor dynamics",
      "chi at t=0: how far spot sits from its own equilibrium."),
    P("annex.s_next", "Successor price", 0.30, 8.0, 0.05, 2.20, "USD/GPU-hr",
      "judgement", "Parity cap", "Price of the next generation."),
    P("annex.perf_ratio", "Throughput ratio", 0.10, 1.00, 0.05, 0.55, "",
      "judgement", "Parity cap",
      "pi_g / pi_{g+1} on the workload buyers actually run."),
    P("annex.c_switch", "Switching cost", 0.0, 1.0, 0.01, 0.10, "USD/GPU-hr",
      "judgement", "Parity cap", "Porting, availability and contract terms."),
    P("annex.lam_chi", "Price of short-term risk", -0.50, 0.50, 0.01, 0.0, "",
      "judgement", "Risk prices", "lambda_chi in the measure change of (7)."),
    P("annex.lam_xi", "Price of equilibrium risk", -0.30, 0.30, 0.01, 0.03, "",
      "judgement", "Risk prices", "lambda_xi; the long-tenor premium."),
    P("annex.lam_q", "Risk-adjusted intensity", 0.0, 4.0, 0.1, 1.1, "/yr",
      "judgement", "Risk prices",
      "lambda^Q: launches priced slightly richer than the roadmap implies."),
    P("annex.t1", "Delivery start", 0.0, 3.0, 0.25, 0.25, "years", "measured",
      "Annex quote", "Strip start."),
    P("annex.t2", "Delivery end", 0.25, 4.0, 0.25, 1.25, "years", "measured",
      "Annex quote", "Strip end; settles monthly in between."),
    P("annex.gamma", "Risk aversion gamma", 0.0, 1.0, 0.01, 0.12, "", 
      "judgement", "Annex quote", "Exponential utility, equation (10)."),
    P("annex.alpha", "Model-risk quantile", 0.50, 0.99, 0.01, 0.90, "",
      "judgement", "Annex quote",
      "alpha for M_alpha: the posterior spread held as reserve."),
    P("annex.recovery", "Recovery R", 0.0, 0.80, 0.05, 0.40, "fraction",
      "measured", "Annex credit", "Unsecured trade claim."),
    P("annex.h0", "Base hazard h0", 0.005, 0.40, 0.005, 0.04, "/yr",
      "measured", "Annex credit", "Level of the hazard process."),
    P("annex.kappa_h", "Hazard reversion", 0.05, 2.0, 0.05, 0.5, "/yr",
      "judgement", "Annex credit", "Reversion of ln h to its level."),
    P("annex.sigma_h", "Hazard vol", 0.1, 2.0, 0.1, 1.0, "/yr", "judgement",
      "Annex credit",
      "Vol of ln h. This is what makes the correlation matter."),
    P("annex.rho_hs", "Hazard/price correlation", -0.95, 0.95, 0.05, -0.40, "",
      "judgement", "Annex credit",
      "Negative IS wrong-way: price falls, hazard rises."),
    P("annex.cva_mat", "CVA maturity", 0.5, 4.0, 0.25, 2.0, "years",
      "judgement", "Annex credit", "Tenor of the capacity sale being charged."),
    P("annex.disc", "Discount rate", 0.0, 0.15, 0.005, 0.05, "/yr", "measured",
      "Annex credit", "Flat curve for B(0,t)."),
    P("annex.horizon", "Projection horizon", 1.0, 5.0, 0.5, 3.0, "years",
      "judgement", "Annex simulation", "Figure 1 runs this far forward."),
    P("annex.hist", "History shown", 0.25, 3.0, 0.25, 1.0, "years",
      "judgement", "Annex simulation", "Synthetic index history before t=0."),
    P("annex.n_paths", "Paths", 1_000, 20_000, 500, 5_000, "", "judgement",
      "Annex simulation", "Figure 1 uses 5,000 in the annex."),
    P("annex.n_post", "Posterior draws", 128, 2_048, 128, 512, "",
      "judgement", "Annex simulation", "Prior draws scored by the likelihood."),
    P("annex.seed", "Random seed", 0, 9_999, 1, 7, "", "judgement",
      "Annex simulation", "Same seed, same figures."),

    # --------------------------------------------------------------- engine
    P("engine.n_paths", "Monte Carlo paths", 1_000, 24_000, 1_000, 6_000, "",
      "judgement", "Engine"),
    P("engine.horizon_months", "Horizon", 12, 60, 3, 36, "months",
      "judgement", "Engine"),
]

BY_KEY: dict[str, Param] = {p.key: p for p in PARAMS}
DEFAULTS: dict[str, float] = {p.key: p.default for p in PARAMS}

#: Counterparty archetypes shown on the credit panel -- judgement on screen
#: rather than buried in code, because no CDS curve exists on any of them.
ARCHETYPES: dict[str, float] = {
    "Hyperscaler (IG)": 0.002,
    "Listed neocloud (HY)": 0.035,
    "Funded lab (late stage)": 0.070,
    "Series-B AI lab": 0.180,
    "GPU reseller (CCC)": 0.260,
}

#: Slider value at which the CSA threshold means "no collateral agreement".
CSA_UNCOLLATERALISED = 8.0


def schema() -> list[dict[str, object]]:
    """The parameter schema, as the front end consumes it."""
    out = []
    for p in PARAMS:
        d = asdict(p)
        d["views"] = list(p.views)
        d["decimals"] = p.decimals
        out.append(d)
    return out


def clean(raw: dict[str, object] | None) -> dict[str, float]:
    """Merge a request body onto the defaults, clipping and rounding.

    Rounding to the declared step is what makes the solve cache hit: a slider
    drag sends float noise in the last digits otherwise, and every request
    would be a fresh miss.
    """
    vals = dict(DEFAULTS)
    for key, v in (raw or {}).items():
        p = BY_KEY.get(key)
        if p is None:
            continue
        try:
            x = float(v)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        x = min(max(x, p.lo), p.hi)
        vals[key] = round(round(x / p.step) * p.step, p.decimals + 2)
    return vals


def group(vals: dict[str, float], prefix: str) -> dict[str, float]:
    """Strip one namespace off the flat value dict."""
    n = len(prefix) + 1
    return {k[n:]: v for k, v in vals.items() if k.startswith(prefix + ".")}
