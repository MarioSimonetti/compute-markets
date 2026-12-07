r"""The cover-letter annex, productionised.

This module is the framework proposed in the application annex, implemented as
written rather than paraphrased.  It is deliberately independent of the rest of
the pricing stack: nothing above reads these functions and they read nothing
above, so the screen is the annex standing on its own and can be compared with
the structural stack rather than being quietly merged into it.

The annex makes four claims and each one is a function here.

1. **Structural anchors.**  With no forward market the economics of supply give
   the bounds.  Equation (1) is the full-cost anchor -- the price at which new
   supply is built, and therefore the long-run attractor of the curve -- and
   the cash-cost floor below it, which is where an owner stops renting at all.
2. **Dynamics with obsolescence in them, not in a vol number.**  Equations
   (3)-(6): a Schwartz-Smith two-factor log-price multiplied by an explicit
   technological decay, smooth erosion :math:`e^{-\delta t}` times a
   compound-Poisson ladder of successor launches.
3. **A forward in closed form.**  Equation (7)-(8).  Because the forward is
   closed form given the states, the Kalman/Bayesian calibration of (9) is
   cheap, and so is the parameter-uncertainty band.
4. **A quote whose width is decomposed.**  Equation (10) splits the half-spread
   into unhedgeable risk and model ignorance, and (11) prices the wrong-way
   credit charge that the annex argues is the dominant credit effect here.

Two implementation choices carry the correctness:

* **The closed-form forward and the simulation agree.**  Setting every market
  price of risk to zero makes :math:`F(0,T)` the physical expectation
  :math:`E^P[S_T]`, and the test suite checks the simulated mean against the
  closed form in standard errors.  That is the same discipline the Monte Carlo
  screen applies to GBM.
* **The posterior is a real reweighting, not a cosmetic band.**  Prior draws
  are scored against the synthetic indications by the Gaussian likelihood of
  (9) and resampled.  Adding indications narrows the band because the
  likelihood is doing work, not because a width parameter was turned down.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

#: Paths drawn on the projection chart; the statistics use every path.
SAMPLE_PATHS = 3

#: Monthly settlement, as the annex specifies for a strip.
MONTHS = 12


# ------------------------------------------------------------- (1) the anchor
@dataclass(frozen=True, slots=True)
class FullCost:
    """Inputs to equation (1), all per delivered GPU."""

    capex: float          # C_0, all-in capital cost, USD/GPU
    life: float           # n, useful life in years
    wacc: float           # r, cost of capital
    util: float           # u, billable utilisation
    power_kw: float       # P, draw at the board, kW
    pue: float            # data-centre efficiency
    p_elec: float         # p_e, USD/kWh
    c_op: float           # c_op, USD/GPU-hour


def annuity(r: float, n: float) -> float:
    r""":math:`a(r,n) = r / (1 - (1+r)^{-n})`, the capital recovery factor."""
    if r <= 0:
        return 1.0 / n
    return r / (1.0 - (1.0 + r) ** (-n))


def anchors(fc: FullCost) -> dict[str, float]:
    r"""Equation (1): capital recovery, cash cost, and the full-cost anchor."""
    a = annuity(fc.wacc, fc.life)
    recovery = fc.capex * a / (8760.0 * fc.util)
    cash = fc.power_kw * fc.pue * fc.p_elec + fc.c_op
    return {"annuity": a, "recovery": recovery, "cash": cash,
            "full_cost": recovery + cash,
            "energy": fc.power_kw * fc.pue * fc.p_elec}


def parity_cap(s_next: float, perf_ratio: float, c_switch: float) -> float:
    r"""Equation (2): :math:`S^{(g)} \le (\pi_g/\pi_{g+1})S^{(g+1)} + c_{sw}`."""
    return perf_ratio * s_next + c_switch


# --------------------------------------------------------- (3)-(6) the states
@dataclass(frozen=True, slots=True)
class TwoFactor:
    """Schwartz-Smith plus the obsolescence factor of equation (6)."""

    kappa: float          # mean reversion of the short-term factor
    sigma_chi: float      # short-term vol
    mu_xi: float          # equilibrium drift
    sigma_xi: float       # equilibrium vol
    rho: float            # correlation of the two Brownians
    delta: float          # smooth technological erosion
    lam: float            # launch intensity, per year
    jump: float           # J, fractional step-down per launch


@dataclass(frozen=True, slots=True)
class RiskPrices:
    """The measure change of equation (7): two Sharpe-like prices and a jump."""

    lam_chi: float        # market price of short-term risk
    lam_xi: float         # market price of equilibrium risk
    lam_q: float          # risk-adjusted launch intensity


@dataclass(frozen=True, slots=True)
class Run:
    """The experiment behind Figure 1."""

    horizon: float
    n_steps: int
    n_paths: int
    seed: int


def _safe(x: np.ndarray | float, eps: float = 1e-12) -> np.ndarray:
    """Guard the 1/kappa limits so kappa -> 0 degrades smoothly."""
    return np.where(np.abs(x) < eps, eps, x)


def a_tau(m: TwoFactor, rp: RiskPrices, tau: np.ndarray | float) -> np.ndarray:
    r"""Equation (8).

    .. math::
        A(\tau) = (\mu_\xi-\lambda_\xi)\tau
                - \frac{\lambda_\chi}{\kappa}(1-e^{-\kappa\tau})
                + \tfrac12\Big[\frac{\sigma_\chi^2}{2\kappa}(1-e^{-2\kappa\tau})
                  + \sigma_\xi^2\tau
                  + \frac{2\rho\sigma_\chi\sigma_\xi}{\kappa}(1-e^{-\kappa\tau})\Big]
    """
    tau = np.asarray(tau, dtype=float)
    k = _safe(m.kappa)
    e1 = 1.0 - np.exp(-k * tau)
    e2 = 1.0 - np.exp(-2.0 * k * tau)
    var = (m.sigma_chi**2 / (2.0 * k)) * e2 + m.sigma_xi**2 * tau \
        + (2.0 * m.rho * m.sigma_chi * m.sigma_xi / k) * e1
    return (m.mu_xi - rp.lam_xi) * tau - (rp.lam_chi / k) * e1 + 0.5 * var


def forward(m: TwoFactor, rp: RiskPrices, chi: np.ndarray | float,
            xi: np.ndarray | float, tau: np.ndarray | float,
            decay: np.ndarray | float = 1.0) -> np.ndarray:
    r"""Equation (7): :math:`F(t,T)=D_t e^{-\delta\tau}e^{-\lambda^Q J\tau}
    \exp(e^{-\kappa\tau}\chi_t+\xi_t+A(\tau))`.

    ``decay`` is :math:`D_t`, the obsolescence realised up to ``t``; it is 1 at
    inception.  :math:`E[(1-J)^{N_\tau}]=e^{-\lambda J\tau}` supplies the jump
    term, which is why the risk-adjusted intensity enters linearly.
    """
    tau = np.asarray(tau, dtype=float)
    drag = np.exp(-(m.delta + rp.lam_q * m.jump) * tau)
    return (np.asarray(decay) * drag
            * np.exp(np.exp(-m.kappa * tau) * np.asarray(chi)
                     + np.asarray(xi) + a_tau(m, rp, tau)))


def strip(m: TwoFactor, rp: RiskPrices, chi: float, xi: float,
          t1: float, t2: float, n: int = MONTHS) -> float:
    """A strip settling monthly over ``[t1, t2]``: the average of (7)."""
    n = max(int(round((t2 - t1) * n)), 1)
    taus = t1 + (np.arange(n) + 0.5) * (t2 - t1) / n
    return float(np.mean(forward(m, rp, chi, xi, taus)))


# --------------------------------------------------------------- (3)-(6) paths
def simulate(m: TwoFactor, rp: RiskPrices, chi0: float, xi0: float, run: Run,
             measure: Literal["P", "Q"] = "P",
             rng: np.random.Generator | None = None,
             ) -> dict[str, np.ndarray]:
    """Exact-step simulation of (4)-(6).

    The OU factor uses its exact transition law and the random walk its exact
    Gaussian increment, so the step count controls resolution only.  Under
    ``Q`` the risk prices shift both drifts and the launch intensity moves to
    :math:`\\lambda^Q`.
    """
    rng = rng or np.random.default_rng(run.seed)
    dt = run.horizon / run.n_steps
    n, s = run.n_paths, run.n_steps
    k = float(_safe(m.kappa))

    # Exact OU transition; the stationary-increment sd collapses to
    # sigma*sqrt(dt) as kappa -> 0, which is the random-walk limit.
    sd_chi = m.sigma_chi * np.sqrt((1.0 - np.exp(-2.0 * k * dt)) / (2.0 * k))
    sd_xi = m.sigma_xi * np.sqrt(dt)

    z1 = rng.standard_normal((n, s))
    z2 = m.rho * z1 + np.sqrt(max(1.0 - m.rho**2, 0.0)) * rng.standard_normal((n, s))

    lam_chi = rp.lam_chi if measure == "Q" else 0.0
    lam_xi = rp.lam_xi if measure == "Q" else 0.0
    lam_jump = rp.lam_q if measure == "Q" else m.lam

    chi = np.empty((n, s + 1))
    xi = np.empty((n, s + 1))
    chi[:, 0], xi[:, 0] = chi0, xi0
    # The risk premium on the short-term factor shifts its reversion level.
    level = -lam_chi / k
    decay_step = np.exp(-k * dt)
    for i in range(s):
        chi[:, i + 1] = level + (chi[:, i] - level) * decay_step + sd_chi * z1[:, i]
        xi[:, i + 1] = xi[:, i] + (m.mu_xi - lam_xi) * dt + sd_xi * z2[:, i]

    # (6): D_t = e^{-delta t} (1-J)^{N_t}, N_t Poisson(lam t).
    counts = rng.poisson(lam_jump * dt, size=(n, s))
    n_cum = np.zeros((n, s + 1))
    np.cumsum(counts, axis=1, out=n_cum[:, 1:])
    t = np.linspace(0.0, run.horizon, s + 1)
    d = np.exp(-m.delta * t) * (1.0 - m.jump) ** n_cum

    return {"t": t, "chi": chi, "xi": xi, "decay": d, "s": d * np.exp(chi + xi)}


def synthetic_history(m: TwoFactor, spot: float, chi0: float, years: float,
                      n_steps: int, seed: int) -> dict[str, np.ndarray]:
    """One seeded path over ``[-years, 0]``, shifted to land on today's print.

    The shift is applied to the random-walk factor only, which is exactly a
    change of its initial value, so the result is still a path of (3)-(6).
    """
    run = Run(years, n_steps, 1, seed)
    rp0 = RiskPrices(0.0, 0.0, m.lam)
    p = simulate(m, rp0, 0.0, 0.0, run, "P", np.random.default_rng(seed))
    # decay is (n_paths, n_steps+1); this run has exactly one path.
    chi, xi, d = p["chi"][0], p["xi"][0], p["decay"][0]
    shift = float(np.log(spot) - (chi[-1] + xi[-1] + np.log(d[-1])))
    return {"t": p["t"] - years, "s": d * np.exp(chi + xi + shift)}


# ------------------------------------------------------ (9) prior to posterior
#: Parameters the annex says carry structural meaning, and so are the ones a
#: price can inform: equilibrium drift, reversion, short-term vol, erosion.
FREE = ("mu_xi", "kappa", "sigma_chi", "delta")


def indications(m: TwoFactor, rp: RiskPrices, chi0: float, xi0: float,
                n: int, horizon: float, seed: int,
                ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Synthetic bilateral indications: tenors, log-prices, and their sigmas.

    ``s_i`` widens with tenor, which is the point of (9): a one-off bilateral
    indication at three years is a much weaker observation than a near-dated
    one, and the likelihood should say so.
    """
    rng = np.random.default_rng(seed)
    if n <= 0:
        return np.zeros(0), np.zeros(0), np.zeros(0)
    taus = np.linspace(0.25, max(horizon - 0.5, 0.5), n)
    sd = 0.04 + 0.05 * taus
    truth = np.log(forward(m, rp, chi0, xi0, taus))
    return taus, truth + sd * rng.standard_normal(n), sd


