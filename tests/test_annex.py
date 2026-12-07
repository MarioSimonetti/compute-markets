r"""Invariants of the cover-letter annex model.

The annex quotes its own worked numbers, so several of these are checks
against the letter itself rather than against the code's past behaviour.
"""

from __future__ import annotations

import unittest

import numpy as np

from compute_markets import annex as AX
from server.api import create_app

FC = AX.FullCost(capex=35_000, life=5, wacc=0.12, util=0.85,
                 power_kw=1.0, pue=1.3, p_elec=0.10, c_op=0.15)
M = AX.TwoFactor(kappa=1.2, sigma_chi=0.35, mu_xi=-0.02, sigma_xi=0.18,
                 rho=0.30, delta=0.10, lam=1.0, jump=0.10)
RP0 = AX.RiskPrices(0.0, 0.0, M.lam)          # zero risk prices: F == E^P[S_T]
SPOT = 2.15
CHI0 = 0.0
XI0 = float(np.log(SPOT))


class AnchorTest(unittest.TestCase):
    def test_matches_the_annex_worked_example(self) -> None:
        """Equation (1) reproduces the figures printed in the letter."""
        a = AX.anchors(FC)
        self.assertAlmostEqual(a["annuity"], 0.2774, places=4)
        self.assertAlmostEqual(a["recovery"], 1.30, places=2)
        self.assertAlmostEqual(a["cash"], 0.28, places=2)
        self.assertAlmostEqual(a["full_cost"], 1.58, places=2)

    def test_capital_recovery_scales_as_one_over_utilisation(self) -> None:
        """Halving u doubles the recovery term and leaves the floor alone."""
        half = AX.FullCost(FC.capex, FC.life, FC.wacc, FC.util / 2,
                           FC.power_kw, FC.pue, FC.p_elec, FC.c_op)
        a, b = AX.anchors(FC), AX.anchors(half)
        self.assertAlmostEqual(b["recovery"] / a["recovery"], 2.0, places=9)
        self.assertAlmostEqual(b["cash"], a["cash"], places=12)

    def test_zero_rate_annuity_is_straight_line(self) -> None:
        self.assertAlmostEqual(AX.annuity(0.0, 5.0), 0.2, places=12)

    def test_parity_cap_is_the_switching_indifference(self) -> None:
        self.assertAlmostEqual(AX.parity_cap(2.20, 0.55, 0.10), 1.31, places=9)


class ForwardTest(unittest.TestCase):
    def test_forward_at_zero_tenor_is_spot(self) -> None:
        """A(0) = 0 and D_0 = 1, so F(0,0) must be the spot print exactly."""
        self.assertAlmostEqual(
            float(AX.forward(M, RP0, CHI0, XI0, 0.0)), SPOT, places=10)

    def test_closed_form_equals_simulated_mean(self) -> None:
        """With every risk price at zero, (7) IS the physical expectation."""
        run = AX.Run(horizon=3.0, n_steps=36, n_paths=60_000, seed=11)
        p = AX.simulate(M, RP0, CHI0, XI0, run, "P")
        for t_i in (0.5, 1.0, 2.0, 3.0):
            i = int(round(t_i / run.horizon * run.n_steps))
            s = p["s"][:, i]
            se = s.std(ddof=1) / np.sqrt(run.n_paths)
            z = (s.mean() - float(AX.forward(M, RP0, CHI0, XI0, t_i))) / se
            self.assertLess(abs(z), 4.0, f"T={t_i}")

    def test_obsolescence_only_bites_forward(self) -> None:
        """Raising delta lowers every tenor but leaves t=0 at spot."""
        slow = AX.TwoFactor(M.kappa, M.sigma_chi, M.mu_xi, M.sigma_xi, M.rho,
                            M.delta + 0.10, M.lam, M.jump)
        taus = np.array([0.0, 1.0, 2.0, 3.0])
        a = AX.forward(M, RP0, CHI0, XI0, taus)
        b = AX.forward(slow, RP0, CHI0, XI0, taus)
        self.assertAlmostEqual(a[0], b[0], places=10)
        self.assertTrue(np.all(b[1:] < a[1:]))

    def test_strip_is_between_its_endpoints(self) -> None:
        """A monotone curve's average must sit inside the window."""
        lo = float(AX.forward(M, RP0, CHI0, XI0, 1.25))
        hi = float(AX.forward(M, RP0, CHI0, XI0, 0.25))
        self.assertTrue(lo < AX.strip(M, RP0, CHI0, XI0, 0.25, 1.25) < hi)


