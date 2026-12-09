r"""Invariants of the chip cross-section.

The claim this layer makes on screen is structural, not decorative: *the model
predicts four parallel curves*.  That is testable -- two generations with
different capex must have exactly the same log shape, because deflation and the
scarcity path are shared and only the level differs.  If that ever stops being
true, the panel's headline sentence is wrong and this suite should say so
before a call does.
"""

from __future__ import annotations

import unittest

import numpy as np

from compute_markets import chips as CH
from compute_markets.lcoc import CostInputs, lcoc
from compute_markets.spot import SpotParams
from server.api import create_app

YEARS = np.arange(37) / 12.0
CI = CostInputs()
SP = SpotParams()
#: A plausible scarcity path: tight now, easing out.
MULT = 1.8 - 0.2 * YEARS


class ChipCostTest(unittest.TestCase):
    def test_facility_capex_follows_power(self) -> None:
        """Facility cost is quoted per megawatt, so it scales with draw."""
        big = CH.Chip("BIG", 70_000.0, 1_400.0)
        got = CH.chip_cost(CI, big, CI.gpu_power_w)
        self.assertEqual(got.gpu_capex, 70_000.0)
        self.assertEqual(got.gpu_power_w, 1_400.0)
        self.assertAlmostEqual(got.dc_capex, CI.dc_capex * 2.0, places=9)
        # Operator properties are untouched -- they are not silicon.
        for field in ("wacc", "pue", "power_price", "om_rate", "utilisation"):
            self.assertEqual(getattr(got, field), getattr(CI, field))

    def test_a_dearer_chip_has_a_higher_floor(self) -> None:
        a = CH.chip_cost(CI, CH.Chip("A", 35_000.0, 700.0), 700.0)
        b = CH.chip_cost(CI, CH.Chip("B", 85_000.0, 1_200.0), 700.0)
        self.assertGreater(lcoc(b), lcoc(a))


class CurveTest(unittest.TestCase):
    def curve(self, capex: float, power: float, anchor: float) -> dict:
        return CH.chip_curve(CI, CH.Chip("X", capex, power), CI.gpu_power_w,
                             YEARS, MULT, anchor, SP, sharpe=0.35,
                             deflation=0.30, n_paths=600, seed=3)

    def test_the_anchor_is_hit_exactly(self) -> None:
        """kappa exists to put the clearing path on that chip's traded front."""
        cv = self.curve(70_000.0, 1_000.0, 9.18)
        self.assertAlmostEqual(float(np.asarray(cv["theta"])[0]), 9.18, places=9)

    def test_kappa_is_the_rent_multiple_relative_to_cost(self) -> None:
        cv = self.curve(35_000.0, 700.0, 3.05)
        theta0 = float(np.asarray(cv["floor"])[0]) * MULT[0] * cv["kappa"]
        self.assertAlmostEqual(theta0, 3.05, places=9)

    def test_equal_obsolescence_gives_parallel_curves(self) -> None:
        """Two very different cost stacks, one log shape -- and only because
        nothing per generation is left to differ.

        This is the null the traded cross-section then falsifies, so it has to
        be a property of the model rather than an accident of defaults.
        """
        a = np.asarray(self.curve(35_000.0, 700.0, 3.05)["theta"])
        b = np.asarray(self.curve(85_000.0, 1_200.0, 10.99)["theta"])
        shape_a = np.log(a / a[0])
        shape_b = np.log(b / b[0])
        self.assertTrue(np.allclose(shape_a, shape_b, atol=1e-12),
                        float(np.abs(shape_a - shape_b).max()))

    def test_own_obsolescence_bends_one_generation_alone(self) -> None:
        """And the model can express four different slopes, which is the whole
        reason four contracts trade rather than one."""
        flat = np.asarray(self.curve(70_000.0, 1_000.0, 9.18)["theta"])
        fast = np.asarray(CH.chip_curve(
            CI, CH.Chip("X", 70_000.0, 1_000.0, "", 0.18), CI.gpu_power_w,
            YEARS, MULT, 9.18, SP, sharpe=0.35, deflation=0.30,
            n_paths=600, seed=3)["theta"])
        self.assertAlmostEqual(float(fast[0]), float(flat[0]), places=9)
        self.assertAlmostEqual(float(np.log(fast[-1] / flat[-1])),
                               -0.18 * float(YEARS[-1]), places=9)

    def test_the_chip_carries_its_own_decay_by_default(self) -> None:
        a = CH.chip_curve(CI, CH.Chip("X", 70_000.0, 1_000.0, "", 0.12),
                          CI.gpu_power_w, YEARS, MULT, 9.18, SP, 0.35, 0.30,
                          n_paths=300, seed=3)
        b = CH.chip_curve(CI, CH.Chip("X", 70_000.0, 1_000.0, "", 0.0),
                          CI.gpu_power_w, YEARS, MULT, 9.18, SP, 0.35, 0.30,
                          n_paths=300, seed=3, decay=0.12)
        self.assertTrue(np.allclose(np.asarray(a["theta"]),
                                    np.asarray(b["theta"]), atol=1e-12))

    def test_window_stats_are_ordered(self) -> None:
        cv = self.curve(70_000.0, 1_000.0, 9.18)
        w = CH.window_stats(np.asarray(cv["paths"]), YEARS, 0.5, 0.58)
        self.assertLess(w["q25"], w["median"])
        self.assertLess(w["median"], w["q75"])


