r"""What the only traded compute market implies, and how to compare it.

A ladder of "will the monthly average index be above :math:`k`?" binaries is a
**distribution**, not a collection of opinions: the price of each rung is the
market's probability :math:`S(k) = \mathbb{P}[X > k]`, so the ladder is a
sampled survival function and

.. math::
    \mathbb{E}[X] = \int_0^\infty S(k)\,dk ,
    \qquad q_\alpha = S^{-1}(1-\alpha).

That matters here more than it would in a listed market, because this project
exists on the premise that **no forward market on compute is observable**.  One
partly is. It is thin, it settles on a different index from the one the model
is calibrated to, and it is a prediction market rather than a futures
exchange -- but it is a two-sided, cash-settled, dated price on the exact
quantity being modelled, and it is the only external check the forward curve
has.

**What it is comparable to.** A prediction-market price is a probability under a
measure that carries essentially no systematic risk premium: the payoff of
"H100 above $3 in March" is idiosyncratic to the people trading it, and both
sides post full collateral, so there is no hedging flow to tilt it.  The
comparable model object is therefore the **physical** distribution
:math:`\mathbb{P}`, not the forward.  The gap between the implied mean and the
forward curve is then not an error -- it is the risk premium being charged,
made observable for the first time:

.. math::
    \lambda_{\text{implied}}(T)
    = \frac{\ln\left(\mathbb{E}^{\text{mkt}}[X_T] / F(0,T)\right)}{v(T)} .

**Estimator.** Nonparametric where there are quotes, parametric only outside
them: the mean is a trapezoid over the quoted rungs plus lognormal tails fitted
to the same rungs, and quantiles are interpolated in probit space, which is
smooth and monotone by construction.  Nothing is extrapolated that the market
has not priced, and the tail assumption is stated rather than hidden.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.stats import norm

from .curve import window_weights


@dataclass(frozen=True, slots=True)
class Ladder:
    """One month's worth of digitals on a published rental index."""

    chip: str
    month: str          # "2027-03"
    label: str          # "Mar 27"
    t1: float           # delivery window start, years from today
    t2: float           # delivery window end
    strikes: tuple[float, ...]
    bid: tuple[float, ...]
    ask: tuple[float, ...]
    mid: tuple[float, ...]
    liquidity: float
    volume: float
    index: str = ""

    @property
    def n(self) -> int:
        return len(self.strikes)


def from_snapshot(data: dict, chip: str | None = None) -> list[Ladder]:
    """Build ladders from a :mod:`server.polymarket` snapshot."""
    out: list[Ladder] = []
    for d in data.get("ladders", []):
        if chip and d["chip"] != chip:
            continue
        rungs = sorted(d["rungs"], key=lambda r: r["strike"])
        out.append(Ladder(
            chip=d["chip"], month=d["month"], label=d["label"],
            t1=float(d["t1"]), t2=float(d["t2"]),
            strikes=tuple(float(r["strike"]) for r in rungs),
            bid=tuple(float(r["bid"]) for r in rungs),
            ask=tuple(float(r["ask"]) for r in rungs),
            mid=tuple(float(r["mid"]) for r in rungs),
            liquidity=float(d.get("liquidity", 0.0)),
            volume=float(d.get("volume", 0.0)),
            index=str(d.get("index", "")),
        ))
    out.sort(key=lambda l: (l.chip, l.t1))
    return out


def monotone(p: np.ndarray) -> np.ndarray:
    r"""Force a survival function to be non-increasing in the strike.

    :math:`\mathbb{P}[X > k]` cannot rise with :math:`k`, so a crossing is an
    arbitrage -- but with cent-wide books and twelve rungs, one stale quote
    produces one, and a raw ladder occasionally shows a one-tick inversion.

    Taking a running minimum is the smallest fix that restores the constraint,
    and it is one-sided in a way worth knowing about: it never raises a quote,
    so it is conservative about the upper tail and therefore about the implied
    mean.  The alternative -- pooled-adjacent-violators, which would average
    the offending pair -- assumes the error is symmetric between the two
    quotes, and on a one-tick crossing that is a distinction without a
    difference.
    """
    q = np.clip(np.asarray(p, dtype=float), 0.0, 1.0)
    return np.minimum.accumulate(q)