class PosteriorTest(unittest.TestCase):
    GRID = np.linspace(0.0, 3.0, 37)

    def _band(self, n_ind: int) -> float:
        rp = AX.RiskPrices(0.0, 0.03, 1.1)
        y_tau, y, y_sd = AX.indications(M, rp, CHI0, XI0, n_ind, 3.0, 3)
        post = AX.posterior(M, rp, CHI0, XI0, self.GRID, 512, 1.0,
                            y_tau, y, y_sd, 3)
        i = -1
        return float((post["hi"][i] - post["lo"][i]) / post["median"][i])

    def test_indications_narrow_the_band(self) -> None:
        """The likelihood does the work: more quotes, tighter posterior."""
        wide, tight = self._band(0), self._band(8)
        self.assertLess(tight, wide)
        self.assertLess(tight, 0.75 * wide)

    def test_no_indications_leaves_the_prior(self) -> None:
        """With an empty likelihood every draw keeps weight 1/n."""
        rp = AX.RiskPrices(0.0, 0.03, 1.1)
        post = AX.posterior(M, rp, CHI0, XI0, self.GRID, 256, 1.0,
                            np.zeros(0), np.zeros(0), np.zeros(0), 3)
        self.assertAlmostEqual(post["ess"], 256.0, places=6)

    def test_band_contains_the_point_curve_at_the_front(self) -> None:
        rp = AX.RiskPrices(0.0, 0.03, 1.1)
        y_tau, y, y_sd = AX.indications(M, rp, CHI0, XI0, 5, 3.0, 3)
        post = AX.posterior(M, rp, CHI0, XI0, self.GRID, 512, 1.0,
                            y_tau, y, y_sd, 3)
        f = AX.forward(M, rp, CHI0, XI0, self.GRID)
        self.assertTrue(post["lo"][4] <= f[4] <= post["hi"][4])


class QuoteTest(unittest.TestCase):
    def test_width_is_two_nonnegative_halves(self) -> None:
        rp = AX.RiskPrices(0.0, 0.03, 1.1)
        grid = np.linspace(0.0, 3.0, 37)
        post = AX.posterior(M, rp, CHI0, XI0, grid, 256, 1.0,
                            *AX.indications(M, rp, CHI0, XI0, 5, 3.0, 3), 3)
        r = AX.reservation(M, rp, CHI0, XI0, 0.25, 1.25, 0.12, 0.90,
                           post, 8_000, 5)
        self.assertGreaterEqual(r["risk_charge"], 0.0)
        self.assertGreaterEqual(r["model_charge"], 0.0)
        self.assertAlmostEqual(r["offer"] - r["bid"],
                               2 * r["half_spread"], places=12)
        self.assertLess(r["bid"], r["fair"])
        self.assertGreater(r["offer"], r["fair"])

    def test_zero_risk_aversion_leaves_only_model_risk(self) -> None:
        """gamma = 0 kills the hedging term and nothing else."""
        rp = AX.RiskPrices(0.0, 0.03, 1.1)
        grid = np.linspace(0.0, 3.0, 37)
        post = AX.posterior(M, rp, CHI0, XI0, grid, 256, 1.0,
                            *AX.indications(M, rp, CHI0, XI0, 5, 3.0, 3), 3)
        r = AX.reservation(M, rp, CHI0, XI0, 0.25, 1.25, 0.0, 0.90,
                           post, 8_000, 5)
        self.assertAlmostEqual(r["risk_charge"], 0.0, places=12)
        self.assertAlmostEqual(r["half_spread"], r["model_charge"], places=12)

    def test_hedge_reduces_variance(self) -> None:
        rp = AX.RiskPrices(0.0, 0.03, 1.1)
        grid = np.linspace(0.0, 3.0, 37)
        post = AX.posterior(M, rp, CHI0, XI0, grid, 256, 1.0,
                            *AX.indications(M, rp, CHI0, XI0, 5, 3.0, 3), 3)
        r = AX.reservation(M, rp, CHI0, XI0, 0.25, 1.25, 0.12, 0.90,
                           post, 8_000, 5)
        self.assertLess(r["var_resid"], r["var_pi"])
        self.assertGreater(r["hedge_r2"], 0.0)


