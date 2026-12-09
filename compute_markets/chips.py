r"""Four accelerator generations against one scarcity cycle.

The traded market does not price "compute" -- it prices an H100-hour, an
H200-hour, a B200-hour and a B300-hour, separately, out to December 2028.  That
is four independent tests of a model that was built against one of them, and it
is the cheapest available evidence on the assumption this project is least
comfortable with: that compute is one homogeneous unit.

**The restriction that makes this a model rather than four curve fits.**  Cost
is per chip; scarcity is not.  Every generation competes for the same HBM and
advanced-packaging capacity and serves the same demand pool, so the structural
layer produces **one** scarcity multiplier

.. math:: m(t) = \theta(t) / \mathrm{LCOC}(t)

and each generation's clearing path is its own cost floor carried by that
shared multiplier:

.. math:: \theta_c(t) = \mathrm{LCOC}_c(t)\, m(t)\, \kappa_c .

:math:`\kappa_c` is one number per chip, solved so the path starts at that
chip's own traded front month.  It is the **rent multiple**: how much more (or
less) than its production cost a generation earns, relative to what the H100
earns.  A frontier part should price above its cost stack and a legacy part
below it, and :math:`\kappa_c` says by how much instead of assuming it.

**What this predicts, and why that is the interesting part.**  Deflation is a
market-wide rate and the scarcity path is shared, so

.. math:: \ln\theta_c(t) - \ln\theta_c(0)

is *identical across chips* -- the model has exactly one obsolescence rate for
all compute, and therefore predicts four parallel curves.  The market prices
four different ones.  That is not a bug to patch with four fudge factors; it is
a measurement, and :func:`implied_step_down` turns it into the number the
model's own generational step-down would have to be.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from .curve import total_log_vol, window_weights
from .lcoc import (HOURS_PER_YEAR, CostInputs, cash_cost, components,
                   deflated_floor, lcoc)
from .spot import SpotParams, simulate


@dataclass(frozen=True, slots=True)
class Chip:
    """One accelerator generation, as a cost stack."""

    name: str
    capex: float          # USD per GPU, landed, including its server share
    power_w: float        # board power draw
    launched: str = ""    # for the label only
    decay: float = 0.0    # this generation's own obsolescence, /yr


def chip_cost(ci: CostInputs, chip: Chip, base_power: float) -> CostInputs:
    """The cost stack of one generation.

    Capex and board power are per chip.  Facility capex follows power, because
    it is quoted per megawatt of grid draw: a part that pulls 1.4× the watts
    occupies 1.4× the shell, cooling and switchgear that had to be built for
    it.  Everything else -- cost of capital, PUE, power price, O&M rate,
    utilisation, lives -- is a property of the operator, not of the silicon,
    and is deliberately shared so the comparison is not four free fits.
    """
    scale = chip.power_w / max(base_power, 1e-9)
    return replace(ci, gpu_capex=chip.capex, gpu_power_w=chip.power_w,
                   dc_capex=ci.dc_capex * scale)


def scarcity_multiplier_path(eq_price: np.ndarray, floor: np.ndarray) -> np.ndarray:
    r"""The market-wide scarcity path, :math:`m(t) = \theta(t)/\mathrm{LCOC}(t)`."""
    return np.asarray(eq_price, dtype=float) / np.maximum(
        np.asarray(floor, dtype=float), 1e-12)


def chip_curve(ci: CostInputs, chip: Chip, base_power: float,
               years: np.ndarray, mult: np.ndarray, anchor: float,
               sp: SpotParams, sharpe: float, deflation: float,
               n_paths: int = 3_000, seed: int = 0,
               decay: float | None = None) -> dict[str, object]:
    r"""One generation's clearing path, path distribution and forward curve.

