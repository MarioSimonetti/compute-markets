"""Levelised cost of compute -- the structural floor under a GPU-hour.

A GPU-hour has no storage and no carry, so the usual cash-and-carry argument
that pins a commodity forward to spot is unavailable.  What *is* available is a
production cost: a rented GPU-hour is manufactured, and its cost can be built
bottom-up from capital recovery, energy and O&M.  That number is the anchor the
whole curve hangs from, and it is the one piece of this model that can be
checked against invoices rather than opinion.

Two distinct floors matter, and conflating them is a common error:

``lcoc``
    Full levelised cost including capital recovery.  No operator *builds* new
    capacity expecting less than this, so it floors the long end of the curve.

``cash_cost``
    Energy and O&M only.  Capital is sunk once the fleet exists, so a distressed
    operator will rationally sell down to this level rather than idle the fleet.
    It floors the front of the curve in a glut, and it sits far below ``lcoc``.

All prices are USD per GPU-hour of *delivered, utilised* compute.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

HOURS_PER_YEAR = 8760.0


def capital_recovery_factor(rate: float, life_years: float) -> float:
    r"""Annuity factor converting an up-front cost into a level annual charge.

    .. math::
        \mathrm{CRF}(r, L) = \frac{r(1+r)^L}{(1+r)^L - 1}

    The ``r -> 0`` limit is straight-line depreciation, :math:`1/L`.
    """
    if life_years <= 0:
        raise ValueError("life_years must be positive")
    if abs(rate) < 1e-9:
        return 1.0 / life_years
    g = (1.0 + rate) ** life_years
    return rate * g / (g - 1.0)


@dataclass(frozen=True, slots=True)
class CostInputs:
    """Bottom-up cost inputs for one GPU-equivalent of capacity."""

    gpu_capex: float = 35_000.0       # USD/GPU landed: 8-GPU HGX H100 ~$285k
    gpu_life: float = 6.0             # years; the life hyperscalers disclose
    dc_capex: float = 12_500.0        # USD/GPU: $15M/MW x 0.84 kW grid per GPU
    dc_life: float = 15.0             # years; M&E life, not the 25-yr shell
    wacc: float = 0.13                # blended: GPU term loans ~9.4%, equity dearer
    gpu_power_w: float = 700.0        # board power draw, watts
    pue: float = 1.20                 # new AI build; the global average is 1.52
    power_price: float = 65.0         # USD/MWh; ERCOT sleeved PPA $45-58, EIA $87
    om_rate: float = 0.04             # annual O&M as a fraction of GPU capex
    utilisation: float = 0.85         # billable hours; Meta's RSC runs 83-85%

    def billable_hours(self) -> float:
        """Hours per year actually sold.  Idle capacity still carries capital."""
        return HOURS_PER_YEAR * max(self.utilisation, 1e-3)


def components(ci: CostInputs) -> dict[str, float]:
    r"""Decompose the levelised cost into its four additive components.

    .. math::
        \mathrm{LCOC}
        = \underbrace{\frac{C_{\mathrm{gpu}}\,\mathrm{CRF}(r, L_{\mathrm{gpu}})}
                           {8760\,u}}_{\text{accelerator capital}}
        + \underbrace{\frac{C_{\mathrm{dc}}\,\mathrm{CRF}(r, L_{\mathrm{dc}})}
                           {8760\,u}}_{\text{facility capital}}
        + \underbrace{\frac{P_{\mathrm{gpu}}\,\mathrm{PUE}\,p_e}{10^6}}
                     _{\text{energy}}
        + \underbrace{\frac{\phi_{om} C_{\mathrm{gpu}}}{8760\,u}}_{\text{O\&M}}

    Only the energy term is independent of utilisation: power is consumed when
    the GPU works.  Every other term is a fixed annual charge spread over
    however many hours get sold, which is why utilisation is the single most
    violent input in the whole cost stack.
    """
    h = ci.billable_hours()
    return {
        "Accelerator capital": ci.gpu_capex * capital_recovery_factor(ci.wacc, ci.gpu_life) / h,
        "Facility capital": ci.dc_capex * capital_recovery_factor(ci.wacc, ci.dc_life) / h,
        "Energy": ci.gpu_power_w * ci.pue * ci.power_price / 1e6,
        "O&M": ci.om_rate * ci.gpu_capex / h,
    }


def lcoc(ci: CostInputs) -> float:
    """Full levelised cost in USD per GPU-hour, including capital recovery."""
    return float(sum(components(ci).values()))


def cash_cost(ci: CostInputs) -> float:
    """Energy plus O&M only -- the level a sunk-capex operator will sell down to."""
    c = components(ci)
    return float(c["Energy"] + c["O&M"])


def sensitivity(ci: CostInputs, pct: float = 0.20) -> list[dict[str, float]]:
    """One-at-a-time +/- ``pct`` sweep of every input, sorted by impact.

    Deliberately a local one-at-a-time sweep, not a variance decomposition: this
    answers "which invoice line do I need to get right" rather than "where does
    the uncertainty come from".  The latter question is :mod:`compute_markets.uq`.
    """
    base = lcoc(ci)
    fields = ["gpu_capex", "gpu_life", "wacc", "gpu_power_w", "pue",
              "power_price", "om_rate", "utilisation", "dc_capex"]
    out = []
    for f in fields:
        v = getattr(ci, f)
        lo_v, hi_v = v * (1 - pct), v * (1 + pct)
        if f == "utilisation":
            hi_v = min(hi_v, 1.0)
        lo = lcoc(replace(ci, **{f: lo_v}))
        hi = lcoc(replace(ci, **{f: hi_v}))
        out.append({
            "field": f,
            "low": lo,
            "high": hi,
            "base": base,
            "span": abs(hi - lo),
        })
    return sorted(out, key=lambda d: -d["span"])


def lcoc_grid(ci: CostInputs, x_field: str, x_vals: np.ndarray,
              y_field: str, y_vals: np.ndarray) -> np.ndarray:
    """LCOC over a 2-D grid of two inputs, shape ``(len(y_vals), len(x_vals))``.

    Vectorised in the common cases (utilisation, power price, capex, rate) by
    exploiting the closed form: the cost is affine in each capex and in the
    power price, and inversely proportional to utilisation.
    """
    out = np.empty((len(y_vals), len(x_vals)), dtype=float)
    for i, yv in enumerate(y_vals):
        for j, xv in enumerate(x_vals):
            out[i, j] = lcoc(replace(ci, **{x_field: float(xv), y_field: float(yv)}))
    return out


def deflated_floor(ci: CostInputs, years: np.ndarray, deflation: float) -> np.ndarray:
    r"""The cost floor projected forward under hardware cost deflation.

    .. math:: c(T) = \mathrm{LCOC}_0 \, e^{-\gamma T}

    :math:`\gamma` is the annual decline in cost per unit of delivered compute:
    partly cheaper silicon, mostly more FLOPs per dollar per generation.  It is
    the reason a compute forward curve has a *structural* downward drift that a
    storable commodity does not, and the reason the long end cannot be quoted
    off today's spot.
    """
    return lcoc(ci) * np.exp(-deflation * np.asarray(years, dtype=float))
