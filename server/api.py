r"""JSON API over the pricing stack, plus the static front end.

The split is deliberate: **every number is computed in Python and nothing is
recomputed in JavaScript.**  The browser owns layout, interaction and drawing;
it never owns a model.  That keeps one implementation of each formula, lets the
test suite cover the thing that actually prices, and means the front end can be
replaced without touching a line of the maths.

Endpoints are split by cost, not by screen, so a drag only pays for what it
moved:

===================  ======  ==========================================
route                warm    contents
===================  ======  ==========================================
``/api/schema``      ~0 ms   parameter schema, served once at start-up
``/api/core``        ~20 ms  cost floor, equilibrium, spot fan, curve
``/api/sweep``       ~90 ms  supply-ceiling sweep (six full re-solves)
``/api/quote``       ~90 ms  two-sided quote and the credit charge
``/api/structured``  ~240 ms swing lattice and the flexibility sweep
``/api/risk``        ~40 ms  parameter ensemble (nested MC, memoised)
``/api/implied``     ~15 ms  the traded market's implied distributions
``/api/cross``       ~320 ms four generations against one scarcity cycle
``/api/mc``          ~30 ms  standalone GBM Monte Carlo vs its closed form
===================  ======  ==========================================

The front end therefore debounces the expensive routes harder than the cheap
ones -- the same trade this project's first, Dash-based build made with
``updatemode``.
"""

from __future__ import annotations

import math
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np
from flask import Flask, jsonify, request, send_from_directory

from compute_markets import annex as AX
from compute_markets import calibrate as CA
from compute_markets import chips as CH
from compute_markets import credit as CR
from compute_markets import implied as IM
from compute_markets import montecarlo as MC
from compute_markets import quote as QT
from compute_markets import structured as ST
from compute_markets import uq as UQ
from compute_markets.curve import strip_price, window_weights
from compute_markets.lcoc import components, sensitivity

from . import polymarket

from . import params as P
from .engine import (Timer, cache_stats, mk, scenario, solve, solve_uq,
                     window)

WEB_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"

#: Swing valuation paths, and the cheaper pair the flexibility sweep uses.
SWING_PATHS = 2_500
FLEX_PATHS = 900
FLEX_RESOLUTION = 4

#: Paths used for the credit and quote panels.  The full solve carries more,
#: but the exposure profile is a loop over exposure dates and does not need
#: them -- and the quote's CVaR is already stable at this count.
PANEL_PATHS = 6_000

COST_LABELS = {
    "gpu_capex": "Accelerator capex", "gpu_life": "Economic life",
    "wacc": "Cost of capital", "gpu_power_w": "Board power", "pue": "PUE",
    "power_price": "Power price", "om_rate": "O&M",
    "utilisation": "Billable utilisation", "dc_capex": "Facility capex",
}

CHARGE_SOURCE = {
    "Credit (CVA)": "credit.py", "Warehoused risk (CVaR)": "quote.py",
    "Funding (FVA)": "quote.py", "Liquidity / impact": "quote.py",
    "Model reserve": "uq.py",
}


# --------------------------------------------------------------- serialising
def f(x: object) -> float | None:
    """One float, JSON-safe: ``inf`` and ``nan`` become ``null``."""
    v = float(x)  # type: ignore[arg-type]
    return None if not math.isfinite(v) else round(v, 6)


def a(x: np.ndarray) -> list[float | None]:
    """One array, JSON-safe and rounded -- six decimals is far inside noise."""
    return [f(v) for v in np.asarray(x, dtype=float).ravel()]


def hist(x: np.ndarray, bins: int = 56) -> dict[str, object]:
    """Bin a sample server-side rather than shipping 6,000 paths."""
    counts, edges = np.histogram(np.asarray(x, dtype=float), bins=bins)
    return {"edges": a(edges), "counts": [int(c) for c in counts]}


def vals() -> dict[str, float]:
    """Parameter values for this request, merged onto the defaults."""
    return P.clean(request.get_json(silent=True) or {})


def credit_params(v: dict[str, float]) -> CR.CreditParams:
    g = P.group(v, "credit")
    thr = g.get("collateral_threshold", P.CSA_UNCOLLATERALISED)
    g["collateral_threshold"] = (np.inf if thr >= P.CSA_UNCOLLATERALISED
                                 else float(thr))
    return mk(CR.CreditParams, g)


