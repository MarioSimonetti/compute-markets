r"""Invariants of the market-implied layer.

Two kinds of test here.  Most are identities -- a ladder built from a known
lognormal has to give that lognormal's mean back, a window average of a
constant path has to be that constant.  One is different: it asserts that the
model's distribution for the front month actually contains the traded price.
That is a calibration check wearing a test's clothes, and it is deliberate.  If
someone moves a default far enough that the model can no longer account for the
only observable price in this market, that should fail loudly rather than be
discovered on a call.
"""

from __future__ import annotations

import unittest
from datetime import date

import numpy as np
from scipy.stats import norm

from compute_markets import implied as IM
from compute_markets.curve import strip_price, window_weights
from server import polymarket
from server.api import create_app

SNAPSHOT = polymarket.load()


def ladder_from_lognormal(mu: float, sigma: float, strikes: np.ndarray) -> IM.Ladder:
    """A perfectly priced ladder: S(k) = P[X > k] for a known lognormal."""
    surv = 1.0 - norm.cdf((np.log(strikes) - mu) / sigma)
    return IM.Ladder(chip="TEST", month="2027-01", label="Jan 27", t1=0.0, t2=1.0,
                     strikes=tuple(strikes), bid=tuple(surv), ask=tuple(surv),
                     mid=tuple(surv), liquidity=0.0, volume=0.0)


class LadderMathTest(unittest.TestCase):
    def test_monotone_fixes_a_crossing_without_inventing_one(self) -> None:
        clean = IM.monotone(np.array([0.9, 0.8, 0.82, 0.5]))
        self.assertTrue(np.all(np.diff(clean) <= 1e-12))
        self.assertEqual(clean[2], 0.8)          # pulled down, never up
        same = np.array([0.9, 0.8, 0.5])
        self.assertTrue(np.allclose(IM.monotone(same), same))

    def test_known_lognormal_round_trips(self) -> None:
        """The estimator must reproduce a distribution it was handed exactly."""
        mu, sigma = np.log(3.0), 0.25
        lad = ladder_from_lognormal(mu, sigma, np.linspace(1.6, 5.5, 24))
        m = IM.moments(np.array(lad.strikes), np.array(lad.mid))
        self.assertAlmostEqual(float(m["sigma"]), sigma, places=3)
        self.assertAlmostEqual(float(m["mean"]), float(np.exp(mu + 0.5 * sigma ** 2)),
                               delta=0.01)
        self.assertAlmostEqual(float(m["median"]), 3.0, delta=0.02)

    def test_a_short_ladder_still_round_trips_through_the_tails(self) -> None:
        """Quotes only in the middle: the tails carry the rest, and say so."""
        mu, sigma = np.log(3.0), 0.4
        lad = ladder_from_lognormal(mu, sigma, np.linspace(2.4, 3.6, 7))
        m = IM.moments(np.array(lad.strikes), np.array(lad.mid))
        self.assertAlmostEqual(float(m["mean"]), float(np.exp(mu + 0.5 * sigma ** 2)),
                               delta=0.05)
        self.assertGreater(float(m["assumed_share"]), 0.0)
        self.assertLess(float(m["assumed_share"]), 0.5)

    def test_quantiles_are_ordered_and_bracket_the_median(self) -> None:
        lad = ladder_from_lognormal(np.log(3.0), 0.3, np.linspace(1.5, 6.0, 20))
        m = IM.moments(np.array(lad.strikes), np.array(lad.mid))
        qs = [float(m[k]) for k in ("q05", "q25", "q50", "q75", "q95")]
        self.assertTrue(all(b > a for a, b in zip(qs, qs[1:])), qs)
        self.assertAlmostEqual(float(m["median"]), qs[2], places=9)

    def test_the_mean_is_never_below_what_is_quoted(self) -> None:
        """``mean_floor`` is assumption-free: no tail model can undercut it."""
        lad = ladder_from_lognormal(np.log(3.0), 0.5, np.linspace(2.0, 4.0, 9))
        m = IM.moments(np.array(lad.strikes), np.array(lad.mid))
        self.assertGreaterEqual(float(m["mean"]), float(m["mean_floor"]))

    def test_premium_inverts_the_curve_definition(self) -> None:
        """F = E·exp(−λv) by construction, so λ must come back out."""
        e, v, lam = 3.1, 0.31, 0.35
        f = e * np.exp(-lam * v)
        self.assertAlmostEqual(IM.premium_from_market(e, f, v), lam, places=9)

    def test_model_survival_is_a_survival_function(self) -> None:
        sample = np.random.default_rng(0).lognormal(np.log(3), 0.2, 4000)
        strikes = np.linspace(2.0, 5.0, 13)
        s = IM.model_survival(sample, strikes)
        self.assertTrue(np.all(np.diff(s) <= 1e-12))
        self.assertTrue(((s >= 0) & (s <= 1)).all())


class WindowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.years = np.arange(37) / 12.0

    def test_weights_are_an_average(self) -> None:
        w = window_weights(self.years, 0.25, 1.25)
        self.assertAlmostEqual(float(w.sum()), 1.0, places=12)
        self.assertTrue((w >= -1e-12).all())
        flat = np.full_like(self.years, 1.87)
        self.assertAlmostEqual(float(flat @ w), 1.87, places=9)

    def test_weights_reproduce_the_strip_price(self) -> None:
        """One operator, used by the curve and by the path sample alike."""
        f = 3.0 * np.exp(-0.1 * self.years) + 0.2 * np.sin(6 * self.years)
        for t1, t2 in ((0.0, 0.25), (0.25, 1.25), (1.1, 1.6), (2.0, 3.0)):
            self.assertAlmostEqual(float(f @ window_weights(self.years, t1, t2)),
                                   strip_price(self.years, f, t1, t2), places=12)

    def test_adjacent_months_do_not_collapse_onto_one_node(self) -> None:
        """The bug a grid mask hides: two calendar months, one answer.

        A monthly node grid has nothing inside a window like [0.170, 0.246], so
        a mask falls back to the nearest node -- and the next month falls back
        to the same one.  Interpolating weights cannot do that.
        """
        rng = np.random.default_rng(1)
        paths = np.cumprod(1 + 0.05 * rng.standard_normal((500, 37)), axis=1) * 3.0
        jan = IM.window_average(paths, self.years, 0.0847, 0.1697)
        feb = IM.window_average(paths, self.years, 0.1697, 0.2464)
        self.assertGreater(float(np.abs(jan - feb).mean()), 1e-6)

    def test_window_average_of_a_constant_path(self) -> None:
        paths = np.full((10, 37), 2.5)
        got = IM.window_average(paths, self.years, 0.3, 0.9)
        self.assertTrue(np.allclose(got, 2.5))


class SnapshotTest(unittest.TestCase):
    """The committed snapshot has to be a usable ladder set, offline."""

    def test_snapshot_is_present_and_dated(self) -> None:
        self.assertFalse(SNAPSHOT.get("missing"), "run: python -m server.polymarket --refresh")
        date.fromisoformat(SNAPSHOT["as_of_date"])
        self.assertTrue(SNAPSHOT["ladders"])

    def test_every_ladder_is_a_distribution(self) -> None:
        for lad in IM.from_snapshot(SNAPSHOT):
            with self.subTest(ladder=f"{lad.chip} {lad.label}"):
                self.assertGreaterEqual(lad.n, 4)
                self.assertTrue(all(b > a for a, b in
                                    zip(lad.strikes, lad.strikes[1:])))
                self.assertTrue(all(0.0 <= p <= 1.0 for p in lad.mid))
                self.assertTrue(all(b >= a for a, b in zip(lad.bid, lad.ask)))
                self.assertLess(lad.t1, lad.t2)

    def test_the_h100_series_spans_a_term_structure(self) -> None:
        lads = IM.from_snapshot(SNAPSHOT, "H100")
        self.assertGreaterEqual(len(lads), 4)
        self.assertTrue(all(b.t1 > a.t1 for a, b in zip(lads, lads[1:])))


class ImpliedEndpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.d = create_app().test_client().post("/api/implied", json={}).get_json()

    def test_ladders_carry_both_sides_of_the_comparison(self) -> None:
        self.assertTrue(self.d["ladders"])
        for l in self.d["ladders"]:
            with self.subTest(month=l["label"]):
                self.assertEqual(len(l["strikes"]), len(l["market_surv"]))
                self.assertEqual(len(l["strikes"]), len(l["model_surv"]))
                self.assertLess(l["market"]["q25"], l["market"]["q75"])

    def test_the_model_can_account_for_the_traded_front_month(self) -> None:
        """Calibration check: the only observable price must not be an outlier
        under the model's own distribution for the same month."""
        front = self.d["ladders"][0]
        self.assertGreater(front["market"]["median"], front["model"]["q05"])
        self.assertLess(front["market"]["median"], front["model"]["q95"])

    def test_dispersion_disagreement_is_reported_not_hidden(self) -> None:
        s = self.d["summary"]
        self.assertIsNotNone(s["sigma_1y_market"])
        self.assertIsNotNone(s["sigma_1y_model"])
        self.assertGreater(s["sigma_1y_market"], 0.0)


if __name__ == "__main__":
    unittest.main()