def posterior(m: TwoFactor, rp: RiskPrices, chi0: float, xi0: float,
              taus_grid: np.ndarray, n_draws: int, width: float,
              y_tau: np.ndarray, y: np.ndarray, y_sd: np.ndarray,
              seed: int) -> dict[str, np.ndarray]:
    r"""Sample :math:`\Theta` from the prior, weight it by the likelihood of (9).

    *Structure is the prior, the market is the likelihood.*  Weights are
    :math:`\exp(-\tfrac12\sum_i((y_i-\ln F_i(\Theta))/s_i)^2)`, so with no
    indications the band is the prior band, and each additional quote tightens
    it.  The effective sample size reports how much the data actually moved it.
    """
    rng = np.random.default_rng(seed + 1)
    base = {"mu_xi": m.mu_xi, "kappa": m.kappa,
            "sigma_chi": m.sigma_chi, "delta": m.delta}
    # Prior sds: absolute for the drifts, relative for the positive parameters.
    sd = {"mu_xi": 0.06 * width, "kappa": 0.45 * width,
          "sigma_chi": 0.10 * width, "delta": 0.06 * width}
    draws = {k: base[k] + sd[k] * rng.standard_normal(n_draws) for k in FREE}
    draws["kappa"] = np.clip(draws["kappa"], 0.05, None)
    draws["sigma_chi"] = np.clip(draws["sigma_chi"], 0.02, None)

    curves = np.empty((n_draws, taus_grid.size))
    logl = np.zeros(n_draws)
    for j in range(n_draws):
        mj = TwoFactor(draws["kappa"][j], draws["sigma_chi"][j],
                       draws["mu_xi"][j], m.sigma_xi, m.rho,
                       draws["delta"][j], m.lam, m.jump)
        curves[j] = forward(mj, rp, chi0, xi0, taus_grid)
        if y.size:
            r = (y - np.log(forward(mj, rp, chi0, xi0, y_tau))) / y_sd
            logl[j] = -0.5 * float(np.sum(r * r))

    w = np.exp(logl - logl.max())
    w /= w.sum()
    ess = float(1.0 / np.sum(w * w))

    order = np.argsort(curves, axis=0)
    sorted_c = np.take_along_axis(curves, order, axis=0)
    cw = np.cumsum(w[order], axis=0)

    def q(p: float) -> np.ndarray:
        idx = np.argmax(cw >= p, axis=0)
        return sorted_c[idx, np.arange(taus_grid.size)]

    return {"median": q(0.50), "lo": q(0.05), "hi": q(0.95),
            "curves": curves, "w": w, "ess": ess}


