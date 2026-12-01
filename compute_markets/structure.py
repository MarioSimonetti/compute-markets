"""Supply-demand equilibrium for compute capacity.

The cost floor in :mod:`compute_markets.lcoc` says what a GPU-hour costs to
make.  It does not say what it clears at.  Compute is non-storable and
delivered against a fleet that is fixed in the short run, so the clearing price
is a *scarcity* price: flat near the cost floor while there is slack, convex and
violent as utilisation approaches one.  This is the same shape as a power market
supply stack, and for the same reason -- inelastic short-run supply meeting
inelastic short-run demand.

Three mechanisms drive everything in this module, and each is a slider on the
dashboard:

**Scarcity convexity.**  Price as a function of utilisation, not of quantity.

**Build lag.**  Capacity ordered today arrives in `lag` months.  A lag turns a
price signal into a delayed supply response, which is precisely the ingredient
that produces overshoot and a capacity cycle rather than smooth convergence.
Set the investment elasticity to zero and the cycle disappears -- that toggle is
the cleanest demonstration in the dashboard that the cycle is endogenous.

**Obsolescence.**  Capacity decays at a rate set by the next generation's
arrival, not by physical wear.  An H100-hour competes with a B200-hour, so the
effective fleet shrinks far faster than the hardware breaks.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

_SLACK_FLOOR = 0.02  # caps the scarcity multiplier; see `scarcity_multiplier`


@dataclass(frozen=True, slots=True)
class MarketStructure:
    """Structural parameters of the capacity market."""

    capacity0: float = 11.0       # M GPU-equivalents: ~7M shipped to Oct-25 + 2026
    demand0: float = 10.1         # M GPU-equivalents at S0 -> utilisation 0.92
    demand_cagr: float = 0.42     # identified off supply growth at a flat price
    demand_growth_terminal: float = 0.15   # growth it decays toward
    demand_growth_halflife: float = 2.0    # years for the excess growth to halve
    demand_elasticity: float = 0.35   # short-run price elasticity, >= 0
    pipeline: float = 6.5         # M GPU/yr; 2026 accelerator shipment run-rate
    pipeline_cap: float = 14.0    # M GPU/yr ceiling set by HBM and CoWoS
    invest_elasticity: float = 1.4    # additions response to margin over cost
    build_lag_months: float = 18.0    # JLL: ~18 months for a 50 MW facility
    obsolescence: float = 0.18    # 1/5.5 yr, the disclosed server life
    scarcity_alpha: float = 1.10  # FITTED so the clearing price reproduces spot
    scarcity_beta: float = 1.60   # convexity of the scarcity rent
    util_threshold: float = 0.85  # rent threshold ~ a 15% reserve margin


def scarcity_multiplier(u: np.ndarray | float, alpha: float, beta: float,
                        u_star: float) -> np.ndarray | float:
    r"""Ratio of clearing price to cost floor at utilisation ``u``.

    .. math::
        m(u) = 1 + \alpha
        \left(\frac{\max(u - u^{*},\,0)}{\max(1 - u,\ \epsilon)}\right)^{\beta}

    Below :math:`u^{*}` there is enough slack that competition holds price at
    cost and the multiplier is one.  Above it the numerator measures how far
    into the tight regime the market is and the denominator measures the
    remaining headroom, so the ratio diverges as the fleet saturates.  The
    :math:`\epsilon` floor caps the multiplier at a finite value -- without it
    the model prints infinite prices, which is both numerically useless and
    economically wrong, since demand destruction binds first.
    """
    u = np.asarray(u, dtype=float)
    excess = np.maximum(u - u_star, 0.0)
    slack = np.maximum(1.0 - u, _SLACK_FLOOR)
    return 1.0 + alpha * (excess / slack) ** beta


def potential_demand(ms: MarketStructure, years: np.ndarray | float) -> np.ndarray | float:
    r"""Trend demand at the reference price, before any price response.

    Compute demand is an adoption process, not a perpetual exponential.  Growth
    starts high and decays toward a terminal rate:

    .. math::
        g(t) = g_\infty + (g_0 - g_\infty)\,e^{-t/\tau},
        \qquad \tau = \frac{t_{1/2}}{\ln 2}

    which integrates in closed form, so the trend path costs one exponential:

    .. math::
        D^{\mathrm{pot}}(t) = D_0 \exp\!\left[
            g_\infty t + (g_0 - g_\infty)\,\tau\left(1 - e^{-t/\tau}\right)\right]

    Assuming a constant CAGR instead is the single most consequential modelling
    error available here: at 45% held flat for five years the model saturates
    the fleet, pins utilisation at the cap and prints a curve in permanent
    backwardation-free contango.  The decay rate is also the parameter the
    market disagrees about most, which is why it carries real risk premium.
    """
    t = np.asarray(years, dtype=float)
    tau = max(ms.demand_growth_halflife, 1e-6) / np.log(2.0)
    g_inf, g_0 = ms.demand_growth_terminal, ms.demand_cagr
    integral = g_inf * t + (g_0 - g_inf) * tau * (1.0 - np.exp(-t / tau))
    return ms.demand0 * np.exp(integral)


def _clear_period(capacity: float, potential_demand: float, floor_price: float,
                  ms: MarketStructure, ref_price: float,
                  iters: int = 40) -> tuple[float, float, float]:
    r"""Solve one period's equilibrium for ``(price, utilisation, demand)``.

    Demand is price-elastic, so utilisation and price are jointly determined:

    .. math::
        u = \\frac{D^{\\mathrm{pot}} (S(u)/S_0)^{-\\varepsilon}}{K},
        \\qquad S(u) = c\\, m(u)

    The left side rises in ``u`` and the right side falls in it, so the root is
    unique and bisection is unconditionally safe here -- which matters more than
    speed, because a Newton step on this kink-at-:math:`u^*` function is not
    guaranteed to stay in the bracket.
    """
    lo, hi = 0.0, 1.0 - _SLACK_FLOOR

    def excess(u: float) -> float:
        price = floor_price * float(scarcity_multiplier(u, ms.scarcity_alpha,
                                                        ms.scarcity_beta,
                                                        ms.util_threshold))
        d = potential_demand * (price / ref_price) ** (-ms.demand_elasticity)
        return u - d / max(capacity, 1e-9)

    if excess(hi) < 0.0:      # demand exceeds the fleet even at the cap
        u = hi
    else:
        for _ in range(iters):
            mid = 0.5 * (lo + hi)
            if excess(mid) > 0.0:
                hi = mid
            else:
                lo = mid
        u = 0.5 * (lo + hi)

    price = floor_price * float(scarcity_multiplier(u, ms.scarcity_alpha,
                                                    ms.scarcity_beta,
                                                    ms.util_threshold))
    demand = potential_demand * (price / ref_price) ** (-ms.demand_elasticity)
    return price, u, demand


def simulate_equilibrium(ms: MarketStructure, floor_path: np.ndarray,
                         ref_price: float, dt: float = 1.0 / 12.0) -> dict[str, np.ndarray]:
    r"""Roll the capacity market forward against a given cost-floor path.

    The fleet evolves as

    .. math::
        K_{t+1} = K_t e^{-\\delta \\Delta} + I_{t - \\ell}\\,\\Delta

    with additions responding to last period's realised margin over cost,

    .. math::
        I_t = \\mathrm{clip}\\!\\left(
            I_{\\mathrm{base}}\\left[1 + \\psi\\left(\\frac{S_t}{c_t} - 1\\right)\\right],
            \\ 0,\\ \\bar I\\right)

    Returns the price, utilisation, capacity, demand and order-book paths on the
    same grid as ``floor_path``.
    """
    floor_path = np.asarray(floor_path, dtype=float)
    n = len(floor_path)
    lag = max(int(round(ms.build_lag_months * dt * 12.0)), 0)

    price = np.empty(n)
    util = np.empty(n)
    cap = np.empty(n)
    dem = np.empty(n)
    orders = np.full(n, ms.pipeline, dtype=float)

    k = ms.capacity0
    decay = np.exp(-ms.obsolescence * dt)

    for t in range(n):
        pot = float(potential_demand(ms, t * dt))
        p, u, d = _clear_period(k, pot, floor_path[t], ms, ref_price)
        price[t], util[t], cap[t], dem[t] = p, u, k, d

        # Investment reacts to the margin it just observed, then waits `lag`.
        margin = p / max(floor_path[t], 1e-9) - 1.0
        orders[t] = float(np.clip(ms.pipeline * (1.0 + ms.invest_elasticity * margin),
                                  0.0, ms.pipeline_cap))
        arriving = orders[t - lag] if t - lag >= 0 else ms.pipeline
        k = k * decay + arriving * dt

    return {"price": price, "utilisation": util, "capacity": cap,
            "demand": dem, "orders": orders}


def supply_stack(ms: MarketStructure, floor_price: float,
                 n: int = 240) -> dict[str, np.ndarray]:
    """The clearing price as a function of utilisation -- the supply curve itself.

    Plotted on its own this is the single most useful picture in the model: it
    shows at a glance how much of the quoted price is cost and how much is rent,
    and where the market currently sits on the curve.
    """
    u = np.linspace(0.0, 1.0 - _SLACK_FLOOR, n)
    m = scarcity_multiplier(u, ms.scarcity_alpha, ms.scarcity_beta, ms.util_threshold)
    return {"utilisation": u, "price": floor_price * np.asarray(m),
            "floor": np.full(n, floor_price), "multiplier": np.asarray(m)}


# --------------------------------------------------------------------------
# Batched equilibrium
# --------------------------------------------------------------------------
# The scalar `simulate_equilibrium` above loops over time with a scalar
# bisection inside, which costs ~9 ms for a five-year monthly path.  That is
# fine for one curve and far too slow for the nested Monte Carlo in
# `compute_markets.uq`, which needs dozens of structurally distinct scenarios.
#
# The loop over time is irreducible -- capacity at t depends on orders placed at
# t - lag, which depend on the price at t - lag -- but the loop over *scenarios*
# is not.  Batching moves the scenario dimension inside the bisection, so the
# whole ensemble advances one month per iteration and the bisection is a
# vectorised elementwise update.

_BATCH_FIELDS = (
    "capacity0", "demand0", "demand_cagr", "demand_growth_terminal",
    "demand_growth_halflife", "demand_elasticity", "pipeline", "pipeline_cap",
    "invest_elasticity", "build_lag_months", "obsolescence", "scarcity_alpha",
    "scarcity_beta", "util_threshold",
)


def broadcast_structure(ms: MarketStructure, n_scen: int,
                        overrides: dict[str, np.ndarray] | None = None
                        ) -> dict[str, np.ndarray]:
    """Expand a :class:`MarketStructure` into ``(n_scen,)`` arrays per field.

    ``overrides`` supplies per-scenario values for whichever fields are being
    swept; everything else is held at the base case and broadcast.
    """
    overrides = overrides or {}
    out: dict[str, np.ndarray] = {}
    for f in _BATCH_FIELDS:
        v = overrides.get(f, getattr(ms, f))
        out[f] = np.broadcast_to(np.asarray(v, dtype=float), (n_scen,)).astype(float)
    return out


def simulate_equilibrium_batch(pars: dict[str, np.ndarray],
                               floor_paths: np.ndarray,
                               ref_price: float,
                               dt: float = 1.0 / 12.0,
                               iters: int = 40) -> dict[str, np.ndarray]:
    r"""Roll the capacity market forward for many scenarios at once.

    ``pars`` comes from :func:`broadcast_structure`; ``floor_paths`` has shape
    ``(n_scen, n_steps)`` (a single row is broadcast).  Every output has shape
    ``(n_scen, n_steps)``.

    The per-period clearing condition is the same monotone root problem as in
    the scalar path, solved by a fixed number of bisection iterations applied to
    the whole scenario vector.  A fixed iteration count rather than a tolerance
    test is deliberate: it makes the cost exactly predictable, which is what a
    latency budget on an interactive dashboard actually needs, and 40
    bisections on a unit bracket is ~1e-12, far tighter than the parameters
    deserve.
    """
    floor_paths = np.atleast_2d(np.asarray(floor_paths, dtype=float))
    n_scen = len(pars["capacity0"])
    if floor_paths.shape[0] == 1 and n_scen > 1:
        floor_paths = np.broadcast_to(floor_paths, (n_scen, floor_paths.shape[1]))
    n = floor_paths.shape[1]

    price = np.empty((n_scen, n))
    util = np.empty((n_scen, n))
    cap = np.empty((n_scen, n))
    dem = np.empty((n_scen, n))
    orders = np.empty((n_scen, n))

    tau = np.maximum(pars["demand_growth_halflife"], 1e-6) / np.log(2.0)
    g_inf, g_0 = pars["demand_growth_terminal"], pars["demand_cagr"]
    alpha, beta = pars["scarcity_alpha"], pars["scarcity_beta"]
    u_star, eps = pars["util_threshold"], pars["demand_elasticity"]
    decay = np.exp(-pars["obsolescence"] * dt)
    lag = np.maximum(np.round(pars["build_lag_months"] * dt * 12.0), 0).astype(int)

    k = pars["capacity0"].copy()
    order_hist = np.empty((n_scen, n))

    for t in range(n):
        tt = t * dt
        pot = pars["demand0"] * np.exp(
            g_inf * tt + (g_0 - g_inf) * tau * (1.0 - np.exp(-tt / tau)))
        c_t = floor_paths[:, t]

        lo = np.zeros(n_scen)
        hi = np.full(n_scen, 1.0 - _SLACK_FLOOR)

        def _excess(u: np.ndarray) -> np.ndarray:
            m = 1.0 + alpha * (np.maximum(u - u_star, 0.0)
                               / np.maximum(1.0 - u, _SLACK_FLOOR)) ** beta
            p = c_t * m
            d = pot * (p / ref_price) ** (-eps)
            return u - d / np.maximum(k, 1e-9)

        # Where even the tightest admissible utilisation leaves excess demand,
        # the market is capacity-rationed and sits at the cap.
        rationed = _excess(hi) < 0.0
        for _ in range(iters):
            mid = 0.5 * (lo + hi)
            up = _excess(mid) > 0.0
            hi = np.where(up, mid, hi)
            lo = np.where(up, lo, mid)
        u = np.where(rationed, 1.0 - _SLACK_FLOOR, 0.5 * (lo + hi))

        m = 1.0 + alpha * (np.maximum(u - u_star, 0.0)
                           / np.maximum(1.0 - u, _SLACK_FLOOR)) ** beta
        p = c_t * m
        d = pot * (p / ref_price) ** (-eps)

        price[:, t], util[:, t], cap[:, t], dem[:, t] = p, u, k, d

        margin = p / np.maximum(c_t, 1e-9) - 1.0
        o = np.clip(pars["pipeline"] * (1.0 + pars["invest_elasticity"] * margin),
                    0.0, pars["pipeline_cap"])
        order_hist[:, t] = o
        orders[:, t] = o

        src = t - lag                                  # per-scenario lag index
        arriving = np.where(src >= 0,
                            order_hist[np.arange(n_scen), np.maximum(src, 0)],
                            pars["pipeline"])
        k = k * decay + arriving * dt

    return {"price": price, "utilisation": util, "capacity": cap,
            "demand": dem, "orders": orders}
