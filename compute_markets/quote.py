r"""Reservation bid and offer on a bilateral compute request.

This is where the rest of the stack has to turn into a single number that can be
sent to a counterparty and then defended line by line in an internal review.
The structure is deliberately a **waterfall from an auditable mid**, not a
spread pulled off a screen:

.. math::
    \mathrm{Offer} = \underbrace{F^{[T_1,T_2]}}_{\text{mid}}
      + \underbrace{\mathrm{CVA}}_{\text{credit}}
      + \underbrace{\phi \cdot \mathrm{CVaR}_{\alpha}}_{\text{warehoused risk}}
      + \underbrace{\mathrm{FVA}}_{\text{funding}}
      + \underbrace{\eta \sqrt{Q / \mathrm{ADV}}}_{\text{liquidity}}
      + \underbrace{z\,\sigma_{\vartheta}}_{\text{model reserve}}

and the bid is the same walk in the other direction.  Every term is a number
produced by a named module upstream, so "why is your offer 2.41?" has an answer
with six parts, each of which can be challenged on its own.

Three choices in here are worth stating explicitly, because they are the ones a
reviewer should push on:

**The risk charge is for warehoused risk, not hedging slippage.**  There is no
liquid compute forward to hedge in -- that is the premise of the whole business.
So the charge is on the capital genuinely put at risk by holding the position to
delivery, measured as conditional value-at-risk on the unhedged P&L, not as an
estimated cost of laying it off.

**The spread is asymmetric, and not by choice.**  Credit risk on this book
depends on direction: selling compute forward to a venture-funded buyer is
wrong-way risk, buying it from them is right-way (see
:mod:`compute_markets.credit`).  The same counterparty and the same notional
therefore attract materially different charges on the two sides, so a
symmetric quote around mid would be systematically mispriced on one of them.

**Size is charged twice, for two different reasons.**  Liquidity impact grows
with :math:`\sqrt{Q/\mathrm{ADV}}` because the position has to be worked into a
thin market.  The risk charge grows separately and roughly linearly in
:math:`Q/\text{limit}`, because capital is finite and a position that uses most
of the book's limit has a higher marginal cost of capital than one that uses a
tenth of it.  Charging size only once understates large tickets.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True, slots=True)
class QuoteRequest:
    """A bilateral request for a fixed-price compute strip."""

    notional_hours: float = 2.0e6   # GPU-hours over the whole delivery window
    t1: float = 0.25                # delivery window start, years
    t2: float = 1.25                # delivery window end, years
    direction: int = -1             # -1: DRW sells forward;  +1: DRW buys forward


@dataclass(frozen=True, slots=True)
class ChargeParams:
    """Policy parameters for the charge waterfall -- the desk's risk appetite."""

    risk_aversion: float = 0.12      # phi: charge per unit of CVaR
    cvar_alpha: float = 0.975        # tail probability for the risk charge
    funding_spread: float = 0.015    # cost of funding posted collateral
    adv_hours: float = 5.0e5         # observable daily traded volume, GPU-hours
    impact_coef: float = 0.08        # USD/GPU-hr of impact at Q = ADV
    risk_limit_hours: float = 5.0e6  # book limit the ticket consumes
    reserve_z: float = 0.75          # model reserve in sigmas of the ensemble


def realised_strip(paths: np.ndarray, years: np.ndarray,
                   t1: float, t2: float) -> np.ndarray:
    """Per-path average spot over the delivery window -- what actually settles.

    A compute strip settles against the *average* price over its window, so the
    P&L distribution that matters is the distribution of that average, not of
    the terminal spot.  Averaging is strongly variance-reducing under mean
    reversion, and using terminal spot instead would overstate the risk charge
    on a long window by a wide margin.
    """
    years = np.asarray(years, dtype=float)
    mask = (years >= t1) & (years <= t2)
    if not mask.any():
        j = int(np.argmin(np.abs(years - t1)))
        return paths[:, j]
    return paths[:, mask].mean(axis=1)


def cvar(pnl: np.ndarray, alpha: float = 0.975) -> float:
    r"""Conditional value-at-risk of a P&L sample, reported as a positive loss.

    .. math::
        \mathrm{CVaR}_{\alpha} = -\,\mathbb{E}\!\left[X \mid X \le q_{1-\alpha}(X)\right]

    CVaR rather than VaR because this distribution has jumps in it: a quantile
    says where the tail starts and says nothing about how far it runs, and the
    tail here is driven by compound-Poisson shocks whose severity is exactly
    what the charge needs to cover.
    """
    q = np.quantile(pnl, 1.0 - alpha)
    tail = pnl[pnl <= q]
    if tail.size == 0:
        return float(max(-q, 0.0))
    return float(max(-tail.mean(), 0.0))