# -------------------------------------------------------- (10) the reservation
def reservation(m: TwoFactor, rp: RiskPrices, chi0: float, xi0: float,
                t1: float, t2: float, gamma: float, alpha: float,
                post: dict[str, np.ndarray], n_paths: int, seed: int,
                ) -> dict[str, float]:
    r"""Equation (10), with the width split into its two defensible halves.

    :math:`\Pi` is the strip average spot.  The hedge :math:`H` is the index at
    the start of delivery -- a listed future as and when one exists -- and
    :math:`h^\star=\mathrm{Cov}^P(\Pi,H)/\mathrm{Var}^P(H)`.  The model-risk
    charge :math:`M_\alpha` is the :math:`\alpha`-quantile half-spread of
    :math:`E^Q[\Pi]` across the posterior, so it shrinks as the market develops.
    """
    n_steps = max(int(round(t2 * MONTHS)), 2)
    run = Run(t2, n_steps, n_paths, seed)
    p = simulate(m, rp, chi0, xi0, run, "P")
    t, s = p["t"], p["s"]

    window = (t >= t1 - 1e-9) & (t <= t2 + 1e-9)
    pi = s[:, window].mean(axis=1)                 # realised strip average
    h = s[:, int(np.argmin(np.abs(t - t1)))]       # the hedge: index at T1

    var_h = float(np.var(h, ddof=1))
    h_star = float(np.cov(pi, h, ddof=1)[0, 1] / var_h) if var_h > 0 else 0.0
    resid = pi - h_star * h
    var_resid = float(np.var(resid, ddof=1))
    var_pi = float(np.var(pi, ddof=1))

    fair = strip(m, rp, chi0, xi0, t1, t2)
    # M_alpha: the alpha-quantile half-spread of the Q-expectation across Theta.
    lo_p, hi_p = (1.0 - alpha) / 2.0, 1.0 - (1.0 - alpha) / 2.0
    band = post["curves"].mean(axis=1)
    order = np.argsort(band)
    cw = np.cumsum(post["w"][order])
    q_lo = float(band[order][int(np.argmax(cw >= lo_p))])
    q_hi = float(band[order][int(np.argmax(cw >= hi_p))])
    m_alpha = 0.5 * (q_hi - q_lo)

    risk = 0.5 * gamma * var_resid
    return {"fair": fair, "risk_charge": risk, "model_charge": m_alpha,
            "half_spread": risk + m_alpha,
            "bid": fair - risk - m_alpha, "offer": fair + risk + m_alpha,
            "h_star": h_star, "var_pi": var_pi, "var_resid": var_resid,
            "hedge_r2": 1.0 - var_resid / var_pi if var_pi > 0 else 0.0,
            "spread_pct": 200.0 * (risk + m_alpha) / fair if fair > 0 else 0.0}