class CreditTest(unittest.TestCase):
    ARGS = dict(maturity=2.0, recovery=0.4, h0=0.04, kappa_h=0.5,
                sigma_h=1.0, disc=0.05, n_paths=4_000, seed=9)

    def _k(self) -> float:
        return AX.strip(M, AX.RiskPrices(0.0, 0.03, 1.1), CHI0, XI0, 1.75, 2.0)

    def test_wrong_way_costs_more_than_right_way(self) -> None:
        """The sign of the correlation is the whole point of (11)."""
        rp = AX.RiskPrices(0.0, 0.03, 1.1)
        k = self._k()
        right = AX.cva(M, rp, CHI0, XI0, k, rho_hs=+0.4, **self.ARGS)
        wrong = AX.cva(M, rp, CHI0, XI0, k, rho_hs=-0.8, **self.ARGS)
        self.assertGreater(wrong, right)

    def test_sweep_is_monotone_in_the_correlation(self) -> None:
        rp = AX.RiskPrices(0.0, 0.03, 1.1)
        rhos = np.linspace(0.4, -0.8, 7)
        bp = AX.cva_sweep(M, rp, CHI0, XI0, self._k(), 2.0, 0.4, 0.04, 0.5,
                          1.0, 0.05, 4_000, 9, rhos)
        self.assertTrue(np.all(np.diff(bp) > 0), bp)

    def test_full_recovery_means_no_charge(self) -> None:
        rp = AX.RiskPrices(0.0, 0.03, 1.1)
        args = {**self.ARGS, "recovery": 1.0}
        self.assertAlmostEqual(
            AX.cva(M, rp, CHI0, XI0, self._k(), rho_hs=-0.4, **args),
            0.0, places=12)


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = create_app().test_client()

    def test_endpoint_serves_every_block(self) -> None:
        r = self.client.post("/api/annex", json={})
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        for k in ("anchor", "fan", "curve", "post", "prior", "ind", "quote",
                  "cva", "hist_s", "parity_cap"):
            self.assertIn(k, d)
        self.assertEqual(len(d["t"]), len(d["fan"]["p50"]))
        self.assertEqual(len(d["tau"]), len(d["curve"]))

    def test_defaults_reproduce_the_letter(self) -> None:
        d = self.client.post("/api/annex", json={}).get_json()
        self.assertAlmostEqual(d["anchor"]["full_cost"], 1.58, places=2)
        self.assertAlmostEqual(d["anchor"]["cash"], 0.28, places=2)

    def test_annex_is_independent_of_the_structural_stack(self) -> None:
        """Moving a structural slider must not move the annex at all."""
        base = self.client.post("/api/annex", json={}).get_json()
        moved = self.client.post(
            "/api/annex", json={"struct.pipeline_cap": 25.0,
                                "cost.gpu_capex": 50_000}).get_json()
        self.assertEqual(base["curve"], moved["curve"])
        self.assertEqual(base["anchor"], moved["anchor"])


if __name__ == "__main__":
    unittest.main()
