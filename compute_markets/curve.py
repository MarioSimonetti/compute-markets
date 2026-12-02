r"""Forward curve construction for an asset with no observable forward market.

This is the module the whole repository exists for, so it is worth being precise
about what *cannot* be done here.

For a storable commodity the forward is pinned to spot by cash-and-carry: buy
the physical, finance it, store it, deliver it.  Any gap is an arbitrage.  That
argument is **unavailable for compute**.  A GPU-hour is not storable -- an
unsold hour is destroyed, not inventoried -- so there is no trade that forces
:math:`F(0,T)` into a band around :math:`S_0`.  Quoting a compute forward by
"spot plus carry" is not a simplification, it is a category error.

What replaces it is a chain of three statements, each separately defensible:

1.  **Expectation.**  :math:`F(0,T) = \\mathbb{E}^{\\mathbb{Q}}[S_T]`.  With no
    traded forward there is no market-implied :math:`\\mathbb{Q}`, so the
    expectation is taken under the structural model and then adjusted.

2.  **Risk premium.**  The physical-to-risk-neutral wedge is a price for risk
    transfer, written as a Sharpe ratio on the quantity of risk actually
    transferred rather than as an unexplained discount rate:

    .. math::
        F(0,T) = \\mathbb{E}^{\\mathbb{P}}[S_T]\\,
                 \\exp\\!\\left(-\\lambda\\, v(T)\\right),
        \\qquad v(T) = \\mathrm{sd}\\!\\left[\\ln S_T\\right]

    :math:`\\lambda` is a Sharpe ratio, so its plausible range is knowable
    a priori (roughly 0.1-0.5) in a way that a discount rate is not, and the
    premium automatically scales with the risk being laid off.  Positive
    :math:`\\lambda` means capacity owners -- structurally long physical compute
    -- dominate hedging flow and will sell forward below expected spot.

3.  **Bounds.**  Production economics replace the arbitrage band:

    * *Floor*: an operator whose capex is sunk sells down to cash cost rather
      than idle the fleet.
    * *Ceiling*: a buyer with access to capital can self-build.  The forward
      cannot exceed the levelised cost of self-build at the buyer's own cost of
      capital -- that is the buyer's walk-away, and it is the binding constraint
      on the long end.

A quote outside those bounds is not aggressive, it is wrong, and the dashboard
shades the band so that is visible at a glance.

Delivery convention follows power rather than metals: compute is bought as a
*strip* of hours over a window, so the tradeable object is the average forward
over the delivery period,

.. math:: F^{[T_1,T_2]} = \\frac{1}{T_2 - T_1}\\int_{T_1}^{T_2} F(0,u)\\, du
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from .lcoc import CostInputs, cash_cost, deflated_floor, lcoc


@dataclass(frozen=True, slots=True)
class CurveParams:
    """Parameters of the physical-to-risk-neutral adjustment."""

    sharpe: float = 0.35          # commodity futures Sharpe is 0.36-0.40
    deflation: float = 0.30       # Epoch AI: performance per dollar +30%/yr
    buyer_wacc_spread: float = 0.10   # unsecured AI-infra paper vs secured ~10pp
    buyer_build_lag: float = 1.50     # years; the same ~18-month facility build
    buyer_utilisation: float = 0.50   # 81-86% of enterprises run at <=50%


def total_log_vol(paths: np.ndarray) -> np.ndarray:
    r"""Cross-sectional standard deviation of :math:`\ln S_T` by tenor.

    This is the "quantity of risk" the premium is charged on.  Measured from the
    simulated paths rather than from a closed form, so it automatically picks up
    the jump and obsolescence contributions that an Ornstein-Uhlenbeck variance
    formula would miss.
    """
    return np.std(np.log(np.maximum(paths, 1e-12)), axis=0)


def build(paths: np.ndarray, years: np.ndarray, ci: CostInputs,
          cp: CurveParams) -> dict[str, np.ndarray]:
    r"""Construct the forward curve and its structural decomposition.

    Returns, on the tenor grid ``years``:

    ``expected``
        :math:`\mathbb{E}^{\mathbb{P}}[S_T]`, the physical expectation.
    ``forward``
        :math:`F(0,T)`, after the risk-premium adjustment.  **This is the quote.**
    ``premium``
        :math:`\mathbb{E}^{\mathbb{P}}[S_T] - F(0,T)`, in dollars per GPU-hour.
    ``cost_floor``
        Full levelised cost of new capacity, deflated -- the long-run anchor.
    ``cash_floor``
        Cash cost of an incumbent, deflated -- the distressed-seller floor.
    ``self_build``
        Levelised cost at the buyer's cost of capital -- the walk-away ceiling.
    ``scarcity_rent``
        :math:`F(0,T) - c(T)`, the part of the quote that is not cost.
    ``log_vol``
        :math:`v(T)`, the risk the premium is charged on.
    """
    years = np.asarray(years, dtype=float)
    expected = paths.mean(axis=0)
    v = total_log_vol(paths)
    forward = expected * np.exp(-cp.sharpe * v)

    cost_floor = deflated_floor(ci, years, cp.deflation)
    cash_floor = cash_cost(ci) * np.exp(-cp.deflation * years)

    # The buyer's walk-away: self-build at a dearer cost of capital, at the
    # utilisation a single buyer can actually hold, and with a build lag, so the
    # ceiling does not bind until capacity could physically land.
    #
    # The utilisation haircut is the substantive assumption here and it is the
    # one that decides whether the ceiling binds at all.  A specialist operator
    # pools demand across many tenants and holds ~90%; one lab's own cluster
    # follows that lab's research calendar and holds far less.  Since every
    # fixed cost is spread over billable hours, a buyer at 60% faces a
    # materially higher levelised cost than the operator quoting to them --
    # which is the actual economic reason renting beats building, and the
    # reason the ceiling sits well above the operator's own cost floor.
    buyer_ci = replace(ci, wacc=ci.wacc + cp.buyer_wacc_spread,
                       utilisation=cp.buyer_utilisation)
    self_build = lcoc(buyer_ci) * np.exp(-cp.deflation * np.maximum(
        years - cp.buyer_build_lag, 0.0))
    # Before the buyer could build, the ceiling is not binding at all.
    self_build = np.where(years < cp.buyer_build_lag, np.inf, self_build)

    return {
        "years": years,
        "expected": expected,
        "forward": forward,
        "premium": expected - forward,
        "cost_floor": cost_floor,
        "cash_floor": cash_floor,
        "self_build": self_build,
        "scarcity_rent": forward - cost_floor,
        "log_vol": v,
    }


def window_weights(years: np.ndarray, t1: float, t2: float) -> np.ndarray:
    r"""Node weights that average a time series over a delivery window.

    The window average is a **linear functional** of whatever lives on the time
    grid, so it is worth having once as a weight vector rather than three times
    as three loops:

    .. math:: \frac{1}{T_2-T_1}\int_{T_1}^{T_2} x(u)\,du = w^{\top}x

    The same vector then prices the strip off the forward curve
    (:func:`strip_price`) and averages six thousand Monte Carlo paths over a
    calendar month with one matrix product -- and, because it is one
    implementation, the two cannot drift apart.

    The weights come from the trapezoid rule on a resampled sub-grid, pushed
    back onto the nodes through the same linear interpolation ``np.interp``
    would use.  Integrating over whichever nodes happen to fall inside the
    window instead makes the average a step function of :math:`T_1`, which
    looks like a model error to anyone dragging a delivery window and is in
    fact a quadrature artefact.
    """
    years = np.asarray(years, dtype=float)
    n = len(years)
    w = np.zeros(n)
    grid = np.linspace(t1, t2, 97) if t2 > t1 else np.array([t1])
    tw = np.full(len(grid), 1.0 / max(len(grid) - 1, 1))
    if len(grid) > 1:
        tw[0] *= 0.5
        tw[-1] *= 0.5
    else:
        tw[0] = 1.0
    j = np.clip(np.searchsorted(years, grid), 1, n - 1)
    lo, hi = years[j - 1], years[j]
    frac = np.clip((grid - lo) / np.maximum(hi - lo, 1e-12), 0.0, 1.0)
    np.add.at(w, j - 1, tw * (1.0 - frac))
    np.add.at(w, j, tw * frac)
    return w


def strip_price(years: np.ndarray, forward: np.ndarray,
                t1: float, t2: float) -> float:
    r"""Average forward over a delivery window -- the actually tradeable price.

    .. math:: F^{[T_1,T_2]} = \frac{1}{T_2-T_1}\int_{T_1}^{T_2} F(0,u)\,du
    """
    return float(np.asarray(forward, dtype=float)
                 @ window_weights(years, float(t1), float(t2)))


def strip_curve(years: np.ndarray, forward: np.ndarray,
                tenor: float = 0.25) -> np.ndarray:
    """Rolling strip price of a fixed-length delivery window starting at each tenor.

    What a quarterly or annual listed contract would print, as opposed to the
    instantaneous forward, which is not a tradeable object.
    """
    return np.array([strip_price(years, forward, float(t), float(t) + tenor)
                     for t in years])


def shape_metrics(years: np.ndarray, forward: np.ndarray,
                  spot: float) -> dict[str, float]:
    """Headline descriptors of curve shape, for the quote sheet.

    ``slope_1y`` is reported as an annualised log slope so it is comparable
    across tenors, and ``backwardation`` is the plain sign question a trader
    actually asks first.
    """
    years = np.asarray(years, dtype=float)
    f1 = float(np.interp(1.0, years, forward))
    f2 = float(np.interp(2.0, years, forward))
    return {
        "spot": float(spot),
        "f_1y": f1,
        "f_2y": f2,
        "slope_1y": float(np.log(f1 / max(spot, 1e-9))),
        "slope_1y2y": float(np.log(f2 / max(f1, 1e-9))),
        "backwardation": float(f1 < spot),
        "max_tenor_forward": float(forward[-1]),
    }


def bound_violations(curve: dict[str, np.ndarray]) -> np.ndarray:
    """Boolean mask of tenors where the quote sits outside the production band.

    Surfaced on the dashboard rather than silently clipped.  A violation is
    information: it means the structural model and the production economics
    disagree, and the right response is to find out which one is wrong, not to
    truncate the curve and quote it anyway.
    """
    f = curve["forward"]
    return (f < curve["cash_floor"]) | (f > curve["self_build"])


def to_risk_neutral(paths: np.ndarray, curve: dict[str, np.ndarray]) -> np.ndarray:
    r"""Rescale physical paths so their mean reproduces the forward curve exactly.

    .. math::
        S^{\mathbb{Q}}_T = S^{\mathbb{P}}_T \cdot
            \frac{F(0,T)}{\mathbb{E}^{\mathbb{P}}[S_T]}

    Every derivative on this book has to be priced off the *same* curve that the
    desk quotes, otherwise the structured book and the forward book disagree
    about the value of the identical cash flow -- which is the fastest way to
    fail an operational due-diligence review.

    The adjustment is a deterministic, tenor-by-tenor change of drift.  It fixes
    the mean by construction and leaves the shape of the conditional
    distribution -- the relative dispersion, the skew, the jump structure -- as
    the physical model produced it.  That is the standard commodity practice of
    calibrating the drift to the curve and taking the risk-neutral *shape* from
    a model, and it is an assumption worth stating out loud: there are no
    liquid compute options, so nothing observable pins that shape.
    """
    expected = np.maximum(paths.mean(axis=0), 1e-12)
    return paths * (curve["forward"] / expected)[None, :]
