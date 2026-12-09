r"""Invariants of the live board, and of the feed underneath it.

The feed tests matter more than they look.  Everything else in this project is
deterministic given a parameter vector; this is the one module whose behaviour
depends on a third party being up, so the properties worth pinning are the ones
about *failure*: that the committed snapshot is always the floor, that a dead
endpoint cannot make a request hang, and that ``POLYMARKET_LIVE=0`` means what
it says even when something explicitly asks to refresh.  None of these tests
touch the network -- the one that needs a failure manufactures one by pointing
the client at a host that cannot resolve.

The board tests are mostly identities about the two anchorings.  One is not: it
asserts that the model, with each generation's level pinned, still contains the
traded price for most of the board.  That is a calibration check wearing a
test's clothes, and it is deliberate.  If a default moves far enough that the
structure can no longer account for the only observable prices in this market,
it should fail here rather than on a call.
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

import numpy as np

from compute_markets import chips as CH
from compute_markets import implied as IM
from compute_markets import calibrate as CA
from server import feed, params as P, polymarket
from server.api import chip_specs, create_app
from server.engine import scenario

SNAPSHOT = polymarket.load()

_SAVED_ENV: dict[str, str | None] = {}


def setUpModule() -> None:
    """Pin the whole module to the committed snapshot.

    Not fastidiousness: ``create_app`` warms the feed, so without this the
    board tests would quietly become network tests -- flaky on a bad
    connection, and asserting against prices that change under them.  The
    tests that exercise the live path turn the switch back on for their own
    scope and mock the fetch, so no test here opens a socket.
    """
    _SAVED_ENV["POLYMARKET_LIVE"] = os.environ.get("POLYMARKET_LIVE")
    os.environ["POLYMARKET_LIVE"] = "0"
    # Belt and braces: if anything earlier in the suite ever warms the feed,
    # this module still starts from the file.
    feed._live = None
    feed._rev = 0
    feed._error = ""


def tearDownModule() -> None:
    old = _SAVED_ENV.get("POLYMARKET_LIVE")
    if old is None:
        os.environ.pop("POLYMARKET_LIVE", None)
    else:
        os.environ["POLYMARKET_LIVE"] = old


def board(**overrides: float) -> dict:
    """The board as the endpoint serves it, off the committed snapshot."""
    return create_app().test_client().post(
        "/api/markets", json=dict(overrides)).get_json()


def fitted(prior_weight: float = 1.0, **overrides: float) -> dict:
    """The board plus the calibration, off the committed snapshot."""
    return create_app().test_client().post(
        "/api/markets/calibrate",
        json={**overrides, "prior_weight": prior_weight}).get_json()


class FeedFallbackTest(unittest.TestCase):
    """What happens when the other end is not there."""

    def setUp(self) -> None:
        # The live path is reachable inside this class only, and every fetch in
        # it is mocked.
        self.live = mock.patch.dict(os.environ, {"POLYMARKET_LIVE": "1"})
        self.live.start()
        self.addCleanup(self.live.stop)
        self.addCleanup(self._settle)
        self._settle()
        # Each test starts from a feed with no live data and no history, so one
        # test's cool-off cannot decide another's outcome.
        feed._live = None
        feed._live_at = 0.0
        feed._rev = 0
        feed._error = ""
        feed._last_try = 0.0
        feed._worker = None

    @staticmethod
    def _settle() -> None:
        """Let any pull this test started finish before the next one resets.

        A worker that lands after the reset would otherwise hand the next test
        a feed it did not ask for, which is exactly the bug this guards.
        """
        w = feed._worker
        if w is not None:
            w.join(15.0)

    def test_the_snapshot_is_the_floor_before_anything_is_pulled(self) -> None:
        with mock.patch.dict(os.environ, {"POLYMARKET_LIVE": "0"}):
            st = feed.get()
        self.assertEqual(st.mode, "off")
        self.assertEqual(st.n_ladders, len(SNAPSHOT["ladders"]))

    def test_the_off_switch_is_not_overridable_by_a_forced_refresh(self) -> None:
        """The switch is a promise not to touch the network.  A refresh button
        that breaks it would make the promise worthless on a bad connection."""
        with mock.patch.dict(os.environ, {"POLYMARKET_LIVE": "0"}):
            with mock.patch.object(polymarket, "fetch") as fake:
                st = feed.get(block=True, force=True)
        fake.assert_not_called()
        self.assertFalse(st.live)
        self.assertEqual(st.n_ladders, len(SNAPSHOT["ladders"]))

    def test_a_failed_pull_still_returns_a_dated_board(self) -> None:
        with mock.patch.object(polymarket, "fetch",
                               side_effect=OSError("down")) as fake:
            st = feed.get(block=True, force=True, timeout=10.0)
        self.assertTrue(fake.called)
        self.assertEqual(st.mode, "snapshot")
        self.assertEqual(st.n_ladders, len(SNAPSHOT["ladders"]))
        self.assertIn("down", st.error)
        self.assertEqual(st.rev, 0)        # a failure must not bump the key

    def test_an_empty_response_counts_as_a_failure(self) -> None:
        """Zero ladders arriving with a 200 would read on screen as "the market
        closed" rather than as "the search returned nothing"."""
        with mock.patch.object(polymarket, "fetch",
                               return_value={"ladders": [], "extras": []}):
            st = feed.get(block=True, force=True, timeout=10.0)
        self.assertEqual(st.mode, "snapshot")
        self.assertEqual(st.n_ladders, len(SNAPSHOT["ladders"]))

    def test_a_good_pull_becomes_the_feed_and_bumps_the_cache_key(self) -> None:
        fake = {"ladders": SNAPSHOT["ladders"][:2], "extras": [],
                "fetched_utc": "2026-12-08T00:00:00+00:00",
                "as_of_date": "2026-12-08"}
        with mock.patch.object(polymarket, "fetch", return_value=fake):
            st = feed.get(block=True, force=True, timeout=10.0)
        self.assertEqual(st.mode, "live")
        self.assertEqual(st.rev, 1)
        self.assertEqual(st.n_ladders, 2)
        self.assertEqual(st.error, "")
        # Inside the TTL a second read must not go anywhere.
        with mock.patch.object(polymarket, "fetch") as again:
            self.assertEqual(feed.get().rev, 1)
        again.assert_not_called()

    def test_a_stale_feed_does_not_block_the_caller(self) -> None:
        """The normal path only *schedules* a refresh, so a slider drag never
        waits on an HTTP round trip."""
        done = []
        with mock.patch.object(polymarket, "fetch",
                               side_effect=OSError("slow")):
            st = feed.get()                       # not blocking
            done.append(st.mode)
        self.assertEqual(done, ["snapshot"])

    def test_a_failure_is_cooled_off_rather_than_retried_per_request(self) -> None:
        with mock.patch.object(polymarket, "fetch",
                               side_effect=OSError("down")) as fake:
            feed.get(block=True, force=True, timeout=10.0)
            calls = fake.call_count
            for _ in range(5):
                feed.get()                        # inside ATTEMPT_GAP
            if feed._worker is not None:
                feed._worker.join(10.0)
            self.assertEqual(fake.call_count, calls)