@lru_cache(maxsize=32)
def swing_solve(sc, terms: ST.SwingTerms, t1: float, t2: float) -> dict:
    """Price the swing on the delivery window, and sweep its flexibility.

    The contract delivers over the window set on the quote screen, not over the
    whole model horizon: pricing it across the full horizon silently turns a
    one-year strip into a three-year one, and the strike then sits far out of
    the money for reasons that have nothing to do with the contract.

    Two path counts, deliberately.  The valuation uses 2,500 paths; the
    flexibility sweep is seven more valuations, so it uses 900 paths and a
    coarser lattice -- the sweep is read for its *shape*, and the level at the
    current flexibility comes from the full-resolution solve beside it.
    """
    res = solve(sc)
    years_all = res["years"]
    win = (years_all >= t1) & (years_all <= t2)
    years, pq = years_all[win], res["paths_q"][:, win]
    sub = pq[:min(SWING_PATHS, pq.shape[0])]
    r = ST.price(sub, years, terms)

    # Start the sweep at the per-period cap that makes the contract a forward:
    # with q_max = total_min there is exactly one feasible schedule, so the
    # optionality at the left-hand end is zero by construction and the chart
    # shows the identity the test asserts.
    q0 = max(terms.total_min, terms.q_min, 0.05)
    qs = np.linspace(q0, max(terms.q_max * 1.45, q0 + 0.6), 7)
    flex = ST.flex_value_curve(pq[:min(FLEX_PATHS, pq.shape[0])], years,
                               replace(terms, resolution=FLEX_RESOLUTION), qs)
    sv, iv = r["swing_value"], r["intrinsic"]
    return {
        "strike": f(terms.strike),
        "swing": f(sv),
        "intrinsic": f(iv),
        "forward_equivalent": f(r["forward_equivalent"]),
        "optionality": f(r["optionality"]),
        "opt_share": f(100.0 * (sv - iv) / max(abs(sv), 1e-9)),
        "n_decisions": int(r["n_decisions"]),
        "n_levels": int(r["n_levels"]),
        "quantum": f(r["quantum"]),
        "decision_years": a(r["decision_years"]),
        "policy_mean": a(np.asarray(r["policy"]).mean(axis=1)),
        "intrinsic_schedule": a(r["intrinsic_schedule"]),
        "value_hist": hist(np.asarray(r["value_dist"]), 48),
        "flex": {"q_max": a(flex["q_max"]), "value": a(flex["value"]),
                 "optionality": a(flex["optionality"]),
                 "intrinsic": a(flex["intrinsic"])},
        "q_min": f(terms.q_min),
        "q_max": f(terms.q_max),
        "total_min": f(terms.total_min),
        "window": {"t1": f(t1), "t2": f(t2)},
    }


#: The one observable this project did not expect to have.  Loaded once from
#: the committed snapshot, never from the network at request time.
SNAPSHOT = polymarket.load()


@lru_cache(maxsize=16)
def implied_view(sc, chip: str = "H100") -> dict:
    """Compare the traded ladders with the model, on the market's own axis.

    Memoised on the scenario: the ladders never change inside a session (they
    come from a file), so the only cost is the model's side of the comparison.
    """
    res = solve(sc)
    years, paths, cv = res["years"], res["paths"], res["curve"]
    ladders = IM.from_snapshot(SNAPSHOT, chip)
    horizon = float(years[-1])

    out: list[dict] = []
    for lad in ladders:
        if lad.t1 > horizon:
            continue                  # beyond the model's own horizon
        mk = IM.implied(lad)
        x = IM.window_average(paths, years, lad.t1, min(lad.t2, horizon))
        strikes = np.asarray(lad.strikes)
        fwd = strip_price(years, cv["forward"], lad.t1, min(lad.t2, horizon))
        q = np.quantile(x, [0.05, 0.25, 0.5, 0.75, 0.95])
        out.append({
            "label": lad.label, "month": lad.month,
            "t1": f(lad.t1), "t2": f(lad.t2), "tmid": f(0.5 * (lad.t1 + lad.t2)),
            "n_rungs": lad.n, "liquidity": f(lad.liquidity),
            "volume": f(lad.volume),
            "strikes": a(strikes),
            "market_surv": a(np.asarray(mk["market_surv"])),
            "model_surv": a(IM.model_survival(x, strikes)),
            "market": {k: f(mk[k]) for k in  # type: ignore[index]
                       ("mean", "median", "sigma", "q05", "q25", "q75", "q95",
                        "mean_bid", "mean_ask", "assumed_share")},
            "model": {"mean": f(x.mean()), "median": f(q[2]),
                      "sigma": f(np.std(np.log(np.maximum(x, 1e-9)))),
                      "q05": f(q[0]), "q25": f(q[1]), "q75": f(q[3]),
                      "q95": f(q[4])},
            "forward": f(fwd),
            "lambda_mean": f(IM.premium_from_market(
                float(mk["mean"]), fwd, float(np.std(np.log(np.maximum(x, 1e-9)))))),
            "lambda_median": f(IM.premium_from_market(
                float(mk["median"]), fwd,
                float(np.std(np.log(np.maximum(x, 1e-9)))))),
        })

    # The cross-section of generations: four underlyings, one market.  It is
    # the cheapest available test of the "one homogeneous unit of compute"
    # assumption, and of how fast a generation actually decays.
    chips: list[dict] = []
    for name in sorted({d["chip"] for d in SNAPSHOT.get("ladders", [])}):
        lads = IM.from_snapshot(SNAPSHOT, name)
        if len(lads) < 2:
            continue
        first, last = IM.implied(lads[0]), IM.implied(lads[-1])
        dt = max(lads[-1].t1 - lads[0].t1, 1e-6)
        m0, m1 = float(first["median"]), float(last["median"])
        chips.append({
            "chip": name,
            "front_label": lads[0].label, "front": f(m0),
            "back_label": lads[-1].label, "back": f(m1),
            "decline_pa": f(100.0 * (np.log(max(m1, 1e-9) / max(m0, 1e-9)) / dt)),
        })

    one_year = min(out, key=lambda d: abs((d["tmid"] or 0) - 1.0)) if out else None
    front = out[0] if out else None
    model_decline = None
    if len(out) >= 2:
        dt = max((out[-1]["tmid"] or 0) - (out[0]["tmid"] or 0), 1e-6)
        model_decline = 100.0 * math.log(
            max(out[-1]["model"]["median"] or 1e-9, 1e-9)
            / max(out[0]["model"]["median"] or 1e-9, 1e-9)) / dt
    return {
        "chip": chip,
        "source": SNAPSHOT.get("source", ""),
        "as_of": SNAPSHOT.get("as_of_date", ""),
        "fetched": SNAPSHOT.get("fetched_utc", ""),
        "index": (ladders[0].index if ladders else ""),
        "ladders": out,
        "chips": chips,
        "extras": SNAPSHOT.get("extras", []),
        "summary": {
            "front_label": front["label"] if front else "",
            "front_market": front["market"]["median"] if front else None,
            "front_model": front["model"]["median"] if front else None,
            "front_basis": (f(100.0 * ((front["market"]["median"] or 0)
                                       / max(front["model"]["median"] or 1e-9, 1e-9) - 1))
                            if front else None),
            "sigma_1y_market": one_year["market"]["sigma"] if one_year else None,
            "sigma_1y_model": one_year["model"]["sigma"] if one_year else None,
            "sigma_1y_label": one_year["label"] if one_year else "",
            "lambda_1y_median": one_year["lambda_median"] if one_year else None,
            "lambda_1y_mean": one_year["lambda_mean"] if one_year else None,
            "decline_market_pa": next((c["decline_pa"] for c in chips
                                       if c["chip"] == chip), None),
            "decline_model_pa": f(model_decline) if model_decline is not None else None,
            "liquidity": f(sum((d["liquidity"] or 0) for d in out)),
            "volume": f(sum((d["volume"] or 0) for d in out)),
            "n_ladders": len(out),
        },
    }


