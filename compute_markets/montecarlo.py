r"""Geometric Brownian motion, simulated, and checked against its closed form.

This module is deliberately free of the rest of the pricing stack.  It is the
textbook model in its simplest honest form,

.. math::  dS_t = \mu S_t\,dt + \sigma S_t\,dW_t ,

and the point of keeping it textbook is that it has an exact answer.  Under GBM
:math:`\ln S_T` is Gaussian, so the terminal distribution is lognormal and every
statistic the simulation estimates also has a closed form.  Putting the two side
by side -- with the Monte Carlo standard error that says how close they *should*
be -- is the test of the simulator, not decoration.

Two implementation choices carry the correctness:

* **Exact log-step, not Euler.**  Each step multiplies by
  :math:`\exp((\mu-\tfrac12\sigma^2)\Delta t + \sigma\sqrt{\Delta t}\,Z)`.  That
  is the exact transition law, so the simulated :math:`S_t` has the correct
  distribution at every grid point for *any* step count; the step count only
  controls how many points of each path are observed.  An Euler step
  :math:`S(1+\mu\Delta t+\sigma\sqrt{\Delta t}Z)` has a discretisation bias and
  can go negative.
* **A seeded generator.**  The same inputs give the same paths, so a number on
  the screen can be reproduced and a change in it is a change in the inputs, not
  in the dice.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import NormalDist

import numpy as np

_N = NormalDist()

#: Paths drawn on the chart.  The statistics use every path; the chart does not
#: need more than a handful to show what one realisation looks like.
SAMPLE_PATHS = 40

QUANTILES = (0.05, 0.25, 0.50, 0.75, 0.95)


@dataclass(frozen=True, slots=True)
class GBM:
    """The model: spot, drift and volatility, both per year."""

    s0: float
    mu: float
    sigma: float


@dataclass(frozen=True, slots=True)
class Run:
    """The experiment: horizon, resolution, sample size, seed."""

    horizon: float
    n_steps: int
    n_paths: int
    seed: int


# ----------------------------------------------------------------- closed form
def log_moments(m: GBM, t: np.ndarray | float) -> tuple[np.ndarray, np.ndarray]:
    """Mean and standard deviation of ``ln S_t``."""
    t = np.asarray(t, dtype=float)
    return (np.log(m.s0) + (m.mu - 0.5 * m.sigma**2) * t,
            m.sigma * np.sqrt(t))


def exact_mean(m: GBM, t: np.ndarray | float) -> np.ndarray:
    """:math:`E[S_t] = S_0 e^{\\mu t}` -- the drift is the *mean* growth rate."""
    return m.s0 * np.exp(m.mu * np.asarray(t, dtype=float))


def exact_median(m: GBM, t: np.ndarray | float) -> np.ndarray:
    """:math:`S_0 e^{(\\mu-\\sigma^2/2)t}` -- the Ito drag sits between this and the mean."""
    return m.s0 * np.exp((m.mu - 0.5 * m.sigma**2) * np.asarray(t, dtype=float))


def exact_sd(m: GBM, t: np.ndarray | float) -> np.ndarray:
    """:math:`S_0 e^{\\mu t}\\sqrt{e^{\\sigma^2 t}-1}`."""
    t = np.asarray(t, dtype=float)
    return exact_mean(m, t) * np.sqrt(np.expm1(m.sigma**2 * t))


def exact_quantile(m: GBM, t: np.ndarray | float, p: float) -> np.ndarray:
    """Lognormal quantile: ``exp(mean + z_p * sd)`` of the log."""
    mean, sd = log_moments(m, t)
    return np.exp(mean + _N.inv_cdf(p) * sd)


def exact_prob_below(m: GBM, t: float, level: float) -> float:
    """:math:`P(S_t<L)=\\Phi\\big((\\ln L-\\ln S_0-(\\mu-\\sigma^2/2)t)/(\\sigma\\sqrt t)\\big)`."""
    mean, sd = log_moments(m, t)
    return _N.cdf((np.log(level) - float(mean)) / float(sd))


def _lognormal_pdf(m: GBM, t: float, x: float) -> float:
    mean, sd = log_moments(m, t)
    z = (np.log(x) - float(mean)) / float(sd)
    return float(np.exp(-0.5 * z * z) / (x * float(sd) * np.sqrt(2.0 * np.pi)))


# ------------------------------------------------------------------ simulation
def simulate(m: GBM, run: Run) -> tuple[np.ndarray, np.ndarray]:
    """``(t, paths)``: a ``(n_steps+1,)`` grid and ``(n_paths, n_steps+1)`` levels."""
    dt = run.horizon / run.n_steps
    rng = np.random.default_rng(run.seed)
    z = rng.standard_normal((run.n_paths, run.n_steps))
    inc = (m.mu - 0.5 * m.sigma**2) * dt + m.sigma * np.sqrt(dt) * z
    logs = np.empty((run.n_paths, run.n_steps + 1))
    logs[:, 0] = np.log(m.s0)
    np.cumsum(inc, axis=1, out=logs[:, 1:])
    logs[:, 1:] += logs[:, :1]
    return np.linspace(0.0, run.horizon, run.n_steps + 1), np.exp(logs)


def _row(name: str, mc: float, exact: float, se: float, fmt: str) -> dict:
    z = (mc - exact) / se if se > 0 else 0.0
    return {"name": name, "mc": mc, "exact": exact, "se": se, "z": z, "fmt": fmt}


def analyse(m: GBM, run: Run) -> dict[str, object]:
    """Simulate, then report the fan, a few paths, and the terminal table.

    Each table row carries the Monte Carlo estimate, the closed form, the
    standard error of the estimate and their gap *in standard errors*.  A
    correct simulator puts that last number inside roughly +/-2 on almost every
    row, which is the single line worth reading.
    """
    t, paths = simulate(m, run)
    n = run.n_paths
    T = run.horizon
    st = paths[:, -1]

    qs = np.quantile(paths, QUANTILES, axis=0)
    fan = {f"p{int(p * 100):02d}": q for p, q in zip(QUANTILES, qs)}
    exact_fan = {f"p{int(p * 100):02d}": exact_quantile(m, t, p)
                 for p in QUANTILES}
    # The closed form at t=0 is a degenerate point mass; keep the grid finite.
    for k in exact_fan:
        exact_fan[k][0] = m.s0

    mean, sd = float(st.mean()), float(st.std(ddof=1))
    med = float(np.median(st))
    kurt = float(np.mean((st - mean) ** 4) / max(sd**4, 1e-300))

    rows = [
        _row("E[S_T]", mean, float(exact_mean(m, T)), sd / np.sqrt(n), "usd"),
        _row("Median", med, float(exact_median(m, T)),
             0.5 / (_lognormal_pdf(m, T, float(exact_median(m, T)))
                    * np.sqrt(n)), "usd"),
        # sd of the sample sd: sqrt((kurtosis - 1) / (4 n)) * sd.
        _row("Std dev", sd, float(exact_sd(m, T)),
             sd * np.sqrt(max(kurt - 1.0, 0.0) / (4.0 * n)), "usd"),
    ]
    for p in (0.05, 0.95):
        qx = float(exact_quantile(m, T, p))
        rows.append(_row(
            f"{int(p * 100)}th percentile", float(np.quantile(st, p)), qx,
            float(np.sqrt(p * (1 - p) / n) / _lognormal_pdf(m, T, qx)), "usd"))
    p_down = float(np.mean(st < m.s0))
    rows.append(_row("P(S_T < S_0)", p_down, exact_prob_below(m, T, m.s0),
                     float(np.sqrt(max(p_down * (1 - p_down), 1e-12) / n)),
                     "pct"))

    return {
        "t": t,
        "fan": fan,
        "exact_fan": exact_fan,
        "mean": paths.mean(axis=0),
        "exact_mean": exact_mean(m, t),
        "exact_median": exact_median(m, t),
        "sample": paths[:SAMPLE_PATHS],
        "rows": rows,
        "ito_drag": 0.5 * m.sigma**2,
        "terminal_cv": float(np.sqrt(np.expm1(m.sigma**2 * T))),
    }