class AnchoringTest(unittest.TestCase):
    """The two comparisons, and why the pinned one is free."""

    def test_the_unpinned_level_uses_no_traded_price(self) -> None:
        """Rent multiple one: the fair value is this generation's own cost
        floor carried by the shared scarcity multiplier, and nothing else.  If
        a traded price leaked into it, the level comparison would be circular
        and the kappa measurement meaningless."""
        from compute_markets.lcoc import deflated_floor
        from server.api import chip_specs
        from server.engine import scenario, solve

        v = P.clean({})
        sc = scenario(v)
        res = solve(sc)
        years = res["years"]
        mult = CH.scarcity_multiplier_path(res["eq"]["price"], res["floor"])
        for chip in chip_specs(v):
            with self.subTest(chip=chip.name):
                ci_c = CH.chip_cost(sc.ci, chip, sc.ci.gpu_power_w)
                floor_c = deflated_floor(ci_c, years, sc.cp.deflation)
                anchor = float(floor_c[0] * mult[0])
                cv = CH.chip_curve(sc.ci, chip, sc.ci.gpu_power_w, years, mult,
                                   anchor, sc.sp, sc.cp.sharpe, sc.cp.deflation,
                                   decay=chip.decay)
                self.assertAlmostEqual(float(cv["kappa"]), 1.0, places=9)

    def test_pinning_a_level_is_exactly_a_scalar_multiple(self) -> None:
        """The view serves the pinned curve as the unpinned one times kappa
        rather than simulating twice.  That is only legitimate because the log
        recursion is affine with weights that sum to one, so this asserts the
        property the shortcut rests on."""
        from server.engine import scenario, solve

        v = P.clean({})
        sc = scenario(v)
        res = solve(sc)
        years = res["years"]
        mult = CH.scarcity_multiplier_path(res["eq"]["price"], res["floor"])
        chip = CH.Chip("B300", float(v["chip.b300_capex"]),
                       float(v["chip.b300_power"]), "2025", 0.0)
        base = CH.chip_curve(sc.ci, chip, sc.ci.gpu_power_w, years, mult, 5.0,
                             sc.sp, sc.cp.sharpe, sc.cp.deflation, decay=0.0)
        c = 1.7391
        up = CH.chip_curve(sc.ci, chip, sc.ci.gpu_power_w, years, mult, 5.0 * c,
                           sc.sp, sc.cp.sharpe, sc.cp.deflation, decay=0.0)
        np.testing.assert_allclose(np.asarray(up["paths"]),
                                   np.asarray(base["paths"]) * c, rtol=1e-10)
        np.testing.assert_allclose(np.asarray(up["forward"]),
                                   np.asarray(base["forward"]) * c, rtol=1e-9)


class BoardEndpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.d = board()

    def test_every_traded_contract_reaches_the_board(self) -> None:
        inside = [l for l in IM.from_snapshot(SNAPSHOT)
                  if l.t1 <= (self.d["horizon"] or 0)]
        self.assertEqual(self.d["summary"]["n_points"], len(inside))
        self.assertEqual(self.d["summary"]["n_points"],
                         sum(c["n_points"] for c in self.d["chips"]))
        self.assertEqual({c["chip"] for c in self.d["chips"]},
                         {l.chip for l in inside})
        self.assertEqual(self.d["feed"]["mode"], "off")

    def test_each_contract_carries_both_sides_and_its_own_ladder(self) -> None:
        for c in self.d["chips"]:
            for p in c["points"]:
                with self.subTest(chip=c["chip"], month=p["label"]):
                    n = p["n_rungs"]
                    self.assertEqual(len(p["strikes"]), n)
                    self.assertEqual(len(p["market_surv"]), n)
                    self.assertEqual(len(p["model_surv"]), n)
                    self.assertEqual(len(p["model_surv_pin"]), n)
                    self.assertLess(p["market_q25"], p["market_q75"])
                    self.assertLessEqual(p["market_bid"], p["market_ask"])
                    self.assertGreater(p["market"], 0.0)
                    self.assertGreater(p["model"], 0.0)
                    # The forward sits below the physical expectation at a
                    # positive market price of risk -- the premium, not an error.
                    self.assertLessEqual(p["forward"], p["model_q75"])

    def test_a_quoted_survival_function_is_non_increasing(self) -> None:
        for c in self.d["chips"]:
            for p in c["points"]:
                with self.subTest(chip=c["chip"], month=p["label"]):
                    self.assertTrue(
                        all(b <= a + 1e-12 for a, b in
                            zip(p["market_surv"], p["market_surv"][1:])))

    def test_pinning_hits_the_front_contract_and_scales_the_rest(self) -> None:
        for c in self.d["chips"]:
            with self.subTest(chip=c["chip"]):
                k = c["kappa_implied"]
                self.assertAlmostEqual(
                    k, c["anchor_market"] / c["anchor"], places=6)
                for p in c["points"]:
                    self.assertAlmostEqual(p["model_pin"], p["model"] * k,
                                           places=5)
                    self.assertAlmostEqual(p["forward_pin"], p["forward"] * k,
                                           places=5)

    def test_the_pinned_model_accounts_for_most_of_the_board(self) -> None:
        """Calibration check.  The level is pinned, so this is a statement
        about shape: the traded median has to land inside the model's own
        interquartile range for most contracts, or the structural curve is not
        tracking the only term structures there are to track."""
        pts = [p for c in self.d["chips"] for p in c["points"]]
        hit = sum(1 for p in pts if p["inside_pin"]) / len(pts)
        self.assertGreater(hit, 0.6, f"only {hit:.0%} of the board inside the IQR")
        self.assertLess(self.d["summary"]["rms_basis"], 20.0)

    def test_the_level_restriction_is_reported_rather_than_fitted_away(self) -> None:
        """kappa = 1 is a null hypothesis and the board's job is to say how
        badly it fails, not to absorb it.  If this ever starts passing, someone
        has quietly fitted four free parameters."""
        s = self.d["summary"]
        self.assertGreater(s["rms_level"], s["rms_basis"])
        self.assertGreater(s["kappa_spread"], 1.2)

    def test_a_cost_slider_moves_the_model_and_not_the_market(self) -> None:
        hit = board(**{"chip.b300_capex": 150_000})
        a = next(c for c in self.d["chips"] if c["chip"] == "B300")
        b = next(c for c in hit["chips"] if c["chip"] == "B300")
        self.assertGreater(b["lcoc"], a["lcoc"])
        self.assertGreater(b["anchor"], a["anchor"])
        self.assertLess(b["kappa_implied"], a["kappa_implied"])
        # The traded side is not a function of my parameters.
        self.assertAlmostEqual(b["anchor_market"], a["anchor_market"], places=6)
        for p, q in zip(a["points"], b["points"]):
            self.assertAlmostEqual(p["market"], q["market"], places=6)

    def test_own_obsolescence_is_the_slider_that_bends_one_curve(self) -> None:
        """The connection the whole cross-section rests on: raising one
        generation's own obsolescence steepens that generation's slope and
        nothing else's.

        The direction used to be enough on its own, because every default was
        zero and every traded curve decayed faster than the model.  The
        defaults are now read off the ladders, so the test is the mechanism
        rather than the sign of a gap that has been closed."""
        hit = board(**{"chip.h100_decay": 0.30})
        for c in self.d["chips"]:
            g = next(q for q in hit["chips"] if q["chip"] == c["chip"])
            with self.subTest(chip=c["chip"]):
                if c["chip"] == "H100":
                    self.assertLess(g["model_decay"], c["model_decay"] - 5.0)
                else:
                    self.assertAlmostEqual(g["model_decay"], c["model_decay"],
                                           places=6)

    def test_the_defaults_are_the_decays_their_own_ladders_imply(self) -> None:
        """The four own-obsolescence defaults are a conditional fit, and this
        is what conditional means: with the shared cycle held where it is, no
        other value of that generation's decay fits its own eight traded months
        better.  Perturbing one in either direction has to make that
        generation's basis worse, or the shipped number is not the optimum it
        claims to be.

        The step is 3 pp rather than one, because the slider's own step is 1 pp
        and the likelihood is flat enough near the optimum -- the H100's
        especially -- that a single step is inside the noise.  That flatness is
        itself reported on the panel.
        """
        v = P.clean({})
        for chip in ("h100", "h200", "b200", "b300"):
            here = v[f"chip.{chip}_decay"]
            base = next(c for c in self.d["chips"]
                        if c["chip"] == chip.upper())["rms_basis"]
            for step in (-0.03, 0.03):
                with self.subTest(chip=chip, step=step):
                    off = board(**{f"chip.{chip}_decay": here + step})
                    worse = next(c for c in off["chips"]
                                 if c["chip"] == chip.upper())["rms_basis"]
                    self.assertGreater(worse, base)

    def test_the_curve_is_more_convex_than_the_market_and_says_so(self) -> None:
        """What the own-decay parameter cannot absorb, and the reason the
        defaults are set on the level basis rather than on the slope.

        A decay is a log-linear tilt, so it can move a curve's average slope
        but not its curvature.  With the level basis minimised on every
        contract, the model's fitted slope *overshoots* the market's on the two
        older generations -- the curve falls too steeply early and flattens too
        much late, which is the scarcity hump at the build lag.  That residual
        is a statement about the functional form and it belongs in a test, not
        in a footnote, so that closing it later is visible as a change.
        """
        by = {c["chip"]: c for c in self.d["chips"]}
        for name in ("H100", "H200"):
            with self.subTest(chip=name):
                self.assertLess(by[name]["model_decay"],
                                by[name]["market_decay"] - 2.0)
        # And on the two newer ones the same objective lands on the slope
        # anyway, which is why the disagreement is about curvature and not
        # about the level of decay.
        for name in ("B200", "B300"):
            with self.subTest(chip=name):
                self.assertLess(abs(by[name]["model_decay"]
                                    - by[name]["market_decay"]), 2.0)

    def test_the_decay_rate_does_not_rest_on_the_thinnest_quote(self) -> None:
        """The generational decay rate is one of the two findings this screen
        reports, and the far contract is the thinnest quote on the board.  The
        reported number is a weighted slope over every traded month; the
        two-point version is carried beside it so the two can be reconciled
        rather than quietly differ.  A given error in that last quote has to
        move the reported slope by less than it moves the two-point
        estimate -- which is the whole reason for fitting rather than
        differencing."""
        from compute_markets import chips as CH

        for c in self.d["chips"]:
            with self.subTest(chip=c["chip"]):
                pts = c["points"]
                t = np.array([p["t"] for p in pts])
                v = np.array([p["market"] for p in pts])
                w = np.array([
                    1.0 / max((p["market_ask"] - p["market_bid"]) / p["market"],
                              0.005) ** 2 for p in pts])
                self.assertAlmostEqual(c["market_decay"],
                                       CH.decay_slope(t, v, w), places=4)
                # Move the thinnest quote on the board by a tenth and see
                # which estimator follows it.
                shifted = v.copy()
                shifted[-1] *= 1.10
                slope = abs(CH.decay_slope(t, shifted, w)
                            - CH.decay_slope(t, v, w))
                ends = abs(CH.log_decay(shifted[0], shifted[-1], t[-1] - t[0])
                           - CH.log_decay(v[0], v[-1], t[-1] - t[0]))
                self.assertLess(slope, ends)

    def test_the_cost_side_inversions_round_trip(self) -> None:
        """The implied capex and the implied utilisation are inversions of the
        same levelised cost, so each has to reproduce the target it was asked
        for -- and reproduce the slider when the target is the model's own
        cost."""
        from compute_markets.lcoc import lcoc

        v = P.clean({})
        sc = scenario(v)
        for chip in chip_specs(v):
            with self.subTest(chip=chip.name):
                cc = CH.chip_cost(sc.ci, chip, sc.ci.gpu_power_w)
                here = lcoc(cc)
                # Feed each inversion the cost the model already has: it must
                # hand back the input it was built from.
                self.assertAlmostEqual(
                    CH.implied_capex(sc.ci, chip, sc.ci.gpu_power_w, here),
                    chip.capex, places=4)
                self.assertAlmostEqual(
                    CH.implied_utilisation(sc.ci, chip, sc.ci.gpu_power_w,
                                           here),
                    sc.ci.utilisation, places=9)
                # And a target under the energy floor has no answer at all,
                # because energy is burned whether or not the hour is sold.
                self.assertTrue(np.isnan(CH.implied_utilisation(
                    sc.ci, chip, sc.ci.gpu_power_w, 0.001)))

    def test_the_board_reports_the_cost_target_it_inverted(self) -> None:
        """Each generation's cost target is its traded front month over the
        *shared* scarcity multiplier, which is exactly the levelised cost that
        would put its rent multiple at one."""
        cs = self.d["cost_side"]
        self.assertEqual({r["chip"] for r in cs["rows"]},
                         {c["chip"] for c in self.d["chips"]})
        for r in cs["rows"]:
            with self.subTest(chip=r["chip"]):
                c = next(c for c in self.d["chips"] if c["chip"] == r["chip"])
                # kappa = front / (LCOC * m0) and target = front / m0, so
                # target / LCOC is kappa to floating point.
                self.assertAlmostEqual(r["target"] / r["lcoc"],
                                       c["kappa_implied"], places=4)

    def test_structural_parameters_cannot_move_the_rent_spread(self) -> None:
        """The headline identification result, as a test.

        ``kappa_c`` is the traded front month over ``LCOC_c(0) * m(0)`` and
        ``m`` is shared across generations, so a parameter that enters only
        through ``m`` cancels out of the *ratio* of two rent multiples
        exactly.  That is the whole supply-and-demand layer and the cost
        deflation with it: the cross-section can tell this model its cycle is
        wrong and cannot tell it anything at all about the spread.  If this
        ever fails, the claim on the tab is no longer true and the copy has to
        change with it.
        """
        base = self.d["summary"]["kappa_spread"]
        self.assertIsNotNone(base)
        for over in ({"cost.deflation": 0.10},
                     {"struct.demand_cagr": 0.20},
                     {"struct.demand_growth_halflife": 0.5},
                     {"struct.build_lag_months": 6},
                     {"struct.util_threshold": 0.70},
                     {"struct.scarcity_beta": 2.5}):
            with self.subTest(**over):
                self.assertAlmostEqual(
                    board(**over)["summary"]["kappa_spread"], base, places=5)

    def test_billable_utilisation_barely_moves_the_rent_spread(self) -> None:
        """Utilisation is the one the screen is asked about most, and it is the
        one case that is *near* rather than exactly unidentified.

        Only energy is independent of how many hours get sold, so lowering
        utilisation lifts the three stacks by slightly different factors and
        the spread does move -- by a fraction of a per cent.  The number is
        worth pinning rather than rounding away, because it is the honest
        width of the claim: halving utilisation is a 3 pp move in the rent
        spread's third decimal place, against the 1.9x it would have to
        explain.
        """
        base = self.d["summary"]["kappa_spread"]
        moved = board(**{"cost.utilisation": 0.45})["summary"]["kappa_spread"]
        self.assertNotAlmostEqual(moved, base, places=5)
        self.assertLess(abs(moved / base - 1.0), 0.01)

    def test_lower_utilisation_fixes_the_level_and_not_the_shape(self) -> None:
        """The hypothesis this panel exists to test, stated as three facts.

        Halving billable utilisation nearly halves the level error, because a
        fixed annual charge spread over half as many sold hours is close to
        twice the cost per hour and the traded board sits well above the
        modelled floor.  It does *not* fix the term structure -- it makes it
        worse, because the floor feeds the equilibrium and a dearer floor bends
        the scarcity multiplier the wrong way.  And it barely touches the
        spread of rent multiples across generations, which is the thing the
        level error actually consists of.

        Three directions rather than one tolerance, because "a lower
        utilisation rate is what we are missing" is a claim that can be right
        about the level and wrong about everything else, and this is where that
        gets settled.
        """
        lo = board(**{"cost.utilisation": 0.45})
        here, there = self.d["summary"], lo["summary"]
        # The level: a real improvement, and the reason the story is tempting.
        self.assertLess(there["rms_level"], 0.85 * here["rms_level"])
        # The shape: no improvement at all.
        self.assertGreater(there["rms_basis"], here["rms_basis"])
        # The spread: untouched for practical purposes, so the cross-section
        # cannot choose between idle silicon and scarcity rent.
        self.assertLess(
            abs(there["kappa_spread"] / here["kappa_spread"] - 1.0), 0.01)

    def test_the_feed_declares_its_own_provenance(self) -> None:
        """A live number with no timestamp on it is worth less than a dated
        one, so every board says which it is."""
        f = self.d["feed"]
        self.assertEqual(f["mode"], "off")
        self.assertFalse(f["live"])
        self.assertFalse(f["enabled"])
        self.assertIsNone(f["age_s"])
        self.assertEqual(f["as_of"], SNAPSHOT["as_of_date"])
        self.assertEqual(f["snapshot_as_of"], SNAPSHOT["as_of_date"])
        self.assertGreater(f["n_ladders"], 0)


