r"""Parameter uncertainty and the model-risk budget.

Everything upstream of this module produces a *number*.  This module answers the
only question that matters when that number is going to be quoted in size
against a counterparty: **how much of it do I actually know?**

In a market with eighteen months of thin spot history and no forward market at
all, the honest answer is that parameter uncertainty dominates diffusion
uncertainty at every tenor past the very front.  That is not a caveat to put in
a footnote; it is the single largest input into the reserve a desk has to hold,
and it is computable.

The total variance of a forward decomposes exactly:

.. math::
    \mathrm{Var}[S_T]
    = \underbrace{\mathbb{E}_{\vartheta}\!\left[\mathrm{Var}(S_T \mid \vartheta)\right]}
                 _{\text{stochastic -- the market moves}}
    + \underbrace{\mathrm{Var}_{\vartheta}\!\left[\mathbb{E}(S_T \mid \vartheta)\right]}
                 _{\text{parameter -- I do not know the model}}

The first term is what a single-calibration model shows you.  The second term is
what it hides.  The ratio between them, by tenor, is the chart on this tab, and
the second term is where the model reserve in
:mod:`compute_markets.quote` comes from.

The outer sample over :math:`\vartheta` is drawn on a scrambled Sobol sequence
rather than pseudo-randomly: the map from parameters to a forward price is
smooth, so quasi-Monte Carlo converges at close to :math:`O(N^{-1})` instead of
:math:`O(N^{-1/2})`, which is what makes a 64-scenario ensemble usable live.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from . import rng, structure
from .curve import CurveParams, build, strip_price
from .lcoc import CostInputs, deflated_floor
from .spot import SpotParams, simulate_batch
from .structure import MarketStructure

# Which parameters are genuinely unknown, where each lives, and how wide the
# prior is (as a multiplicative range).  These are the inputs with no market
# observable behind them -- the ones a committee argues about.  Anything
# invoice-checkable (capex, power price, PUE) is deliberately excluded: it
# belongs in the cost stack, not the model-risk budget.
PARAM_SPEC: dict[str, tuple[str, float, float, str]] = {
    # name:                 (target,     lo_mult, hi_mult, label)
    "demand_cagr":          ("ms", 0.55, 1.55, "Demand growth (initial)"),
    "demand_growth_halflife": ("ms", 0.50, 2.00, "Growth decay half-life"),
    "pipeline":             ("ms", 0.65, 1.45, "Capacity additions"),
    "obsolescence":         ("ms", 0.55, 1.60, "Obsolescence rate"),
    "scarcity_alpha":       ("ms", 0.50, 1.80, "Scarcity rent scale"),
    "scarcity_beta":        ("ms", 0.70, 1.40, "Scarcity convexity"),
    "deflation":            ("cp", 0.50, 1.55, "Cost deflation"),
    "sigma":                ("sp", 0.65, 1.45, "Spot volatility"),
}


@dataclass(frozen=True, slots=True)
class UQSettings:
    """Controls for the nested Monte Carlo."""

    n_draws: int = 64          # outer sample over parameters; snapped to a
    #                            power of two so the Sobol balance holds
    n_paths: int = 1500        # inner sample over market paths, per draw
    prior_width: float = 1.0   # global scaling of every prior range
    seed: int = 0
    reserve_z: float = 1.0     # reserve = z * sd of the strip across draws


def draw_parameters(st: UQSettings, ms: MarketStructure, sp: SpotParams,
                    cp: CurveParams) -> dict[str, np.ndarray]:
    """Sobol sample of the uncertain parameters, shape ``(n_draws,)`` each.

    Each parameter is mapped log-uniformly across its prior range, so a width of
    ``[0.5x, 2x]`` is symmetric in proportional terms rather than in levels --
    the right geometry for rates and scales, none of which can go negative.
    """
    names = list(PARAM_SPEC)
    n = rng.pow2_at_least(st.n_draws)
    pts = np.asarray(rng.sobol(int(np.log2(n)), len(names), st.seed))
    base = {"ms": ms, "sp": sp, "cp": cp}
    out: dict[str, np.ndarray] = {}
    for j, nm in enumerate(names):
        target, lo_m, hi_m, _ = PARAM_SPEC[nm]
        b = float(getattr(base[target], nm))
        # Widen or narrow the prior symmetrically in log space.
        lo = b * lo_m ** st.prior_width
        hi = b * hi_m ** st.prior_width
        out[nm] = np.exp(np.log(lo) + pts[:, j] * (np.log(hi) - np.log(lo)))
    return out


def ensemble(ci: CostInputs, ms: MarketStructure, sp: SpotParams,
             cp: CurveParams, years: np.ndarray, s0: float,
             st: UQSettings) -> dict[str, object]:
    """Run the nested Monte Carlo and return the full model-risk budget.

    Outer loop: parameters.  Inner loop: market paths.  Both are batched, so the
    whole ensemble is a handful of vectorised passes rather than a Python loop
    over scenarios.
    """
    years = np.asarray(years, dtype=float)
    n = len(years)
    draws = draw_parameters(st, ms, sp, cp)
    # The Sobol design snapped the count to a power of two, so take the actual
    # size from the draws rather than from the requested setting.
    nd = int(len(next(iter(draws.values()))))

    # Cost floor varies by draw only through the deflation rate.
    floors = np.stack([deflated_floor(ci, years, float(g)) for g in draws["deflation"]])

    ms_over = {k: v for k, v in draws.items()
               if PARAM_SPEC[k][0] == "ms"}
    pars = structure.broadcast_structure(ms, nd, ms_over)
    eq = structure.simulate_equilibrium_batch(pars, floors, s0)
    theta = eq["price"]                                    # (nd, n)

    paths = simulate_batch(
        theta, kappa=np.full(nd, sp.kappa), sigma=draws["sigma"],
        jump_intensity=np.full(nd, sp.jump_intensity),
        jump_mean=np.full(nd, sp.jump_mean),
        jump_vol=np.full(nd, sp.jump_vol),
        obs_intensity=np.full(nd, sp.obs_intensity),
        obs_depth=np.full(nd, sp.obs_depth),
        s0=s0, n_paths=int(st.n_paths), seed=st.seed)       # (nd, n_paths, n)

    # Per-draw forward curve, built with that draw's own deflation rate.
    fwd = np.empty((nd, n))
    for d in range(nd):
        c = build(paths[d], years, ci, replace(cp, deflation=float(draws["deflation"][d])))
        fwd[d] = c["forward"]

    within = paths.var(axis=1)                 # Var(S_T | theta), per draw
    means = paths.mean(axis=1)                 # E[S_T | theta], per draw
    e_within = within.mean(axis=0)             # E_theta[Var]
    v_between = means.var(axis=0)              # Var_theta[E]

    return {
        "years": years,
        "draws": draws,
        "forward_ensemble": fwd,
        "forward_median": np.median(fwd, axis=0),
        "forward_q05": np.quantile(fwd, 0.05, axis=0),
        "forward_q95": np.quantile(fwd, 0.95, axis=0),
        "stochastic_var": e_within,
        "parameter_var": v_between,
        "total_var": e_within + v_between,
        "parameter_share": v_between / np.maximum(e_within + v_between, 1e-12),
        "path_mean": means.mean(axis=0),
        "n_draws": nd,
    }


def model_reserve(ens: dict[str, object], t1: float, t2: float,
                  z: float = 1.0) -> dict[str, float]:
    """Reserve on a delivery strip, from the dispersion of the ensemble.

    The reserve answers a concrete question: if the parameters are drawn from my
    own stated priors, how far from my quoted strip price could the *correct*
    strip price be?  A one-sigma reserve is the default, and the full ensemble
    range is reported alongside it, because the distribution of the strip price
    across plausible models is markedly skewed -- which is itself the argument
    for reserving rather than just widening the spread symmetrically.
    """
    years = np.asarray(ens["years"])
    fwd = np.asarray(ens["forward_ensemble"])
    strips = np.array([strip_price(years, f, t1, t2) for f in fwd])
    mid = float(np.median(strips))
    return {
        "mid": mid,
        "sd": float(strips.std()),
        "reserve": float(z * strips.std()),
        "p05": float(np.quantile(strips, 0.05)),
        "p95": float(np.quantile(strips, 0.95)),
        "rel_reserve": float(z * strips.std() / max(mid, 1e-9)),
        "strips": strips,
    }


def regression_sensitivity(ens: dict[str, object], t1: float, t2: float
                           ) -> dict[str, object]:
    r"""First-order variance shares of the strip price, by standardised regression.

    Standardise both the sampled parameters and the resulting strip price, fit
    OLS, and read the squared coefficients as variance shares:

    .. math::
        S_i \approx \beta_i^{2}, \qquad \sum_i \beta_i^{2} \approx R^{2}

    This is exact for a linear response and approximate otherwise, and the
    approximation is *checkable* -- which is why :math:`R^2` is returned and
    displayed next to the chart rather than left out.  A high :math:`R^2` means
    the shares can be read as first-order Sobol indices; a low one means the
    response is driven by interactions or curvature and the ranking should be
    treated as indicative only.

    The Sobol design of the outer sample keeps the parameter columns close to
    orthogonal, which is what lets the squared coefficients be read as shares in
    the first place.
    """
    years = np.asarray(ens["years"])
    fwd = np.asarray(ens["forward_ensemble"])
    draws: dict[str, np.ndarray] = ens["draws"]           # type: ignore[assignment]
    y = np.array([strip_price(years, f, t1, t2) for f in fwd])

    names = list(draws)
    x = np.column_stack([np.log(draws[n]) for n in names])
    x = (x - x.mean(axis=0)) / np.maximum(x.std(axis=0), 1e-12)
    yz = (y - y.mean()) / max(y.std(), 1e-12)

    beta, *_ = np.linalg.lstsq(np.column_stack([np.ones(len(yz)), x]), yz, rcond=None)
    b = beta[1:]
    pred = np.column_stack([np.ones(len(yz)), x]) @ beta
    r2 = 1.0 - float(np.sum((yz - pred) ** 2) / max(np.sum(yz ** 2), 1e-12))

    order = np.argsort(-np.abs(b))
    return {
        "names": [PARAM_SPEC[names[i]][3] for i in order],
        "beta": b[order],
        "share": (b[order] ** 2),
        "r2": r2,
    }
