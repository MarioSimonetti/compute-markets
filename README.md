# Compute Markets — a structural pricing stack

Pricing infrastructure for **compute capacity as a tradeable asset**: cost floor
to two-sided reservation quote, with every assumption on a slider and labelled
by how much evidence stands behind it.

```bash
./run.sh                 # builds the front end once, then http://127.0.0.1:8060
PORT=9000 ./run.sh       # different port
```

Python owns every number. The browser owns layout and drawing, and **computes
nothing** — it posts the parameter vector to a JSON API and renders what comes
back. One implementation of each formula, covered by the test suite.

```
compute_markets/   the models — NumPy/SciPy, no web import, usable as a library
server/            Flask: the parameter schema, seven JSON endpoints, the bundle
web/               React + TypeScript, hand-rolled SVG charts, no chart library
data/              a dated snapshot of the one traded market, committed
tests/             136 invariant tests, on the models and the serving layer
notes/             calibration record, modelling notes, the 40-minute talk track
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
| Implied | `implied.py` | What the one traded market says, and where it disagrees |
| Cross-section | `chips.py` | Four generations, four obsolescence rates, one cycle |
| Calibration | `calibrate.py` | The parameters the traded curve implies, and what it pinned |
| Monte Carlo | `montecarlo.py` | Standalone GBM simulated and checked against its closed form |
| Annex | `annex.py` | The cover-letter framework, standalone: anchors, Schwartz-Smith with obsolescence, Bayesian curve, decomposed quote, wrong-way CVA |

Nothing downstream invents a price level that the layer above it cannot account
for. That constraint is the whole design.

## Four tabs

The dashboard is a terminal, not a deck: pure black ground, amber default text,
white reserved for the numbers you are actually reading, cyan for field labels,
navy bars for panel headers, monospace throughout, and 1px rules instead of
gutters. Density is the point — one claim per *panel*, the objections collapsed
under each one rather than printed over it.

1. **Markets** — the live board, and the only screen on which a price I did
   not make sets the terms. Thirty-two cash-settled Polymarket contracts across
   four accelerator generations, pulled off the book on a 90-second TTL, each
   one a ladder of digitals and therefore a *distribution* rather than a quote.
   Every contract is shown against the model's own fair value, twice: with each
   generation's level pinned to its front month, which tests the **shape** a
   forward curve has to get right, and with nothing pinned at all — rent
   multiple one, no traded price anywhere in the calculation — which tests the
   **level** and is rejected. Both readings are below under *What it finds*.
   The feed never blocks a render and falls back to the committed snapshot the
   moment the network does; `POLYMARKET_LIVE=0` pins it to the file. The last
   panel on the tab calibrates the model *to* the board — four shared
   structural parameters searched under Gaussian priors, every level and
   obsolescence rate profiled out — and then inverts the traded levels for the
   capex and the billable utilisation that would each explain them without any
   scarcity rent at all.
2. **Monte Carlo** — a standalone modelling exhibit, independent of the pricing
   stack: geometric Brownian motion simulated by exact log-steps, a table that
   puts each Monte Carlo statistic beside its closed-form lognormal value and
   reports the gap in standard errors, then the equations with a bullet for
   every parameter (role, what it measures, effect of raising or lowering it),
   the assumptions and the pitfalls. Its seven inputs (`mc.*`) are read by
   nothing else.
3. **Annex** — the framework proposed in the application letter, productionised and
   standing on its own: the full-cost anchor and cash-cost floor of equation (1), the
   performance-parity cap, Schwartz-Smith dynamics times an explicit obsolescence
   factor, the closed-form forward with a Bayesian band in which *structure is the
   prior and the market is the likelihood*, a reservation quote whose width splits
   into unhedgeable risk and model ignorance, and the wrong-way CVA. Illustrative
   parameters and synthetic evidence throughout; its inputs (`annex.*`) are read by
   nothing else.
4. **Forward curve** — the pricing stack end to end, in reading order, with a
   jump bar across the top rather than four separate screens:
   - *Thesis* — what a $3.05 GPU-hour is made of, the chain from invoice line
     to quote, and the one comparative static that beats any demand forecast.
   - *Curve* — expectation, Sharpe-scaled risk premium, and the two production
     bounds that replace the arbitrage band.
   - *Quote* — the waterfall from mid to bid and offer, wrong-way credit, and
     size.
   - *Structured* — why the deals actually negotiated are swing options.
   - *Model risk* — the variance budget, what drives it, and the reserve that
     falls out of it.

   These were four tabs and are now one surface, because the argument runs in
   one direction — cost floor to clearing price to forward to quote to reserve —
   and splitting it hid the fact that each layer is downstream of the one
   before. The jump bar navigates; it does not filter, so the chain stays
   visible joined up.

`1`–`4` switch tabs, `P` opens all 124 parameters, `R` resets to the calibrated
set. Each tab has its own URL (`#markets`, `#mc`, `#annex`, `#pricing`); the app
opens on `#markets`.