class CalibrationTest(unittest.TestCase):
    """The fit to the traded board, and the honesty of its own report card."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.d = fitted(1.0)
        cls.ft = cls.d["fit"]

    def test_the_plain_board_carries_no_calibration(self) -> None:
        """``/api/markets`` is polled on a heartbeat and must not pay for a
        four-parameter search; the fit only exists when it is asked for."""
        self.assertNotIn("fit", board())
        self.assertTrue(self.ft["on"])

    def test_the_fit_beats_the_assumptions_it_started_from(self) -> None:
        """Not a tautology worth skipping: the search is penalised towards the
        priors, so a fit can legitimately end up near where it started.  What
        it cannot do is end up *worse*, and a fit that does is a broken
        objective rather than a surprising market."""
        self.assertLessEqual(self.ft["rmse"], self.ft["rmse_prior"] + 1e-6)
        self.assertLessEqual(self.ft["rmse"],
                             self.ft["rmse_uncalibrated"] + 1e-6)
        self.assertGreater(self.ft["n_obs"], 20)

    def test_every_searched_parameter_reports_both_widths(self) -> None:
        """A fitted number whose posterior is as wide as its prior was assumed,
        not measured.  The screen says which, so the payload has to carry
        both -- and a posterior wider than the prior would mean the curvature
        came out the wrong sign."""
        self.assertEqual(len(self.ft["params"]), len(CA.FREE))
        for q in self.ft["params"]:
            with self.subTest(param=q["key"]):
                self.assertGreater(q["prior_sd"], 0.0)
                self.assertGreater(q["post_sd"], 0.0)
                self.assertLessEqual(q["post_sd"], q["prior_sd"] + 1e-9)

    def test_the_fitted_board_is_the_patch_applied(self) -> None:
        """The second board in the payload has to be reproducible from the
        patch the fit publishes, or the picture and the numbers are two
        different models."""
        again = board(**self.ft["patch"])
        self.assertAlmostEqual(again["summary"]["rms_basis"],
                               self.ft["fitted"]["summary"]["rms_basis"],
                               places=6)
        for c in self.ft["fitted"]["chips"]:
            g = next(q for q in again["chips"] if q["chip"] == c["chip"])
            with self.subTest(chip=c["chip"]):
                self.assertAlmostEqual(c["rms_basis"], g["rms_basis"],
                                       places=6)
                self.assertAlmostEqual(c["model_decay"], g["model_decay"],
                                       places=6)

    def test_the_holdout_contracts_are_the_ones_never_searched(self) -> None:
        """The whole point of the held-out error is that those contracts are
        out of the objective.  They are the back month of each generation,
        which is also the thinnest quote on the board -- so a structural fit
        beating an unrestricted line there would be worth something, and the
        test exists to stop that claim being made by accident."""
        h = self.ft["holdout"]
        self.assertIsNotNone(h)
        self.assertEqual(h["n"], len(h["contracts"]))
        self.assertEqual(h["n"], len(self.d["chips"]))
        self.assertGreater(h["error"], 0.0)
        self.assertGreater(h["error_free"], 0.0)

    def test_dropping_the_priors_moves_the_fit_further(self) -> None:
        """The prior weight is the only knob on this panel, and it has to do
        what the label says: less penalty, a closer fit to the board and a
        longer walk from the sliders."""
        loose = fitted(0.0)["fit"]
        # The objective is weighted by each book's own width, and chi2 is that
        # objective; rmse is reported unweighted and a pure fit is free to
        # trade a little of it for a thin contract it can now reach.  Testing
        # rmse here would be testing the wrong number, which is exactly the
        # mistake the panel's own copy has to avoid making out loud.
        self.assertLessEqual(loose["chi2"], self.ft["chi2"] + 1e-6)
        far = sum(abs(q["value"] - q["prior"]) / q["prior_sd"]
                  for q in loose["params"])
        near = sum(abs(q["value"] - q["prior"]) / q["prior_sd"]
                   for q in self.ft["params"])
        self.assertGreaterEqual(far, near - 1e-9)

    def test_the_fit_cannot_see_the_cost_side(self) -> None:
        """The companion to the board-level identification test.  Every level
        and every obsolescence rate is profiled out per generation, so the
        rent spread is the same after calibration as before it -- the search
        has no instrument for it at all."""
        after = board(**self.ft["patch"])["summary"]["kappa_spread"]
        self.assertAlmostEqual(after, self.d["summary"]["kappa_spread"],
                               places=5)


if __name__ == "__main__":
    unittest.main()
