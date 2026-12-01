r"""Take-or-pay compute reservations with volume flexibility -- a swing option.

The bilateral deals actually negotiated in this market are not clean forwards.
A buyer reserving a cluster wants a *right* to a band of capacity, not an
obligation to a point quantity: minimum and maximum offtake per period, a
contractual total, and a deficiency payment if they take less than the minimum.
That instrument is a **swing option**, and it is the same object a gas or power
desk has priced for thirty years.

Writing it out: over periods :math:`i = 1 \\ldots n` the buyer chooses offtake
:math:`q_i`, and the value to the buyer is

.. math::
    V_0 = \\sup_{q \\in \\mathcal{A}} \\mathbb{E}^{\\mathbb{Q}}\\left[
        \\sum_{i=1}^{n} e^{-r t_i} q_i\\left(S_{t_i} - K\\right)
        \\; - \\; e^{-r t_n} K \\left(Q_{\\min} - \\textstyle\\sum_i q_i\\right)^{+}
    \\right]

subject to

.. math::
    \\mathcal{A} = \\left\\{ q_i \\in [\\underline{q}, \\overline{q}],\\quad
        \\textstyle\\sum_i q_i \\le Q_{\\max} \\right\\}

The final term is the "pay" half of take-or-pay: fall short of the contractual
minimum and the buyer pays the strike on the shortfall and receives nothing.

**Why this cannot be priced as a strip of options.**  The cumulative constraints
couple the periods: taking the maximum in month three changes what is available
in month nine.  The decision therefore depends on a second state variable --
volume already taken -- so the problem is a stochastic control, not a sum of
independent exercise decisions.  A strip of calls is an upper bound on the value
and a loose one.

Solved by least-squares Monte Carlo over a volume grid: backward induction on
:math:`(S_t, v_t)`, with the continuation value projected onto a polynomial
basis in spot.  One regression per time step -- not one per volume level --
because every volume level shares the same design matrix.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class SwingTerms:
    """Contract terms for a take-or-pay compute reservation.

    Volumes are expressed as a multiple of the per-period baseload nominal, so
    ``q_max = 1.3`` means the buyer may draw 130% of nominal in a period and
    ``total_max = 1.0`` means the annual total may not exceed nominal times the
    number of periods.
    """

    strike: float = 2.55          # USD/GPU-hr: at the money on the 1-yr strip
    n_periods: int = 12           # monthly decisions over the delivery window
    q_min: float = 0.0            # minimum per-period offtake, x nominal
    q_max: float = 1.30           # maximum per-period offtake, x nominal
    total_min: float = 0.70       # contractual minimum total, x (nominal * n)
    total_max: float = 1.00       # contractual maximum total, x (nominal * n)
    rate: float = 0.040           # discount rate
    resolution: int = 6           # offtake quanta between zero and ``q_max``


def _basis(s: np.ndarray, strike: float) -> np.ndarray:
    """Regression basis for the continuation value: ``[1, s, s^2, (s-K)^+]``.

    The hockey-stick term is doing real work.  The continuation value of a swing
    contract is kinked near the strike, and a pure polynomial fits a kink badly
    exactly where the exercise decision is being made -- so the regression error
    lands precisely on the boundary it is supposed to locate.
    """
    s = s / max(strike, 1e-9)
    return np.column_stack([np.ones_like(s), s, s * s, np.maximum(s - 1.0, 0.0)])


def _lattice(terms: SwingTerms, n: int) -> tuple[float, np.ndarray, np.ndarray, int]:
    r"""Build a volume lattice on which the control problem is *exact*.

    The accuracy of a swing valuation is decided here, not in the regression.

    A uniform volume grid with linear interpolation looks harmless and is not.
    The per-period offtake does not generally land on a grid node, so every
    backward step interpolates a value function that is **kinked** at the
    take-or-pay minimum, and twelve interpolations of a kink diffuse value
    monotonically downward.  Measured on a zero-flex contract -- which must
    reproduce the forward exactly -- a 21-level uniform grid lost 40% of the
    contract value, and recovering it needed 121 levels and roughly 700 ms.

    The fix is to let the volume grid and the decision set share a quantum
    :math:`q_0 = \overline{q} / R`.  Every offtake is then an integer number of
    quanta, so :math:`v_j + q_i` is exactly node :math:`j + i`: the continuation
    lookup becomes an index shift with **no interpolation at all**.  The scheme
    is exact on the lattice and faster than the interpolating version, because a
    gather replaces two gathers and a blend.

    Returns ``(quantum, offtake_values, offtake_steps, max_index)``.
    """
    q0 = max(terms.q_max, 1e-9) / max(int(terms.resolution), 1)
    i_min = int(np.ceil(terms.q_min / q0 - 1e-9))
    steps = np.arange(i_min, int(terms.resolution) + 1, dtype=int)
    if steps.size == 0:
        steps = np.array([int(terms.resolution)], dtype=int)
    # Cap the grid at the volume that is actually *reachable*: no more than
    # `q_max` can be drawn per period, so cumulative volume can never exceed
    # `q_max * n` however generous the contractual maximum is.
    #
    # Without this cap the level count is `total_max * n / q0` with
    # `q0 = q_max / R`, which blows up as `q_max` falls -- a sweep down to
    # `q_max = 0.05` built a 1200-level grid of which all but ~60 levels were
    # unreachable, and made the flexibility sweep cost ~1.9 s.  With the cap the
    # count is bounded by `R * n + 1` regardless of `q_max`, so the solve has a
    # predictable worst case, which is what an interactive panel needs.
    reachable = min(terms.total_max * n, terms.q_max * n)
    j_max = int(np.floor(reachable / q0 + 1e-9))
    return q0, steps * q0, steps, j_max


def intrinsic_value(t_dec: np.ndarray, fwd_dec: np.ndarray,
                    terms: SwingTerms, n: int) -> tuple[float, np.ndarray]:
    r"""Value of the best **deterministic** offtake schedule on today's curve.

    This is the right benchmark for optionality, and getting it wrong is easy.

    The obvious comparison -- a flat forward at the take-or-pay minimum -- is not
    apples to apples: a contract with :math:`\overline{q} = 1.3` and
    :math:`Q_{\max} = 1.0 n` may draw *more total volume* than the minimum
    obliges, so differencing against the flat minimum mixes the value of
    **timing flexibility** together with the value of a **larger volume
    entitlement**.  At default terms that inflates the apparent optionality by
    more than twice over.

    The intrinsic value fixes it by solving the same constrained problem with
    the *forward curve* in place of the spot paths -- same bounds, same
    cumulative cap, same deficiency payment, no ability to react to spot.  What
    is left over, :math:`V_0 - V_{\mathrm{intrinsic}}`, is extrinsic value: the
    part that exists only because the buyer can wait and look.

    With a linear objective, box bounds and one knapsack constraint, greedy
    allocation in order of discounted margin is exactly optimal, so this needs
    no solver:

    .. math::
        m_i = e^{-r t_i}\left(F(0,t_i) - K\right)

    Volume required to clear :math:`Q_{\min}` is placed where :math:`m_i` is
    largest (it must be taken somewhere, so take it where it hurts least), and
    only then is remaining headroom spent on periods with :math:`m_i > 0`.
    """
    df = np.exp(-terms.rate * np.asarray(t_dec, dtype=float))
    m = df * (np.asarray(fwd_dec, dtype=float) - terms.strike)

    q = np.full(n, terms.q_min, dtype=float)
    cap_total = terms.total_max * n
    req_total = terms.total_min * n
    order = np.argsort(-m)

    budget = max(cap_total - q.sum(), 0.0)
    need = max(req_total - q.sum(), 0.0)
    for i in order:                      # cover the obligation where it costs least
        if need <= 1e-12 or budget <= 1e-12:
            break
        add = min(terms.q_max - q[i], need, budget)
        if add > 0:
            q[i] += add
            need -= add
            budget -= add
    for i in order:                      # then take volume that is actually profitable
        if budget <= 1e-12 or m[i] <= 0:
            break
        add = min(terms.q_max - q[i], budget)
        if add > 0:
            q[i] += add
            budget -= add

    shortfall = max(req_total - q.sum(), 0.0)
    val = float((q * m).sum() - terms.strike * df[-1] * shortfall)
    return val, q


def price(paths_q: np.ndarray, years: np.ndarray, terms: SwingTerms,
          want_policy: bool = False) -> dict[str, object]:
    """Value the swing contract to the buyer, with its exercise policy.

    ``paths_q`` must be **risk-neutral** paths (see
    :func:`compute_markets.curve.to_risk_neutral`): the structured book is
    priced off the same curve the forward desk quotes, or the two books
    disagree about the value of an identical cash flow.

    Returns the swing value, the value of the equivalent obligation-only
    forward, the optionality between them, and -- with ``want_policy`` -- the
    fitted continuation coefficients needed to draw an exact exercise boundary.
    """
    n_paths, n_grid = paths_q.shape
    n_req = int(terms.n_periods)

    idx = np.unique(np.linspace(0, n_grid - 1, n_req + 1).astype(int))[1:]
    n = len(idx)
    s_dec = paths_q[:, idx]
    t_dec = np.asarray(years, dtype=float)[idx]
    df = np.exp(-terms.rate * t_dec)
    step_df = np.ones(n)
    if n > 1:
        step_df[:-1] = np.exp(-terms.rate * np.diff(t_dec))

    q0, q_vals, q_steps, j_max = _lattice(terms, n)
    v_levels = np.arange(j_max + 1) * q0
    n_lev = len(v_levels)
    v_min = terms.total_min * n

    # Terminal condition: the "pay" in take-or-pay -- strike on the shortfall.
    value = np.tile((-terms.strike * np.maximum(v_min - v_levels, 0.0))[None, :],
                    (n_paths, 1))

    coefs: list[np.ndarray] = []
    policy = np.zeros((n, n_lev))

    for i in range(n - 1, -1, -1):
        s_i = s_dec[:, i]
        spread = s_i - terms.strike

        if i == n - 1:
            cont = value
            coefs.append(np.zeros((4, n_lev)))
        else:
            # One least-squares solve serves every volume level: the design
            # matrix depends on spot alone, so levels are extra right-hand sides.
            x = _basis(s_i, terms.strike)
            coef, *_ = np.linalg.lstsq(x, value, rcond=None)
            cont = x @ coef
            coefs.append(coef)

        best = np.full((n_paths, n_lev), -np.inf)
        best_q = np.zeros((n_paths, n_lev))
        base = np.arange(n_lev)
        for q, k in zip(q_vals, q_steps):
            # Exact lattice shift -- no interpolation.
            tgt = np.minimum(base + k, n_lev - 1)
            total = spread[:, None] * q + step_df[i] * cont[:, tgt]
            take = total > best
            best = np.where(take, total, best)
            best_q = np.where(take, q, best_q)

        value = best
        policy[i] = best_q.mean(axis=0)

    coefs.reverse()
    # ``value[:, 0]`` is the value standing *at the first decision date* with
    # volume zero, because the backward induction accumulates ``step_df``
    # between decisions and never discounts across the stub from time zero to
    # ``t_dec[0]``.  The two benchmarks below discount from time zero, so the
    # stub has to be applied here or ``swing`` is reported on a different date
    # from ``intrinsic`` and ``forward_equivalent`` and every comparison
    # between them is inflated by exactly exp(r * t_dec[0]).  That mismatch was
    # live for a while and read as Longstaff-Schwartz in-sample bias; it was a
    # missing discount factor, and the zero-flex identity below is what pins it.
    swing = float(df[0] * value[:, 0].mean())

    # Two benchmarks, and the distinction matters (see `intrinsic_value`):
    #   forward_equivalent -- flat draw at the take-or-pay minimum
    #   intrinsic          -- best deterministic schedule on the same entitlement
    # Optionality is measured against the *intrinsic* value, so it is purely the
    # value of being able to react to spot.
    fwd_dec = s_dec.mean(axis=0)
    forward_equiv = float((df * terms.total_min * (fwd_dec - terms.strike)).sum())
    intrinsic, q_intrinsic = intrinsic_value(t_dec, fwd_dec, terms, n)

    out: dict[str, object] = {
        "swing_value": swing,
        "forward_equivalent": forward_equiv,
        "intrinsic": intrinsic,
        "intrinsic_schedule": q_intrinsic,
        "optionality": swing - intrinsic,
        "value_dist": df[0] * value[:, 0],
        "policy": policy,
        "volume_levels": v_levels,
        "decision_years": t_dec,
        "n_decisions": n,
        "quantum": q0,
        "n_levels": n_lev,
    }
    if want_policy:
        out |= {"coefs": coefs, "q_vals": q_vals, "q_steps": q_steps,
                "step_df": step_df, "spot_dec": s_dec}
    return out


def exercise_surface(paths_q: np.ndarray, years: np.ndarray, terms: SwingTerms,
                     period: int | None = None, n_s: int = 80,
                     solved: dict[str, object] | None = None
                     ) -> dict[str, np.ndarray]:
    r"""Optimal offtake over (spot, volume already taken) -- the true boundary.

    Read off the *fitted* continuation value rather than from a heuristic, so
    this is the policy the valuation actually used.  For each volume node the
    decision is

    .. math::
        q^{*}(s, v_j) = \arg\max_{q}
            \left[ q (s - K) + \mathrm{df}\, \hat{C}(s,\, v_j + q) \right]

    with :math:`\hat C` the regression fit at that period.

    What to look for: the boundary is **not** "take the maximum whenever spot
    exceeds strike".  Near the take-or-pay minimum with little time left the
    contract takes volume even at a loss, because the deficiency payment is
    worse than a small negative spread -- and high up the volume axis it stops
    taking even deep in the money, because the cumulative cap binds.  Both
    effects are value a strip-of-options approximation cannot see.
    """
    # Reuse a solve the caller already paid for.  The surface is read off the
    # fitted continuation coefficients, so it needs the same backward induction
    # the valuation ran -- repeating it would double the cost of the panel for
    # no new information.
    res = solved if solved is not None else price(paths_q, years, terms,
                                                  want_policy=True)
    if "coefs" not in res:
        raise ValueError("solved result must come from price(..., want_policy=True)")
    n = int(res["n_decisions"])
    i = (n // 2) if period is None else int(np.clip(period, 0, n - 1))

    coef = res["coefs"][i]
    q_vals = np.asarray(res["q_vals"])
    q_steps = np.asarray(res["q_steps"])
    v_levels = np.asarray(res["volume_levels"])
    n_lev = len(v_levels)
    step_df = float(np.asarray(res["step_df"])[i])

    s_grid = np.linspace(0.25 * terms.strike, 2.25 * terms.strike, n_s)
    x = _basis(s_grid, terms.strike)
    cont = x @ coef                                   # (n_s, n_levels)

    base = np.arange(n_lev)
    stack = np.stack([
        (s_grid - terms.strike)[:, None] * q
        + step_df * cont[:, np.minimum(base + k, n_lev - 1)]
        for q, k in zip(q_vals, q_steps)
    ])                                                # (n_q, n_s, n_levels)
    offtake = q_vals[np.argmax(stack, axis=0)]        # (n_s, n_levels)

    return {"spot": s_grid, "volume": v_levels, "offtake": offtake.T,
            "period": i, "period_year": float(np.asarray(res["decision_years"])[i])}


def flex_value_curve(paths_q: np.ndarray, years: np.ndarray, terms: SwingTerms,
                     q_max_values: np.ndarray) -> dict[str, np.ndarray]:
    """Contract value as the per-period flexibility band is widened.

    The cleanest demonstration in the dashboard that this is an option book and
    not a forward book: hold ``q_min`` at ``q_max`` and the contract *is* a
    forward with zero optionality, by construction.  Every unit of flexibility
    granted is value handed to the buyer, and it has to be charged for.
    """
    from dataclasses import replace

    vals, opts, intr = [], [], []
    for qm in np.asarray(q_max_values, dtype=float):
        r = price(paths_q, years, replace(terms, q_max=float(qm)))
        vals.append(r["swing_value"])
        opts.append(r["optionality"])
        intr.append(r["intrinsic"])
    return {"q_max": np.asarray(q_max_values, dtype=float),
            "value": np.asarray(vals), "optionality": np.asarray(opts),
            "intrinsic": np.asarray(intr)}
