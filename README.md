# Compute Markets — a structural pricing stack

An interactive pricing dashboard for **compute capacity as a tradeable asset**,
built for the DRW *Quantitative Researcher — Compute Markets* role.

Spot indices for compute exist, listed futures are in development, and bilateral
forwards and structured deals are already being negotiated. What is missing is
the ability to price the underlying risk. This builds that, from first
principles, in nine tabs — and exposes every assumption on a slider.

```bash
./run.sh                 # http://127.0.0.1:8060
PORT=9000 ./run.sh       # different port
```

## Why not "spot plus carry"

A GPU-hour is **not storable**. An unsold hour is destroyed, not inventoried, so
the cash-and-carry argument that pins a commodity forward to spot is simply
unavailable. Quoting a compute forward as spot plus carry is not a
simplification — it is a category error.

What replaces it is production economics, in one direction:

| Layer | Module | Produces |
|---|---|---|
| Cost floor | `lcoc.py` | What a GPU-hour costs to make — checkable against invoices |
| Equilibrium | `structure.py` | Where it clears above that floor, and the capacity cycle |
| Spot dynamics | `spot.py` | The distribution around the clearing path |
| Forward curve | `curve.py` | The quote: expectation, risk premium, production bounds |
| Structured | `structured.py` | Take-or-pay volume flex as a swing option (LSMC) |
| Credit | `credit.py` | CVA with wrong-way risk, priced pathwise |
| Reservation quote | `quote.py` | Two-sided quote, charge by charge |
| Model risk | `uq.py` | How much of the number is actually known |

Nothing downstream invents a price level that the layer above it cannot account
for. That constraint is the whole design.

## What it finds, at calibrated settings

Every default is now a number taken from published evidence, or derived from
numbers that are — see **[notes/calibration.md](notes/calibration.md)** for the
parameter-by-parameter record, the sources and the four honesty tiers
(measured / derived / fitted / judgement). Spot is Silicon Data's H100 index at
**$3.04 on 30 November 2026**.

- **A $3.05 GPU-hour is 55% production cost and 45% scarcity rent.** Levelised
  cost is **$1.68/hr**, of which 70% is accelerator capital recovery and only
  **3% is energy**. Cash cost is $0.24 — a 7× gap, and that gap is the price at
  which capacity actually switches off.
- **The supply-chain ceiling is the most consequential number in the model.**
  Hold everything else and move HBM/CoWoS-limited additions alone: at 8 M
  GPU/yr the three-year price is **$4.63**, at 14 it is **$2.15**, at 30 it is
  **$1.20**. Allocation is worth more to this curve than any demand forecast.
