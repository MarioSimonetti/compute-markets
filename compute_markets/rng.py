"""Cached common random numbers.

Every Monte Carlo routine in this package draws its randomness here rather than
from a fresh ``default_rng`` call.  Two deliberate consequences:

1.  **Speed.**  Variates are generated once per ``(shape, seed, stream)`` and
    cached, so moving a slider re-runs only the cheap pathwise transformation --
    typically a handful of vectorised numpy ops over a preallocated block.

2.  **Smoothness and valid sensitivities.**  With the noise held fixed, output
    moves only through the model, not through fresh sampling error.  Curves
    slide rather than jitter as a parameter is dragged, and a finite-difference
    sensitivity is meaningful at a small bump size because the Monte Carlo error
    largely cancels between the two legs.

Arrays are returned read-only: callers must transform, never mutate in place.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

_MAX_CELLS = 40_000_000  # ~320 MB of float64 per cached block, hard ceiling


def _frozen(a: np.ndarray) -> np.ndarray:
    a.flags.writeable = False
    return a


@lru_cache(maxsize=64)
def normals(n_paths: int, n_steps: int, seed: int = 0, stream: int = 0) -> np.ndarray:
    """Standard normal block of shape ``(n_paths, n_steps)``, cached and read-only.

    ``stream`` selects an independent source of randomness (diffusion, jump
    sizes, jump counts, hazard rate, ...) so that bumping a parameter that only
    touches one stream leaves the others bit-identical.
    """
    _check(n_paths, n_steps)
    rng = np.random.default_rng((seed, stream, n_paths, n_steps))
    return _frozen(rng.standard_normal((n_paths, n_steps)))


@lru_cache(maxsize=64)
def uniforms(n_paths: int, n_steps: int, seed: int = 0, stream: int = 0) -> np.ndarray:
    """Uniform(0,1) block of shape ``(n_paths, n_steps)``, cached and read-only.

    Used for jump counts via the Poisson inverse CDF.  Holding the uniforms
    fixed makes the realised jump count a monotone step function of the
    intensity, so raising lambda only ever *adds* jumps to a path.
    """
    _check(n_paths, n_steps)
    rng = np.random.default_rng((seed, 9_000 + stream, n_paths, n_steps))
    return _frozen(rng.random((n_paths, n_steps)))


def pow2_at_least(n: int) -> int:
    """Smallest power of two greater than or equal to ``n`` (minimum 2)."""
    return int(2 ** max(1, int(np.ceil(np.log2(max(int(n), 1))))))


@lru_cache(maxsize=16)
def sobol(m: int, d: int, seed: int = 0) -> np.ndarray:
    """Scrambled Sobol points in ``[0,1)^d``, shape ``(2**m, d)``.

    Used for the parameter-space sweeps in :mod:`compute_markets.uq`, where the
    integrand is smooth in the parameters and quasi-Monte Carlo converges far
    faster than pseudo-random sampling.

    The sample size is given as an **exponent**, not a count, because a Sobol
    sequence only has its balance (low-discrepancy) property at
    :math:`n = 2^m`.  Taking an arbitrary prefix -- 48 points, say -- quietly
    forfeits exactly the convergence advantage the sequence was chosen for, so
    the API makes that impossible to do by accident rather than warning about it
    afterwards.
    """
    from scipy.stats import qmc

    n = 2 ** int(m)
    _check(n, max(d, 1))
    eng = qmc.Sobol(d=d, scramble=True, seed=seed)
    return _frozen(eng.random_base2(int(m)))


def _check(n_paths: int, n_steps: int) -> None:
    if n_paths <= 0 or n_steps <= 0:
        raise ValueError(f"shape must be positive, got ({n_paths}, {n_steps})")
    if n_paths * n_steps > _MAX_CELLS:
        raise ValueError(
            f"requested {n_paths}x{n_steps} = {n_paths * n_steps:,} variates, "
            f"ceiling is {_MAX_CELLS:,}"
        )


def clear_cache() -> None:
    """Drop every cached block (used by the tests, and on demand from the UI)."""
    for fn in (normals, uniforms, sobol):
        fn.cache_clear()


def cache_report() -> dict[str, int]:
    """Cache hit/miss counters, surfaced on the dashboard's diagnostics strip."""
    out: dict[str, int] = {}
    for fn in (normals, uniforms, sobol):
        info = fn.cache_info()
        out[f"{fn.__name__}_hits"] = info.hits
        out[f"{fn.__name__}_misses"] = info.misses
    return out