#: Depths swept once to invert "what step-down would this traded decay imply".
DEPTH_GRID = np.linspace(0.0, 0.50, 7)


@lru_cache(maxsize=8)
def cross_fit(sc, specs: tuple[CH.Chip, ...], prior_weight: float) -> CA.Fit:
    """Read the shared parameters off every traded ladder at once.

    Separate from the view it feeds, and separately memoised, because the
    calibration depends on the *untouched* parameters -- move accelerator capex
    and the fit has to run again; move the market price of risk and it does
    not, since the ladders are matched on the physical median.
    """
    years = np.arange(sc.horizon_months + 1) / 12.0
    lads = [l for ch in specs for l in IM.from_snapshot(SNAPSHOT, ch.name)]
    return CA.fit(sc.ci, sc.ms, sc.sp, sc.cp, years, sc.s0,
                  CA.build_targets(lads, float(years[-1])),
                  prior_weight=float(prior_weight))


@lru_cache(maxsize=12)
def cross_view(sc, specs: tuple[CH.Chip, ...],
               prior_weight: float | None = None) -> dict:
    """Four traded generations against four cost stacks and one cycle.

    With ``prior_weight`` set, the five market-wide parameters are first
    calibrated to all thirty-two traded contracts and the view is rebuilt on
    the fitted scenario; with it ``None`` the view shows the assumptions as
    they stand on the sliders.  Both are served from the same code so the
    before and the after are genuinely the same picture.

    The expensive parts are the calibration and the inversion grid -- seven
    path sets so that the question "what single shared step-down would this
    traded decay imply?" can be answered per chip.  The grid is skipped once
    the fit is on, because a fitted per-generation obsolescence answers that
    question directly and better.
    """
    fitted = None if prior_weight is None else cross_fit(sc, specs, prior_weight)
    if fitted is not None:
        ms2, cp2 = CA.apply_fit(sc.ms, sc.cp, fitted)
        sc = replace(sc, ms=ms2, cp=cp2)

    res = solve(sc)
    years, eq = res["years"], res["eq"]
    mult = CH.scarcity_multiplier_path(eq["price"], res["floor"])
    horizon = float(years[-1])

    out: list[dict] = []
    grid_done = None
    for chip in specs:
        lads = [l for l in IM.from_snapshot(SNAPSHOT, chip.name) if l.t1 <= horizon]
        if not lads:
            continue
        # Uncalibrated, each generation is pinned to its own traded front
        # month and its rent is held flat.  Calibrated, both come out of the
        # cross-section: the level is least squares over the whole ladder
        # rather than one quote, and the rent decays at the rate the traded
        # slopes imply relative to the market-wide average.
        if fitted is not None:
            anchor = float(fitted.level[chip.name])
            decay = float(fitted.obsolescence[chip.name]) / 100.0
        else:
            anchor = float(IM.implied(lads[0])["median"])
            decay = float(chip.decay)
        cv = CH.chip_curve(sc.ci, chip, sc.ci.gpu_power_w, years, mult, anchor,
                           sc.sp, sc.cp.sharpe, sc.cp.deflation, decay=decay)
        median = np.median(np.asarray(cv["paths"]), axis=0)

        pts = []
        for lad in lads:
            mk = IM.implied(lad)
            t2 = min(lad.t2, horizon)
            md = CH.window_stats(cv["paths"], years, lad.t1, t2)  # type: ignore[arg-type]
            pts.append({
                "label": lad.label, "t": f(0.5 * (lad.t1 + t2)),
                "market": f(mk["median"]), "q25": f(mk["q25"]), "q75": f(mk["q75"]),
                "model": f(md["median"]),
                "forward": f(np.asarray(cv["forward"])
                             @ window_weights(years, lad.t1, t2)),
            })
        # The traded months are a term structure, not a scatter; drawing them
        # as a shape-preserving interpolant stops the eye doing that job badly.
        spline_t, spline_v = IM.term_spline(
            np.array([p["t"] for p in pts], dtype=float),
            np.array([p["market"] for p in pts], dtype=float))

        dt = max((pts[-1]["t"] or 0) - (pts[0]["t"] or 0), 1e-9)
        mkt_decay = CH.log_decay(pts[0]["market"] or 0, pts[-1]["market"] or 0, dt)
        mdl_decay = CH.log_decay(pts[0]["model"] or 0, pts[-1]["model"] or 0, dt)

        if grid_done is None and fitted is None:
            # One inversion curve serves every chip: deflation and the
            # scarcity path are shared, so the log shape of every clearing
            # path is the same and only the level differs -- and a level
            # cancels out of a decay rate.
            grid_done = CH.decay_grid(
                years, mult, np.asarray(cv["floor"]), anchor, sc.sp, DEPTH_GRID,
                float(pts[0]["t"] or 0.0), float(pts[-1]["t"] or 1.0))

        # What this generation would have had to cost to earn the H100's rent
        # over its own production cost.  A diagnostic the desk can check.
        base = out[0] if out else None
        target_lcoc = (anchor * (base["lcoc"] or 1.0)
                       / max(base["anchor"] or 1e-9, 1e-9)
                       if base else float(cv["lcoc"]))
        out.append({
            "chip": chip.name, "launched": chip.launched,
            "implied_capex": f(CH.implied_capex(sc.ci, chip, sc.ci.gpu_power_w,
                                                target_lcoc)),
            "capex": f(chip.capex), "power": f(chip.power_w),
            "anchor": f(anchor), "lcoc": f(cv["lcoc"]), "cash": f(cv["cash"]),
            "kappa": f(cv["kappa"]),
            "rent_share": f(100.0 * (1.0 - float(cv["lcoc"]) / max(anchor, 1e-9))),
            "decay": f(100.0 * decay),
            "market_years": a(spline_t),
            "market_curve": a(spline_v),
            "years": a(years),
            "curve": a(median),
            "forward_curve": a(np.asarray(cv["forward"])),
            "floor_curve": a(np.asarray(cv["floor"])),
            "points": pts,
            "market_decay": f(mkt_decay),
            "model_decay": f(mdl_decay),
            "implied_depth": None if grid_done is None else f(
                CH.implied_step_down(DEPTH_GRID, grid_done, mkt_decay)),
            "depth_at_edge": bool(grid_done is not None
                                  and mkt_decay <= float(np.min(grid_done)) + 1e-9),
        })

    return {
        "as_of": SNAPSHOT.get("as_of_date", ""),
        "chips": out,
        "obs_depth": f(sc.sp.obs_depth),
        "depth_grid": a(DEPTH_GRID),
        "decay_grid": a(grid_done) if grid_done is not None else [],
        "fit": fit_block(fitted, prior_weight),
    }


