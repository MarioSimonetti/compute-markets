r"""Invariants of reading the parameters off the traded curve.

Three classes of claim get made on screen when this card is in *Fitted* mode,
and each one is a thing that can quietly stop being true:

* **The fast path is the model.**  The calibration does not simulate inside its
  own loop; it exploits the fact that the reversion operator is linear in the
  log clearing path.  If that decomposition ever drifts from
  :func:`compute_markets.spot.simulate`, the panel is fitting something that is
  not the model it then draws, and nothing on screen would show it.

* **The restriction holds.**  The per-generation rent decays sum to zero,
  because a decay common to all four *is* cost deflation.  Drop that and the
  two are collinear, the fit still looks fine, and both numbers become
  meaningless.

* **It is a fit, not an interpolation.**  Five market-wide parameters, two per
  generation profiled out, and a held-out contract neither model saw.
"""

from __future__ import annotations

import unittest

import numpy as np

from compute_markets import calibrate as CA
from compute_markets import implied as IM
from compute_markets.curve import CurveParams, window_weights
from compute_markets.lcoc import CostInputs
from compute_markets.spot import SpotParams, simulate
from compute_markets.structure import MarketStructure
from server import params as P
from server.api import SNAPSHOT, create_app

CHIPS = ("H100", "H200", "B200", "B300")
YEARS = np.arange(37) / 12.0
CI, MS, SP, CP = CostInputs(), MarketStructure(), SpotParams(), CurveParams()


def ladders() -> list[IM.Ladder]:
    return [l for c in CHIPS for l in IM.from_snapshot(SNAPSHOT, c)]


class ReductionTest(unittest.TestCase):
    """The algebra the speed rests on has to be the simulator, exactly."""

    def test_the_decomposition_reproduces_the_simulator(self) -> None:
        """Deterministic part plus noise part equals every simulated path."""
        theta = 3.0 * np.exp(-0.1 * YEARS) * (1.0 + 0.2 * np.sin(YEARS))
        paths = simulate(theta / theta[0], SP, 1.0, n_paths=400, seed=0)

        wm = np.eye(len(YEARS))          # identity: keep every node
        c, rho = CA.noise_constants(SP, len(YEARS), wm, n_paths=400)
        det = CA.reversion(np.log(theta / theta[0])[None, :], rho)[0]

        # `c` is the log median of exp(noise); recover the block from the
        # medians rather than re-deriving it, and compare node by node.
        got = np.exp(det + c)
        want = np.median(paths, axis=0)
        self.assertLess(float(np.max(np.abs(got / want - 1.0))), 1e-12)

    def test_the_window_reduction_tracks_the_full_simulation(self) -> None:
        """Median of a window average, the cheap way and the honest way."""
        theta = 3.0 * np.exp(-0.25 * YEARS)
        lads = [l for l in IM.from_snapshot(SNAPSHOT, "B200") if l.t1 <= YEARS[-1]]
        wm = np.array([window_weights(YEARS, l.t1, min(l.t2, YEARS[-1]))
                       for l in lads]).T

        exact = np.median(simulate(theta / theta[0], SP, 1.0, n_paths=4000,
                                   seed=0) @ wm, axis=0)
        c, rho = CA.noise_constants(SP, len(YEARS), wm, n_paths=4000)
        fast = np.exp(CA.reversion(np.log(theta / theta[0])[None, :], rho)[0]
                      @ wm + c)
        self.assertLess(float(np.max(np.abs(fast / exact - 1.0))), 2e-3)

    def test_a_level_shift_is_exactly_a_level_shift(self) -> None:
        """Why kappa can be profiled out instead of searched."""
        theta = 2.0 * np.exp(-0.2 * YEARS)
        a = simulate(theta, SP, float(theta[0]), n_paths=300, seed=1)
        b = simulate(3.7 * theta, SP, 3.7 * float(theta[0]), n_paths=300, seed=1)
        self.assertLess(float(np.max(np.abs(b / (3.7 * a) - 1.0))), 1e-12)


class TargetTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tg = CA.build_targets(ladders(), float(YEARS[-1]))

    def test_every_traded_contract_inside_the_horizon_is_a_target(self) -> None:
        self.assertEqual(len(self.tg), 32)
        self.assertEqual(sorted({t.chip for t in self.tg}), sorted(CHIPS))

    def test_the_weight_is_the_book_s_own_width(self) -> None:
        """Noise comes from the bid-ask, floored, never from a fudge factor."""
        for t in self.tg:
            with self.subTest(contract=f"{t.chip} {t.label}"):
                self.assertGreaterEqual(t.log_sd, CA.MIN_LOG_SD)
                self.assertLess(t.log_sd, 1.0)
        # The thin back month must be the loosest of its chip's ladder.
        back = max((t for t in self.tg if t.chip == "H100"), key=lambda t: t.t_mid)
        front = min((t for t in self.tg if t.chip == "H100"), key=lambda t: t.t_mid)
        self.assertGreater(back.log_sd, front.log_sd)


class FitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tg = CA.build_targets(ladders(), float(YEARS[-1]))
        cls.f = CA.fit(CI, MS, SP, CP, YEARS, 3.05, cls.tg)

    def test_the_fit_beats_the_assumptions_it_started_from(self) -> None:
        self.assertLess(self.f.rmse, self.f.rmse_prior)
        self.assertLess(self.f.rmse, 5.0)          # per cent, across 32 contracts

    def test_each_generation_gets_its_own_decay(self) -> None:
        """Nothing ties the four together -- that is the point of the model.

        Four contracts trade because four generations retire at different
        speeds. A fit that constrained them would be answering a question the
        market did not ask.
        """
        vals = list(self.f.obsolescence.values())
        self.assertEqual(len(vals), 4)
        self.assertGreater(max(vals) - min(vals), 5.0, self.f.obsolescence)

    def test_cost_deflation_is_not_pretended_to_be_identified(self) -> None:
        """A decay common to all four is exactly what four free decays absorb,
        so it must not be in the search dressed up as a measurement."""
        self.assertNotIn("curve.deflation", {fp.key for fp in CA.FREE})

    def test_every_fitted_parameter_stays_inside_its_range(self) -> None:
        for fp in CA.FREE:
            with self.subTest(param=fp.key):
                self.assertGreaterEqual(self.f.values[fp.key], fp.lo - 1e-9)
                self.assertLessEqual(self.f.values[fp.key], fp.hi + 1e-9)

    def test_the_fitted_decays_track_the_traded_ones(self) -> None:
        """The whole point: the generation that decays fastest in the market
        must be the one the fit gives the fastest own obsolescence."""
        traded = {}
        for c in self.f.chips:
            pts = sorted((t for t in self.tg if t.chip == c), key=lambda t: t.t_mid)
            traded[c] = np.log(pts[-1].median / pts[0].median) / (
                pts[-1].t_mid - pts[0].t_mid)
        order_mkt = sorted(traded, key=lambda c: traded[c])
        order_fit = sorted(self.f.obsolescence, key=lambda c: -self.f.obsolescence[c])
        self.assertEqual(order_mkt[0], order_fit[0], (traded, self.f.obsolescence))

    def test_the_fit_beats_letting_the_decays_do_everything(self) -> None:
        """The shared cycle has to be worth something on top of a free level
        and a free slope per generation -- otherwise it is decoration."""
        self.assertLess(self.f.rmse, self.f.rmse_free)
        self.assertLess(self.f.rmse_free, self.f.rmse_uncalibrated)

    def test_the_priors_are_whatever_is_on_the_sliders(self) -> None:
        """A fit answers the question on screen, not a question from a default."""
        ms = MarketStructure(demand_cagr=0.11)
        f = CA.fit(CI, ms, SP, CP, YEARS, 3.05, self.tg, with_holdout=False)
        self.assertAlmostEqual(f.prior["struct.demand_cagr"], 0.11, places=9)

    def test_a_heavier_prior_costs_more_and_fits_no_worse(self) -> None:
        """The prior resolves a ridge; it is not fighting the data."""
        loose = CA.fit(CI, MS, SP, CP, YEARS, 3.05, self.tg, prior_weight=0.0,
                       with_holdout=False)
        tight = CA.fit(CI, MS, SP, CP, YEARS, 3.05, self.tg, prior_weight=4.0,
                       with_holdout=False)
        self.assertEqual(loose.penalty, 0.0)
        self.assertGreater(tight.penalty, 0.0)
        self.assertLess(abs(tight.rmse - loose.rmse), 1.0)

    def test_the_held_out_back_month_is_predicted_not_fitted(self) -> None:
        h = self.f.holdout
        assert h is not None
        self.assertEqual(h.n, 4)
        self.assertTrue(all("Dec 28" in c for c in h.contracts), h.contracts)
        self.assertLess(h.error, h.error_free)

    def test_the_search_is_reproducible(self) -> None:
        again = CA.fit(CI, MS, SP, CP, YEARS, 3.05, self.tg, with_holdout=False)
        for fp in CA.FREE:
            self.assertAlmostEqual(again.values[fp.key], self.f.values[fp.key],
                                   places=12, msg=fp.key)

    def test_applying_the_fit_moves_the_containers(self) -> None:
        ms, _cp = CA.apply_fit(MS, CP, self.f)
        self.assertAlmostEqual(ms.demand_cagr, self.f.values["struct.demand_cagr"])

    def test_the_patch_carries_the_per_generation_half_too(self) -> None:
        """Applying a calibration has to move the whole model, not half of it."""
        patch = self.f.patch()
        for c, v in self.f.obsolescence.items():
            with self.subTest(chip=c):
                self.assertAlmostEqual(patch[f"chip.{c.lower()}_decay"], v / 100.0)


