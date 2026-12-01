r"""Counterparty valuation adjustment on a compute forward, with wrong-way risk.

The position modelled is the one the desk actually takes: **DRW sells a
fixed-price forward strip of compute** to a counterparty at strike :math:`K`.
DRW delivers compute and receives cash, so DRW is short the forward and its
mark-to-market rises when compute prices *fall*.

That sign is the whole story, and it is why a textbook independent-default CVA
understates the charge badly here:

* DRW has **positive exposure** (the counterparty owes DRW) exactly when the
  forward has fallen below :math:`K`.
* The counterparty is typically a venture-funded AI lab whose access to funding
  depends on exactly the same sentiment that sets compute demand.  When compute
  prices collapse, its next round does not close.
* So **default becomes more likely in precisely the states where the claim is
  largest**.  Exposure and default intensity are positively correlated: textbook
  wrong-way risk.

The hazard rate is therefore written as a function of the spot path:

.. math::
    \\lambda_t = \\lambda_0
                \\left(\\frac{S_t}{S_0}\\right)^{-b}
                \\exp\\!\\left(\\sigma_\\lambda Z^{\\lambda}
                               - \\tfrac12 \\sigma_\\lambda^2\\right)

:math:`b > 0` is the wrong-way coefficient -- the elasticity of default intensity
to the compute price.  :math:`Z^\\lambda` is a path-level frailty capturing
idiosyncratic credit quality, normalised so the median multiplier is one.

CVA is then accumulated **pathwise**, which is the only way the correlation
survives:

.. math::
    \\mathrm{CVA} = (1 - R)\\;
    \\mathbb{E}\\!\\left[\\sum_k e^{-r t_k}
        \\left(V_{t_k}\\right)^{+}
        \\left(Q_{t_{k-1}} - Q_{t_k}\\right)\\right],
    \\qquad Q_{t} = \\exp\\!\\left(-\\int_0^{t}\\lambda_s\\, ds\\right)

Taking the expectation of the exposure and of the default probability
*separately* -- the standard independence shortcut -- discards the covariance
term, and :func:`cva` reports both numbers side by side so the size of that
error is visible rather than assumed away.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import rng


@dataclass(frozen=True, slots=True)
class CreditParams:
    """Counterparty credit parameters."""

    hazard0: float = 0.035      # 1/yr; Moody's Q1-26 US high-yield 1-yr PD 3.2%
    wrong_way: float = 1.50     # elasticity of intensity to the compute price
    frailty_vol: float = 0.45   # idiosyncratic dispersion of credit quality
    recovery: float = 0.40      # unsecured claim; Moody's senior unsecured ~38%
    rate: float = 0.040         # discount rate ~ SOFR implied by 2026 loan pricing
    collateral_threshold: float = np.inf   # CSA threshold; inf = uncollateralised


# Indicative base hazard rates by counterparty archetype.  These are judgement,
# not calibration -- there is no CDS curve on a Series-B AI lab -- which is
# precisely why they belong in one visible table rather than buried in code.
ARCHETYPES: dict[str, float] = {
    "Hyperscaler (IG)": 0.002,       # S&P 1-yr IG 0.08%, grossed up to risk-neutral
    "Listed neocloud (HY)": 0.035,   # Moody's Q1-26 US HY 1-yr PD 3.2%
    "Funded AI lab (late stage)": 0.070,
    "Series-B AI lab": 0.180,        # 75% of VC-backed firms never return capital
    "Crypto/GPU reseller": 0.260,    # S&P 1-yr CCC/C 26.1%, 1981-2024
}


def conditional_forward(paths: np.ndarray, theta: np.ndarray, kappa: float,
                        t_idx: int, u_idx: np.ndarray, dt: float) -> np.ndarray:
    r"""Conditional expectation :math:`\mathbb{E}_t[S_u]` under the OU dynamics.

    Used to mark the *remaining* strip at each exposure date.  Marking the
    remaining contract off the conditional forward rather than off spot matters:
    with mean reversion at a 4.6-month half-life, a spot dislocation has largely
    decayed by the time a two-year strip delivers, so using spot as the mark
    overstates exposure volatility on long strips by a wide margin.

    Shape ``(n_paths, len(u_idx))``.  The convexity term is omitted
    deliberately: this is a mark, not a quote, and the risk-premium and
    convexity adjustments belong in :mod:`compute_markets.curve`.
    """
    tau = (u_idx - t_idx) * dt
    a = np.exp(-max(kappa, 1e-8) * tau)                      # (n_u,)
    ln_s = np.log(np.maximum(paths[:, t_idx], 1e-12))[:, None]
    ln_theta = np.log(np.maximum(theta[u_idx], 1e-12))[None, :]
    return np.exp(a[None, :] * ln_s + (1.0 - a[None, :]) * ln_theta)


def exposure_profile(paths: np.ndarray, theta: np.ndarray, years: np.ndarray,
                     strike: float, kappa: float, cr: CreditParams,
                     n_exposure_dates: int = 13,
                     hours_per_period: float = 1.0,
                     direction: int = -1,
                     delivery: np.ndarray | None = None) -> dict[str, np.ndarray]:
    r"""Mark-to-market and exposure of the short forward strip through time.

    At each exposure date :math:`t_k`, the remaining strip is marked as

    .. math::
        V_{t_k} = d \, q \sum_{u > t_k} e^{-r(u - t_k)}
                  \left(\mathbb{E}_{t_k}[S_u] - K\right)

    with ``direction`` :math:`d = +1` when DRW is **long** the forward (buying
    compute forward) and :math:`d = -1` when DRW is **short** it (selling
    compute forward, the default).

    The sign is not cosmetic -- it decides whether this book carries wrong-way
    or right-way risk.  Short the forward, DRW's claim grows as prices fall,
    which is when a venture-funded counterparty is least able to pay: wrong-way.
    Long the forward, the claim grows as prices rise, when the counterparty's
    own economics are working: right-way, and a materially smaller charge for
    the identical notional and the identical counterparty.  That asymmetry is
    what skews the bid-offer in :mod:`compute_markets.quote`.

    Exposure is evaluated on a coarse (quarterly by default) grid, as a real CVA
    engine does: the exposure profile is smooth in time, so a fine grid buys
    accuracy that the hazard-rate assumption cannot support, at a cost the
    latency budget cannot.

    ``delivery`` is a boolean mask over the time grid selecting the periods the
    contract actually delivers in.  It matters for two reasons.  A strip that
    starts in three months still carries exposure today, so exposure dates must
    run from now, while only in-window cash flows may be marked.  And the sum is
    normalised by the number of delivery periods, so the result is in **dollars
    per GPU-hour of the contract** and is directly comparable with the quoted
    price.  Summing un-normalised over a model horizon longer than the contract
    inflates the charge by roughly the ratio of the two, which is the kind of
    error that looks like a modelling result rather than a units bug.
    """
    n_paths, n = paths.shape
    dt = float(years[1] - years[0]) if n > 1 else 1.0 / 12.0
    k_idx = np.unique(np.linspace(0, n - 1, n_exposure_dates).astype(int))

    if delivery is None:
        delivery = np.ones(n, dtype=bool)
        delivery[0] = False
    n_delivery = max(int(np.count_nonzero(delivery)), 1)
    scale = direction * hours_per_period / n_delivery

    mtm = np.zeros((n_paths, len(k_idx)))
    for j, t_idx in enumerate(k_idx):
        u = np.arange(t_idx + 1, n)
        u = u[delivery[u]]
        if u.size == 0:
            continue                      # contract fully delivered, no exposure
        disc = np.exp(-cr.rate * (u - t_idx) * dt)
        fwd = conditional_forward(paths, theta, kappa, t_idx, u, dt)
        mtm[:, j] = scale * ((fwd - strike) * disc[None, :]).sum(axis=1)

    pos = np.maximum(mtm, 0.0)
    if np.isfinite(cr.collateral_threshold):
        # Threshold CSA: the counterparty posts everything above the threshold,
        # so residual exposure is capped.  The margin period of risk is NOT
        # modelled here, so this is an optimistic view of the mitigation.
        pos = np.minimum(pos, cr.collateral_threshold)

    return {
        "dates": years[k_idx],
        "idx": k_idx,
        "mtm": mtm,
        "exposure": pos,
        "ee": pos.mean(axis=0),
        "pfe95": np.quantile(pos, 0.95, axis=0),
        "pfe975": np.quantile(pos, 0.975, axis=0),
    }


def hazard_paths(paths: np.ndarray, s0: float, cr: CreditParams,
                 seed: int = 0) -> np.ndarray:
    """Pathwise default intensity, shape equal to ``paths``.

    The spot-dependent term is what creates wrong-way risk; the frailty term is
    a path-level draw, not a per-step one, because credit quality is persistent.
    """
    n_paths, n = paths.shape
    rel = np.maximum(paths, 1e-9) / max(s0, 1e-9)
    frail = rng.normals(n_paths, 1, seed, stream=7)[:, 0]
    mult = np.exp(cr.frailty_vol * frail - 0.5 * cr.frailty_vol ** 2)[:, None]
    return cr.hazard0 * rel ** (-cr.wrong_way) * mult


def _accumulate(exp_prof: dict[str, np.ndarray], lam: np.ndarray,
                years: np.ndarray, cr: CreditParams) -> dict[str, object]:
    """Accumulate CVA from a precomputed exposure profile and hazard path block.

    Split out of :func:`cva` so that a sweep over credit parameters reuses the
    one expensive object -- the exposure profile, which depends on the market
    model and the strike but not on the counterparty at all.
    """
    k_idx = exp_prof["idx"]
    dt = float(years[1] - years[0]) if len(years) > 1 else 1.0 / 12.0

    surv = np.exp(-np.cumsum(lam, axis=1) * dt)          # Q_t pathwise
    surv_k = surv[:, k_idx]
    pd_k = np.maximum(
        np.concatenate([1.0 - surv_k[:, :1], surv_k[:, :-1] - surv_k[:, 1:]], axis=1),
        0.0)

    disc = np.exp(-cr.rate * exp_prof["dates"])[None, :]
    lgd = 1.0 - cr.recovery

    pathwise = lgd * (exp_prof["exposure"] * pd_k * disc).sum(axis=1)
    cva_ww = float(pathwise.mean())
    # Independence approximation: average the two factors, then multiply.
    cva_ind = float(lgd * (exp_prof["ee"] * pd_k.mean(axis=0) * disc[0]).sum())

    tenor = float(years[-1] - years[0]) or 1.0
    return {
        "cva": cva_ww,
        "cva_independent": cva_ind,
        "wrong_way_ratio": cva_ww / cva_ind if cva_ind > 1e-12 else float("nan"),
        "cva_dist": pathwise,
        "epe": float(exp_prof["ee"].mean()),
        "peak_ee": float(exp_prof["ee"].max()),
        "peak_pfe975": float(exp_prof["pfe975"].max()),
        "survival_curve": surv_k.mean(axis=0),
        "cum_pd": float(1.0 - surv_k.mean(axis=0)[-1]),
        "implied_spread_bp": 1e4 * cva_ww / max(exp_prof["ee"].mean() * tenor, 1e-12),
        "profile": exp_prof,
        "hazard_mean": lam.mean(axis=0),
    }


def cva(paths: np.ndarray, theta: np.ndarray, years: np.ndarray, strike: float,
        kappa: float, cr: CreditParams, s0: float,
        n_exposure_dates: int = 13, hours_per_period: float = 1.0,
        seed: int = 0, direction: int = -1,
        delivery: np.ndarray | None = None) -> dict[str, object]:
    """Pathwise CVA, the independence-approximation CVA, and the exposure profile.

    ``cva`` is the correct number.  ``cva_independent`` is what you get by
    pricing the average exposure against the average survival curve.  The ratio
    is the cost of the independence assumption, and on this book it is not small.
    """
    exp_prof = exposure_profile(paths, theta, years, strike, kappa, cr,
                                n_exposure_dates, hours_per_period, direction,
                                delivery)
    lam = hazard_paths(paths, s0, cr, seed)
    return _accumulate(exp_prof, lam, years, cr)


def wrong_way_sweep(paths: np.ndarray, theta: np.ndarray, years: np.ndarray,
                    strike: float, kappa: float, cr: CreditParams, s0: float,
                    b_values: np.ndarray, n_exposure_dates: int = 13,
                    hours_per_period: float = 1.0, seed: int = 0,
                    direction: int = -1,
                    delivery: np.ndarray | None = None) -> dict[str, np.ndarray]:
    """CVA as a function of the wrong-way coefficient ``b``.

    The exposure profile does not depend on ``b`` -- it is a property of the
    market model and the strike, not of the counterparty -- so it is computed
    once and reused across the whole sweep.  Only the hazard paths are rebuilt,
    which is a single vectorised power and exponential.
    """
    from dataclasses import replace as _replace

    exp_prof = exposure_profile(paths, theta, years, strike, kappa, cr,
                                n_exposure_dates, hours_per_period, direction,
                                delivery)
    cvas, ratios = [], []
    for b in np.asarray(b_values, dtype=float):
        cr_b = _replace(cr, wrong_way=float(b))
        lam = hazard_paths(paths, s0, cr_b, seed)
        r = _accumulate(exp_prof, lam, years, cr_b)
        cvas.append(r["cva"])
        ratios.append(r["wrong_way_ratio"])
    return {"b": np.asarray(b_values, dtype=float),
            "cva": np.asarray(cvas), "ratio": np.asarray(ratios)}


def hazard_sweep(paths: np.ndarray, theta: np.ndarray, years: np.ndarray,
                 strike: float, kappa: float, cr: CreditParams, s0: float,
                 hazards: dict[str, float], n_exposure_dates: int = 13,
                 hours_per_period: float = 1.0, seed: int = 0,
                 direction: int = -1, delivery: np.ndarray | None = None
                 ) -> dict[str, dict[str, object]]:
    """CVA for several base hazard rates, sharing one exposure profile.

    The exposure profile is a property of the market model, the strike and the
    direction -- not of the counterparty.  Pricing a table of counterparty
    archetypes therefore needs exactly one exposure calculation and one cheap
    hazard-path rebuild per row, instead of a full recomputation each time.
    """
    from dataclasses import replace as _replace

    exp_prof = exposure_profile(paths, theta, years, strike, kappa, cr,
                                n_exposure_dates, hours_per_period, direction,
                                delivery)
    out: dict[str, dict[str, object]] = {}
    for name, h in hazards.items():
        cr_h = _replace(cr, hazard0=float(h))
        out[name] = _accumulate(exp_prof, hazard_paths(paths, s0, cr_h, seed),
                                years, cr_h)
    return out
