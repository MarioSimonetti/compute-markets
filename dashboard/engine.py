r"""Cached evaluation of the shared model stack.

Nine tabs read from one upstream solve: cost floor, structural equilibrium,
spot paths, forward curve, risk-neutral paths.  Recomputing that per tab would
be wasteful and -- worse -- would let two tabs disagree about the same number.

So the solve is a pure function of a frozen :class:`Scenario` and is memoised.
Three things make the cache actually hit:

* every parameter container is a frozen, slotted dataclass, hence hashable;
* slider values are rounded to their declared step before the key is built
  (see :func:`dashboard.controls.read`), so float noise cannot miss the cache;
* the Monte Carlo noise comes from :mod:`compute_markets.rng`, which caches the
  variate blocks separately, so even a genuine cache miss does not pay to
  regenerate randomness.

The net effect is that dragging one slider re-runs only the arithmetic that
actually depends on it, and the tabs that do not depend on it return instantly.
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


def _mk(cls, vals: dict[str, float]):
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
    from .controls import group

    return Scenario(
        ci=_mk(CostInputs, group(vals, "cost")),
        ms=_mk(MarketStructure, group(vals, "struct")),
        sp=_mk(SpotParams, group(vals, "spot")),
        cp=_mk(C.CurveParams, group(vals, "curve")),
        horizon_months=int(vals.get("engine.horizon_months", 36)),
        n_paths=int(vals.get("engine.n_paths", 6_000)),
        s0=float(vals.get("spot.s0", 3.05)),
    )


@lru_cache(maxsize=64)
def solve(sc: Scenario) -> dict[str, object]:
    """Evaluate the whole stack for one scenario.

    Order matters and is the argument of the whole repository: the cost floor
    anchors the structural clearing path, the clearing path anchors the
    stochastic model's reversion level, the paths give the physical expectation,
    and the risk premium turns that into a quote.  Nothing downstream invents a
    level that the layer above it cannot account for.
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


class Timer:
    """Context manager reporting elapsed milliseconds.

    Used to put a live latency figure on each tab.  It is there because
    "interactive" is a claim that should be measurable rather than asserted --
    and because watching the number while dragging a slider is the fastest way
    to notice that a panel has quietly become expensive.
    """

    def __enter__(self) -> "Timer":
        self._t = time.perf_counter()
        return self

    def __exit__(self, *_exc) -> None:
        self.ms = (time.perf_counter() - self._t) * 1e3

    def __str__(self) -> str:
        ms = getattr(self, "ms", 0.0)
        # A cache hit genuinely costs microseconds; printing "0 ms" reads as a
        # broken timer rather than as a fast one.
        return "<1 ms" if ms < 1.0 else f"{ms:.0f} ms"


def cache_stats() -> str:
    """One-line cache summary for the diagnostics badge."""
    i = solve.cache_info()
    total = i.hits + i.misses
    rate = (100.0 * i.hits / total) if total else 0.0
    return f"solve cache {i.hits}/{total} ({rate:.0f}%)"


@lru_cache(maxsize=32)
def solve_uq(sc: Scenario, n_draws: int, n_paths: int,
             prior_width: float) -> dict[str, object]:
    """Memoised nested Monte Carlo for a scenario.

    The ensemble is the most expensive object in the app -- a few hundred
    milliseconds for 64 parameter draws -- and it depends only on the *market*
    scenario and the priors, never on desk policy.

    That distinction is what makes the quote tab usable.  Risk aversion, the
    CVaR level, the funding spread, ticket size and the reserve multiplier all
    change the quote without changing the ensemble, so dragging any of them is a
    cache hit and the waterfall redraws in a few milliseconds.  Only a genuine
    change to the market model or to the priors pays for the nested loop again.
    """
    from compute_markets import uq as _uq

    st = _uq.UQSettings(n_draws=int(n_draws), n_paths=int(n_paths),
                        prior_width=float(prior_width))
    years = np.arange(sc.horizon_months + 1) / 12.0
    return _uq.ensemble(sc.ci, sc.ms, sc.sp, sc.cp, years, sc.s0, st)


def uq_cache_stats() -> str:
    i = solve_uq.cache_info()
    total = i.hits + i.misses
    return f"uq cache {i.hits}/{total}"