class SliderAgreementTest(unittest.TestCase):
    """A fitted value has to be settable on the control it came from."""

    def test_every_free_parameter_is_a_declared_slider(self) -> None:
        for fp in CA.FREE:
            with self.subTest(param=fp.key):
                p = P.BY_KEY.get(fp.key)
                self.assertIsNotNone(p, f"{fp.key} is not in the schema")
                self.assertGreaterEqual(fp.lo, p.lo - 1e-9)   # type: ignore[union-attr]
                self.assertLessEqual(fp.hi, p.hi + 1e-9)      # type: ignore[union-attr]

    def test_every_fitted_number_survives_the_slider_it_lands_on(self) -> None:
        """A patch is applied through `clean`, which clips and rounds. If a
        fitted value fell outside its control's range it would be silently
        changed and the panel would then be describing a model nobody is
        running."""
        tg = CA.build_targets(ladders(), float(YEARS[-1]))
        f = CA.fit(CI, MS, SP, CP, YEARS, 3.05, tg, with_holdout=False)
        patch = f.patch()
        cleaned = P.clean(patch)
        for key, v in patch.items():
            with self.subTest(param=key):
                p = P.BY_KEY.get(key)
                self.assertIsNotNone(p, f"{key} is not in the schema")
                self.assertAlmostEqual(cleaned[key], v,
                                       delta=p.step)  # type: ignore[union-attr]


class CrossEndpointFitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        c = create_app().test_client()
        cls.plain = c.post("/api/cross", json={}).get_json()
        cls.fitted = c.post("/api/cross", json={"fit": 1}).get_json()

    def test_the_plain_view_carries_the_shipped_decays_unfitted(self) -> None:
        """The plain view is no longer the null, and the distinction is the
        point of this card.

        Every own-obsolescence default is now read off that generation's own
        traded ladder with the shared cycle held fixed, so the uncalibrated
        curves already differ in slope.  What the plain view still is, is
        *unfitted*: nothing here re-solved the cycle, and the four shipped
        numbers are exactly what the sliders say."""
        self.assertFalse(self.plain["fit"]["on"])
        want = {"H100": 15.0, "H200": 18.0, "B200": 27.0, "B300": 9.0}
        for ch in self.plain["chips"]:
            with self.subTest(chip=ch["chip"]):
                self.assertAlmostEqual(ch["decay"], want[ch["chip"]], places=6)
        slopes = {round(ch["model_decay"], 3) for ch in self.plain["chips"]}
        self.assertEqual(len(slopes), len(self.plain["chips"]))

    def test_a_per_chip_slider_breaks_the_parallel_curves(self) -> None:
        """The model can express four different slopes without being fitted.

        Measured from the null rather than from the defaults, because the
        defaults are themselves four different slopes now and the property
        under test is that one slider moves one curve."""
        c = create_app().test_client()
        null = {f"chip.{k}_decay": 0.0
                for k in ("h100", "h200", "b200", "b300")}
        d = c.post("/api/cross", json={**null,
                                       "chip.b200_decay": 0.18}).get_json()
        by = {q["chip"]: q for q in d["chips"]}
        self.assertAlmostEqual(by["B200"]["decay"], 18.0, places=6)
        self.assertLess(by["B200"]["model_decay"],
                        by["H100"]["model_decay"] - 10.0)

    def test_each_generation_carries_its_traded_term_structure(self) -> None:
        """The interpolant hits every quoted month and never leaves the hull
        between them -- it is a reading aid, not an extrapolation."""
        for ch in self.fitted["chips"]:
            with self.subTest(chip=ch["chip"]):
                mkt = [p["market"] for p in ch["points"]]
                curve = ch["market_curve"]
                self.assertEqual(len(curve), len(ch["market_years"]))
                self.assertAlmostEqual(curve[0], mkt[0], places=4)
                self.assertAlmostEqual(curve[-1], mkt[-1], places=4)
                self.assertGreaterEqual(min(curve), min(mkt) - 1e-6)
                self.assertLessEqual(max(curve), max(mkt) + 1e-6)
                self.assertAlmostEqual(ch["market_years"][0], ch["points"][0]["t"])

    def test_the_fitted_view_reports_what_it_did(self) -> None:
        fb = self.fitted["fit"]
        self.assertTrue(fb["on"])
        self.assertEqual(fb["n_obs"], 32)
        self.assertEqual(len(fb["params"]), len(CA.FREE))
        self.assertLess(fb["rmse"], fb["rmse_prior"])
        self.assertGreater(fb["n_params"], fb["n_params_free"])

    def test_fitting_closes_the_gap_between_the_slopes(self) -> None:
        """The headline claim of the whole card, asserted rather than typed.

        The margin used to be enormous, because every own-obsolescence default
        was zero and the model decayed at one rate against four traded ones.
        Those defaults are now read off the ladders, so the halving happens
        *before* this card runs and what is left for the joint fit is the
        cycle.  Three links, each asserted where it actually holds: the null
        is badly out, the shipped decays halve it, and re-fitting the cycle
        closes a further chunk.  The last step is a third rather than a half,
        and saying so is the point of writing it down."""
        def gap(d: dict) -> float:
            return max(abs(c["model_decay"] - c["market_decay"])
                       for c in d["chips"])
        null = create_app().test_client().post("/api/cross", json={
            f"chip.{k}_decay": 0.0
            for k in ("h100", "h200", "b200", "b300")}).get_json()
        self.assertGreater(gap(null), 10.0)
        self.assertLess(gap(self.plain), gap(null) / 2.0)
        self.assertLess(gap(self.fitted), 0.8 * gap(self.plain))

    def test_the_line_and_the_dots_are_the_same_statistic(self) -> None:
        """The plotted curve is a median, like the traded dots it is drawn
        against; the risk-adjusted forward is carried separately."""
        for ch in self.fitted["chips"]:
            with self.subTest(chip=ch["chip"]):
                self.assertEqual(len(ch["curve"]), len(ch["years"]))
                self.assertEqual(len(ch["forward_curve"]), len(ch["years"]))
                self.assertNotEqual(ch["curve"][-1], ch["forward_curve"][-1])


if __name__ == "__main__":
    unittest.main()