``decay`` is :math:`\delta_c`, **this generation's own obsolescence**:
    the rate at which its clearing price declines beyond what the shared cost
    floor and the shared scarcity cycle already explain.

    .. math:: \theta_c(t) = \mathrm{LCOC}_c(t)\, m(t)\, \kappa_c\, e^{-\delta_c t}

    It defaults to the chip's own :attr:`Chip.decay`.  Holding it equal across
    generations is what makes the four curves parallel in logs, and that is a
    null rather than a belief: an H100 and a B300 plainly do not depreciate at
    the same rate, which is precisely why four separate contracts trade.  With
    nothing per generation to measure it from, equality is the honest default
    -- and :mod:`compute_markets.calibrate` replaces it with one number per
    generation read off that generation's own ladder.
    """
    ci_c = chip_cost(ci, chip, base_power)
    floor = deflated_floor(ci_c, years, deflation)
    d = chip.decay if decay is None else float(decay)
    theta_raw = floor * mult * np.exp(-d * np.asarray(years, dtype=float))
    kappa = float(anchor / max(theta_raw[0], 1e-12))
    theta = theta_raw * kappa
    paths = simulate(theta, sp, anchor, n_paths=n_paths, seed=seed)
    expected = paths.mean(axis=0)
    v = total_log_vol(paths)
    return {
        "chip": chip.name,
        "lcoc": float(lcoc(ci_c)),
        "cash": float(cash_cost(ci_c)),
        "floor": floor,
        "kappa": kappa,
        "theta": theta,
        "paths": paths,
        "expected": expected,
        "forward": expected * np.exp(-sharpe * v),
    }


def window_stats(paths: np.ndarray, years: np.ndarray, t1: float,
                 t2: float) -> dict[str, float]:
    """Distribution of one generation's monthly average, as the ladder settles."""
    x = np.asarray(paths, dtype=float) @ window_weights(years, t1, t2)
    q = np.quantile(x, [0.25, 0.5, 0.75])
    return {"mean": float(x.mean()), "median": float(q[1]),
            "q25": float(q[0]), "q75": float(q[2])}


def log_decay(y0: float, y1: float, dt: float) -> float:
    """Continuously compounded decay rate, in per cent a year."""
    if y0 <= 0 or y1 <= 0 or dt <= 0:
        return float("nan")
    return float(100.0 * np.log(y1 / y0) / dt)


def decay_slope(t: np.ndarray, v: np.ndarray,
                w: np.ndarray | None = None) -> float:
    r"""Decay of a term structure, as a weighted log-linear slope, in %/yr.

    :func:`log_decay` answers the same question from the two end points, which
    is the right thing when a curve has two of them and the wrong thing on a
    traded board.  The far-dated contract is the thinnest one quoted -- on the
    December 2028 H100 ladder a third of the implied *mean* rests on a fitted
    tail -- so reading the whole generation's obsolescence off that one point
    hangs a headline number on the least reliable quote on the screen.

    This regresses :math:`\ln v` on :math:`t` across every traded month
    instead, weighted by each quote's own precision, so a thin month moves the
    answer in proportion to how well it is known.  Applied identically to the
    market's medians and the model's, it keeps the comparison like for like.
    """
    t = np.asarray(t, dtype=float)
    y = np.log(np.maximum(np.asarray(v, dtype=float), 1e-12))
    good = np.isfinite(t) & np.isfinite(y)
    if good.sum() < 2:
        return float("nan")
    t, y = t[good], y[good]
    om = (np.ones_like(t) if w is None
          else np.maximum(np.asarray(w, dtype=float)[good], 0.0))
    if not np.any(om > 0):
        om = np.ones_like(t)
    tbar = float(np.sum(om * t) / np.sum(om))
    ybar = float(np.sum(om * y) / np.sum(om))
    var = float(np.sum(om * (t - tbar) ** 2))
    if var <= 1e-12:
        return float("nan")
    return float(100.0 * np.sum(om * (t - tbar) * (y - ybar)) / var)


def decay_grid(years: np.ndarray, mult: np.ndarray, floor: np.ndarray,
               anchor: float, sp: SpotParams, depths: np.ndarray,
               t_from: float, t_to: float, n_paths: int = 2_000,
               seed: int = 0) -> np.ndarray:
    r"""Realised decay of the median monthly average, against the step-down.

    Only one curve is needed for all four generations: the clearing path is
    :math:`\mathrm{LCOC}_c(t)\,m(t)\,\kappa_c` and both the deflation rate and
    the scarcity path are shared, so the log *shape* is identical across chips
    and the level cancels.  Four inversions, one set of simulations.
    """
    out = []
    for d in np.asarray(depths, dtype=float):
        paths = simulate(floor * mult * (anchor / max((floor * mult)[0], 1e-12)),
                         replace(sp, obs_depth=float(d)), anchor,
                         n_paths=int(n_paths), seed=seed)
        a = float(np.median(paths @ window_weights(years, t_from, t_from + 1 / 12)))
        b = float(np.median(paths @ window_weights(years, t_to, t_to + 1 / 12)))
        out.append(log_decay(a, b, max(t_to - t_from, 1e-9)))
    return np.asarray(out)


