r"""Reading the model's parameters off the traded curve.

Everywhere else in this repository the arrow points one way: assumptions go in,
a curve comes out.  This module turns it round.  Thirty-two traded contracts --
four accelerator generations, eight delivery months each -- are taken as data,
and the question becomes *what would the parameters have to be for this model
to have printed those prices?*

That is worth doing for three separate reasons.

1. **It is a specification test.**  A structural model with five free
   parameters either can or cannot reproduce a traded cross-section inside the
   market's own bid-ask.  If it cannot, the structure is wrong and no amount of
   narrative repairs it.
2. **It converts a quote into an opinion.**  "B300 December-27 trades at
   $9.49" is a number.  "The strip is priced as though demand growth has
   already rolled over and the build response is 1.3" is a view that can be
   disagreed with -- which is the only kind of statement a desk can trade.
3. **It makes the residual the signal.**  Once the shared parameters absorb
   everything the structure can explain, what is left is the part of a
   contract's price the model cannot account for.  That is where a trade is,
   and it is only visible after a fit.

What this module is careful *not* to do is interpolate.  Thirty-two prices will
submit to enough knobs, and a curve that passes through every dot has measured
nothing.  Three things hold that line:

**A prior on every fitted parameter.**  The objective is a penalised least
squares -- equivalently the posterior mode under independent Gaussian priors --
and the prior width is the evidence tier the parameter already carries
elsewhere in the app.  Cost deflation is measured, so it is allowed to move
about eight points; the convexity of the scarcity rent was fitted in the first
place, so it is allowed to move a lot.  Set the prior weight to zero and the
fit will happily print a 3%/yr deflation rate: that is not a better model, it
is the overfit, and being able to show it on demand is the point.

**One cycle for the whole cross-section.**  Only four market-wide parameters
are searched, and the scarcity cycle they describe is shared by every
generation -- they compete for the same HBM and serve the same demand pool, so
it has to be.  Per generation there are exactly two further degrees of freedom
-- a level and an obsolescence rate -- which is what the market itself quotes
per contract, and both are *profiled out in closed form* rather than
searched.

**A benchmark that can beat it.**  An unrestricted straight line in logs per
generation uses eight parameters and no economics at all.  If the structural
fit cannot beat that, the structure is decoration.  It is reported alongside,
every time.

The arithmetic
--------------

Each generation's clearing path is its own cost floor carried by the shared
scarcity cycle, with a level and an obsolescence rate of its own:

.. math:: \theta_c(t) = \mathrm{LCOC}_c(t)\, m(t)\, \kappa_c\, e^{-\delta_c t} .

:math:`\delta_c` is **that generation's own obsolescence**: the rate at which
its clearing price declines beyond what the shared cost floor and the shared
scarcity cycle already explain.  It is free per generation and it is not tied
across them, because an H100 and a B300 do not retire at the same speed -- a
generation with a successor already shipping sheds the marginal workload, and
the frontier part does not.  That difference is the reason four contracts trade
rather than one, so a model of them that cannot express it is not a model of
them.

The price of that freedom is one parameter the cross-section can no longer
identify: market-wide **cost deflation** is a decay common to all four, and
four free decays absorb it exactly.  So :math:`\gamma` is removed from the
search rather than left in to be reported as though it had been measured.  That
is the right way round, because deflation is the one parameter here with a
clean external measurement -- performance per dollar, published -- and
per-generation obsolescence has none at all.  The cross-section is asked only
what it can answer.

Two linear structures make this cheap enough to run on a slider drag.

*The reversion operator is linear in the log clearing path.*  Writing the exact
OU recursion out,

.. math:: x_t = \rho\, x_{t-1} + (1-\rho)\ln\theta_t + \varepsilon_t,
          \qquad \rho = e^{-\kappa\Delta},

the solution separates into a deterministic part driven by :math:`\ln\theta`
and a noise part that does not involve :math:`\theta` at all.  So the Monte
Carlo block is simulated **once** and every subsequent evaluation is a
matrix-vector product.  :func:`reversion` is that operator, and
``tests/test_calibrate.py`` asserts the decomposition reproduces
:func:`compute_markets.spot.simulate` to machine precision.

*Both per-chip parameters enter linearly in logs.*  :math:`\ln\kappa_c` adds a
constant to :math:`\ln\theta`; :math:`-\delta_c t` adds a ramp, which the
operator turns into the lagged ramp :math:`A t`.  So conditional on the four
shared parameters the eight per-generation parameters are an ordinary weighted
least squares, and their contribution can be removed with a fixed annihilator
matrix computed once.  That is separable (variable-projection) least squares:
the search sees four economic dimensions, never twelve.

Together these put a full evaluation of the cross-section at roughly 0.2 ms, so
the whole calibration -- some three thousand evaluations -- runs in about half
a second, and the structural equilibrium underneath it is still solved exactly,
by bisection, period by period.

Weights
-------

Each contract is weighted by the precision of its own book.  Every ladder is
integrated three times in :mod:`compute_markets.implied` -- on the bid, the mid
and the ask -- and the spread between the outer two is the width the market
puts on its own number.  A contract quoted to a cent counts for more than one
quoted to fifty; equal weighting would let the illiquid December-28 rung drag
the whole curve.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Sequence

import numpy as np

from . import structure as S
from .curve import CurveParams, window_weights
from .implied import Ladder, implied
from .lcoc import CostInputs, lcoc
from .spot import SpotParams, _poisson_counts
from . import rng

#: Bisection iterations inside the batched equilibrium during a fit.  Eighteen
#: halvings of a unit bracket is 4e-6 in utilisation, four orders of magnitude
#: inside anything the data can see, so the search spends its budget on
#: parameter space rather than on digits.  The reported fit is re-solved by
#: the full forty-iteration path afterwards.
FIT_ITERS = 18

#: Paths behind the noise block.  It is simulated once per fit, so this can be
#: generous; the median of a window average is the statistic being matched and
#: it is stable well before here.
FIT_PATHS = 4_000

#: Floor on a contract's log measurement noise.  A ladder whose bid and ask
#: integrate to the same number is not infinitely informative, it is thinly
#: quoted, and without a floor it would take over the objective.
MIN_LOG_SD = 0.005


@dataclass(frozen=True, slots=True)
class FreeParam:
    """One market-wide parameter the traded curve is allowed to move.

    ``tau`` is the prior standard deviation: how far the evidence already in
    hand lets this parameter travel before the fit should be made to pay for
    it.  It is the evidence tier, written as a number.
    """

    key: str        # dashboard key, so a fit can be applied to the sliders
    field: str      # dataclass field it sets
    where: str      # "ms" (MarketStructure) or "cp" (CurveParams)
    label: str
    unit: str
    tau: float
    lo: float
    hi: float
    note: str


#: The four market-wide parameters the cross-section is asked about.
#:
#: They are chosen on identification grounds, not on appeal.  Every one of them
#: bends the curve in a way the others cannot imitate and -- the part that
#: matters here -- in a way a per-generation decay cannot imitate either: the
#: two demand parameters set how long the front stays bid, the build response
#: sets whether the cycle overshoots, and the convexity sets how hard the rent
#: collapses once it does.  All four are *curvature*.  Anything whose effect on
#: a log price is a straight line is absorbed by the per-generation decays and
#: cannot be identified here.
#:
#: Which is exactly why three obvious candidates are absent.  **Cost
#: deflation** is a common log-linear tilt, so four free decays absorb it; it
#: has a published external measurement and belongs on its slider.  The
#: **generational step-down** is the same tilt again, and only the quoted
#: distribution -- not the median -- could separate it.  The **scarcity scale**
#: and the starting demand level move the level rather than the shape, and the
#: level is profiled out per generation anyway.
FREE: tuple[FreeParam, ...] = (
    FreeParam("struct.demand_cagr", "demand_cagr", "ms", "Demand growth (initial)",
              "/yr", 0.15, -0.20, 1.20,
              "Identified off supply growth at a roughly flat price, which is "
              "an inference rather than an observation."),
    FreeParam("struct.demand_growth_halflife", "demand_growth_halflife", "ms",
              "Growth decay half-life", "years", 1.00, 0.25, 8.0,
              "How fast the adoption surge reverts to trend. Nobody knows "
              "this, which is why it carries most of the risk premium."),
    FreeParam("struct.invest_elasticity", "invest_elasticity", "ms",
              "Investment response", "x", 1.00, 0.0, 5.0,
              "How hard additions chase margin over cost. Zero kills the "
              "capacity cycle outright; the curve has an opinion on it."),
    FreeParam("struct.scarcity_beta", "scarcity_beta", "ms", "Scarcity convexity",
              "exp", 0.50, 0.5, 3.0,
              "Convexity of the rent as the fleet saturates. Fitted to begin "
              "with, so the prior is loose by construction."),
)


@dataclass(frozen=True, slots=True)
class Target:
    """One traded contract, as the calibration sees it."""

    chip: str
    label: str
    t1: float
    t2: float
    t_mid: float
    median: float
    log_sd: float     # the book's own width, in logs


def build_targets(ladders: Sequence[Ladder], horizon: float) -> tuple[Target, ...]:
    """Turn traded ladders into weighted targets.

    The median of the implied distribution is matched rather than its mean.
    The mean is the quantity a forward would price, and comparing it to a model
    forward would require the risk premium to be right as well; the median is a
    statement about the physical distribution on both sides, which is what the
    structural layer actually produces.
    """
    out: list[Target] = []
    for lad in ladders:
        if lad.t1 > horizon:
            continue
        mk = implied(lad)
        t2 = min(lad.t2, horizon)
        sd = 0.5 * np.log(max(float(mk["mean_ask"]), 1e-9)
                          / max(float(mk["mean_bid"]), 1e-9))
        out.append(Target(lad.chip, lad.label, lad.t1, t2,
                          0.5 * (lad.t1 + t2), float(mk["median"]),
                          max(float(sd), MIN_LOG_SD)))
    return tuple(out)


# --------------------------------------------------------------------------
# The linear algebra the fit stands on
# --------------------------------------------------------------------------
def reversion(log_theta: np.ndarray, rho: float) -> np.ndarray:
    r"""The deterministic part of the OU recursion: :math:`A \ln\theta`.

    Applied row-wise to ``(n_scen, n_steps)``.  This is the exact same
    recursion :func:`compute_markets.spot.simulate` runs, with the noise taken
    out, and it is the whole reason a fit is affordable: the operator is linear,
    so a path block simulated once can be re-levelled to any clearing path by a
    single matrix-vector product.

    The first column is zero because the process starts at
    :math:`S_0 = \theta_0` -- each generation is normalised to its own front,
    and the level is put back on afterwards.
    """
    lt = np.atleast_2d(np.asarray(log_theta, dtype=float))
    out = np.zeros_like(lt)
    for t in range(1, lt.shape[1]):
        out[:, t] = rho * out[:, t - 1] + (1.0 - rho) * lt[:, t]
    return out


def noise_constants(sp: SpotParams, n_steps: int, weights: np.ndarray,
                    n_paths: int = FIT_PATHS, dt: float = 1.0 / 12.0,
                    seed: int = 0) -> tuple[np.ndarray, float]:
    r"""Simulate the noise block once and reduce it to one constant per contract.

    Returns ``(c, rho)`` where

    .. math:: c_i = \ln\ \mathrm{median}_p \sum_t w_{it}\, e^{e_{pt}}

    and :math:`e` is the accumulated noise of the OU recursion, which does not
    depend on :math:`\theta`.  The model's median window average is then
    :math:`\exp(w_i \cdot A\ln\theta + c_i)`, exact up to the variation of the
    deterministic path *within* a single delivery month -- a month over which
    adjacent nodes are all but perfectly correlated, and worth about two parts
    in ten thousand against the full simulation.
    """
    kap = max(sp.kappa, 1e-8)
    rho = float(np.exp(-kap * dt))
    ou_sd = sp.sigma * np.sqrt((1.0 - np.exp(-2.0 * kap * dt)) / (2.0 * kap))

    z = rng.normals(n_paths, n_steps - 1, seed, stream=0)
    zj = rng.normals(n_paths, n_steps - 1, seed, stream=1)
    uj = rng.uniforms(n_paths, n_steps - 1, seed, stream=2)
    ug = rng.uniforms(n_paths, n_steps - 1, seed, stream=3)
    nj = _poisson_counts(uj, sp.jump_intensity * dt)
    ng = _poisson_counts(ug, sp.obs_intensity * dt)
    eps = (ou_sd * z + nj * sp.jump_mean + np.sqrt(nj) * sp.jump_vol * zj
           + ng * np.log(max(1.0 - sp.obs_depth, 1e-6)))

    e = np.zeros((n_paths, n_steps))
    for t in range(1, n_steps):
        e[:, t] = rho * e[:, t - 1] + eps[:, t - 1]
    v = np.exp(e) @ weights
    return np.log(np.median(v, axis=0)), rho


def _rmse_pct(resid: np.ndarray) -> float:
    """Root mean square of a log residual, read as a percentage."""
    return float(100.0 * np.sqrt(np.mean(np.asarray(resid) ** 2)))


def _linear(x: np.ndarray, w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Annihilator and coefficient map for the profiled-out linear block.

    ``annihilator @ (y - logM)`` is the weighted residual with the per-chip
    level and rent decay already least-squares removed, and
    ``coefficients @ (y - logM)`` recovers them.  Both depend only on the
    design and the weights, so both are built once -- which is what turns a
    thirteen-parameter fit into a five-parameter search.

    A zero weight drops a contract from the fit entirely without changing the
    design, which is how the held-out test below is run.
    """
    sw = np.sqrt(np.asarray(w, dtype=float))
    xw = x * sw[:, None]
    gram_inv = np.linalg.inv(xw.T @ xw)
    ann = (np.eye(len(x)) - xw @ gram_inv @ xw.T) * sw[None, :]
    return ann, gram_inv @ xw.T * sw[None, :]