def fit_block(ft: CA.Fit | None, prior_weight: float | None) -> dict:
    """The calibration, as the panel reports it.

    Three numbers carry the argument and they are all here: how far the
    assumptions were from the traded curve, how far the fit is, and how far an
    unrestricted straight line per generation gets with no economics in it at
    all.  Alongside them, per parameter, the prior width and the posterior
    width -- because a fitted number whose posterior is as wide as its prior
    was not measured, it was assumed, and saying so is the difference between
    a calibration and a decoration.
    """
    if ft is None:
        return {"on": False}
    h = ft.holdout
    return {
        "on": True,
        "prior_weight": f(prior_weight),
        "rmse": f(ft.rmse), "rmse_prior": f(ft.rmse_prior),
        "rmse_uncalibrated": f(ft.rmse_uncalibrated),
        "rmse_free": f(ft.rmse_free),
        "n_params": ft.n_params, "n_params_free": ft.n_params_free,
        "chi2": f(ft.chi2), "chi2_prior": f(ft.chi2_prior),
        "penalty": f(ft.penalty), "n_obs": ft.n_obs, "evals": ft.evals,
        "holdout": None if h is None else {
            "contracts": list(h.contracts), "n": h.n,
            "error": f(h.error), "error_free": f(h.error_free)},
        "patch": {k: f(v) for k, v in ft.patch().items()},
        "params": [{
            "key": fp.key, "label": fp.label, "unit": fp.unit, "note": fp.note,
            "prior": f(ft.prior[fp.key]), "value": f(ft.values[fp.key]),
            "prior_sd": f(fp.tau), "post_sd": f(ft.posterior_sd[fp.key]),
            "pinned": bool(abs(ft.values[fp.key] - fp.lo) < 1e-6
                           or abs(ft.values[fp.key] - fp.hi) < 1e-6),
        } for fp in CA.FREE],
    }


@lru_cache(maxsize=16)
def mc_view(s0: float, mu: float, sigma: float, horizon: float, n_steps: int,
            n_paths: int, seed: int) -> dict:
    """Memoised on the inputs: a seeded simulation is a pure function of them."""
    r = MC.analyse(MC.GBM(s0, mu, sigma),
                   MC.Run(horizon, n_steps, n_paths, seed))
    return {
        "t": a(r["t"]),
        "fan": {k: a(x) for k, x in r["fan"].items()},
        "exact_fan": {k: a(x) for k, x in r["exact_fan"].items()},
        "mean": a(r["mean"]),
        "exact_mean": a(r["exact_mean"]),
        "exact_median": a(r["exact_median"]),
        "sample": [a(p) for p in r["sample"]],
        "rows": [{**row, "mc": f(row["mc"]), "exact": f(row["exact"]),
                  "se": f(row["se"]), "z": f(row["z"])} for row in r["rows"]],
        "ito_drag": f(r["ito_drag"]),
        "terminal_cv": f(r["terminal_cv"]),
        "n_paths": n_paths, "n_steps": n_steps, "seed": seed,
    }