def fit_lognormal(strikes: np.ndarray, surv: np.ndarray) -> tuple[float, float]:
    r"""Fit :math:`\ln X \sim N(\mu, \sigma^2)` to the quoted rungs.

    In probit space the lognormal is a straight line --
    :math:`\ln k = \mu + \sigma\,\Phi^{-1}(1 - S(k))` -- so this is one
    weighted least-squares solve rather than an optimisation.

    Rungs priced below 2% or above 98% are dropped and the rest are weighted by
    :math:`S(1-S)`: a penny of quote error moves the probit of a 1% rung by
    almost half a sigma and the probit of a 50% rung by two hundredths, so an
    unweighted fit is driven almost entirely by the least informative rungs on
    the ladder.
    """
    k = np.asarray(strikes, dtype=float)
    s = np.asarray(surv, dtype=float)
    use = (s > 0.02) & (s < 0.98) & (k > 0)
    if use.sum() < 2:                       # degenerate ladder: widen the gate
        use = (s > 0.005) & (s < 0.995) & (k > 0)
    if use.sum() < 2:
        return float(np.log(max(k.mean(), 1e-9))), 0.3
    z = norm.ppf(1.0 - s[use])
    w = np.sqrt(s[use] * (1.0 - s[use]))
    a = np.column_stack([np.ones(use.sum()), z]) * w[:, None]
    beta, *_ = np.linalg.lstsq(a, np.log(k[use]) * w, rcond=None)
    mu, sigma = float(beta[0]), float(abs(beta[1]))
    return mu, max(sigma, 1e-4)


def _partial_mean(mu: float, sigma: float, a: float) -> float:
    r"""Closed form for :math:`\mathbb{E}[\min(X, a)]` under a lognormal.

    This is what turns the two unquoted tails into numbers without inventing a
    shape for the quoted middle: the integral of the survival function below
    the lowest rung and above the highest one.
    """
    if a <= 0:
        return 0.0
    d = (np.log(a) - mu) / sigma
    return float(np.exp(mu + 0.5 * sigma ** 2) * norm.cdf(d - sigma)
                 + a * (1.0 - norm.cdf(d)))


def moments(strikes: np.ndarray, surv: np.ndarray,
            quantiles: tuple[float, ...] = (0.05, 0.25, 0.5, 0.75, 0.95),
            ) -> dict[str, object]:
    r"""Mean, quantiles and implied log-vol of one ladder."""
    k = np.asarray(strikes, dtype=float)
    s = monotone(surv)
    mu, sigma = fit_lognormal(k, s)

    core = float(np.trapezoid(s, k))                     # quoted region
    left = _partial_mean(mu, sigma, float(k[0]))         # below the lowest rung
    total = float(np.exp(mu + 0.5 * sigma ** 2))
    right = max(total - _partial_mean(mu, sigma, float(k[-1])), 0.0)
    mean = left + core + right

    # How much of the mean rests on the lognormal tail assumption rather than
    # on quotes.  The region below the lowest rung is nearly assumption-free --
    # it is bounded by k0*S(k0) and k0, a band of width k0*(1 - S(k0)) -- so
    # only the excess over that floor counts, together with the whole of the
    # upper tail.  On a ladder that is quoted out to a few cents this is a
    # couple of per cent; on a far-dated one with a live top rung it is not,
    # and the number says so instead of the chart implying otherwise.
    floor = float(k[0]) * float(s[0]) + core
    assumed = (left - float(k[0]) * float(s[0])) + right

    # Quantiles by interpolation in probit space: monotone by construction,
    # and it degrades to the fitted lognormal outside the quoted range instead
    # of running off the end of the ladder.
    z_obs = norm.ppf(np.clip(1.0 - s, 1e-6, 1 - 1e-6))
    qs: dict[str, float] = {}
    for a in quantiles:
        z = float(norm.ppf(a))
        if z_obs[0] <= z <= z_obs[-1]:
            qs[f"q{int(round(a * 100)):02d}"] = float(
                np.exp(np.interp(z, z_obs, np.log(k))))
        else:
            qs[f"q{int(round(a * 100)):02d}"] = float(np.exp(mu + sigma * z))

    return {
        "mean": mean,
        "median": qs.get("q50", float(np.exp(mu))),
        "sigma": sigma,          # sd[ln X] of the monthly average
        "mu": mu,
        "quoted_low": float(s[0]),
        "quoted_high": float(s[-1]),
        "mean_floor": floor,
        "assumed_share": float(assumed / max(mean, 1e-9)),
        **qs,
    }