- **At the calibrated parameters the capacity cycle is *not* the story.** The
  supply ceiling binds before the investment response does, utilisation never
  leaves 0.92–0.94, and the curve's shape is **cost deflation at 30%/yr**
  (Epoch AI's measured performance-per-dollar trend). Zero the investment
  response and prices get *worse*, not flatter — $5.87 at three years — because
  nothing then absorbs 42%/yr demand growth. This reverses the finding the
  uncalibrated model gave, and the slider shows why.
- **Demand growth is identified off the supply side, not off a forecast.**
  Published forecasts span 2.4× to 30× a year. The model instead uses net
  supply growth (6.5/11.0 − 0.18 = 0.41/yr) plus one price fact — the rental
  index has been range-bound for two and a half years — so demand must be
  growing at about that rate. An equilibrium restriction, not a view.
- **The independence assumption understates CVA by 82%.** Selling compute
  forward to a venture-funded buyer is wrong-way risk (1.82×) — default becomes
  more likely exactly where the claim is largest. Buying it from them is
  *right-way* (0.79×): same counterparty, same notional, a materially smaller
  charge, and an asymmetric bid-offer as a direct consequence.
- **Almost all of a structured deal's value is flexibility.** With the strike
  defaulted to the money, extrinsic value is **93%** of a 12-period take-or-pay
  with a 1.3× draw band.
- **Past one year, most of the uncertainty is not market risk.** Parameter
  uncertainty is 1% of total variance at three months, 25% at one year and
  **70% at three years**. Demand growth (46%) and capacity additions (42%)
  account for **88%** of the variance in a one-year strip price, R² = 0.97.
- **The two-sided spread is wide — 39% of mid — and that is the finding.** Bid
  $2.11 / mid $2.57 / offer $3.11. The model is saying this risk is close to
  unquotable two-sided at size, which is the economic argument for structured
  and credit-linked deals rather than market-making.
- **The curve now respects its own production bounds.** The self-build ceiling
  no longer binds at the front, because a buyer faces the same ~18-month
  facility build the operator does: there is nothing to build into for six
  quarters, so the ceiling is infinite there by construction.

### One thing to own rather than hide

- **The one-year forward sits at the tight end of the only comparable.** The
  model says $2.54 against $3.05 spot, a 17% discount; vendor benchmarks put
  1-year reserved contracts 20–50% below on-demand, and SemiAnalysis's reserved
  index was $2.35 in March 2026. Either the risk premium is too small, or a
  reserved rate is not a forward — it bundles availability and a service level,
  and should trade below one. The dashboard does not choose.

## Interactivity

- **65 parameters, each declared once and shared across tabs.** Move the
  accelerator capex slider on *Cost floor* and the cost floor, clearing price,
  forward curve, swing value, CVA and quoted spread all move, because they are
  all downstream of that number.
- **Every parameter is a slider *and* a number box**, synced by a clientside
  callback — a drag costs one model evaluation and no sync round-trip.
- **Measured latency, printed on each panel.** Warm recompute times:

  | Panel | ms | Update |
  |---|---|---|
  | Forward curve | 18 | on drag |
  | Supply & scarcity | 33 | on drag |
  | Model risk | 35 | on drag (ensemble cached) |
  | Cost floor | 36 | on drag |
  | Spot dynamics | 36 | on drag |
  | Reservation quote | 70 | on drag (ensemble cached) |
  | Credit | 124 | on drag |
  | Structured deal | 244 | on release |

- **Common random numbers.** Monte Carlo variates are drawn once and cached, so
  changing a parameter moves the output only through the model, not through
  fresh sampling error. Curves *slide* instead of jittering, and a
  finite-difference sensitivity is meaningful at a small bump.

What made it fast, in order of effect: caching the variate blocks separately
from the model solve; batching the equilibrium solver over scenarios (10×);
capping the swing volume lattice at reachable volume (20×, and it was a
correctness bug too); memoising the nested Monte Carlo on the market scenario
only, so desk-policy sliders are cache hits.

## Tests

55 invariant tests, mostly identities where the right answer is known
independently of the model:

```bash
python -m unittest discover -s tests -t .
```

Two of them caught real bugs:

- **Zero-flex swing must reproduce the forward exactly.** It did not — a
  uniform volume grid with linear interpolation was destroying 40% of the
  contract value, because the per-period offtake does not land on a grid node
  and twelve interpolations of a kinked value function bleed value downward.
  Fixed by making the grid and the decision set share a quantum, so the
  continuation lookup is an index shift with no interpolation. A 1.34%
  residual survived that fix and was recorded as Longstaff–Schwartz in-sample
  bias — wrongly, since a constant offset is also resolution-independent.
  Recalibrating the delivery window moved it, which gave it away: the swing
  value was discounted to the first decision date while its benchmarks were
  discounted to time zero, so the ratio was exactly e^(r·t₁). With the stub
  discount applied, **the zero-flex contract reproduces its closed-form value
  to 9×10⁻¹⁵ at every lattice resolution**, and the test is now an equality
  rather than a 2% tolerance. The loose tolerance is what let it live.
- **Exact OU transition must reproduce the stationary variance.** An Euler step
  misstates it by several percent at monthly steps — a bias that lands in every
  forward quote in the same direction, for no saving.

## Layout

```
app.py                  Dash entry point
compute_markets/        the models — no UI imports
  rng.py                cached common random numbers
  lcoc.py structure.py spot.py curve.py
  structured.py credit.py quote.py uq.py
dashboard/
  params.py             all 65 parameters, declared once
  controls.py           linked slider + box, clientside sync
  engine.py             memoised solve + nested MC
  theme.py ui.py        validated palette, plotly template
  tabs/                 one module per tab
tests/test_models.py    55 invariant tests
notes/modeling-notes.md talking points per model
notes/calibration.md    every default, its source and its honesty tier
```

`compute_markets/` has no dependency on `dashboard/` and is usable as a library.

## Known limitations

Stated here rather than discovered in review; each tab also carries its own
"assumptions and where they bite" block.

- **No calibration to observed data.** Parameters are judgement with explicit
  priors. The *Model risk* tab quantifies the cost of that; it does not remove it.
- **One risk-neutral shape, not an implied one.** With no liquid compute
  options, the measure change fixes the drift to the curve and takes the
  distribution's shape from the physical model. Nothing observable pins that
  shape — which matters most for the swing, since optionality is priced off
  shape rather than mean.
- **Obsolescence and cost deflation overlap.** Both express the frontier moving.
  Defaults avoid gross double-counting; the split is a judgement call.
- **Quote charges are added independently.** The same adverse scenario drives
  the credit and risk charges simultaneously, so the sum double-counts part of
  the tail. A joint tail measure would come out somewhat below it.
- **Margin period of risk is not modelled** in the collateralised CVA, so the
  mitigation shown is optimistic.
- **UQ priors are a sensitivity budget, not a posterior.** No likelihood is
  involved, parameters are drawn independently when they are not, and a genuine
  regime break sits outside every prior range.