## An observable, after all

The premise of the project is that no forward market on compute is observable.
That is *almost* true, and the exception is worth more than anything else on
screen: Polymarket runs ladders of **"will the monthly average index be above
$k?"** binaries on published GPU rental indices — eight H100 months out to
December 2028, roughly **$2.5M of resting liquidity**, cent-wide books, zero
fees. A ladder of digitals is a distribution, so this is a dated, two-sided,
cash-settled observable on the exact quantity being modelled.

```bash
python -m server.polymarket --refresh   # rewrite the committed snapshot
POLYMARKET_LIVE=0 ./run.sh              # never touch the network at all
```

**Two ways of reading the same ladders, on purpose.** The pricing tabs read
`data/polymarket-snapshot.json`, which carries the date it was taken, so every
number in the annex and on the forward-curve screen traces to a committed file
rather than to someone else's uptime and is still reproducible six months from
now. The Markets tab reads the book *as it stands*, through `server/feed.py`,
because a claim about a live market should be checkable live. That module exists
to make the dependency safe rather than to hide it: the snapshot is the floor
and there is no state in which it returns nothing, a stale feed schedules its
own replacement on a worker thread instead of blocking a render, a failure is
cooled off rather than retried in a loop, and every number carries the mode,
fetch time and age that produced it. At the time of writing, 29 of the 32
contracts had repriced since the snapshot was committed a week earlier, by a
mean of 4.2% — which is the cheapest available evidence that this is a feed and
not a picture of one.
`compute_markets/implied.py` turns each ladder into a mean, quantiles and an
implied log-vol — nonparametric over the quoted rungs, with a fitted lognormal
only in the two tails, and the panel reports how much of the mean rests on that
assumption.

**What it is comparable to matters.** A prediction-market price carries
essentially no systematic risk premium — the payoff is idiosyncratic to the
people trading it and both sides post full collateral — so the comparable model
object is the **physical** distribution, not the forward. The distance from the
implied expectation down to the forward curve is then the risk premium being
charged, measured instead of assumed.

Four things come out of it, and two of them are uncomfortable:

- **The front month agrees to 0.4%.** The market's December-2026 median is
  **$3.04** against the model's **$3.03** for the same calendar month — on a
  different index (Ornn OCPI), from a market that has never seen this model.
  That is the structural layer validated against a traded price, and it bounds
  the index basis at the same time.
- **The market's distribution is 2.6× wider than the model's at one year** —
  implied sd[ln] of **0.79** against **0.31** — and the gap grows with tenor.
  Some of that is longshot bias on penny rungs. The rest is precisely what the
  model-risk screen says it cannot express: log-uniform priors have no tails.
  **It is the strongest evidence available that the model reserve is a floor.**
- **The market prices the H100 generation decaying at −25%/yr; the model says
  −7%/yr** over the same months. Across four generations the implied decay is
  −16% to −28%/yr, which is a better place to re-estimate the generational
  step-down from than the single vendor retention curve used now.