def implied(ladder: Ladder) -> dict[str, object]:
    """Implied distribution of one ladder, with a quote-driven error bar.

    The mean is computed three times -- on the mid, on the bid side and on the
    ask side of every rung.  The spread between the last two is the width the
    *market* puts on its own number, and quoting the implied mean without it
    would borrow a precision the book does not have.
    """
    mid = moments(np.array(ladder.strikes), np.array(ladder.mid))
    lo = moments(np.array(ladder.strikes), np.array(ladder.bid))
    hi = moments(np.array(ladder.strikes), np.array(ladder.ask))
    return {
        "chip": ladder.chip, "month": ladder.month, "label": ladder.label,
        "t1": ladder.t1, "t2": ladder.t2, "n_rungs": ladder.n,
        "liquidity": ladder.liquidity, "volume": ladder.volume,
        "strikes": [float(x) for x in ladder.strikes],
        "market_surv": [float(x) for x in monotone(np.array(ladder.mid))],
        "mean_bid": float(lo["mean"]), "mean_ask": float(hi["mean"]),
        # The same width on the median.  The mean's width is contaminated by
        # the fitted tail, which is the same on both sides; the median's comes
        # only from quotes, so it is the honest answer to "how precisely does
        # this book know its own number?"
        "median_bid": float(lo["median"]), "median_ask": float(hi["median"]),
        **mid,
    }


def term_spline(ts: np.ndarray, values: np.ndarray,
                n: int = 97) -> tuple[np.ndarray, np.ndarray]:
    r"""The traded term structure as a smooth curve through its own points.

    Eight delivery months per generation are a *curve*, not a scatter, and
    drawing them as dots makes the eye do the interpolation.  So they are
    interpolated here instead -- in logs, because the object is a price that
    decays geometrically, and with a **shape-preserving cubic** (PCHIP) rather
    than a natural cubic spline.

    That choice is not decoration.  The H100 ladder is not monotone -- the
    September, December and far-December rungs go 2.74, 2.92, 1.86 -- and a
    natural cubic through those overshoots below two dollars between the last
    two, inventing a dip the market never quoted.  PCHIP is :math:`C^1`, hits
    every traded point exactly and cannot overshoot between them, so what is
    drawn is the market's own term structure and nothing else.

    This is a reading aid, not an input: the calibration in
    :mod:`compute_markets.calibrate` consumes the quoted points with their own
    bid-ask weights and never sees the interpolant.
    """
    from scipy.interpolate import PchipInterpolator

    t = np.asarray(ts, dtype=float)
    v = np.asarray(values, dtype=float)
    order = np.argsort(t)
    t, v = t[order], v[order]
    if len(t) < 2:
        return t, v
    grid = np.linspace(float(t[0]), float(t[-1]), int(n))
    return grid, np.exp(PchipInterpolator(t, np.log(np.maximum(v, 1e-12)))(grid))


def window_average(paths: np.ndarray, years: np.ndarray,
                   t1: float, t2: float) -> np.ndarray:
    """Each path's average over a calendar month, as the contract settles.

    One matrix product against :func:`compute_markets.curve.window_weights`.
    Masking the monthly grid instead -- the cheap version -- silently rounds a
    calendar month to whichever nodes fall inside it, and two adjacent months
    can then collapse onto the same node and return identical distributions.
    """
    w = window_weights(np.asarray(years, dtype=float), float(t1), float(t2))
    return np.asarray(paths, dtype=float) @ w


def model_survival(strip_sample: np.ndarray, strikes: np.ndarray) -> np.ndarray:
    """The model's own ladder: P[window average > k] on the same strikes.

    Putting the model on the market's axis is the honest comparison. A mean is
    one number and two models can match on it while disagreeing about
    everything else; the ladder tests the **shape**, which is the part of this
    model nothing else observes.
    """
    x = np.asarray(strip_sample, dtype=float)
    return np.array([float((x > k).mean()) for k in np.asarray(strikes)])


def premium_from_market(mean_market: float, forward: float,
                        log_vol: float) -> float:
    r"""The market price of risk implied by quoting ``forward`` against it.

    With :math:`F = \mathbb{E}[X]e^{-\lambda v}`, an observable expectation
    turns :math:`\lambda` from an assumption into a measurement -- of the
    premium *this desk* would be charging, not of one the market has agreed.
    """
    if forward <= 0 or mean_market <= 0 or log_vol <= 1e-9:
        return float("nan")
    return float(np.log(mean_market / forward) / log_vol)
