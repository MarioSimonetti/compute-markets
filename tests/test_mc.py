r"""Invariants of the standalone GBM Monte Carlo."""

from __future__ import annotations

import unittest

import numpy as np

from compute_markets import montecarlo as MC
from server.api import create_app

M = MC.GBM(s0=3.05, mu=0.05, sigma=0.31)
RUN = MC.Run(horizon=1.0, n_steps=52, n_paths=40_000, seed=7)


class MonteCarloTest(unittest.TestCase):
    def test_estimates_match_closed_form_within_error(self) -> None:
        """Every table row inside 4 standard errors: the simulator is unbiased."""
        for row in MC.analyse(M, RUN)["rows"]:
            self.assertLess(abs(row["z"]), 4.0, row["name"])

    def test_same_seed_same_paths(self) -> None:
        _, a = MC.simulate(M, RUN)
        _, b = MC.simulate(M, RUN)
        np.testing.assert_array_equal(a, b)
        _, c = MC.simulate(M, MC.Run(1.0, 52, 40_000, 8))
        self.assertFalse(np.array_equal(a, c))

    def test_zero_vol_is_deterministic(self) -> None:
        t, p = MC.simulate(MC.GBM(3.0, 0.10, 1e-9), MC.Run(2.0, 24, 50, 1))
        np.testing.assert_allclose(
            p, np.tile(3.0 * np.exp(0.10 * t), (p.shape[0], 1)), rtol=1e-6)

    def test_step_count_does_not_change_terminal_law(self) -> None:
        """Exact log-step: 1 step and 200 steps share a terminal distribution."""
        for n in (1, 200):
            r = MC.analyse(M, MC.Run(1.0, n, 40_000, 3))
            self.assertLess(abs(r["rows"][0]["z"]), 4.0, n)

    def test_prices_stay_positive_and_start_at_s0(self) -> None:
        _, p = MC.simulate(MC.GBM(3.0, -0.5, 1.5), MC.Run(5.0, 100, 2_000, 2))
        self.assertTrue(np.all(p > 0))
        np.testing.assert_allclose(p[:, 0], 3.0)

    def test_mean_exceeds_median_by_ito_drag(self) -> None:
        ratio = MC.exact_mean(M, 2.0) / MC.exact_median(M, 2.0)
        self.assertAlmostEqual(float(ratio), float(np.exp(0.5 * 0.31**2 * 2.0)))

    def test_endpoint(self) -> None:
        r = create_app().test_client().post("/api/mc", json={"mc.n_paths": 1_000})
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertEqual(len(j["t"]), len(j["mean"]))
        self.assertEqual(len(j["sample"]), MC.SAMPLE_PATHS)
        self.assertEqual(len(j["rows"]), 6)


if __name__ == "__main__":
    unittest.main()