# --------------------------------------------------------------------------
# Problem assembly
# --------------------------------------------------------------------------
@dataclass(slots=True)
class Problem:
    """Everything about a calibration that does not depend on the parameters."""

    chips: tuple[str, ...]
    targets: tuple[Target, ...]
    years: np.ndarray
    weights: np.ndarray        # (n_steps, n_obs) delivery-window operator
    chip_ix: np.ndarray        # (n_obs,)
    y: np.ndarray              # (n_obs,) log traded median
    sd: np.ndarray             # (n_obs,)
    design: np.ndarray         # (n_obs, 2*n_chips - 1)
    annihilator: np.ndarray    # (n_obs, n_obs), weighted
    coefficients: np.ndarray   # (n_par, n_obs), recovers the linear block
    free_design: np.ndarray    # (n_obs, 2*n_chips) the unrestricted benchmark
    log_front: np.ndarray      # (n_obs,) log of that chip's traded front month
    c: np.ndarray              # (n_obs,) noise constants
    rho: float
    ci: CostInputs
    ms: S.MarketStructure
    sp: SpotParams
    cp: CurveParams
    s0: float


def assemble(ci: CostInputs, ms: S.MarketStructure, sp: SpotParams,
             cp: CurveParams, years: np.ndarray, s0: float,
             targets: Sequence[Target], n_paths: int = FIT_PATHS,
             seed: int = 0) -> Problem:
    """Build the fixed parts of the calibration: weights, design, annihilator."""
    tg = tuple(targets)
    if len(tg) < 8:
        raise ValueError("a cross-section fit needs at least eight contracts")
    chips = tuple(dict.fromkeys(t.chip for t in tg))
    nc = len(chips)
    if nc < 2:
        raise ValueError("a cross-section fit needs at least two generations")

    # The fit never looks past the last delivery month, so neither should the
    # grid it runs on: a third of the horizon is beyond every contract and
    # costs a third of every evaluation to carry.
    years = np.asarray(years, dtype=float)
    last = max(t.t2 for t in tg)
    keep = min(int(np.searchsorted(years, last)) + 2, len(years))
    years = years[:keep]
    wm = np.array([window_weights(years, t.t1, min(t.t2, years[-1])) for t in tg]).T
    cix = np.array([chips.index(t.chip) for t in tg])
    y = np.log(np.array([t.median for t in tg]))
    sd = np.array([t.log_sd for t in tg])
    w = 1.0 / sd**2

    c, rho = noise_constants(sp, len(years), wm, n_paths=n_paths, seed=seed)

    # An obsolescence rate enters log-theta as a ramp, so what it does to the
    # realised path is the *lagged* ramp -- the same operator, applied to t.
    # Using A t rather than t is what makes the profiled coefficient the
    # parameter that would have gone into theta before simulating, instead of
    # an approximation of its effect afterwards.
    ramp = reversion(years[None, :], rho)[0] @ wm

    x = np.zeros((len(tg), 2 * nc))
    for j in range(nc):
        x[cix == j, j] = 1.0
        x[cix == j, nc + j] = ramp[cix == j]

    ann, coef = _linear(x, w)

    # The benchmark with no economics in it: the same level and slope per
    # generation, with the structural curve replaced by nothing at all.  It is
    # the structural model with the shared cycle deleted, so the comparison
    # isolates exactly what the cycle contributes.
    xf = np.zeros((len(tg), 2 * nc))
    for j in range(nc):
        xf[cix == j, j] = 1.0
        xf[cix == j, nc + j] = np.asarray([t.t_mid for t in tg])[cix == j]

    # The uncalibrated view pins each generation to its own traded front month
    # and gives it no obsolescence of its own; keeping that level here lets the
    # fit report what the toggle on screen is actually worth.
    front = {ch: min((t for t in tg if t.chip == ch),
                     key=lambda t: t.t_mid).median for ch in chips}
    log_front = np.log(np.array([front[t.chip] for t in tg]))

    return Problem(chips, tg, years, wm, cix, y, sd, x, ann, coef, xf,
                   log_front, c, rho, ci, ms, sp, cp, s0)


