r"""Cached evaluation of the shared model stack.

Every screen reads from one upstream solve: cost floor, structural
equilibrium, spot paths, forward curve, risk-neutral paths.  Recomputing that
per request would be wasteful and -- worse -- would let two panels disagree
about the same number.

So the solve is a pure function of a frozen :class:`Scenario` and is memoised.
Three things make the cache actually hit:

* every parameter container is a frozen, slotted dataclass, hence hashable;
* slider values are rounded to their declared step before the key is built
  (see :func:`server.params.clean`), so float noise cannot miss the cache;
* the Monte Carlo noise comes from :mod:`compute_markets.rng`, which caches the
  variate blocks separately, so even a genuine cache miss does not pay to
  regenerate randomness.

The net effect is that dragging one slider re-runs only the arithmetic that
actually depends on it.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, fields
from functools import lru_cache

import numpy as np

from compute_markets import curve as C
from compute_markets import structure as S
from compute_markets.lcoc import CostInputs, cash_cost, deflated_floor, lcoc
from compute_markets.spot import SpotParams, simulate
from compute_markets.structure import MarketStructure

from .params import group


def mk(cls, vals: dict[str, float]):
    """Build a dataclass from a parameter dict, ignoring anything it lacks."""
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in vals.items() if k in names})


@dataclass(frozen=True, slots=True)
class Scenario:
    """A fully specified market state -- the cache key for :func:`solve`."""

    ci: CostInputs
    ms: MarketStructure
    sp: SpotParams
    cp: C.CurveParams
    horizon_months: int = 36
    n_paths: int = 6_000
    s0: float = 3.05
    seed: int = 0


def scenario(vals: dict[str, float]) -> Scenario:
    """Assemble a :class:`Scenario` from namespaced control values."""
    return Scenario(
        ci=mk(CostInputs, group(vals, "cost")),
        ms=mk(MarketStructure, group(vals, "struct")),
        sp=mk(SpotParams, group(vals, "spot")),
        cp=mk(C.CurveParams, group(vals, "curve")),
        horizon_months=int(vals.get("engine.horizon_months", 36)),
        n_paths=int(vals.get("engine.n_paths", 6_000)),
        s0=float(vals.get("spot.s0", 3.05)),
    )


@lru_cache(maxsize=96)
def solve(sc: Scenario) -> dict[str, object]:
    """Evaluate the whole stack for one scenario.

    Order matters and is the argument of the whole repository: the cost floor
    anchors the structural clearing path, the clearing path anchors the
    stochastic model's reversion level, the paths give the physical
    expectation, and the risk premium turns that into a quote.  Nothing
    downstream invents a level that the layer above it cannot account for.
    """
    years = np.arange(sc.horizon_months + 1) / 12.0
    floor = deflated_floor(sc.ci, years, sc.cp.deflation)
    eq = S.simulate_equilibrium(sc.ms, floor, sc.s0)
    paths = simulate(eq["price"], sc.sp, sc.s0, n_paths=sc.n_paths, seed=sc.seed)
    cv = C.build(paths, years, sc.ci, sc.cp)
    paths_q = C.to_risk_neutral(paths, cv)
    return {
        "scenario": sc,
        "years": years,
        "floor": floor,
        "lcoc": lcoc(sc.ci),
        "cash_cost": cash_cost(sc.ci),
        "eq": eq,
        "paths": paths,
        "paths_q": paths_q,
        "curve": cv,
        "shape": C.shape_metrics(years, cv["forward"], sc.s0),
        "violations": C.bound_violations(cv),
    }


@lru_cache(maxsize=48)
def solve_uq(sc: Scenario, n_draws: int, n_paths: int,
             prior_width: float) -> dict[str, object]:
    """Memoised nested Monte Carlo for a scenario.

    The ensemble is the most expensive object in the app and it depends only on
    the *market* scenario and the priors, never on desk policy.  That
    distinction is what makes the quote screen usable: risk aversion, the CVaR
    level, the funding spread, ticket size and the reserve multiplier all change
    the quote without changing the ensemble, so dragging any of them is a cache
    hit and the waterfall redraws in a few milliseconds.
    """
    from compute_markets import uq as _uq

    st = _uq.UQSettings(n_draws=int(n_draws), n_paths=int(n_paths),
                        prior_width=float(prior_width))
    years = np.arange(sc.horizon_months + 1) / 12.0
    return _uq.ensemble(sc.ci, sc.ms, sc.sp, sc.cp, years, sc.s0, st)


class Timer:
    """Context manager reporting elapsed milliseconds.

    Every response carries one, because "interactive" is a claim that should be
    measurable rather than asserted.
    """

    def __enter__(self) -> "Timer":
        self._t = time.perf_counter()
        return self

    def __exit__(self, *_exc) -> None:
        self.ms = (time.perf_counter() - self._t) * 1e3


def cache_stats() -> dict[str, object]:
    """Cache summary for the diagnostics badge."""
    i, j = solve.cache_info(), solve_uq.cache_info()
    total = i.hits + i.misses
    return {
        "solve_hits": i.hits,
        "solve_total": total,
        "solve_rate": round(100.0 * i.hits / total, 0) if total else 0.0,
        "uq_hits": j.hits,
        "uq_total": j.hits + j.misses,
    }


def window(years: np.ndarray, t1: float, t2: float) -> tuple[float, float]:
    """Clamp a requested delivery window onto the solved horizon."""
    hi = float(years[-1])
    a = min(max(float(t1), 0.0), hi)
    b = min(max(float(t2), a + 1.0 / 12.0), hi)
    return a, b