- **The implied market price of risk at one year is λ = 0.45 on the median**,
  against the 0.35 assumed from the commodity-futures Sharpe ratio. On the
  *mean* it is 1.38, which no plausible premium justifies — the market's mean
  is carried by a right tail the model does not have, so the median is the
  honest comparison and the panel says which one it is using.

The same market prices a **76% chance that a GPU compute futures contract
trades on a US exchange by June 2027**, which is the premise of this role with
a number on it.

### Four contracts, four cost stacks, one scarcity cycle

The market does not price "compute" — it prices an H100-hour, an H200-hour, a
B200-hour and a B300-hour **separately**, out to December 2028. That is four
independent tests of a model built against one of them, and the cheapest
evidence available on the assumption this project is least comfortable with.

`chips.py` re-solves the stack per generation under one restriction: **the
scarcity cycle is shared; cost and obsolescence are not.** Every generation
competes for the same HBM and packaging capacity and serves the same demand
pool, so there is one scarcity multiplier `m(t)` and each generation's clearing
path is its own cost floor carried by it, decaying at its own rate:

```
θ_c(t) = LCOC_c(t) · m(t) · κ_c · exp(−δ_c·t)
```

`δ_c` is **that generation's own obsolescence** — the rate at which its
clearing price declines beyond what the shared cost floor and the shared cycle
already explain. Nothing ties the four together, because an H100 and a B300 do
not retire at the same speed: a generation with a successor already shipping
sheds the marginal workload, and the frontier part does not. *That difference
is the reason four contracts trade rather than one*, so a model of them that
cannot express it is not a model of them.

The panel runs both ways.

**As assumed** is the null — every `δ_c` at zero, each generation pinned to its
own traded front month — and it fails exactly where it should:

| | H100 | H200 | B200 | B300 |
|---|---|---|---|---|
| Traded now | $3.04 | $6.76 | $9.18 | $10.99 |
| Production cost | $1.68 | $1.87 | $3.18 | $3.85 |
| Rent multiple `κ` | 1.00 | 1.99 | 1.59 | 1.57 |
| **Traded decay** | −25%/yr | −23%/yr | −28%/yr | −16%/yr |
| Model decay | −7%/yr | −7%/yr | −7%/yr | −7%/yr |
| Step-down implied | ≥0.50 | 0.48 | ≥0.50 | 0.35 |
| Capex implied | $35k ✓ | $88k | $118k | $142k |

With nothing per generation left to differ, the four can only decay at one
rate, and there is a test asserting they do — so the null cannot quietly stop
being a null. Reconciling the traded slopes with a *single shared* step-down
would need 0.35–0.50 against the 0.15 assumed, two of them pegging the
parameter's ceiling: the wrong instrument, which is the clue that the missing
channel is per generation rather than market-wide.

The last row is a question for the desk rather than for the model. For the
newer parts to earn the H100's rent over their own production cost they would
have had to cost $88k, $118k and $142k against the $40k, $70k and $85k
assumed. Either frontier silicon costs well above the assumption, or it earns
materially more rent than a legacy part. The market cannot separate those two;
a desk with a quote sheet can. The H100 column reproduces its own input
exactly — that identity is what keeps the diagnostic honest.

## The curve, read backwards

`calibrate.py` asks the inverse question: *what would the parameters have to be
for this model to have printed those thirty-two prices?* That turns a quote
into an opinion — "B300 December-27 trades at $9.49" is a number; "the strip is
priced as though the adoption surge has already rolled over" is a view someone
can disagree with, which is the only kind of statement a desk can trade.

Four market-wide parameters are searched. Per generation there are two more —
the level `κ_c` and the obsolescence `δ_c` — and both enter **linearly in logs**,
so both are profiled out in closed form rather than searched. The search sees
four economic dimensions, never twelve.

| Market-wide parameter | Assumed | Market-implied | Posterior ± | Prior ± | |
|---|---|---|---|---|---|
| Demand growth (initial) | 0.420 | **0.677** | 0.060 | 0.150 | pinned by the curve |
| Growth decay half-life | 2.00 | **0.25** | 0.045 | 1.000 | at the edge of its range |
| Investment response | 1.40 | 0.578 | 0.413 | 1.000 | narrowed |
| Scarcity convexity | 1.60 | 1.71 | 0.469 | 0.500 | the prior, not the market |