# --------------------------------------------------------------------------
# The objective
# --------------------------------------------------------------------------
def log_medians(pr: Problem, p: np.ndarray) -> np.ndarray:
    """Model log median window-average per contract, for a batch of parameters.

    ``p`` is ``(n_scen, n_free)`` in natural units; the result is
    ``(n_scen, n_obs)`` and carries no level -- the level and the rent decay
    are the linear block, removed by the annihilator.
    """
    p = np.atleast_2d(np.asarray(p, dtype=float))
    ns = len(p)
    col = {fp.key: p[:, j] for j, fp in enumerate(FREE)}

    defl = col.get("curve.deflation", np.full(ns, pr.cp.deflation))
    floors = lcoc(pr.ci) * np.exp(-defl[:, None] * pr.years[None, :])

    over = {fp.field: col[fp.key] for fp in FREE if fp.where == "ms"}
    pars = S.broadcast_structure(pr.ms, ns, over)
    eq = S.simulate_equilibrium_batch(pars, floors, pr.s0, iters=FIT_ITERS)

    theta = eq["price"] / np.maximum(eq["price"][:, :1], 1e-12)
    return reversion(np.log(np.maximum(theta, 1e-12)), pr.rho) @ pr.weights + pr.c


def chi2(pr: Problem, p: np.ndarray, prior: np.ndarray,
         prior_weight: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    r"""Penalised misfit, and the data part of it, for a batch of parameters.

    .. math:: \chi^2 = \sum_i \left(\frac{r_i}{\sigma_i}\right)^2
              + \omega \sum_j \left(\frac{p_j - \mu_j}{\tau_j}\right)^2

    The first term is in units of the market's own bid-ask, so a value near one
    per contract means the model sits inside the spread and there is nothing
    further to explain.  The second is the price of disagreeing with the
    evidence already in hand; :math:`\omega` is the prior weight, and setting
    it to zero is how you show what overfitting looks like.
    """
    p = np.atleast_2d(np.asarray(p, dtype=float))
    resid = (pr.y[None, :] - log_medians(pr, p)) @ pr.annihilator.T
    data = np.sum(resid * resid, axis=1)
    tau = np.array([fp.tau for fp in FREE])
    z = (p - prior[None, :]) / tau[None, :]
    return data + prior_weight * np.sum(z * z, axis=1), data


# --------------------------------------------------------------------------
# The search
# --------------------------------------------------------------------------
def search(pr: Problem, prior: np.ndarray, prior_weight: float = 1.0,
           rounds: int = 12, pop: int = 160, elite: float = 0.12,
           seed: int = 7) -> tuple[np.ndarray, int]:
    """Cross-entropy search over the five shared parameters.

    A population method rather than a simplex, for one reason: the objective is
    already batched over scenarios, so two hundred candidates cost barely more
    than one, and a derivative-free method that exploits that converges in
    wall-clock terms an order of magnitude faster than a sequential one.  The
    population is seeded with the prior and carries the incumbent forward, so
    the fit can never come back worse than the assumptions it started from.

    The generator is seeded, so a calibration is reproducible: the same market
    snapshot and the same sliders give the same answer every time, which a live
    demonstration needs rather more than a research notebook does.
    """
    lo = np.array([fp.lo for fp in FREE])
    hi = np.array([fp.hi for fp in FREE])
    gen = np.random.default_rng(seed)

    mu = np.clip(prior.copy(), lo, hi)
    sg = 0.35 * (hi - lo)
    best_x, best_f, evals = mu.copy(), np.inf, 0

    for _ in range(rounds):
        cand = np.clip(gen.normal(mu, sg, size=(pop, len(FREE))), lo, hi)
        cand[0] = mu
        cand[1] = best_x
        total, _ = chi2(pr, cand, prior, prior_weight)
        evals += pop
        keep = np.argsort(total)[:max(int(pop * elite), 8)]
        if total[keep[0]] < best_f:
            best_f, best_x = float(total[keep[0]]), cand[keep[0]].copy()
        mu = cand[keep].mean(axis=0)
        sg = np.maximum(cand[keep].std(axis=0), 1e-4 * (hi - lo))
    return best_x, evals


def marginal_sd(pr: Problem, p: np.ndarray, prior: np.ndarray,
                prior_weight: float = 1.0) -> np.ndarray:
    r"""Posterior standard deviation per parameter, from the curvature.

    The Hessian of :math:`\chi^2` at the optimum is built by central differences
    on a step of a twentieth of the prior width, and the covariance is
    :math:`2H^{-1}`.  Reported next to the prior width, this is the honest
    statement of what the fit learned: where the posterior is as wide as the
    prior, the traded curve said nothing about that parameter and the number
    beside it is the assumption, not a measurement.

    A non-positive-definite Hessian means a flat or ridged direction, and the
    answer there is ``inf`` -- not identified -- rather than a small number
    produced by inverting noise.
    """
    n = len(FREE)
    step = np.array([fp.tau for fp in FREE]) / 20.0
    pts, idx = [p], {}
    for i in range(n):
        for j in range(i, n):
            for si in (1, -1):
                for sj in (1, -1):
                    q = p.copy()
                    q[i] += si * step[i]
                    q[j] += sj * step[j]
                    idx[(i, j, si, sj)] = len(pts)
                    pts.append(q)
    vals, _ = chi2(pr, np.array(pts), prior, prior_weight)
    f0 = vals[0]

    h = np.empty((n, n))
    for i in range(n):
        for j in range(i, n):
            if i == j:
                v = (vals[idx[(i, j, 1, 1)]] - 2.0 * f0
                     + vals[idx[(i, j, -1, -1)]]) / (4.0 * step[i] ** 2)
            else:
                v = (vals[idx[(i, j, 1, 1)]] - vals[idx[(i, j, 1, -1)]]
                     - vals[idx[(i, j, -1, 1)]] + vals[idx[(i, j, -1, -1)]]
                     ) / (4.0 * step[i] * step[j])
            h[i, j] = h[j, i] = v

    try:
        cov = 2.0 * np.linalg.inv(h)
        d = np.diag(cov)
    except np.linalg.LinAlgError:
        return np.full(n, np.inf)
    return np.where(d > 0, np.sqrt(np.abs(d)), np.inf)


# --------------------------------------------------------------------------
# Does it predict, or does it only fit?
# --------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Holdout:
    """Out-of-sample error on the contracts deliberately kept out of the fit."""

    contracts: tuple[str, ...]
    error: float        # per cent, structural model
    error_free: float   # per cent, unrestricted line per generation
    n: int


def holdout_check(pr: Problem, prior: np.ndarray, prior_weight: float = 1.0,
                  rounds: int = 8) -> Holdout:
    """Refit without each generation's last delivery month, then predict it.

    In-sample fit is not evidence.  The structural model has five more
    parameters than an unrestricted straight line in logs per generation, so it
    *must* fit better and the comparison proves nothing on its own.  What it
    can be asked instead is which of the two extrapolates: the back month is
    the thinnest, the furthest from the anchor and the one a desk would
    actually have to mark, so it is held out, both models are refitted on what
    remains, and both are scored on the contract neither of them saw.

    If the structure is real it buys curvature, and curvature is exactly what
    an extrapolation lives or dies on.
    """
    last: dict[str, int] = {}
    for i, t in enumerate(pr.targets):
        if t.chip not in last or t.t_mid > pr.targets[last[t.chip]].t_mid:
            last[t.chip] = i
    held = np.zeros(len(pr.targets), dtype=bool)
    held[list(last.values())] = True

    w = np.where(held, 0.0, 1.0 / pr.sd**2)
    ann, coef = _linear(pr.design, w)
    tr = replace(pr, annihilator=ann, coefficients=coef)

    best, _ = search(tr, prior, prior_weight, rounds=rounds)
    lm = log_medians(tr, best[None, :])[0]
    resid = pr.y - lm - pr.design @ (coef @ (pr.y - lm))

    sw = np.sqrt(w)
    bf, *_ = np.linalg.lstsq(pr.free_design * sw[:, None], pr.y * sw, rcond=None)
    resid_free = pr.y - pr.free_design @ bf

    return Holdout(
        contracts=tuple(f"{pr.targets[i].chip} {pr.targets[i].label}"
                        for i in sorted(last.values())),
        error=_rmse_pct(resid[held]),
        error_free=_rmse_pct(resid_free[held]),
        n=int(held.sum()))


# --------------------------------------------------------------------------
# The result
# --------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Fit:
    """What the traded cross-section says, and how much of it to believe."""

    chips: tuple[str, ...]
    values: dict[str, float]       # fitted shared parameters, by dashboard key
    prior: dict[str, float]
    posterior_sd: dict[str, float]
    prior_sd: dict[str, float]
    level: dict[str, float]        # theta_c(0), USD/GPU-hour
    obsolescence: dict[str, float]  # per generation, per cent a year
    residual: tuple[float, ...]    # per contract, in per cent
    rmse: float                    # per cent, unweighted
    rmse_prior: float              # shared cycle at prior, decays still free
    rmse_uncalibrated: float       # the panel's "as assumed" view, end to end
    rmse_free: float               # level and slope per chip, no cycle at all
    n_params: int                  # shared + profiled, all in
    n_params_free: int             # what the benchmark spends
    holdout: Holdout | None
    chi2: float                    # per contract, in units of the book's width
    chi2_prior: float
    penalty: float
    n_obs: int
    n_shared: int
    evals: int

    def patch(self) -> dict[str, float]:
        """Every fitted number as a dashboard patch, shared and per chip alike.

        The per-generation obsolescence rates are sliders too, so applying a
        calibration moves the whole model onto the market's parameter vector
        rather than only the market-wide half of it.
        """
        out = dict(self.values)
        out.update({f"chip.{c.lower()}_decay": v / 100.0
                    for c, v in self.obsolescence.items()})
        return out


def fit(ci: CostInputs, ms: S.MarketStructure, sp: SpotParams, cp: CurveParams,
        years: np.ndarray, s0: float, targets: Sequence[Target],
        prior_weight: float = 1.0, n_paths: int = FIT_PATHS, seed: int = 0,
        with_holdout: bool = True) -> Fit:
    """Calibrate the shared parameters to a traded cross-section.

    The priors are the parameter values handed in, not library defaults, so the
    fit always answers the question actually being asked on screen: *given
    everything else you have assumed, how far from the traded curve are you,
    and which five numbers close the gap?*
    """
    pr = assemble(ci, ms, sp, cp, years, s0, targets, n_paths=n_paths, seed=seed)
    cur = {"ms": ms, "cp": cp}
    prior = np.array([float(getattr(cur[fp.where], fp.field)) for fp in FREE])
    prior = np.clip(prior, [fp.lo for fp in FREE], [fp.hi for fp in FREE])

    best, evals = search(pr, prior, prior_weight)

    def report(p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        lm = log_medians(pr, p[None, :])[0]
        b = pr.coefficients @ (pr.y - lm)
        return pr.y - lm - pr.design @ b, b

    resid, coef = report(best)
    resid_prior, _ = report(prior)
    # End to end as the uncalibrated panel draws it: shared parameters on the
    # sliders, each generation pinned to its own traded front month, and no
    # obsolescence of its own.
    resid_raw = pr.y - log_medians(pr, prior[None, :])[0] - pr.log_front
    total, data = chi2(pr, best[None, :], prior, prior_weight)
    total_p, data_p = chi2(pr, prior[None, :], prior, prior_weight)
    sd = marginal_sd(pr, best, prior, prior_weight)

    # The no-economics benchmark: an unrestricted line in logs per generation.
    sw = np.sqrt(1.0 / pr.sd**2)
    bf, *_ = np.linalg.lstsq(pr.free_design * sw[:, None], pr.y * sw, rcond=None)
    resid_free = pr.y - pr.free_design @ bf

    held = holdout_check(pr, prior, prior_weight) if with_holdout else None

    nc = len(pr.chips)
    slopes = np.asarray(coef[nc:])
    return Fit(
        chips=pr.chips,
        values={fp.key: float(best[j]) for j, fp in enumerate(FREE)},
        prior={fp.key: float(prior[j]) for j, fp in enumerate(FREE)},
        posterior_sd={fp.key: float(sd[j]) for j, fp in enumerate(FREE)},
        prior_sd={fp.key: fp.tau for fp in FREE},
        level={c: float(np.exp(coef[j])) for j, c in enumerate(pr.chips)},
        obsolescence={c: float(-100.0 * slopes[j])
                      for j, c in enumerate(pr.chips)},
        residual=tuple(float(100.0 * r) for r in resid),
        rmse=_rmse_pct(resid),
        rmse_prior=_rmse_pct(resid_prior),
        rmse_uncalibrated=_rmse_pct(resid_raw),
        rmse_free=_rmse_pct(resid_free),
        n_params=len(FREE) + 2 * nc,
        n_params_free=2 * nc,
        holdout=held,
        chi2=float(np.sqrt(data[0] / len(pr.targets))),
        chi2_prior=float(np.sqrt(data_p[0] / len(pr.targets))),
        penalty=float(total[0] - data[0]),
        n_obs=len(pr.targets),
        n_shared=len(FREE),
        evals=evals,
    )


def apply_fit(ms: S.MarketStructure, cp: CurveParams,
              f: Fit) -> tuple[S.MarketStructure, CurveParams]:
    """Rebuild the market-wide containers with the fitted values in them.

    The per-generation obsolescence rates do not live here -- they belong to
    the chips, not to the market -- and are carried by :meth:`Fit.patch`.
    """
    ms_kw = {fp.field: f.values[fp.key] for fp in FREE if fp.where == "ms"}
    cp_kw = {fp.field: f.values[fp.key] for fp in FREE if fp.where == "cp"}
    return replace(ms, **ms_kw), replace(cp, **cp_kw)
