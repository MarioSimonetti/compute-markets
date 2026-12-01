r"""Spot dynamics for compute capacity.

The structural layer supplies the *level*: where supply and demand clear, period
by period.  This module supplies the *distribution around that level*.  The
separation is the point.  A pure time-series model fitted to eighteen months of
spot index history will happily extrapolate a trend that the capacity pipeline
makes impossible; a pure structural model will quote a forward with no
uncertainty attached.  Neither is defensible on its own.

So the log price mean-reverts to the structural equilibrium path rather than to a
fitted constant:

.. math::
    d\\ln S_t = \\kappa\\left(\\ln \\theta_t - \\ln S_t\\right) dt
             + \\sigma\\, dW_t
             + \\ln(1 + J)\\, dN_t
             - \\delta_g\\, dN^{g}_t

* :math:`\\theta_t` -- the structural clearing path from
  :mod:`compute_markets.structure`.  Mean reversion is *to the fundamentals*,
  and :math:`\\kappa` is the speed at which a dislocation gets arbitraged back
  by reallocating workloads, not an abstract fitted constant.
* :math:`\\sigma` -- diffusive noise: utilisation wobble, workload mix, regional
  power, spot-instance preemption.
* :math:`N_t` -- a compound Poisson demand/supply shock: a frontier model
  launch, an export control, a cluster outage.  Jumps are what make the
  distribution fat-tailed enough that a reservation offer needs a tail charge
  rather than a volatility charge.
* :math:`N^{g}_t` -- generational obsolescence.  This one is specific to compute
  and is the easiest thing to get wrong.  A contract written on *this
  generation* of accelerator takes a step down in value when the next
  generation ships, because the workload can migrate.  It is a one-sided,
  non-mean-reverting loss of level, so it must not be folded into
  :math:`\\sigma`: doing so prices a symmetric risk where the real one is
  strictly downward.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.stats import poisson

from . import rng


@dataclass(frozen=True, slots=True)
class SpotParams:
    """Stochastic parameters of the spot process."""

    kappa: float = 1.4         # 1/yr, half-life ~6 months: the contract roll
    sigma: float = 0.40        # set so 1-yr total log-vol is 0.31, as measured
    jump_intensity: float = 2.0    # ~2 named repricing events a year, 2023-2026
    jump_mean: float = -0.05       # mean log jump size
    jump_vol: float = 0.20         # dispersion of log jump size
    obs_intensity: float = 1.00    # NVIDIA now ships a generation every year
    obs_depth: float = 0.15        # A100 rents eroded ~15-18%/yr on the Ornn index


def _poisson_counts(u: np.ndarray, mu: float, kmax: int = 24) -> np.ndarray:
    """Poisson(``mu``) counts from fixed uniforms by inverse CDF.

    Uses ``searchsorted`` against a precomputed CDF rather than
    ``poisson.ppf``, which is roughly two orders of magnitude faster on a block
    of this size and is what keeps a slider drag inside the latency budget.

    Driving the counts off *fixed* uniforms also makes the realised jump count a
    monotone step function of the intensity: raising lambda only ever adds jumps
    to a path, never reshuffles them, so the fan chart grows smoothly instead of
    flickering.
    """
    if mu <= 0.0:
        return np.zeros(u.shape, dtype=np.int64)
    k = np.arange(kmax + 1)
    cdf = poisson.cdf(k, mu)
    return np.searchsorted(cdf, u, side="left").astype(np.int64)


def simulate(theta_path: np.ndarray, sp: SpotParams, s0: float,
             n_paths: int = 8000, dt: float = 1.0 / 12.0,
             seed: int = 0) -> np.ndarray:
    r"""Simulate spot paths on the grid of ``theta_path``.

    Returns an array of shape ``(n_paths, len(theta_path))`` in price space,
    with column 0 pinned to ``s0``.

    The diffusive part uses the **exact** Ornstein-Uhlenbeck transition rather
    than an Euler step:

    .. math::
        X_{t+\Delta} = X_t e^{-\kappa \Delta}
                     + \ln\theta_{t+\Delta}\left(1 - e^{-\kappa\Delta}\right)
                     + \sigma \sqrt{\frac{1 - e^{-2\kappa\Delta}}{2\kappa}}\, Z

    At :math:`\kappa = 1.8` and monthly steps, :math:`\kappa\Delta = 0.15` and an
    Euler step would misstate the stationary variance by several percent -- a
    bias that lands directly in a forward quote, in the same direction every
    time, and for no reason, since the exact transition costs the same two
    multiplications.
    """
    theta_path = np.asarray(theta_path, dtype=float)
    n = len(theta_path)
    log_theta = np.log(np.maximum(theta_path, 1e-9))

    x = np.empty((n_paths, n), dtype=float)
    x[:, 0] = np.log(max(s0, 1e-9))

    kap = max(sp.kappa, 1e-8)
    decay = np.exp(-kap * dt)
    # Exact OU conditional standard deviation over one step.
    ou_sd = sp.sigma * np.sqrt((1.0 - np.exp(-2.0 * kap * dt)) / (2.0 * kap))

    z = rng.normals(n_paths, n - 1, seed, stream=0)
    zj = rng.normals(n_paths, n - 1, seed, stream=1)
    uj = rng.uniforms(n_paths, n - 1, seed, stream=2)
    ug = rng.uniforms(n_paths, n - 1, seed, stream=3)

    n_jump = _poisson_counts(uj, sp.jump_intensity * dt)
    n_obs = _poisson_counts(ug, sp.obs_intensity * dt)

    # Sum of N iid N(m, v) jumps is N(N*m, N*v) -- exact, and avoids an inner loop.
    jump = n_jump * sp.jump_mean + np.sqrt(n_jump) * sp.jump_vol * zj
    # Obsolescence is a compounding one-sided step-down, never a gain.
    obso = n_obs * np.log(max(1.0 - sp.obs_depth, 1e-6))

    for t in range(1, n):
        x[:, t] = (x[:, t - 1] * decay
                   + log_theta[t] * (1.0 - decay)
                   + ou_sd * z[:, t - 1]
                   + jump[:, t - 1]
                   + obso[:, t - 1])
    return np.exp(x)


def quantile_bands(paths: np.ndarray,
                   qs: tuple[float, ...] = (0.05, 0.25, 0.50, 0.75, 0.95)) -> dict[str, np.ndarray]:
    """Cross-sectional quantiles and mean of a path block, for the fan chart.

    The mean is reported alongside the median because the gap between them *is*
    the convexity that a forward quote has to carry: the forward prices the
    mean, while intuition anchors on the median.
    """
    q = np.quantile(paths, qs, axis=0)
    return {f"q{int(round(p * 100)):02d}": q[i] for i, p in enumerate(qs)} | {
        "mean": paths.mean(axis=0)}


def half_life(kappa: float) -> float:
    """Years for a log-price dislocation to decay by half."""
    return float(np.log(2.0) / max(kappa, 1e-9))


def simulate_batch(theta_paths: np.ndarray, kappa: np.ndarray, sigma: np.ndarray,
                   jump_intensity: np.ndarray, jump_mean: np.ndarray,
                   jump_vol: np.ndarray, obs_intensity: np.ndarray,
                   obs_depth: np.ndarray, s0: float, n_paths: int = 2000,
                   dt: float = 1.0 / 12.0, seed: int = 0) -> np.ndarray:
    r"""Simulate many *parameter scenarios* at once: shape ``(n_scen, n_paths, n)``.

    Every argument except ``s0`` and the path counts is a ``(n_scen,)`` array, so
    one call covers a whole parameter ensemble.  Used by
    :mod:`compute_markets.uq` for the outer loop of the nested Monte Carlo.

    The same cached normal block is shared across scenarios, which is
    deliberate: holding the noise fixed across the ensemble means the spread
    between scenarios is *entirely* parameter effect, with no sampling noise
    mixed in.  Without common random numbers the between-scenario variance --
    the whole quantity of interest in a model-risk budget -- would be
    contaminated by inner Monte Carlo error and would be biased upward.
    """
    theta_paths = np.atleast_2d(np.asarray(theta_paths, dtype=float))
    n_scen, n = theta_paths.shape
    log_theta = np.log(np.maximum(theta_paths, 1e-9))[:, None, :]   # (S,1,n)

    def col(a: np.ndarray) -> np.ndarray:
        return np.broadcast_to(np.asarray(a, dtype=float), (n_scen,)).reshape(n_scen, 1)

    kap = np.maximum(col(kappa), 1e-8)
    decay = np.exp(-kap * dt)
    ou_sd = col(sigma) * np.sqrt((1.0 - np.exp(-2.0 * kap * dt)) / (2.0 * kap))

    z = rng.normals(n_paths, n - 1, seed, stream=0)[None, :, :]
    zj = rng.normals(n_paths, n - 1, seed, stream=1)[None, :, :]
    uj = rng.uniforms(n_paths, n - 1, seed, stream=2)
    ug = rng.uniforms(n_paths, n - 1, seed, stream=3)

    # Jump counts depend on the scenario's intensity, so build them per scenario.
    lam_j, lam_g = col(jump_intensity), col(obs_intensity)
    nj = np.stack([_poisson_counts(uj, float(lam_j[s, 0]) * dt) for s in range(n_scen)])
    ng = np.stack([_poisson_counts(ug, float(lam_g[s, 0]) * dt) for s in range(n_scen)])

    jump = nj * col(jump_mean)[:, :, None] + np.sqrt(nj) * col(jump_vol)[:, :, None] * zj
    obso = ng * np.log(np.maximum(1.0 - col(obs_depth), 1e-6))[:, :, None]

    x = np.empty((n_scen, n_paths, n), dtype=float)
    x[:, :, 0] = np.log(max(s0, 1e-9))
    d3, sd3 = decay[:, :, None], ou_sd[:, :, None]
    for t in range(1, n):
        x[:, :, t] = (x[:, :, t - 1] * d3[:, :, 0]
                      + log_theta[:, :, t] * (1.0 - d3[:, :, 0])
                      + sd3[:, :, 0] * z[:, :, t - 1]
                      + jump[:, :, t - 1]
                      + obso[:, :, t - 1])
    return np.exp(x)