def implied_step_down(depths: np.ndarray, decays: np.ndarray,
                      target: float) -> float:
    """Invert :func:`decay_grid`: the step-down a traded decay implies.

    Monotone by construction -- a deeper step-down cannot raise the price path
    -- so a plain interpolation is enough, and a target outside the grid is
    reported as the grid edge rather than extrapolated into nonsense.
    """
    d = np.asarray(depths, dtype=float)
    y = np.asarray(decays, dtype=float)
    order = np.argsort(y)                      # decay falls as depth rises
    return float(np.interp(float(target), y[order], d[order]))


def implied_capex(ci: CostInputs, chip: Chip, base_power: float,
                  target_lcoc: float) -> float:
    r"""The capex that would put a generation on the H100's price-to-cost ratio.

    Levelised cost is **affine** in capex -- capital recovery and O&M scale
    with it, facility and energy do not -- so this inverts in closed form:

    .. math:: \mathrm{LCOC} = \underbrace{\frac{\mathrm{CRF} + \phi_{om}}
              {8760u}}_{A}\,C_{\mathrm{gpu}} + \underbrace{(\text{facility} +
              \text{energy})}_{B}

    It is a diagnostic, not a price.  No public invoice pins a 2026 B300, so
    rather than assert one the panel asks the traded curve what it would have
    to be for that generation to earn the same rent over cost that the H100
    earns -- a number a desk can check against what it is actually quoted.
    """
    from .lcoc import capital_recovery_factor

    ci_c = chip_cost(ci, chip, base_power)
    h = ci_c.billable_hours()
    a = (capital_recovery_factor(ci_c.wacc, ci_c.gpu_life) + ci_c.om_rate) / h
    comp = components(ci_c)
    b = comp["Facility capital"] + comp["Energy"]
    return float(max((target_lcoc - b) / max(a, 1e-12), 0.0))



def implied_utilisation(ci: CostInputs, chip: Chip, base_power: float,
                        target_lcoc: float) -> float:
    r"""The billable utilisation that would put a generation on that cost.

    The companion to :func:`implied_capex`, and the other half of the same
    question.  Levelised cost splits into a fixed annual charge spread over
    however many hours get sold, and energy, which is burned only while the
    GPU works:

    .. math:: \mathrm{LCOC}(u) = \frac{F}{8760\,u} + E, \qquad
              u = \frac{F}{8760\,(\mathrm{LCOC} - E)}

    So this inverts too, in closed form, and the asymmetry in that formula is
    the whole point: energy is a floor no amount of idling can push the cost
    below, which is why the answer is ``nan`` when the target is under it.

    Read it as the operating assumption the traded level would need in order to
    be a cost story rather than a scarcity story.  It is a diagnostic and not a
    forecast -- and a weak one in the cross-section, because energy is three
    per cent of this stack, so utilisation is very nearly a common scaling of
    all four generations and the per-chip rent multiples absorb it almost
    exactly.
    """
    ci_c = chip_cost(ci, chip, base_power)
    comp = components(ci_c)
    fixed = (comp["Accelerator capital"] + comp["Facility capital"]
             + comp["O&M"]) * ci_c.billable_hours()
    room = target_lcoc - comp["Energy"]
    if room <= 0.0 or fixed <= 0.0:
        return float("nan")
    return float(fixed / (HOURS_PER_YEAR * room))


#: Defaults for the four generations that trade.  Capex and power are
#: **judgement** and they are on sliders for exactly that reason: no invoice
#: for a 2026 B300 is public, and the panel's job is to show what the traded
#: curve implies rather than to assert what it cost.
#:
#: The own-obsolescence rates are **fitted** -- each one is the decay that
#: minimises that generation's basis against its own traded ladder, with the
#: shared cycle held fixed.  The dataclass still defaults to zero, so
#: ``Chip(name, capex, power, year)`` is the null of four exactly parallel
#: curves; these four say what the market thinks instead.
DEFAULT_CHIPS: tuple[Chip, ...] = (
    Chip("H100", 35_000.0, 700.0, "2022", 0.15),
    Chip("H200", 40_000.0, 700.0, "2024", 0.18),
    Chip("B200", 70_000.0, 1_000.0, "2024", 0.27),
    Chip("B300", 85_000.0, 1_200.0, "2025", 0.09),
)
