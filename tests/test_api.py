r"""Invariants of the HTTP layer.

These are deliberately not "does the endpoint return 200" tests.  The serving
layer has exactly one job -- hand the model's numbers to the browser unchanged
-- so what is worth asserting is that it does not quietly alter them, and that
the front end cannot be served a payload the model would disagree with.

The modelling invariants themselves live in ``test_models.py``.
"""

from __future__ import annotations

import math
import unittest

import numpy as np

from compute_markets.curve import strip_price
from server import params as P
from server.api import create_app
from server.engine import scenario, solve


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = create_app().test_client()

    def post(self, route: str, body: dict | None = None) -> dict:
        r = self.client.post(route, json=body or {})
        self.assertEqual(r.status_code, 200, route)
        return r.get_json()

    # ------------------------------------------------------------- schema
    def test_schema_covers_every_model_field(self) -> None:
        """Every dataclass field the engine builds must have a declared control.

        Without this a parameter added to a model silently takes its dataclass
        default forever, because nothing in the UI can reach it and nothing in
        the request body names it.
        """
        sc = scenario(P.DEFAULTS)
        for prefix, obj in (("cost", sc.ci), ("struct", sc.ms), ("spot", sc.sp),
                            ("curve", sc.cp)):
            for f in obj.__dataclass_fields__:
                self.assertIn(f"{prefix}.{f}", P.BY_KEY,
                              f"{prefix}.{f} has no control declared")

    def test_defaults_round_trip(self) -> None:
        """Cleaning the defaults must not move them off their own values."""
        cleaned = P.clean({})
        for k, v in P.DEFAULTS.items():
            self.assertAlmostEqual(cleaned[k], v, places=9, msg=k)

    def test_clean_clips_and_rounds(self) -> None:
        v = P.clean({"cost.utilisation": 99.0, "spot.kappa": -5.0,
                     "curve.sharpe": 0.3141592653})
        self.assertEqual(v["cost.utilisation"], P.BY_KEY["cost.utilisation"].hi)
        self.assertEqual(v["spot.kappa"], P.BY_KEY["spot.kappa"].lo)
        # Snapped to the declared step, which is what makes the solve cache hit.
        self.assertAlmostEqual(v["curve.sharpe"], 0.30, places=9)

    def test_unknown_keys_are_ignored(self) -> None:
        self.assertEqual(P.clean({"not.a.parameter": 3.0}), P.clean({}))

    # --------------------------------------------------------------- core
    def test_core_matches_the_model_exactly(self) -> None:
        """The API must not round or re-derive anything the model produced."""
        d = self.post("/api/core")
        res = solve(scenario(P.DEFAULTS))
        self.assertAlmostEqual(d["cost"]["lcoc"], res["lcoc"], places=5)
        self.assertAlmostEqual(d["head"]["f_1y"],
                               float(res["curve"]["forward"][12]), places=5)
        mid = strip_price(res["years"], res["curve"]["forward"], 0.25, 1.25)
        self.assertAlmostEqual(d["strip"]["mid"], mid, places=5)

    def test_infinities_serialise_as_null(self) -> None:
        """The self-build ceiling is infinite before the buyer could build.

        JSON has no infinity, and a front end that charted ``Infinity`` would
        collapse every other series into a flat line at the bottom of the
        panel.  They have to arrive as nulls and be skipped.
        """
        d = self.post("/api/core")
        ceiling = d["curve"]["self_build"]
        self.assertIsNone(ceiling[0])
        self.assertTrue(any(v is not None for v in ceiling))
        for v in ceiling:
            self.assertFalse(v is not None and not math.isfinite(v))

    def test_every_series_has_one_point_per_month(self) -> None:
        d = self.post("/api/core")
        n = len(d["years"])
        for group in ("curve", "bands", "eq"):
            for name, series in d[group].items():
                self.assertEqual(len(series), n, f"{group}.{name}")

    # -------------------------------------------------------------- quote
    def test_quote_sheet_adds_up(self) -> None:
        """Bid and offer must be the mid plus or minus the charges shown.

        The sheet is the artefact that gets defended internally, so a
        component that is charted but not summed -- or summed but not charted
        -- is the one failure mode that matters here.
        """
        d = self.post("/api/quote")
        q = d["quote"]
        self.assertAlmostEqual(q["offer"],
                               q["mid"] + sum(p["offer"] for p in q["parts"]),
                               places=4)
        self.assertAlmostEqual(q["bid"],
                               q["mid"] - sum(p["bid"] for p in q["parts"]),
                               places=4)
        self.assertAlmostEqual(q["spread"], q["offer"] - q["bid"], places=6)

    def test_selling_forward_is_wrong_way_and_buying_is_right_way(self) -> None:
        d = self.post("/api/quote")["credit"]
        self.assertGreater(d["ratio"], 1.0)       # sell: exposure when prices fall
        self.assertLess(d["ratio_buy"], 1.0)      # buy: the opposite corner
        self.assertGreater(d["cva_sell"], d["cva_ind"])

    def test_zero_elasticity_reproduces_the_independence_charge(self) -> None:
        """b = 0 is the textbook independent-default CVA.

        Not to machine precision: the idiosyncratic credit frailty still varies
        path by path, so the pathwise and factorised charges differ by Monte
        Carlo error at this path count.  The point of the test is that the
        *structural* correlation is gone -- a residual under a percent rather
        than the 82% the calibrated elasticity produces.
        """
        d = self.post("/api/quote", {"credit.wrong_way": 0.0})["credit"]
        self.assertAlmostEqual(d["ratio"], 1.0, delta=0.03)

    # --------------------------------------------------------- structured
    def test_zero_flex_contract_has_no_optionality(self) -> None:
        """Cap the per-period draw at the take-or-pay minimum and the contract
        is a forward: there is exactly one feasible schedule left."""
        d = self.post("/api/structured",
                      {"swing.q_max": 0.70, "swing.q_min": 0.0,
                       "swing.total_min": 0.70, "swing.total_max": 0.70})
        self.assertAlmostEqual(d["optionality"], 0.0, places=6)
        self.assertAlmostEqual(d["swing"], d["intrinsic"], places=6)

    def test_flexibility_is_monotone(self) -> None:
        d = self.post("/api/structured")
        vals = [v for v in d["flex"]["value"] if v is not None]
        self.assertTrue(all(b >= a - 1e-6 for a, b in zip(vals, vals[1:])),
                        "granting more flexibility cannot lower the value")

    # --------------------------------------------------------------- risk
    def test_variance_shares_are_shares(self) -> None:
        d = self.post("/api/risk")
        share = np.array([v for v in d["variance"]["share"] if v is not None])
        self.assertTrue(((share >= -1e-9) & (share <= 100 + 1e-9)).all())
        # Parameter uncertainty grows with tenor: it is the whole argument.
        self.assertLess(d["share_at"]["3m"], d["share_at"]["1y"])
        self.assertLess(d["share_at"]["1y"], d["share_at"]["3y"])

    def test_wider_priors_mean_a_bigger_reserve(self) -> None:
        narrow = self.post("/api/risk", {"uq.prior_width": 0.5})["reserve"]
        wide = self.post("/api/risk", {"uq.prior_width": 2.0})["reserve"]
        self.assertGreater(wide["sd"], narrow["sd"])

    # --------------------------------------------------------------- shell
    def test_api_404s_are_not_swallowed_by_the_spa_fallback(self) -> None:
        """Any path falls back to the bundle so client routing works -- but an
        unknown *API* path must still fail loudly rather than return HTML."""
        self.assertEqual(self.client.post("/api/nope").status_code, 405)


if __name__ == "__main__":
    unittest.main()
