"""Invariant tests for the pricing stack.

These are mostly **identity tests**: cases where the correct answer is known
independently of the model, so the test can fail rather than merely change.
Several of them caught real bugs during development and are kept for that
reason -- in particular the zero-flex swing identity, which is what exposed a
volume-grid discretisation error that was silently destroying 40% of the
contract value.

Run with::

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import unittest

import numpy as np

from compute_markets import credit as CR
from compute_markets import curve as C
from compute_markets import quote as QT
from compute_markets import rng
from compute_markets import structure as S
from compute_markets import structured as ST
from compute_markets import uq as UQ
from compute_markets.lcoc import (CostInputs, capital_recovery_factor,
                                  cash_cost, components, lcoc)
from compute_markets.spot import SpotParams, simulate, simulate_batch

S0 = 3.05


def market(horizon: int = 24, n_paths: int = 4000):
    """A standard scenario the tests share."""
    ci, ms, sp, cp = CostInputs(), S.MarketStructure(), SpotParams(), C.CurveParams()
    years = np.arange(horizon + 1) / 12.0
    from compute_markets.lcoc import deflated_floor
    floor = deflated_floor(ci, years, cp.deflation)
    eq = S.simulate_equilibrium(ms, floor, S0)
    paths = simulate(eq["price"], sp, S0, n_paths=n_paths)
    cv = C.build(paths, years, ci, cp)
    # At-the-money strike for the whole window.  The credit tests need a
    # position that is actually live: a hard-coded strike silently turns into a
    # deep out-of-the-money forward when the calibrated spot level moves, and
    # then every exposure invariant is trivially satisfied -- or, for the
    # quantile ones, falsely violated, because over 97.5% of paths have zero
    # exposure and PFE collapses below EE.
    strike = float(C.strip_price(years, cv["forward"], years[0], years[-1]))
    return dict(ci=ci, ms=ms, sp=sp, cp=cp, years=years, floor=floor, eq=eq,
                paths=paths, curve=cv, strike=strike)


class TestCostStack(unittest.TestCase):
    def test_crf_zero_rate_is_straight_line(self):
        self.assertAlmostEqual(capital_recovery_factor(1e-12, 5.0), 1 / 5.0, 6)

    def test_crf_monotone_in_rate_and_life(self):
        self.assertGreater(capital_recovery_factor(0.20, 4),
                           capital_recovery_factor(0.05, 4))
        self.assertLess(capital_recovery_factor(0.12, 8),
                        capital_recovery_factor(0.12, 3))

    def test_components_sum_to_total(self):
        ci = CostInputs()
        self.assertAlmostEqual(sum(components(ci).values()), lcoc(ci), 12)

    def test_cash_cost_is_strictly_below_levelised(self):
        ci = CostInputs()
        self.assertLess(cash_cost(ci), lcoc(ci))

    def test_only_energy_survives_full_utilisation_limit(self):
        """Fixed costs vanish as hours -> infinity; energy does not."""
        from dataclasses import replace
        ci = CostInputs(utilisation=1.0)
        huge = replace(ci, gpu_capex=1e-9, dc_capex=1e-9, om_rate=0.0)
        self.assertAlmostEqual(lcoc(huge), components(ci)["Energy"], 6)

    def test_utilisation_halving_roughly_doubles_fixed_costs(self):
        from dataclasses import replace
        ci = CostInputs(utilisation=0.9)
        half = replace(ci, utilisation=0.45)
        fixed = lcoc(ci) - components(ci)["Energy"]
        fixed_half = lcoc(half) - components(half)["Energy"]
        self.assertAlmostEqual(fixed_half / fixed, 2.0, 6)


class TestStructure(unittest.TestCase):
    def test_no_rent_below_threshold(self):
        m = S.scarcity_multiplier(np.array([0.0, 0.4, 0.79]), 0.55, 1.6, 0.80)
        np.testing.assert_allclose(m, 1.0)

    def test_rent_increases_above_threshold(self):
        u = np.linspace(0.81, 0.97, 20)
        m = S.scarcity_multiplier(u, 0.55, 1.6, 0.80)
        self.assertTrue(np.all(np.diff(m) > 0))
        self.assertTrue(np.all(np.isfinite(m)))

    def test_multiplier_is_capped(self):
        """The epsilon floor must keep the multiplier finite at saturation."""
        m = S.scarcity_multiplier(1.0, 0.55, 1.6, 0.80)
        self.assertTrue(np.isfinite(m))

    def test_batch_equals_scalar_exactly(self):
        mk = market(horizon=36)
        a = S.simulate_equilibrium(mk["ms"], mk["floor"], S0)
        b = S.simulate_equilibrium_batch(
            S.broadcast_structure(mk["ms"], 1), mk["floor"], S0)
        for k in ("price", "utilisation", "capacity", "demand"):
            np.testing.assert_allclose(a[k], b[k][0], rtol=0, atol=0)

    def test_zero_investment_response_removes_the_cycle(self):
        """With no supply response the price path should not oscillate."""
        mk = market(horizone := 48) if False else market(48)
        flat = S.simulate_equilibrium(
            S.MarketStructure(invest_elasticity=0.0), mk["floor"], S0)["price"]
        cyc = S.simulate_equilibrium(
            S.MarketStructure(invest_elasticity=2.5), mk["floor"], S0)["price"]
        # Count sign changes in the first difference: a cycle turns, a trend does not.
        turns = lambda x: int(np.sum(np.diff(np.sign(np.diff(x))) != 0))
        self.assertLess(turns(flat), turns(cyc))

    def test_potential_demand_growth_decays(self):
        ms = S.MarketStructure()
        yrs = np.array([0.0, 1.0, 2.0, 10.0])
        d = S.potential_demand(ms, yrs)
        g = np.diff(np.log(d)) / np.diff(yrs)
        self.assertTrue(np.all(np.diff(g) < 0), "growth must decelerate")
        self.assertAlmostEqual(float(d[0]), ms.demand0, 9)


class TestSpot(unittest.TestCase):
    def test_common_random_numbers_are_deterministic(self):
        a = rng.normals(100, 10, 0, 0)
        b = rng.normals(100, 10, 0, 0)
        self.assertIs(a, b)
        np.testing.assert_array_equal(a, b)
        self.assertFalse(a.flags.writeable, "cached blocks must be read-only")

    def test_streams_are_independent(self):
        a = rng.normals(200, 20, 0, 0)
        b = rng.normals(200, 20, 0, 1)
        self.assertGreater(np.abs(a - b).mean(), 0.5)

    def test_exact_ou_reproduces_stationary_variance(self):
        """With a flat theta and no jumps, Var[ln S] -> sigma^2 / (2 kappa)."""
        kappa, sigma = 2.0, 0.6
        n = 600
        theta = np.full(n, 1.0)
        sp = SpotParams(kappa=kappa, sigma=sigma, jump_intensity=0.0,
                        obs_intensity=0.0)
        p = simulate(theta, sp, 1.0, n_paths=20000, dt=1 / 12, seed=3)
        var = float(np.var(np.log(p[:, -1])))
        self.assertAlmostEqual(var, sigma ** 2 / (2 * kappa), delta=0.004)

    def test_mean_reverts_to_theta(self):
        theta = np.full(400, 3.0)
        sp = SpotParams(kappa=4.0, sigma=0.2, jump_intensity=0.0,
                        obs_intensity=0.0)
        p = simulate(theta, sp, 1.0, n_paths=8000, seed=1)
        self.assertAlmostEqual(float(np.median(p[:, -1])), 3.0, delta=0.05)

    def test_obsolescence_is_one_sided(self):
        """Raising the step-down depth can only lower the distribution."""
        theta = np.full(60, 2.0)
        base = simulate(theta, SpotParams(obs_depth=0.0), 2.0, n_paths=4000, seed=5)
        deep = simulate(theta, SpotParams(obs_depth=0.30), 2.0, n_paths=4000, seed=5)
        self.assertLess(deep[:, -1].mean(), base[:, -1].mean())

    def test_more_jumps_only_adds_jumps(self):
        """Fixed uniforms make the jump count monotone in the intensity."""
        theta = np.full(40, 2.0)
        lo = simulate(theta, SpotParams(jump_intensity=0.5, jump_mean=-0.2,
                                        obs_intensity=0.0), 2.0, n_paths=3000, seed=2)
        hi = simulate(theta, SpotParams(jump_intensity=3.0, jump_mean=-0.2,
                                        obs_intensity=0.0), 2.0, n_paths=3000, seed=2)
        self.assertLess(hi[:, -1].mean(), lo[:, -1].mean())

    def test_batch_matches_single_scenario(self):
        theta = np.linspace(2.0, 1.5, 30)
        sp = SpotParams()
        one = simulate(theta, sp, S0, n_paths=1000, seed=0)
        many = simulate_batch(
            theta[None, :], kappa=np.array([sp.kappa]), sigma=np.array([sp.sigma]),
            jump_intensity=np.array([sp.jump_intensity]),
            jump_mean=np.array([sp.jump_mean]), jump_vol=np.array([sp.jump_vol]),
            obs_intensity=np.array([sp.obs_intensity]),
            obs_depth=np.array([sp.obs_depth]), s0=S0, n_paths=1000, seed=0)
        np.testing.assert_allclose(one, many[0], rtol=1e-12, atol=1e-12)


class TestCurve(unittest.TestCase):
    def test_measure_change_reproduces_the_curve_exactly(self):
        mk = market()
        q = C.to_risk_neutral(mk["paths"], mk["curve"])
        np.testing.assert_allclose(q.mean(axis=0), mk["curve"]["forward"],
                                   rtol=1e-12)

    def test_positive_premium_discounts_the_forward(self):
        mk = market()
        cv = mk["curve"]
        self.assertTrue(np.all(cv["forward"][1:] < cv["expected"][1:]))
        self.assertTrue(np.all(cv["premium"][1:] > 0))

    def test_zero_premium_gives_the_physical_expectation(self):
        from dataclasses import replace
        mk = market()
        cv = C.build(mk["paths"], mk["years"], mk["ci"],
                     replace(mk["cp"], sharpe=0.0))
        np.testing.assert_allclose(cv["forward"], cv["expected"], rtol=1e-12)

    def test_strip_of_a_flat_curve_is_that_level(self):
        years = np.linspace(0, 3, 37)
        flat = np.full_like(years, 1.87)
        self.assertAlmostEqual(C.strip_price(years, flat, 0.4, 2.3), 1.87, 9)

    def test_strip_is_continuous_across_a_grid_node(self):
        """The quadrature must not step as the window edge crosses a node."""
        mk = market()
        f = mk["curve"]["forward"]
        y = mk["years"]
        node = float(y[6])
        a = C.strip_price(y, f, node - 1e-4, node + 0.5)
        b = C.strip_price(y, f, node + 1e-4, node + 0.5)
        self.assertAlmostEqual(a, b, delta=2e-3)

    def test_strip_of_full_window_matches_curve_average(self):
        mk = market()
        y, f = mk["years"], mk["curve"]["forward"]
        self.assertAlmostEqual(C.strip_price(y, f, y[0], y[-1]),
                               float(np.trapezoid(f, y) / (y[-1] - y[0])), 4)

    def test_cash_floor_sits_below_cost_floor(self):
        mk = market()
        self.assertTrue(np.all(mk["curve"]["cash_floor"] < mk["curve"]["cost_floor"]))

    def test_self_build_ceiling_not_binding_before_lead_time(self):
        mk = market()
        early = mk["years"] < mk["cp"].buyer_build_lag
        self.assertTrue(np.all(np.isinf(mk["curve"]["self_build"][early])))


class TestStructured(unittest.TestCase):
    """The zero-flex identity is the load-bearing test in this file."""

    def _rn_paths(self, horizon=12, n_paths=4000):
        mk = market(horizon=horizon, n_paths=n_paths)
        return C.to_risk_neutral(mk["paths"], mk["curve"]), mk["years"]

    def test_zero_flex_reproduces_the_forward(self):
        q, years = self._rn_paths()
        t = ST.SwingTerms(q_min=0.7, q_max=0.7, total_min=0.7, total_max=1.0)
        r = ST.price(q, years, t)
        # With no choice available there is nothing for the regression to get
        # wrong and nothing for the lattice to round, so all three numbers are
        # the same number.  This is an identity, not an approximation, and the
        # tolerance says so: a loose tolerance here hid a missing discount
        # factor worth 1.34% of contract value for as long as it was loose.
        self.assertAlmostEqual(r["intrinsic"], r["forward_equivalent"], 9)
        self.assertAlmostEqual(r["swing_value"], r["forward_equivalent"], 9)

    def test_extrinsic_vanishes_without_flexibility(self):
        q, years = self._rn_paths()
        t = ST.SwingTerms(q_min=0.7, q_max=0.7, total_min=0.7, total_max=1.0)
        r = ST.price(q, years, t)
        self.assertAlmostEqual(r["optionality"], 0.0, 9)

    def test_swing_dominates_intrinsic(self):
        """Reacting to spot can never be worth less than a fixed schedule."""
        q, years = self._rn_paths()
        for qm in (0.9, 1.3, 1.7):
            r = ST.price(q, years, ST.SwingTerms(q_max=qm))
            self.assertGreaterEqual(r["swing_value"], r["intrinsic"] - 1e-6)

    def test_intrinsic_schedule_respects_the_constraints(self):
        q, years = self._rn_paths()
        t = ST.SwingTerms(q_min=0.1, q_max=1.2, total_min=0.6, total_max=0.9)
        r = ST.price(q, years, t)
        sched = np.asarray(r["intrinsic_schedule"])
        n = int(r["n_decisions"])
        self.assertGreaterEqual(sched.min(), t.q_min - 1e-9)
        self.assertLessEqual(sched.max(), t.q_max + 1e-9)
        self.assertLessEqual(sched.sum(), t.total_max * n + 1e-9)

    def test_zero_flex_error_is_zero_at_every_resolution(self):
        """The lattice is exact: refining it changes nothing, because there is
        nothing to refine.  Resolution independence alone is the weaker claim
        and it is what mis-diagnosed the old discounting error as LSMC bias --
        a constant offset is also resolution-independent.  Assert the level."""
        q, years = self._rn_paths()
        errs = []
        for res in (4, 6, 9):
            t = ST.SwingTerms(q_min=0.7, q_max=0.7, total_min=0.7,
                              total_max=1.0, resolution=res)
            r = ST.price(q, years, t)
            errs.append(r["swing_value"] - r["forward_equivalent"])
        self.assertLess(max(errs) - min(errs), 1e-9)
        self.assertLess(max(abs(e) for e in errs), 1e-9)

    def test_level_count_is_bounded_by_resolution_times_periods(self):
        q, years = self._rn_paths()
        for qm in (0.05, 0.3, 1.3, 2.0):
            t = ST.SwingTerms(q_max=qm, resolution=5, n_periods=12)
            r = ST.price(q, years, t)
            self.assertLessEqual(r["n_levels"], 5 * r["n_decisions"] + 1)

    def test_flexibility_is_monotonically_valuable(self):
        q, years = self._rn_paths(n_paths=3000)
        t = ST.SwingTerms(resolution=4)
        fc = ST.flex_value_curve(q, years, t, np.array([0.7, 1.0, 1.3, 1.6]))
        self.assertTrue(np.all(np.diff(fc["value"]) > 0))
        self.assertTrue(np.all(np.diff(fc["optionality"]) > 0),
                        "extrinsic value must rise with flexibility")

    def test_offtake_stays_within_the_contractual_band(self):
        q, years = self._rn_paths(n_paths=2000)
        t = ST.SwingTerms(q_min=0.2, q_max=1.1)
        r = ST.price(q, years, t)
        self.assertGreaterEqual(r["policy"].min(), t.q_min - 1e-9)
        self.assertLessEqual(r["policy"].max(), t.q_max + 1e-9)

    def test_exercise_surface_reuses_a_solve(self):
        q, years = self._rn_paths(n_paths=2000)
        t = ST.SwingTerms()
        solved = ST.price(q, years, t, want_policy=True)
        a = ST.exercise_surface(q, years, t, solved=solved)
        b = ST.exercise_surface(q, years, t)
        np.testing.assert_allclose(a["offtake"], b["offtake"])
        with self.assertRaises(ValueError):
            ST.exercise_surface(q, years, t, solved=ST.price(q, years, t))


class TestCredit(unittest.TestCase):
    def test_independence_is_recovered_at_zero_elasticity(self):
        mk = market()
        cr = CR.CreditParams(wrong_way=0.0, frailty_vol=0.0)
        r = CR.cva(mk["paths"], mk["eq"]["price"], mk["years"], mk["strike"],
                   mk["sp"].kappa, cr, S0)
        self.assertAlmostEqual(r["wrong_way_ratio"], 1.0, delta=0.02)

    def test_wrong_way_risk_raises_the_charge(self):
        mk = market()
        base = CR.CreditParams(wrong_way=0.0)
        ww = CR.CreditParams(wrong_way=2.0)
        a = CR.cva(mk["paths"], mk["eq"]["price"], mk["years"], mk["strike"],
                   mk["sp"].kappa, base, S0)
        b = CR.cva(mk["paths"], mk["eq"]["price"], mk["years"], mk["strike"],
                   mk["sp"].kappa, ww, S0)
        self.assertGreater(b["cva"], a["cva"])
        self.assertGreater(b["wrong_way_ratio"], 1.1)

    def test_selling_forward_is_wrong_way_and_buying_is_right_way(self):
        mk = market()
        cr = CR.CreditParams(wrong_way=1.5)
        sell = CR.cva(mk["paths"], mk["eq"]["price"], mk["years"], mk["strike"],
                      mk["sp"].kappa, cr, S0, direction=-1)
        buy = CR.cva(mk["paths"], mk["eq"]["price"], mk["years"], mk["strike"],
                     mk["sp"].kappa, cr, S0, direction=+1)
        self.assertGreater(sell["wrong_way_ratio"], 1.0)
        self.assertLess(buy["wrong_way_ratio"], 1.0)

    def test_collateral_reduces_the_charge(self):
        mk = market()
        unc = CR.CreditParams()
        col = CR.CreditParams(collateral_threshold=0.25)
        a = CR.cva(mk["paths"], mk["eq"]["price"], mk["years"], mk["strike"],
                   mk["sp"].kappa, unc, S0)
        b = CR.cva(mk["paths"], mk["eq"]["price"], mk["years"], mk["strike"],
                   mk["sp"].kappa, col, S0)
        self.assertLess(b["cva"], a["cva"])

    def test_zero_hazard_gives_zero_cva(self):
        mk = market()
        r = CR.cva(mk["paths"], mk["eq"]["price"], mk["years"], mk["strike"],
                   mk["sp"].kappa, CR.CreditParams(hazard0=0.0), S0)
        self.assertAlmostEqual(r["cva"], 0.0, 12)

    def test_full_recovery_gives_zero_cva(self):
        mk = market()
        r = CR.cva(mk["paths"], mk["eq"]["price"], mk["years"], mk["strike"],
                   mk["sp"].kappa, CR.CreditParams(recovery=1.0), S0)
        self.assertAlmostEqual(r["cva"], 0.0, 12)

    def test_exposure_is_non_negative_and_pfe_dominates_ee(self):
        mk = market()
        p = CR.exposure_profile(mk["paths"], mk["eq"]["price"], mk["years"], mk["strike"],
                                mk["sp"].kappa, CR.CreditParams())
        self.assertGreaterEqual(p["exposure"].min(), 0.0)
        # PFE is monotone in the confidence level everywhere.
        self.assertTrue(np.all(p["pfe975"] >= p["pfe95"] - 1e-12))
        # A tail quantile dominates the mean only where the position is
        # actually live.  One month into a window the forward has barely moved,
        # so over 97.5% of paths are at zero exposure and PFE(97.5%) is itself
        # zero while EE is a few basis points -- the quantile is below the mean
        # and that is arithmetic, not a bug.  Assert the invariant where it
        # holds and name the condition rather than asserting it blindly.
        live = (p["exposure"] > 0.0).mean(axis=0) > 0.025
        self.assertTrue(live.any())
        self.assertTrue(np.all(p["pfe975"][live] >= p["ee"][live] - 1e-12))

    def test_hazard_sweep_matches_individual_calls(self):
        mk = market()
        cr = CR.CreditParams()
        hz = {"a": 0.01, "b": 0.12}
        swept = CR.hazard_sweep(mk["paths"], mk["eq"]["price"], mk["years"], mk["strike"],
                                mk["sp"].kappa, cr, S0, hz)
        from dataclasses import replace
        for name, h in hz.items():
            one = CR.cva(mk["paths"], mk["eq"]["price"], mk["years"], mk["strike"],
                         mk["sp"].kappa, replace(cr, hazard0=h), S0)
            self.assertAlmostEqual(swept[name]["cva"], one["cva"], 12)


class TestUQ(unittest.TestCase):
    def test_variance_decomposition_is_exact(self):
        mk = market()
        ens = UQ.ensemble(mk["ci"], mk["ms"], mk["sp"], mk["cp"], mk["years"],
                          S0, UQ.UQSettings(n_draws=16, n_paths=600))
        np.testing.assert_allclose(
            ens["total_var"], ens["stochastic_var"] + ens["parameter_var"],
            rtol=1e-12)

    def test_parameter_share_grows_with_tenor(self):
        mk = market(horizon=36)
        ens = UQ.ensemble(mk["ci"], mk["ms"], mk["sp"], mk["cp"], mk["years"],
                          S0, UQ.UQSettings(n_draws=32, n_paths=800))
        self.assertLess(ens["parameter_share"][2], ens["parameter_share"][-1])

    def test_narrower_priors_shrink_the_reserve(self):
        mk = market()
        wide = UQ.ensemble(mk["ci"], mk["ms"], mk["sp"], mk["cp"], mk["years"],
                           S0, UQ.UQSettings(n_draws=24, n_paths=600,
                                             prior_width=1.5))
        tight = UQ.ensemble(mk["ci"], mk["ms"], mk["sp"], mk["cp"], mk["years"],
                            S0, UQ.UQSettings(n_draws=24, n_paths=600,
                                              prior_width=0.3))
        self.assertGreater(UQ.model_reserve(wide, 0.5, 1.5)["sd"],
                           UQ.model_reserve(tight, 0.5, 1.5)["sd"])

    def test_variance_shares_are_non_negative_and_bounded(self):
        mk = market()
        ens = UQ.ensemble(mk["ci"], mk["ms"], mk["sp"], mk["cp"], mk["years"],
                          S0, UQ.UQSettings(n_draws=32, n_paths=600))
        s = UQ.regression_sensitivity(ens, 0.5, 1.5)
        self.assertTrue(np.all(s["share"] >= 0))
        self.assertLessEqual(float(np.sum(s["share"])), 1.3)
        self.assertGreater(s["r2"], 0.5)

    def test_priors_bracket_the_base_case(self):
        ms, sp, cp = S.MarketStructure(), SpotParams(), C.CurveParams()
        draws = UQ.draw_parameters(UQ.UQSettings(n_draws=64), ms, sp, cp)
        base = {"ms": ms, "sp": sp, "cp": cp}
        for name, (target, _lo, _hi, _lab) in UQ.PARAM_SPEC.items():
            b = float(getattr(base[target], name))
            self.assertLess(float(draws[name].min()), b)
            self.assertGreater(float(draws[name].max()), b)


class TestQuote(unittest.TestCase):
    def _setup(self):
        mk = market()
        q = C.to_risk_neutral(mk["paths"], mk["curve"])
        mid = C.strip_price(mk["years"], mk["curve"]["forward"], 0.25, 1.25)
        return mk, q, mid

    def test_offer_above_mid_above_bid(self):
        mk, q, mid = self._setup()
        r = QT.build_quote(q, mk["years"], mid, QT.QuoteRequest(),
                           QT.ChargeParams(), 0.10, 0.03, 1.0, 0.2)
        self.assertGreater(r["offer"], mid)
        self.assertLess(r["bid"], mid)
        self.assertAlmostEqual(r["spread"], r["offer"] - r["bid"], 12)

    def test_all_charges_zero_collapses_to_mid(self):
        mk, q, mid = self._setup()
        ch = QT.ChargeParams(risk_aversion=0.0, funding_spread=0.0,
                             impact_coef=0.0, reserve_z=0.0)
        r = QT.build_quote(q, mk["years"], mid, QT.QuoteRequest(), ch,
                           0.0, 0.0, 0.0, 0.0)
        self.assertAlmostEqual(r["offer"], mid, 12)
        self.assertAlmostEqual(r["bid"], mid, 12)

    def test_spread_widens_with_size(self):
        mk, q, mid = self._setup()
        lad = QT.size_ladder(q, mk["years"], mid, QT.QuoteRequest(),
                             QT.ChargeParams(), 0.10, 0.03, 1.0, 0.2,
                             np.array([1e5, 1e6, 5e6, 2e7]))
        self.assertTrue(np.all(np.diff(lad["spread"]) > 0))

    def test_cvar_is_at_least_var_and_positive(self):
        pnl = np.random.default_rng(0).standard_normal(20000)
        var = -float(np.quantile(pnl, 0.025))
        self.assertGreaterEqual(QT.cvar(pnl, 0.975), var)
        self.assertGreater(QT.cvar(pnl, 0.975), 0.0)

    def test_realised_strip_averages_over_the_window(self):
        years = np.linspace(0, 2, 25)
        paths = np.tile(np.linspace(1.0, 3.0, 25), (10, 1))
        got = QT.realised_strip(paths, years, 0.0, 2.0)
        np.testing.assert_allclose(got, np.full(10, 2.0), rtol=1e-12)

    def test_wrong_way_asymmetry_skews_the_quote(self):
        """A bigger sell-side CVA must widen the offer more than the bid."""
        mk, q, mid = self._setup()
        ch = QT.ChargeParams(risk_aversion=0.0, funding_spread=0.0,
                             impact_coef=0.0, reserve_z=0.0)
        r = QT.build_quote(q, mk["years"], mid, QT.QuoteRequest(), ch,
                           cva_sell=0.20, cva_buy=0.05, epe=1.0, model_sd=0.0)
        self.assertAlmostEqual(r["offer"] - mid, 0.20, 9)
        self.assertAlmostEqual(mid - r["bid"], 0.05, 9)


if __name__ == "__main__":
    unittest.main(verbosity=2)