# --------------------------------------------------------------- (11) the CVA
def cva(m: TwoFactor, rp: RiskPrices, chi0: float, xi0: float, k_strike: float,
        maturity: float, recovery: float, h0: float, kappa_h: float,
        sigma_h: float, rho_hs: float, disc: float, n_paths: int, seed: int,
        ) -> float:
    r"""Equation (11) by joint Monte Carlo, in USD per GPU-hour of notional.

    We have *sold* capacity forward at ``k_strike``, so the contract is worth
    :math:`V_t=(K-F(t,T))e^{-r(T-t)}` to us and the exposure is positive when
    the price falls.  :math:`\ln h_t` is a correlated OU, and ``rho_hs < 0``
    is the wrong-way case: price down, hazard up.
    """
    n_steps = max(int(round(maturity * MONTHS)), 2)
    dt = maturity / n_steps
    rng = np.random.default_rng(seed)
    k = float(_safe(m.kappa))

    sd_chi = m.sigma_chi * np.sqrt((1.0 - np.exp(-2.0 * k * dt)) / (2.0 * k))
    sd_xi = m.sigma_xi * np.sqrt(dt)
    sd_h = sigma_h * np.sqrt((1.0 - np.exp(-2.0 * kappa_h * dt)) / (2.0 * kappa_h))

    z1 = rng.standard_normal((n_paths, n_steps))
    z2 = m.rho * z1 + np.sqrt(max(1.0 - m.rho**2, 0.0)) * rng.standard_normal((n_paths, n_steps))
    # The hazard shock loads on the SHORT-TERM price factor: that is the
    # channel the annex describes (revenue and collateral fall together).
    zh = rho_hs * z1 + np.sqrt(max(1.0 - rho_hs**2, 0.0)) * rng.standard_normal((n_paths, n_steps))

    chi = np.full(n_paths, float(chi0))
    xi = np.full(n_paths, float(xi0))
    log_h = np.full(n_paths, np.log(h0))
    n_jump = np.zeros(n_paths)
    surv = np.ones(n_paths)
    acc = np.zeros(n_paths)

    lvl = -rp.lam_chi / k
    dec = np.exp(-k * dt)
    for i in range(n_steps):
        chi = lvl + (chi - lvl) * dec + sd_chi * z1[:, i]
        xi = xi + (m.mu_xi - rp.lam_xi) * dt + sd_xi * z2[:, i]
        n_jump += rng.poisson(rp.lam_q * dt, size=n_paths)
        log_h = np.log(h0) + (log_h - np.log(h0)) * np.exp(-kappa_h * dt) + sd_h * zh[:, i]

        t = (i + 1) * dt
        tau = maturity - t
        d_t = np.exp(-m.delta * t) * (1.0 - m.jump) ** n_jump
        f_t = forward(m, rp, chi, xi, tau, d_t)
        v_pos = np.maximum(k_strike - f_t, 0.0) * np.exp(-disc * tau)

        h_t = np.exp(log_h)
        surv = surv * np.exp(-h_t * dt)
        acc += np.exp(-disc * t) * v_pos * h_t * surv * dt

    return float((1.0 - recovery) * acc.mean())


def cva_sweep(m: TwoFactor, rp: RiskPrices, chi0: float, xi0: float,
              k_strike: float, maturity: float, recovery: float, h0: float,
              kappa_h: float, sigma_h: float, disc: float, n_paths: int,
              seed: int, rhos: np.ndarray) -> np.ndarray:
    """Figure 3: CVA against the hazard/price correlation, same seed throughout."""
    return np.array([cva(m, rp, chi0, xi0, k_strike, maturity, recovery, h0,
                         kappa_h, sigma_h, float(r), disc, n_paths, seed)
                     for r in rhos])