def build_quote(paths_q: np.ndarray, years: np.ndarray, mid: float,
                req: QuoteRequest, cp: ChargeParams,
                cva_sell: float, cva_buy: float,
                epe: float, model_sd: float) -> dict[str, object]:
    """Assemble the two-sided quote and its charge waterfall.

    ``cva_sell`` / ``cva_buy`` come from :func:`compute_markets.credit.cva` run
    at ``direction = -1`` and ``+1`` respectively, both per GPU-hour.
    ``model_sd`` is the ensemble dispersion of the strip from
    :func:`compute_markets.uq.model_reserve`.

    Returns the mid, both sides, and the component breakdown for each side, so
    the dashboard can draw the waterfall straight from this dict.
    """
    strip = realised_strip(paths_q, years, req.t1, req.t2)
    tenor = max(req.t2 - req.t1, 1e-6)
    size_ratio = req.notional_hours / max(cp.adv_hours * 252.0 * tenor, 1e-9)
    limit_use = req.notional_hours / max(cp.risk_limit_hours, 1e-9)

    # Risk charge: CVaR of the unhedged P&L per GPU-hour, scaled up as the
    # ticket consumes more of the book's limit.
    def risk_charge(direction: int) -> float:
        pnl = direction * (strip - mid)
        return cp.risk_aversion * cvar(pnl, cp.cvar_alpha) * (1.0 + limit_use)

    liquidity = cp.impact_coef * np.sqrt(max(size_ratio, 0.0))
    funding = cp.funding_spread * max(epe, 0.0) * (req.t2 + req.t1) / 2.0
    reserve = cp.reserve_z * max(model_sd, 0.0)

    offer_parts = {
        "Credit (CVA)": cva_sell,
        "Warehoused risk (CVaR)": risk_charge(-1),
        "Funding (FVA)": funding,
        "Liquidity / impact": liquidity,
        "Model reserve": reserve,
    }
    bid_parts = {
        "Credit (CVA)": cva_buy,
        "Warehoused risk (CVaR)": risk_charge(+1),
        "Funding (FVA)": funding,
        "Liquidity / impact": liquidity,
        "Model reserve": reserve,
    }

    offer = mid + sum(offer_parts.values())
    bid = mid - sum(bid_parts.values())
    spread = offer - bid

    return {
        "mid": mid,
        "offer": offer,
        "bid": bid,
        "spread": spread,
        "spread_pct": 100.0 * spread / max(mid, 1e-9),
        "offer_parts": offer_parts,
        "bid_parts": bid_parts,
        "notional_usd": req.notional_hours * mid,
        "size_ratio": size_ratio,
        "limit_use": limit_use,
        "pnl_sell": -(strip - mid),
        "pnl_buy": (strip - mid),
        "cvar_sell": cvar(-(strip - mid), cp.cvar_alpha),
        "cvar_buy": cvar((strip - mid), cp.cvar_alpha),
        "strip_dist": strip,
    }


def size_ladder(paths_q: np.ndarray, years: np.ndarray, mid: float,
                req: QuoteRequest, cp: ChargeParams, cva_sell: float,
                cva_buy: float, epe: float, model_sd: float,
                sizes: np.ndarray) -> dict[str, np.ndarray]:
    """Bid, offer and spread as a function of ticket size.

    The picture a trader wants before quoting: where does the spread stop being
    linear in size.  Liquidity impact is concave in size while the capital
    charge is linear, so the total spread is neither -- and the point where the
    capital term overtakes the impact term is the size above which the ticket
    is a balance-sheet decision rather than a trading one.
    """
    from dataclasses import replace

    bids, offers = [], []
    for q in np.asarray(sizes, dtype=float):
        r = build_quote(paths_q, years, mid, replace(req, notional_hours=float(q)),
                        cp, cva_sell, cva_buy, epe, model_sd)
        bids.append(r["bid"])
        offers.append(r["offer"])
    bids_a, offers_a = np.asarray(bids), np.asarray(offers)
    return {"sizes": np.asarray(sizes, dtype=float), "bid": bids_a,
            "offer": offers_a, "spread": offers_a - bids_a}