| Per generation | H100 | H200 | B200 | B300 |
|---|---|---|---|---|
| Traded front month | $3.04 | $6.76 | $9.18 | $10.99 |
| Model front month | $3.05 | $6.65 | $9.29 | $11.06 |
| Traded decay | −25%/yr | −23%/yr | −28%/yr | −16%/yr |
| **Model decay** | −20%/yr | −22%/yr | −32%/yr | −18%/yr |
| **Own obsolescence `δ_c`** | +1.8%/yr | +4.5%/yr | **+18.3%/yr** | −0.7%/yr |
| Worst single contract | 9.8% | 2.2% | 6.1% | 3.3% |

The ordering of `δ_c` is the economics, not an artefact: the B200 has a direct
successor already shipping and sheds the marginal workload fastest; the B300 is
the frontier and nothing displaces it inside the traded horizon, so it barely
decays on its own at all. Across all thirty-two contracts the model lands
**3.1% from the traded term structures against 11.9% uncalibrated**, and every
number above is a slider — including the four `δ_c` — so one button pushes the
market's whole parameter vector into the rest of the app and the quote screen
prices off it.

**It is a fit, and it is reported as one.** Four disciplines keep it from
becoming an interpolation:

- **One parameter is given up to buy the per-generation freedom, and it is said
  out loud.** Market-wide cost deflation is a decay common to all four, and
  four free `δ_c` absorb a common decay exactly. So `γ` is *removed from the
  search* and left on its slider at the published figure rather than fitted and
  reported as though it had been measured. The cross-section is asked only what
  it can answer.
- **A prior on every searched parameter, whose width is its evidence tier.**
  The objective is the posterior mode under independent Gaussian priors, and
  the `Market only` setting drops the penalty entirely. The posterior column
  says which parameters the curve actually pinned and which came back the width
  of the prior: a fitted number whose posterior equals its prior was assumed,
  not measured.
- **A held-out contract.** In-sample fit proves nothing when the structural
  model spends twelve parameters against the same levels and slopes with no
  cycle at all, which spends eight. So each generation's December-28 contract —
  the thinnest, furthest from the anchor, the one a desk would actually have to
  mark — is dropped, both models are refitted, and both predict it: **17.5%
  against 19.5%**.
- **The market's own error bars.** Each contract is weighted by the spread
  between its bid-side and ask-side integrated ladder, so a contract quoted to
  a cent counts for more than one quoted to fifty.

The fit decomposes cleanly, which is the most useful thing about it:

| Residual across the 32 contracts | |
|---|---|
| Uncalibrated, as the null draws it | **11.9%** |
| Give each generation its own level and decay, nothing else | 5.0% |
| Shared cycle on the sliders, decays free | 5.1% |
| Everything fitted | **3.1%** |

Most of the gap is per-generation obsolescence, which is the user-visible point
— and the shared cycle is still worth 2 points on top of a free line per
contract, which is what says the structure is doing work rather than decorating.

The growth half-life pins at the bottom of its declared range. Widening the
range to hide that would be the wrong move; it is reported as pinned instead.
Either the range is wrong, or the front months carry a scarcity premium the
supply curve cannot reach and the fit is bending the only parameter that can.

### Reading the traded side

Eight delivery months per generation are a term structure, not a scatter, so
they are drawn as one: a **shape-preserving cubic** (PCHIP) through the ladder
medians, in logs. Not a natural cubic — the H100 rungs are not monotone (2.74,
2.92, 1.86) and a natural spline overshoots below $2 between the last two,
inventing a dip the market never quoted. The interpolant hits every traded
point exactly and cannot leave their hull. It is a reading aid: the calibration
consumes the quoted points with their own bid-ask weights and never sees it.

### How it runs in a third of a second

The calibration is roughly two thousand model evaluations and it has to finish
while someone is still talking, which falls out of two pieces of structure
rather than out of approximation:

- **The reversion operator is linear in `ln θ`.** Writing the exact OU
  recursion out, every path separates into a deterministic part driven by the
  clearing path and a noise part that does not involve it at all. So the Monte
  Carlo block is simulated **once** and every later evaluation is a mat-vec.
  A test asserts the decomposition reproduces `spot.simulate` to 1e-12.
- **The per-generation parameters are linear, so they are annihilated, not
  searched.** Separable (variable-projection) least squares: one fixed
  projection matrix, built once, removes all eight of them. The ramp column is
  the reversion operator applied to `t`, not `t` itself, so the profiled
  coefficient is exactly the `δ_c` that would have gone into `θ` before
  simulating.

The structural equilibrium underneath stays an exact bisection, period by
period, batched across the whole candidate population.

## What it finds, at calibrated settings

Every default is a number taken from published evidence or derived from numbers
that are — see **[notes/calibration.md](notes/calibration.md)** for the
parameter-by-parameter record, the sources, and the four honesty tiers
(measured 13 / derived 6 / fitted 6 / judgement 8), which the UI shows as a
badge on every control. Four parameters moved from judgement to fitted when the
traded board listed: each generation's **own obsolescence**, which used to
default to zero and now defaults to what its own ladder implies. Spot is Silicon Data's H100 index at **$3.04 on 30
November 2026**.

- **A $3.05 GPU-hour is 55% production cost and 45% scarcity rent.** Levelised
  cost is **$1.68/hr**, of which 86% is capital recovery and only **3% is
  energy**. Cash cost is $0.24 — a 7× gap, and that gap is the price at which
  capacity actually switches off.
- **The supply-chain ceiling is the most consequential number in the model.**
  Hold everything else and move HBM/CoWoS-limited additions alone: at 8 M
  GPU/yr the three-year price is **$3.18**, at 14 it is **$1.89**, at 30 it is
  **$1.43**. Allocation is worth more to this curve than any demand forecast.
- **At the calibrated parameters the capacity cycle is *not* the story.** The
  supply ceiling binds before the investment response does, utilisation never
  leaves 0.92–0.94, and the curve's shape is cost deflation at 30%/yr. Zero the
  investment response and prices get *worse*, not flatter, because nothing then
  absorbs 42%/yr demand growth. This reverses the finding the uncalibrated model
  gave, and the slider shows why.
- **Demand growth is identified off the supply side, not off a forecast.**
  Published forecasts span 2.4× to 30× a year. The model instead uses net supply
  growth (6.5/11.0 − 0.18 = 0.41/yr) plus one price fact — the index has been
  range-bound for two and a half years — so demand must be growing at about that
  rate. An equilibrium restriction, not a view.
- **Against the traded board, the shape holds and the level does not.** Pin each
  generation's level to its own front contract and the structural curve tracks
  four independent traded term structures to **5.4% RMS**, with **every one of
  the thirty-two contracts inside the model's own interquartile range** (10.2%
  and 91% before the own-obsolescence rates were read off the ladders). Unpin
  it — rent multiple one, every generation earning the same return over its own
  production cost — and the error is **68% RMS** with 25% inside. The market is
  not rejecting the structure; it is rejecting one restriction, and it says by
  how much: κ is 1.99 for the H200, 1.59 for the B200 and 1.57 for the B300, a
  **2.0× spread** of rent-over-cost across generations. (Figures off the
  committed snapshot, so they reproduce; the live board moves them by a point
  or two.)
- **κ = 1.00 for the H100 is a basis check, not a structural one — and the
  distinction matters.** That generation's level at *t* = 0 is the spot index
  the model is calibrated to, so agreeing with the traded front month to 0.4%
  tests the index basis and the monthly-average convention, not the cost-plus-
  scarcity argument. The structural content is in the other three, whose levels
  come from their own cost stacks with no traded price anywhere in the
  calculation — which is exactly where κ departs from one.