@lru_cache(maxsize=8)
def annex_view(key: tuple) -> dict:
    """The annex model end to end; memoised, since it is a pure function of
    the parameter vector and the heavy parts are two Monte Carlos."""
    g = dict(key)
    fc = AX.FullCost(g["capex"], g["life"], g["wacc"], g["util"],
                     g["power_kw"], g["pue"], g["p_elec"], g["c_op"])
    an = AX.anchors(fc)
    cap = AX.parity_cap(g["s_next"], g["perf_ratio"], g["c_switch"])

    m = AX.TwoFactor(g["kappa"], g["sigma_chi"], g["mu_xi"], g["sigma_xi"],
                     g["rho"], g["delta"], g["lam"], g["jump"])
    rp = AX.RiskPrices(g["lam_chi"], g["lam_xi"], g["lam_q"])
    chi0 = g["chi0"]
    xi0 = math.log(g["spot"]) - chi0
    horizon, seed = g["horizon"], int(g["seed"])
    n_steps = max(int(round(horizon * AX.MONTHS)), 2)

    # --- Figure 1: synthetic history and the projection fan ----------------
    run = AX.Run(horizon, n_steps, int(g["n_paths"]), seed)
    sim = AX.simulate(m, rp, chi0, xi0, run, "P")
    paths, t = sim["s"], sim["t"]
    qs = np.percentile(paths, [5, 25, 50, 75, 95], axis=0)
    hist_n = max(int(round(g["hist"] * AX.MONTHS)), 2)
    hy = AX.synthetic_history(m, g["spot"], chi0, g["hist"], hist_n, seed)

    # --- Figure 2: the curve, its posterior band, and the indications ------
    grid = np.linspace(0.0, horizon, n_steps + 1)
    y_tau, y, y_sd = AX.indications(m, rp, chi0, xi0, int(g["n_ind"]),
                                    horizon, seed)
    post = AX.posterior(m, rp, chi0, xi0, grid, int(g["n_post"]),
                        g["prior_width"], y_tau, y, y_sd, seed)
    curve = AX.forward(m, rp, chi0, xi0, grid)

    # The same band with no indications, to show what the quotes bought.
    prior = AX.posterior(m, rp, chi0, xi0, grid, int(g["n_post"]),
                         g["prior_width"], *AX.indications(m, rp, chi0, xi0, 0,
                                                           horizon, seed), seed)

    # --- (10) the reservation quote ----------------------------------------
    res = AX.reservation(m, rp, chi0, xi0, g["t1"], g["t2"], g["gamma"],
                         g["alpha"], post, int(g["n_paths"]), seed + 1)

    # --- (11) CVA against the wrong-way correlation ------------------------
    k_strike = AX.strip(m, rp, chi0, xi0, g["cva_mat"] - 0.25, g["cva_mat"])
    rhos = np.linspace(0.4, -0.8, 13)
    sweep = AX.cva_sweep(m, rp, chi0, xi0, k_strike, g["cva_mat"],
                         g["recovery"], g["h0"], g["kappa_h"], g["sigma_h"],
                         g["disc"], max(int(g["n_paths"]) // 2, 1000),
                         seed + 2, rhos)
    cva_now = AX.cva(m, rp, chi0, xi0, k_strike, g["cva_mat"], g["recovery"],
                     g["h0"], g["kappa_h"], g["sigma_h"], g["rho_hs"],
                     g["disc"], max(int(g["n_paths"]) // 2, 1000), seed + 2)
    bp = sweep / k_strike * 1e4

    return {
        "anchor": {k: f(v) for k, v in an.items()},
        "parity_cap": f(cap), "spot": f(g["spot"]),
        "t": a(t), "fan": {"p05": a(qs[0]), "p25": a(qs[1]), "p50": a(qs[2]),
                           "p75": a(qs[3]), "p95": a(qs[4])},
        "sample": [a(p_) for p_ in paths[:AX.SAMPLE_PATHS]],
        "hist_t": a(hy["t"]), "hist_s": a(hy["s"]),
        "tau": a(grid), "curve": a(curve),
        "post": {"median": a(post["median"]), "lo": a(post["lo"]),
                 "hi": a(post["hi"])},
        "prior": {"lo": a(prior["lo"]), "hi": a(prior["hi"])},
        "ess": f(post["ess"]), "n_post": int(g["n_post"]),
        "ind": {"tau": a(y_tau), "price": a(np.exp(y)),
                "lo": a(np.exp(y - 2 * y_sd)), "hi": a(np.exp(y + 2 * y_sd))},
        "band_1y": f(_width(post, grid, 1.0)),
        "prior_1y": f(_width(prior, grid, 1.0)),
        "quote": {k: f(v) for k, v in res.items()},
        "cva": {"rho": a(-rhos), "bp": a(bp), "now_bp": f(cva_now / k_strike * 1e4),
                "strike": f(k_strike), "lift": f(bp[-1] / bp[0] - 1.0)},
    }


def _width(post: dict, grid: np.ndarray, at: float) -> float:
    """Relative 5-95% band width at one tenor -- the headline of (9)."""
    i = int(np.argmin(np.abs(grid - at)))
    return float((post["hi"][i] - post["lo"][i]) / post["median"][i]) \
        if post["median"][i] > 0 else 0.0


# ---------------------------------------------------------------- the routes
def create_app() -> Flask:
    app = Flask(__name__, static_folder=None)
    # Keys stay in the order the model produced them -- a cost decomposition
    # reads in the order the formula adds it up, not alphabetically.
    app.json.sort_keys = False

    # ---------------------------------------------------------------- schema
    @app.get("/api/schema")
    def schema():
        return jsonify({
            "params": P.schema(),
            "archetypes": P.ARCHETYPES,
            "csa_uncollateralised": P.CSA_UNCOLLATERALISED,
        })

    # ------------------------------------------------------------------ core
    @app.post("/api/core")
    def core():
        """Cost floor, structural equilibrium, spot fan and forward curve.

        One response feeds two screens.  It is cheap enough to serve on every
        drag frame, which is the point: the chain from an invoice line to a
        forward quote has to be watchable in real time or the claim that the
        layers are connected is just an assertion.
        """
        with Timer() as tm:
            v = vals()
            sc = scenario(v)
            res = solve(sc)
            years, cv, eq = res["years"], res["curve"], res["eq"]
            paths = res["paths"]
            t1, t2 = window(years, v["curve.strip_t1"], v["curve.strip_t2"])
            mid = strip_price(years, cv["forward"], t1, t2)

            qs = np.quantile(paths, [0.05, 0.25, 0.5, 0.75, 0.95], axis=0)
            comp = components(sc.ci)
            sens = sensitivity(sc.ci, 0.20)
            lc, cash = res["lcoc"], res["cash_cost"]
            i1 = int(np.argmin(np.abs(years - 1.0)))
            out = {
                "cache": cache_stats(),
                "years": a(years),
                "curve": {k: a(cv[k]) for k in
                          ("forward", "expected", "cost_floor", "cash_floor",
                           "self_build", "log_vol", "premium")},
                "bands": {"p05": a(qs[0]), "p25": a(qs[1]), "p50": a(qs[2]),
                          "p75": a(qs[3]), "p95": a(qs[4])},
                "eq": {k: a(eq[k]) for k in
                       ("price", "utilisation", "capacity", "demand")},
                "cost": {
                    "lcoc": f(lc),
                    "cash": f(cash),
                    "components": {k: f(x) for k, x in comp.items()},
                    "sensitivity": [
                        {"label": COST_LABELS.get(d["field"], d["field"]),
                         "low": f(d["low"]), "high": f(d["high"]),
                         "base": f(d["base"]), "span": f(d["span"])}
                        for d in sens],
                },
                "shape": {k: f(x) for k, x in res["shape"].items()},
                "violations": [bool(x) for x in res["violations"]],
                "strip": {"t1": f(t1), "t2": f(t2), "mid": f(mid)},
                "head": {
                    "spot": f(sc.s0),
                    "lcoc": f(lc),
                    "cash": f(cash),
                    "rent_share": f(100.0 * (sc.s0 - lc) / max(sc.s0, 1e-9)),
                    "energy_share": f(100.0 * comp["Energy"] / max(lc, 1e-9)),
                    "capital_share": f(100.0 * (comp["Accelerator capital"]
                                                + comp["Facility capital"])
                                       / max(lc, 1e-9)),
                    "f_1y": f(cv["forward"][i1]),
                    "f_end": f(cv["forward"][-1]),
                    "disc_1y": f(100.0 * (cv["forward"][i1] / sc.s0 - 1.0)),
                    "premium_1y": f(cv["premium"][i1]),
                    "premium_1y_pct": f(100.0 * cv["premium"][i1]
                                        / max(cv["expected"][i1], 1e-9)),
                    "vol_1y": f(cv["log_vol"][i1]),
                    "util_min": f(eq["utilisation"].min()),
                    "util_max": f(eq["utilisation"].max()),
                    "mid": f(mid),
                    "horizon": f(years[-1]),
                },
            }
        out["ms"] = round(tm.ms, 1)
        return jsonify(out)

    # ----------------------------------------------------------------- sweep
    @app.post("/api/sweep")
    def sweep():
        """Price against the supply-chain ceiling, everything else held.

        Six full re-solves.  It is the single most consequential comparative
        static in the model -- allocation of HBM and advanced packaging moves
        the three-year price further than any demand forecast does -- so it is
        worth the latency and it is cached like everything else.
        """
        with Timer() as tm:
            v = vals()
            sc = scenario(v)
            caps = [6.0, 8.0, 11.0, 14.0, 20.0, 30.0]
            rows = []
            for cap in caps:
                s2 = replace(sc, ms=replace(sc.ms, pipeline_cap=float(cap)))
                r = solve(s2)
                yy, fwd = r["years"], r["curve"]["forward"]
                rows.append({
                    "cap": f(cap),
                    "f_1y": f(np.interp(1.0, yy, fwd)),
                    "f_3y": f(np.interp(min(3.0, yy[-1]), yy, fwd)),
                    "util": f(r["eq"]["utilisation"].max()),
                    "current": bool(abs(cap - sc.ms.pipeline_cap) < 1e-9),
                })
        return jsonify({"ms": round(tm.ms, 1), "rows": rows,
                        "current_cap": f(sc.ms.pipeline_cap)})

    # ----------------------------------------------------------------- quote
    @app.post("/api/quote")
    def quote():
        """The two-sided reservation quote, and the credit charge inside it.

        Credit and quote are served together because the quote *is* the credit
        charge plus four others: splitting them would let the screen show a
        waterfall whose largest block came from a stale request.
        """
        with Timer() as tm:
            v = vals()
            sc = scenario(v)
            res = solve(sc)
            years, cv = res["years"], res["curve"]
            n = min(PANEL_PATHS, res["paths"].shape[0])
            paths, pq = res["paths"][:n], res["paths_q"][:n]
            theta = res["eq"]["price"]

            t1, t2 = window(years, v["curve.strip_t1"], v["curve.strip_t2"])
            mid = strip_price(years, cv["forward"], t1, t2)
            deliv = (years >= t1) & (years <= t2)

            cr = credit_params(v)
            rs = CR.cva(paths, theta, years, mid, sc.sp.kappa, cr, sc.s0,
                        direction=-1, delivery=deliv)
            rb = CR.cva(paths, theta, years, mid, sc.sp.kappa, cr, sc.s0,
                        direction=+1, delivery=deliv)
            bs = np.linspace(0.0, 4.0, 9)
            sw = CR.wrong_way_sweep(paths, theta, years, mid, sc.sp.kappa, cr,
                                    sc.s0, bs, direction=-1, delivery=deliv)
            arch = CR.hazard_sweep(paths, theta, years, mid, sc.sp.kappa, cr,
                                   sc.s0, P.ARCHETYPES, direction=-1,
                                   delivery=deliv)

            ens = solve_uq(sc, int(v["uq.n_draws"]), int(v["uq.n_paths"]),
                           float(v["uq.prior_width"]))
            mr = UQ.model_reserve(ens, t1, t2, z=1.0)

            g = P.group(v, "quote")
            req = QT.QuoteRequest(notional_hours=g["notional_mhours"] * 1e6,
                                  t1=t1, t2=t2)
            ch = QT.ChargeParams(
                risk_aversion=g["risk_aversion"], cvar_alpha=g["cvar_alpha"],
                funding_spread=g["funding_spread"],
                adv_hours=g["adv_khours"] * 1e3, impact_coef=g["impact_coef"],
                risk_limit_hours=g["risk_limit_mhours"] * 1e6,
                reserve_z=g["reserve_z"])
            q = QT.build_quote(pq, years, mid, req, ch, rs["cva"], rb["cva"],
                               rs["epe"], mr["sd"])
            sizes = np.geomspace(0.1e6, 20e6, 16)
            lad = QT.size_ladder(pq, years, mid, req, ch, rs["cva"], rb["cva"],
                                 rs["epe"], mr["sd"], sizes)

            prof = rs["profile"]
            out = {
                "cache": cache_stats(),
                "window": {"t1": f(t1), "t2": f(t2)},
                "quote": {
                    "mid": f(q["mid"]), "bid": f(q["bid"]),
                    "offer": f(q["offer"]), "spread": f(q["spread"]),
                    "spread_pct": f(q["spread_pct"]),
                    "notional_usd": f(q["notional_usd"]),
                    "notional_hours": f(req.notional_hours),
                    "limit_use": f(q["limit_use"]),
                    "size_ratio": f(q["size_ratio"]),
                    "cvar_sell": f(q["cvar_sell"]),
                    "cvar_buy": f(q["cvar_buy"]),
                    "parts": [
                        {"name": k, "offer": f(q["offer_parts"][k]),
                         "bid": f(q["bid_parts"][k]),
                         "source": CHARGE_SOURCE.get(k, "")}
                        for k in q["offer_parts"]],
                },
                "ladder": {"sizes": a(lad["sizes"] / 1e6), "bid": a(lad["bid"]),
                           "offer": a(lad["offer"])},
                "pnl": {
                    "hist": hist(q["strip_dist"]),
                    "var": f(np.quantile(q["strip_dist"], 1 - ch.cvar_alpha)),
                    "tail_pct": f(100.0 * (1 - ch.cvar_alpha)),
                },
                "credit": {
                    "cva_sell": f(rs["cva"]), "cva_ind": f(rs["cva_independent"]),
                    "ratio": f(rs["wrong_way_ratio"]), "cva_buy": f(rb["cva"]),
                    "ratio_buy": f(rb["wrong_way_ratio"]),
                    "cum_pd": f(100.0 * rs["cum_pd"]), "epe": f(rs["epe"]),
                    "peak_pfe975": f(rs["peak_pfe975"]),
                    "spread_bp": f(rs["implied_spread_bp"]),
                    "profile": {"dates": a(prof["dates"]), "ee": a(prof["ee"]),
                                "pfe95": a(prof["pfe95"]),
                                "pfe975": a(prof["pfe975"])},
                    "sweep": {"b": a(sw["b"]), "cva": a(sw["cva"]),
                              "ratio": a(sw["ratio"])},
                    "wrong_way": f(cr.wrong_way),
                    "collateralised": bool(np.isfinite(cr.collateral_threshold)),
                    "archetypes": [
                        {"name": k, "hazard": f(P.ARCHETYPES[k]),
                         "cva": f(r["cva"]),
                         "spread_bp": f(r["implied_spread_bp"])}
                        for k, r in arch.items()],
                },
                "reserve": {"sd": f(mr["sd"]), "p05": f(mr["p05"]),
                            "p95": f(mr["p95"]), "mid": f(mr["mid"])},
            }
        out["ms"] = round(tm.ms, 1)
        return jsonify(out)

    # ------------------------------------------------------------ structured
    @app.post("/api/structured")
    def structured():
        """Take-or-pay with volume flex, priced as a swing option.

        The backward induction plus the flexibility sweep is the most expensive
        object in the app, so the front end sends this one on release rather
        than on every drag frame, and the result is memoised on the contract
        terms as well as on the market scenario.
        """
        with Timer() as tm:
            v = vals()
            sc = scenario(v)
            res = solve(sc)
            years = res["years"]
            t1, t2 = window(years, v["curve.strip_t1"], v["curve.strip_t2"])
            g = P.group(v, "swing")
            terms = ST.SwingTerms(
                strike=g["strike"], n_periods=int(g["n_periods"]),
                q_min=g["q_min"], q_max=max(g["q_max"], g["q_min"]),
                total_min=g["total_min"], total_max=g["total_max"],
                rate=v["credit.rate"], resolution=int(g["resolution"]))
            out = swing_solve(sc, terms, round(t1, 4), round(t2, 4))
        out = dict(out)
        out["ms"] = round(tm.ms, 1)
        return jsonify(out)

    # ------------------------------------------------------------ model risk
    @app.post("/api/risk")
    def risk():
        """Parameter uncertainty: the variance budget and what drives it."""
        with Timer() as tm:
            v = vals()
            sc = scenario(v)
            res = solve(sc)
            years = res["years"]
            t1, t2 = window(years, v["curve.strip_t1"], v["curve.strip_t2"])
            ens = solve_uq(sc, int(v["uq.n_draws"]), int(v["uq.n_paths"]),
                           float(v["uq.prior_width"]))
            mr = UQ.model_reserve(ens, t1, t2, z=float(v["quote.reserve_z"]))
            reg = UQ.regression_sensitivity(ens, t1, t2)

            share = np.asarray(ens["parameter_share"])
            fwd_ens = np.asarray(ens["forward_ensemble"])
            # Twenty curves is enough to read the fan; shipping 64 is not.
            step = max(1, fwd_ens.shape[0] // 20)
            sh = reg["share"] / max(float(np.sum(reg["share"])), 1e-12)

            def at(t: float) -> float | None:
                return f(np.interp(min(t, years[-1]), years, share) * 100.0)

            out = {
                "cache": cache_stats(),
                "years": a(years),
                "n_draws": int(ens["n_draws"]),
                "fan": {
                    "median": a(ens["forward_median"]),
                    "q05": a(ens["forward_q05"]),
                    "q95": a(ens["forward_q95"]),
                    "base": a(res["curve"]["forward"]),
                    "sample": [a(c) for c in fwd_ens[::step][:20]],
                },
                "variance": {
                    "stochastic": a(ens["stochastic_var"]),
                    "parameter": a(ens["parameter_var"]),
                    "share": a(share * 100.0),
                },
                "share_at": {"3m": at(0.25), "1y": at(1.0), "3y": at(3.0)},
                "attribution": {
                    "names": list(reg["names"]),
                    "beta": a(reg["beta"]),
                    "share": a(sh * 100.0),
                    "r2": f(reg["r2"]),
                },
                "reserve": {
                    "mid": f(mr["mid"]), "sd": f(mr["sd"]),
                    "reserve": f(mr["reserve"]), "p05": f(mr["p05"]),
                    "p95": f(mr["p95"]),
                    "rel": f(100.0 * mr["rel_reserve"]),
                    "z": f(v["quote.reserve_z"]),
                },
                "strips": hist(np.asarray(mr["strips"]), 24),
                "window": {"t1": f(t1), "t2": f(t2)},
                "prior_width": f(v["uq.prior_width"]),
            }
        out["ms"] = round(tm.ms, 1)
        return jsonify(out)

    # --------------------------------------------------------------- implied
    @app.post("/api/implied")
    def implied():
        """The traded ladders, and the model put on the same axis.

        This is the only endpoint whose data did not come out of the model, so
        it is the only one that can contradict it.
        """
        with Timer() as tm:
            out = dict(implied_view(scenario(vals())))
        out["ms"] = round(tm.ms, 1)
        return jsonify(out)

    # ----------------------------------------------------------- cross-section
    @app.post("/api/cross")
    def cross():
        """Four traded chip curves against four cost stacks."""
        with Timer() as tm:
            v = vals()
            # The base cost stack is the H100 by construction; every other
            # per-generation input is part of the cache key, so moving a capex
            # or an obsolescence slider invalidates the solve rather than
            # being smuggled past it.
            specs = (CH.Chip("H100", sc_capex := float(v["cost.gpu_capex"]),
                             float(v["cost.gpu_power_w"]), "2022",
                             float(v["chip.h100_decay"])),) + tuple(
                CH.Chip(name, float(v[f"chip.{name.lower()}_capex"]),
                        float(v[f"chip.{name.lower()}_power"]), launched,
                        float(v[f"chip.{name.lower()}_decay"]))
                for name, launched in (("H200", "2024"), ("B200", "2024"),
                                       ("B300", "2025")))
            del sc_capex
            raw = request.get_json(silent=True) or {}
            pw = (max(float(raw.get("prior_weight", 1.0)), 0.0)
                  if raw.get("fit") else None)
            out = dict(cross_view(scenario(v), specs, pw))
        out["ms"] = round(tm.ms, 1)
        return jsonify(out)

    # ----------------------------------------------------------- monte carlo
    @app.post("/api/mc")
    def mc():
        """Standalone GBM Monte Carlo, with the closed form beside it."""
        with Timer() as tm:
            g = P.group(vals(), "mc")
            out = dict(mc_view(g["s0"], g["mu"], g["sigma"], g["horizon"],
                               int(g["n_steps"]), int(g["n_paths"]),
                               int(g["seed"])))
        out["ms"] = round(tm.ms, 1)
        return jsonify(out)

    # ----------------------------------------------------------------- annex
    @app.post("/api/annex")
    def annex():
        """The cover-letter annex: anchors, dynamics, curve, quote, CVA."""
        with Timer() as tm:
            g = P.group(vals(), "annex")
            out = dict(annex_view(tuple(sorted(g.items()))))
        out["ms"] = round(tm.ms, 1)
        return jsonify(out)

    # ------------------------------------------------------------ the bundle
    @app.get("/")
    def index():
        if not (WEB_DIST / "index.html").exists():
            return (
                "<pre>The front end has not been built yet.\n\n"
                "  cd web && npm install && npm run build\n\n"
                "or run ./run.sh, which does it for you.</pre>", 503,
                {"Content-Type": "text/html"})
        return send_from_directory(WEB_DIST, "index.html")

    @app.get("/<path:path>")
    def static_files(path: str):
        target = WEB_DIST / path
        if target.is_file():
            return send_from_directory(WEB_DIST, path)
        return index()

    return app