class InversionTest(unittest.TestCase):
    def test_deeper_step_downs_decay_faster(self) -> None:
        depths = np.linspace(0.0, 0.4, 5)
        floor = np.full_like(YEARS, 1.68)
        decays = CH.decay_grid(YEARS, MULT, floor, 3.05, SP, depths,
                               0.08, 2.0, n_paths=400, seed=1)
        self.assertTrue(np.all(np.diff(decays) < 0), decays)

    def test_step_down_inversion_round_trips(self) -> None:
        depths = np.array([0.0, 0.1, 0.2, 0.3, 0.4])
        decays = np.array([-2.0, -6.0, -10.0, -14.0, -18.0])
        self.assertAlmostEqual(CH.implied_step_down(depths, decays, -10.0), 0.2,
                               places=9)
        # Off the end of the grid, report the edge rather than extrapolate.
        self.assertAlmostEqual(CH.implied_step_down(depths, decays, -99.0), 0.4,
                               places=9)

    def test_implied_capex_reproduces_its_own_input(self) -> None:
        """The identity that keeps the diagnostic honest."""
        chip = CH.Chip("H100", CI.gpu_capex, CI.gpu_power_w)
        target = lcoc(CH.chip_cost(CI, chip, CI.gpu_power_w))
        self.assertAlmostEqual(
            CH.implied_capex(CI, chip, CI.gpu_power_w, target),
            CI.gpu_capex, delta=1.0)

    def test_implied_capex_rises_with_the_price_it_must_explain(self) -> None:
        chip = CH.Chip("B300", 85_000.0, 1_200.0)
        lo = CH.implied_capex(CI, chip, CI.gpu_power_w, 3.0)
        hi = CH.implied_capex(CI, chip, CI.gpu_power_w, 6.0)
        self.assertGreater(hi, lo)
        self.assertGreaterEqual(lo, 0.0)

    def test_log_decay_is_a_rate(self) -> None:
        self.assertAlmostEqual(CH.log_decay(100.0, 100.0 * np.e ** -0.2, 1.0),
                               -20.0, places=6)


class CrossEndpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.d = create_app().test_client().post("/api/cross", json={}).get_json()

    def test_every_traded_generation_is_priced(self) -> None:
        names = [c["chip"] for c in self.d["chips"]]
        self.assertEqual(names[:1], ["H100"])
        for want in ("H200", "B200", "B300"):
            self.assertIn(want, names)

    def test_the_base_chip_is_the_identity(self) -> None:
        """H100 is the cost stack the whole model is built on, so it must come
        back unchanged: rent multiple one, implied capex equal to the input."""
        h100 = self.d["chips"][0]
        self.assertAlmostEqual(h100["kappa"], 1.0, delta=0.05)
        self.assertAlmostEqual(h100["implied_capex"], h100["capex"], delta=500.0)

    def test_the_traded_generations_do_not_share_one_decay_rate(self) -> None:
        """The observation the per-generation parameter exists to carry.

        The *model* no longer decays at one rate either -- the four defaults
        are read off the four ladders -- so the null has to be constructed to
        be tested, which the companion below does.  What stands on its own is
        the market side: it is not a function of any parameter here, and it
        spreads."""
        market = [c["market_decay"] for c in self.d["chips"]]
        self.assertGreater(max(market) - min(market), 1.0)
        model = {round(c["model_decay"], 3) for c in self.d["chips"]}
        self.assertEqual(len(model), len(self.d["chips"]),
                         "four fitted decays should give four model slopes")

    def test_zeroing_every_decay_restores_one_shared_rate(self) -> None:
        """The null, now that it is no longer the default.

        With nothing per generation left, the shared cost floor and the shared
        scarcity cycle are all that remain and the log shape has to be
        identical across four very different cost stacks.  That is a property
        of the model, so it has to survive the defaults moving off it."""
        d = create_app().test_client().post("/api/cross", json={
            f"chip.{c}_decay": 0.0
            for c in ("h100", "h200", "b200", "b300")}).get_json()
        slopes = [c["model_decay"] for c in d["chips"]]
        # Simulated paths, so "identical" is to Monte Carlo noise: these agree
        # to five decimal places on a number reported in per cent a year.
        self.assertLess(max(slopes) - min(slopes), 1e-4, slopes)

    def test_each_chip_carries_its_ladder_points(self) -> None:
        for c in self.d["chips"]:
            with self.subTest(chip=c["chip"]):
                self.assertGreaterEqual(len(c["points"]), 4)
                ts = [p["t"] for p in c["points"]]
                self.assertEqual(ts, sorted(ts))
                self.assertEqual(len(c["curve"]), len(c["years"]))


if __name__ == "__main__":
    unittest.main()