- **The market measures generational obsolescence, nothing published does, and
  these four numbers are now the defaults.** They used to be zero — an
  assumption dressed as a control, which made the four model curves exactly
  parallel. Each one is now the decay that minimises that generation's basis
  against its *own* eight traded months with the shared cycle held fixed:
  **H100 +15, H200 +18, B200 +27, B300 +9 %/yr**. The scan is a joint minimum
  rather than a greedy one, because a chip's anchor is its own cost floor times
  the shared multiplier and neither depends on any decay, so the four are
  exactly separable. What that buys across the whole board: RMS basis **10.2%
  → 5.4%**, contracts inside the model's own interquartile range **91% →
  100%**, back-month basis **−15…−33% → −2…−12%**. The ordering was not
  imposed and it is the economics: the B200 has a direct successor shipping and
  comes out steepest, the B300 is the frontier and comes out flattest, in every
  fit on both books and at every prior weight. Zeroing all four is one drag
  away and two tests pin the parallel-curve property so it cannot drift. Both
  decay rates are **precision-weighted log-linear slopes over all eight traded
  months**, not end-to-end differences: the far contract is the thinnest quote
  on the board (a quarter of its implied mean rests on a fitted tail), and the
  two-point estimate puts 3× more weight on it, which overstated the
  disagreement at 23–28%/yr.
- **What the own-decay parameter cannot absorb is curvature, and that is what
  is left.** With the levels fitted on every contract the model's slope now
  *overshoots* the traded one on the two older generations — −19%/yr against
  −14, −21 against −17 — while landing on it for the two newer, −26 against −26
  and −15 against −15. A decay is a log-linear tilt, so it moves a curve's
  average slope but not how convex it is, and this curve is too convex: it
  falls too steeply into the 18-month build lag and flattens too much after it.
  The shared step-down is the wrong instrument for the same reason. That
  residual is asserted in a test rather than left in a footnote, so closing it
  later is visible as a change.
- **Calibrated to the board, the fit beats a curve-fit with no economics in
  it — and says the cycle is the part that was wrong.** Searching the four
  shared structural parameters under Gaussian priors, with every generation's
  level and obsolescence rate profiled out in closed form, takes the weighted
  RMS basis to **3.1%** against **5.0%** for an unrestricted level and
  log-linear slope per generation — 12 parameters against 8. The ladder matters
  more than any single rung, and the panel reports all four steps: the old null
  with no generational decay is **11.9%**, the shipped defaults are **5.1%**,
  the benchmark line is 5.0%, and only re-solving the cycle beats it at 3.1%.
  Quoting the fit against the null would be taking credit twice for the
  obsolescence rates already on the rail, which is why that number is labelled
  as the null on screen rather than as "the model". What the board
  chooses is a faster cycle than I assumed: initial demand growth 0.42 → **0.68
  /yr** (1.7σ, posterior 40% of prior width), the growth half-life pinned at
  the **bottom of its range**, and the investment response 1.4 → 0.58. Two
  caveats carried on screen rather than in a footnote. A parameter at its bound
  is a statement about my functional form, not a measurement — the board wants
  a demand path fading faster than this parameterisation can express. And on
  the four December 2028 contracts held out of the search the structural fit
  gets **17.5%** against the unrestricted line's 19.5%: it wins, by two points,
  which is a thinner margin than the in-sample gap and the honest size of the
  claim.
- **Three parameters were substitutes for the missing decay, and adopting the
  decay retires all three.** Measured against the *old* defaults, one change at
  a time got most of the way on its own: build lag 18 → 12 months gave 4.9% RMS
  and 100% in-IQR, the growth half-life 2.0 → 1.0 gave 6.6%, a flat 15%/yr own
  obsolescence gave 6.4%. They were never complements — lag 12 with 12%/yr
  obsolescence read 8.4%, worse than either alone. Now that the per-generation
  decays are the defaults, every one of those structural moves makes the fit
  *worse*: build lag 12 reads **10.5%** against the shipped 5.4%, half-life 1.0
  reads 7.3%, half-life at the 0.25 the joint fit wants reads 23.5%. That is
  the cleanest evidence available that the decay was the right parameter to
  move and the cycle was not — four descriptions of one missing tilt, and only
  one of them had an observable behind it.
- **Lower GPU utilisation is the right instinct about the level and the wrong
  one about the curve.** Only energy — 3% of this stack — is independent of how
  many hours get sold, so every other term is a fixed annual charge divided by
  billable hours. Invert each traded front month at rent multiple one: the H100
  needs **85.2%** against the 85% assumed, which is the control rather than a
  result (it is the pinned generation), while the H200, B200 and B300 need
  **42%, 53% and 54%** — half the year idle. Take it seriously and the level
  error falls **68% → 50% RMS**, a quarter of it gone. Two things it does not
  buy. It does not fix the term structure; it makes it worse, 5.4% → 7.7%,
  because a dearer floor feeds back through the equilibrium. And it leaves the
  1.99× rent spread where it was, to within **0.16%**, because it is a
  near-common scaling of all four cost stacks. Which is the actual result: the
  cross-section cannot choose between idle silicon and scarcity rent, and the
  tab says so instead of picking one. `cost.utilisation` therefore stays at the
  *measured* 0.85 — Meta's Research SuperCluster reports 83–85% — and the
  inversion is reported beside it as a question for an operator, not answered
  from a price.
- **The cross-section identifies the cycle and is *exactly* blind to the cost
  side.** κ_c is the traded front month over LCOC_c(0)·m(0) with m shared
  across generations, so any parameter entering only through m cancels out of
  the *ratio* of two rent multiples. Cost deflation, demand growth, the growth
  half-life, the build lag, the rent threshold and the scarcity convexity all
  move the whole board and leave the 1.99× spread unchanged to five decimal
  places. Two tests assert it, so if the claim ever stops holding the suite
  fails rather than the copy quietly lying.
- **The independence assumption understates CVA by 82%.** Selling compute
  forward to a venture-funded buyer is wrong-way risk (1.82×) — default becomes
  more likely exactly where the claim is largest. Buying from them is
  *right-way* (0.79×): same counterparty, same notional, a materially smaller
  charge, and an asymmetric bid-offer as a direct consequence.
- **Almost all of a structured deal's value is flexibility.** With the strike at
  the money, extrinsic value is **93%** of a 12-period take-or-pay with a 1.3×
  draw band.
- **Past one year, most of the uncertainty is not market risk.** Parameter
  uncertainty is 1% of total variance at three months, 25% at one year and
  **70% at three years**. Demand growth (47%) and capacity additions (43%)
  account for **90%** of the variance in a one-year strip price, R² = 0.97.
- **The two-sided spread is wide — 39% of mid — and that is the finding.** Bid
  $2.11 / mid $2.57 / offer $3.11. The model is saying this risk is close to
  unquotable two-sided at size, which is the economic argument for structured
  and credit-linked deals rather than market-making.

### One thing to own rather than hide

- **The one-year forward sits at the tight end of the only comparable.** The
  model says $2.54 against $3.05 spot, a 17% discount; vendor benchmarks put
  1-year reserved contracts 20–50% below on-demand, and SemiAnalysis's reserved
  index was $2.35 in March 2026. Either the risk premium is too small, or a
  reserved rate is not a forward — it bundles availability and a service level,
  and should trade below one. The dashboard does not choose.

## Interactivity and speed

- **82 parameters, declared once in Python** and rendered from the API schema;
  the front end hard-codes no parameter. Move accelerator capex on the Thesis screen and
  the cost floor, clearing price, forward curve, swing value, CVA and quoted
  spread all move, because they are all downstream of that number.
- **Endpoints are split by cost, not by screen**, and the client debounces each
  one accordingly — the same trade the earlier Dash build made with
  `updatemode`. Warm server times, printed live on every panel:

  | Endpoint | warm | what it carries |
  |---|---|---|
  | `/api/core` | 6 ms | cost stack, equilibrium, spot fan, forward curve |
  | `/api/risk` | 3 ms | parameter ensemble (nested MC, memoised) |
  | `/api/sweep` | 104 ms cold, cached after | six full re-solves against the supply ceiling |
  | `/api/implied` | 1 ms warm | the traded ladders, and the model on their axis |
  | `/api/markets` | 240 ms cold, cached | the live board: 32 contracts against the model, both anchorings |
  | `/api/markets/calibrate` | 550 ms cold, 3 ms warm | the same board fitted to itself, plus the cost-side inversion |
  | `/api/cross` | 280 ms cold, cached | four generations, and the step-down inversion |
  | `/api/quote` | 106 ms | two-sided quote and the credit charge |
  | `/api/structured` | 275 ms | swing lattice and the flexibility sweep |
  | `/api/mc` | ~30 ms | standalone GBM paths, quantile fan, and the Monte Carlo vs closed-form table |

- **Common random numbers.** Monte Carlo variates are drawn once and cached, so
  changing a parameter moves the output through the model rather than through
  fresh sampling error. Curves *slide* instead of jittering, and a
  finite-difference sensitivity is meaningful at a small bump.

What made it fast, in order of effect: caching the variate blocks separately
from the model solve; batching the equilibrium solver over scenarios (10×);
capping the swing volume lattice at reachable volume (20×, and it was a
correctness bug too); memoising the nested Monte Carlo on the market scenario
only, so desk-policy sliders are cache hits.

## Tests

```bash
python -m unittest discover -s tests -t .
```

187 tests, mostly identities where the right answer is known independently of the
model. Two caught real bugs:

- **Zero-flex swing must reproduce the forward exactly.** It did not — a uniform
  volume grid with linear interpolation was destroying 40% of the contract
  value, because the per-period offtake does not land on a grid node and twelve
  interpolations of a kinked value function bleed value downward. Fixed by
  making the grid and the decision set share a quantum, so the continuation
  lookup is an index shift with no interpolation. A 1.34% residual survived that
  fix and was recorded as Longstaff–Schwartz bias — wrongly: the swing value was
  discounted to the first decision date while its benchmarks were discounted to
  time zero, so the ratio was exactly e^(r·t₁). With the stub discount applied,
  **the zero-flex contract reproduces its closed-form value to 9×10⁻¹⁵ at every
  lattice resolution**, and the test is an equality rather than a 2% tolerance.
  The loose tolerance is what let it live.
- **Exact OU transition must reproduce the stationary variance.** An Euler step
  misstates it by several percent at monthly steps — a bias that lands in every
  forward quote in the same direction, for no saving.

The serving layer has its own invariants: the schema must cover every model
field, the quote sheet must add up to the quoted bid and offer, infinities must
serialise as nulls, and wider priors must produce a bigger reserve.

The implied layer adds one test that is a calibration check wearing a test's
clothes: **the traded front-month price must lie inside the model's own
distribution for that month.** If a default moves far enough that the model can
no longer account for the only observable price in this market, that should
fail in CI rather than on a call.

## Known limitations

Stated here rather than discovered in review; each panel also carries its own
"assumptions and where they bite" block.

- **No calibration to observed data.** Parameters are judgement with explicit
  priors, and the one traded market is used as a *check* rather than as a
  target — nothing here is fitted to it. The model-risk screen quantifies the
  cost of that; it does not remove it.
- **The implied layer compares across indices.** The ladders settle on the Ornn
  OCPI index and the model is calibrated to Silicon Data's; the front-month gap
  of 0.4% is an upper bound on that basis and on model error together, not a
  decomposition of them.
- **One risk-neutral shape, not an implied one.** With no liquid compute
  options, the measure change fixes the drift to the curve and takes the
  distribution's shape from the physical model. The traded ladders are the
  first thing that constrains that shape, and they say it is too narrow; they
  are not yet used to fit it, because a prediction-market measure is not the
  pricing measure a book is marked in.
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

## Development

```bash
cd web && npm install && npm run dev    # Vite on :5173, proxying /api to :8060
python app.py --port 8060               # the API, in another shell
cd web && npm run build                 # refresh the bundle Flask serves
```

`notes/talk-track.md` is the 40-minute script: what to say on each screen, which
slider to move, and the answer to every objection worth expecting.
