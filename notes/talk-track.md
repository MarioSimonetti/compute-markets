# 40-minute call — the script

Four pricing screens (the Monte Carlo tab, now first, is a standalone modelling
exhibit -- open it only if asked how the simulation is validated; the "screen
N" labels below count the four pricing screens, which are keys `2`-`5`), ~28 minutes of driving, ~12 for questions. The rule: **one claim
per screen, one slider per claim.** Everything else is in the collapsed notes
and in `notes/modeling-notes.md`, to be opened only if asked.

Keyboard: `1` Monte Carlo, `2` `3` `4` `5` the four pricing screens below; `P` opens every parameter, `R` resets
to the calibrated set. Reset before each new screen so nothing is left dragged.

**Before the call:** `./run.sh`, open `http://127.0.0.1:8060`, share that tab
only, zoom to 100%, check the header reads spot $3.05 / cost $1.68 / 1y fwd
$2.54. Have `notes/calibration.md` open in a second tab for source questions.
Refresh the traded-market snapshot the morning of the call --
`python -m server.polymarket --refresh` -- and glance at the front-month basis
on screen 2: if it has moved, say the new number rather than the one below.

---

## 0:00–1:30 — Frame it before sharing anything

> "Compute capacity is becoming tradeable: spot indices exist, futures are in
> development, bilateral forwards and structured deals are being negotiated
> now. The problem is that almost nobody transacting can price the underlying
> risk. I built the pricing stack I would want to own on day one — cost floor
> to two-sided quote, with every assumption on a slider. I'll spend five
> minutes on why the usual forward argument fails, ten on the curve, eight on
> the quote, five on what I don't know, and leave the rest for questions."

Share the screen on **screen 1**.

---

## 1:30–5:30 — Screen 1 · Thesis

**The one claim:** a GPU-hour is manufactured and cannot be stored, so there is
no cash-and-carry and the forward has to be built from production economics.

Say, pointing at the stat row:

- "Spot is $3.05 — that's Silicon Data's H100 index on 30 November. Levelised
  cost of producing an hour is $1.68. So **45% of the price is scarcity rent**,
  and the rent is the part a model has to earn rather than assert."
- "Cash cost is $0.24. That seven-times gap is where capacity actually switches
  off, and it is why the lower bound on the curve sits so far below full cost."
- "**Energy is 3% of the cost.** Compute is a capital cost problem, not an
  energy cost problem, at today's power prices."

One drag, no more: **billable utilisation** on the rail, 0.85 → 0.60. The cost
floor jumps, the whole stack moves with it. "Every term but energy scales as
1/u. This is the most violent input in the model, and it is also the reason a
buyer's self-build ceiling sits far above an operator's cost — a single lab
cannot pool demand across tenants." Then `R` to reset.

Point at the chain, left to right: "cost floor anchors the clearing path, the
clearing path anchors the stochastic model's reversion level, the paths give
the physical expectation, the premium turns that into a quote. **Nothing
downstream invents a level the layer above it cannot account for.**"

Close on the ceiling sweep: "Hold everything else and move the HBM and
advanced-packaging ceiling alone: three-year price $3.18 at 8 M GPU/yr, $1.89
at 14, $1.43 at 30. **Allocation is worth more to this curve than any demand
forecast** — that is where I would spend research time."

---

## 5:30–12:30 — Screen 2 · Forward curve *(the centrepiece — protect this time)*

**The one claim:** no arbitrage band, so I replace it with three separable
statements, each falsifiable on its own.

1. **The expectation** comes from the structural model, not from a trend.
2. **The premium** is a Sharpe ratio times the risk being laid off:
   `F = E[S_T]·exp(−λ·v(T))`. "I write it this way because λ's plausible range
   is knowable a priori — 0.1 to 0.5, and the measured commodity futures Sharpe
   is 0.36–0.40 — in a way that an unexplained discount rate is not. And the
   premium scales automatically with the risk. Positive λ asserts capacity
   owners dominate hedging flow; **flip the sign and you are asserting buyers
   do**, which is a statement about the market you can be wrong about out loud."
3. **The bounds** replace the arbitrage band: cash cost below, buyer self-build
   above. "Capital is sunk, so a distressed operator sells down to cash cost
   rather than idle. Above, the buyer can build — at a dearer cost of capital
   and at the utilisation one lab can actually hold, which is why renting beats
   building and why the ceiling sits well above the operator's own cost."

Three drags, in this order:

| Drag | What to say |
|---|---|
| `Market price of risk` 0.35 → 0 → 0.7 | "The premium is the only piece that is a preference. At zero the forward *is* the expectation; this is the number I would argue about with the desk, not with the data." |
| `Self-build lead time` 1.50 → 0 | "Now the ceiling binds at the front. At 18 months there is nothing to build into for six quarters, so it cannot. That's a production fact doing work, not a fudge." |
| `Supply-chain ceiling` 14 → 8 | "The whole curve lifts and the breach counter starts flagging. The dashboard flags, it does not clip." |

Then the two small panels. Left: "the level is never asserted — of $2.54 at one
year, $1.24 is production cost, the rest is rent the model has to earn from
utilisation." Right: "**utilisation never leaves 92–94%.** The supply ceiling
binds before the investment response does, so the classic capacity cycle does
not appear at calibrated parameters. Zero the investment response and the
three-year price gets *worse*, not flatter, because nothing absorbs 42%/yr
demand growth. That reverses the conclusion the uncalibrated model gave, and
the slider is how I found it."

**Volunteer the weak point before being asked** (open "What I would own in this
room"): "The one-year forward is $2.54 against $3.05 spot — a 17% discount.
Vendor benchmarks put one-year reserved contracts 20–50% below on-demand and
SemiAnalysis's reserved index was $2.35. So either my risk premium is too
small, or a reserved rate is not a forward — it bundles availability and a
service level and should trade below one. I haven't resolved it, and I'd want
realised entry-rate data to decide."

---

## 12:30–18:30 — Screen 2, lower half · The one observable

**The one claim:** I said there is no observable forward market. That is almost
true, and the exception validates the front of my curve and indicts the width
of my distribution at the same time.

> "Polymarket runs ladders of 'will the monthly average H100 index be above $k'
> binaries — eight months out to December 2028, about $2.5 million of resting
> liquidity, cent-wide books, zero fees. **A ladder of digitals is a
> distribution**, so I can read a mean, quantiles and an implied vol straight
> off it. It is the only forward-looking price that exists on this asset."

Three readings, in this order:

1. **"The front month agrees to 0.4%."** My structural stack says $3.03 for the
   December average; the market says $3.04 — on a *different* index, from a
   market that has never seen this model. That is cost floor plus scarcity rent
   validated against a traded price, and it bounds the index basis at the same
   time.
2. **"The market's distribution is 2.6× wider than mine at a year"** — 0.79
   against 0.31, and the gap grows with tenor. Part of that is longshot bias on
   penny rungs. The rest is exactly what my own model-risk screen says it
   cannot express: log-uniform priors have no tails. **So my reserve is a
   floor, not a conservative number — and that is evidence, not an opinion.**
3. **"The market prices the H100 generation decaying at 25% a year; I say 7%."**
   A specific, actionable disagreement: my obsolescence channel is too weak for
   a legacy generation, and the cross-section of four chip ladders is a better
   place to re-estimate it than the one vendor retention curve I used.

Click two of the month tabs — **Dec 26** then **Dec 28** — on the right-hand
chart. "Same comparison, two tenors: at the front the two survival curves sit
on top of each other; at two years mine is far too steep."

Then the premium, said carefully:

> "If I take the market's **median** as the expectation, the implied market
> price of risk at a year is 0.45, against the 0.35 I assumed — close enough
> that I would not move it without more. If I take the **mean** it is 1.38,
> which no plausible risk premium justifies. The mean is carried by a right
> tail I do not model. I quote the median, and I say which one I am using."

### The cross-section — the strongest ninety seconds in the deck

Scroll to the second panel. **This is the one to lead with if the call is
running short.**

> "The market does not price *compute*. It prices an H100-hour, an H200-hour, a
> B200-hour and a B300-hour, separately, out to December 2028. So I get four
> independent tests of a model I built against one of them."

> "I re-solve the stack per generation under one restriction: **the scarcity
> cycle is shared, cost and obsolescence are not.** They all compete for the
> same HBM and packaging and serve the same demand pool, so there is one
> scarcity multiplier and each generation is its own cost floor carried by it,
> decaying at its own rate. Four free fits would prove nothing; one shared
> cycle and one number per generation is a model."

Start on **As assumed** — but it is no longer the null, and say so first,
because an interviewer who zeroes the four sliders will find out in one drag:

> "Each generation's own obsolescence used to default to zero here, and that
> made the four curves come out exactly parallel. It was an assumption dressed
> as a control, so it is gone: all four now default to the decay that minimises
> that generation's basis against its *own* eight traded months, with the
> shared cycle held where the published evidence put it. Plus 15 for the H100,
> 18 for the H200, **27 for the B200 and 9 for the B300.** That ordering is the
> economics and I did not impose it — the B200 has a direct successor already
> shipping, so it sheds the marginal workload fastest; nothing displaces a B300
> inside this horizon. It holds in every fit, on both books, at every prior
> weight."

> "Across the board it is worth RMS basis 10.2 to 5.4 per cent and takes
> contracts inside the model's own interquartile range from 91 per cent to all
> thirty-two. Zero the four sliders and you are back in the null, the curves go
> parallel again, and two tests pin that property so it cannot quietly drift."

> "What is left is curvature, not decay. My slope now *overshoots* the traded
> one on the two older parts — minus 19 against minus 14 — and lands on it for
> the two newer. A decay is a log-linear tilt: it moves an average slope, not
> how convex a curve is. Mine falls too steeply into the eighteen-month build
> lag and flattens too much after it. That residual is in a test, not a
> footnote."

> "Reconciling those four slopes with a *single shared* step-down would need
> 0.35 to 0.5 against the 0.15 I assume, and two of the four peg the top of
> that parameter's range. That is the wrong instrument — the channel is per
> generation, not market-wide."

Finish on the last column, which is the line that gets remembered:

> "And one question for the desk rather than for the model. For the newer parts
> to earn the H100's rent over their own production cost, they would have had
> to cost $88k, $118k and $142k against the $40k, $70k and $85k I assumed.
> Either frontier silicon costs far more than I think, or it earns far more
> rent than a legacy part. **The market cannot separate those two. A desk with
> a quote sheet can** — that is the first question I would ask on day one."

### Then turn the arrow round — the other strongest ninety seconds

Click **Fitted to the market**. The four lines bend apart and land on the
traded term structures. Wait for it before saying anything.

> "That is the same model with the arrow reversed. Instead of assumptions in
> and a curve out, I take the thirty-two traded prices as data and ask what the
> parameters would have to be for this model to have printed them. It lands
> **3.1% from the traded curves against 11.9% uncalibrated**."

Point at the chip table first — this is the half that answers the obvious
objection to the previous view:

> "This is the *joint* fit, and it gives different per-generation numbers from
> the sliders on purpose: **plus 18 a year for the B200, essentially zero for
> the B300.** Lower than the shipped 27 and 9, because here the shared cycle is
> free too — the half-life is driven to its floor, so the shared curve already
> falls fast and less per-generation decay is needed. Loosen the prior and all
> four slide up together by the same amount. What this cross-section identifies
> is the *spread* between generations, not its common level, and that is worth
> saying before someone asks why two tables disagree."

Then one row of the parameter table, not four:

> "Market-wide, the strip is priced as though demand growth is running at
> **68% a year but halving every three months** — the adoption surge already
> rolling over. I assumed 42% halving every two years. *That* is a
> disagreement I can size, and it is the single thing I would want to argue
> about with whoever runs this book."

Then the honesty, which is the part that actually earns the job:

> "Two caveats I would rather raise than be asked. First, letting every
> generation have its own decay costs me one parameter I can no longer
> identify: market-wide **cost deflation** is a decay common to all four, and
> four free decays absorb a common decay exactly. So I take it out of the
> search and leave it at the published figure, rather than fit it and report it
> as though I had measured it. The posterior column says the same thing for the
> four I do fit — the scarcity convexity came back the width of my prior, so
> that number is an assumption that survived, not a measurement."

> "Second, in-sample fit proves nothing — the structural model spends twelve
> parameters against the same levels and slopes with the cycle deleted, which
> spends eight, so it *has* to fit better. So I hold out each generation's
> December-28 contract, the thinnest one and the one a desk actually has to
> mark, refit both, and let them predict it: **17.5% against 19.5%**. And the
> residual decomposes cleanly: 11.9% uncalibrated, 5.0% once each generation
> has its own decay, 3.1% with the cycle fitted too. Most of it is the
> per-generation obsolescence; the cycle is worth the last two points."

Finally, the button that makes the point land:

> "And this is not a picture — it is the parameter vector." Click **Apply to
> the whole model**. "Every slider on the left has just moved to the
> market-implied value, so the quote screen you are about to see is now pricing
> off the market's parameters rather than mine."

*If you are short on time, cut the two caveats, not the Apply click.*

**Expect:** "Isn't the half-life just hitting your lower bound?" — "Yes, and
the panel says so rather than widening the range to hide it. The market is
pricing a faster collapse in demand growth than my declared range allows. The
right response is to go and find out whether three months is credible, not to
move the bound so the fit looks tidy."

**Expect:** "Why not fit the step-down too?" — "Because a 1% step-down once a
year and 1%/yr of cheaper silicon are the same thing to a median, so they are
collinear and I would be reporting noise. Only the quoted *distribution*
separates them — and these ladders carry the distribution, so fitting the
widths as well as the medians is the next build."

**Expect:** "Couldn't the per-generation decay be absorbing something that
isn't obsolescence?" — "Yes, and that is exactly what it would absorb: it is
everything log-linear in that generation's price that my shared cost floor and
shared cycle do not already explain. I call it own obsolescence because the
ordering across the four is what obsolescence predicts, not because the
estimate is clean. The way to sharpen it is a cost stack per generation that I
have sourced rather than assumed — which is the capex question at the end of
this panel."

**Expect:** "That is a prediction market, not a futures market." — "Correct,
and that is exactly why I compare it with my *physical* distribution rather
than with my forward: the payoff is idiosyncratic to the people trading it and
both sides post full collateral, so there is no hedging flow to tilt it into a
risk-neutral price. The same market gives a **76% chance that a listed US
compute future trades by June 2027** — at which point this panel gets replaced
by a real curve, and the first thing I would do is re-run this comparison
against it."

---

## 18:30–25:30 — Screen 3 · Reservation quote

**The one claim:** a quote is a waterfall from an auditable mid, so "why that
price?" has six answers, each challengeable separately.

Walk the waterfall left to right, naming the module behind each block. Then:

> "**The spread is 39% of mid.** Bid $2.11, mid $2.57, offer $3.11. That is not
> a bug to tune away — the model is saying this risk is close to unquotable
> two-sided at size, which is precisely the economic argument for structured
> and credit-linked deals rather than market-making. The way to narrow it is
> narrower priors, with evidence, not a smaller charge."

Then the credit panel — the part to spend real time on:

> "Selling a fixed-price compute forward to a venture-funded lab is wrong-way
> risk, and the sign is the whole story. DRW short the forward has positive
> exposure when prices *fall*. The counterparty is funded by the same sentiment
> that sets compute demand, so its default intensity rises when prices fall.
> Default becomes more likely exactly where the claim is largest."

Two drags:

- `Wrong-way elasticity` 1.5 → 0: "**Zero is exactly the independence
  assumption.** At 1.5 the pathwise charge is 1.82× it. Averaging exposure and
  default probability separately throws away the covariance, and on this book
  that is 82%."
- Point at the right-way figure, no drag: "same counterparty, same notional,
  buying instead of selling is 0.79×. **That is why the bid-offer is
  asymmetric** — a symmetric quote around mid would be systematically
  mispriced on one side."

Volunteer: "Margin period of risk is not modelled, so the collateral mitigation
I show is optimistic. And the charges are added independently when they are
not — the same adverse scenario drives credit and risk together, so this sum
double-counts part of the tail. A joint tail measure is the next thing I'd
build."

Last two minutes, structured: "The deals actually being negotiated are not
forwards. A buyer wants a band of capacity with a take-or-pay floor — that is a
swing option, the same object a gas desk has priced for thirty years, and the
cumulative constraints couple the periods so it is stochastic control rather
than a strip of calls. **93% of the value here is flexibility.** Set the
per-period cap equal to the take-or-pay minimum and optionality collapses to
zero by construction — that identity is a test, and it caught a real bug: a
uniform volume grid was destroying 40% of the contract value through
interpolation of a kinked value function."

---

## 25:30–30:00 — Screen 4 · Model risk

**The one claim:** in a market with thin history and no forward curve,
parameter uncertainty dominates diffusion uncertainty past the front — and that
is computable, not a caveat.

> "Total variance splits into the market moving, and me not knowing the
> parameters. **1% at three months, 25% at one year, 70% at three.** A
> single-calibration model shows you only the first term. The second term *is*
> the model reserve in the quote — 10% of mid at three-quarters of a sigma."

One drag: `Prior width` 1.0 → 2.0. "Widen what I claim not to know and the
reserve widens with it. That is the honest statement that the route to a
tighter spread is evidence, not optimism."

Then the attribution: "Demand growth and capacity additions are 90% of the
variance of a one-year strip, at R² = 0.97. Note what is *not* there: spot
volatility contributes almost nothing. **The risk is structural, not
stochastic** — which is an argument for spending research effort on the
capacity pipeline rather than on a better volatility model."

Say the limitation first: "This is a sensitivity budget over stated priors, not
a posterior. There is no likelihood in it, parameters are drawn independently
when they are not, and log-uniform priors have no tails — so it covers
parameter error, not model error. The deepest uncertainty is whether scarcity
pricing is the right functional form at all, and varying its parameters cannot
express that."

---

## 30:00–32:00 — Close

> "Three things I would do first on the desk, in order. One, **fit the quoted
> distributions, not just their medians** — the ladders carry a full
> distribution per contract, and that is what separates the generational
> step-down from cost deflation, which today I cannot identify and have to
> leave on a slider. Two, a joint tail measure across credit and market risk,
> because the current sum double-counts and I would rather quote a tighter
> spread for a defensible reason. Three, segment the underlying properly: one
> homogeneous GPU-hour is the assumption I am least comfortable with, and the
> fact that the four generations trade at ratios that move is the market
> telling me so — the rent-decay term is a first pass at it, not an answer.
> Everything here is 3,400 lines of model code in Python with 129 tests, and
> the browser does no arithmetic — it asks the model."

---

## Question bank — one line each

| If asked | Answer |
|---|---|
| "Did you curve-fit this?" | The base case, no: one parameter is fitted to price — `scarcity_alpha`, solved so the clearing price reproduces the index at $3.05 — and everything upstream is bottom-up, with 13 defaults measured, 6 derived, 12 judgement, all labelled on the control. The calibration is a *separate mode* you can toggle on and off beside the uncalibrated view, and it reports its own posterior widths and a held-out contract so you can see which of it to believe. |
| "Where does demand growth come from?" | Not a forecast — published ones span 2.4× to 30×. It is an equilibrium restriction: net supply growth is 6.5/11.0 − 0.18 = 0.41/yr and the index has been range-bound for 2.5 years, so demand must be growing at about that. |
| "Why not spot plus carry?" | A GPU-hour cannot be stored, so there is no cash-and-carry to arbitrage. The bounds that replace it are production facts, not a convenience yield. |
| "One homogeneous unit of compute?" | A real weakness. Capacity is segmented by generation, interconnect and region, and the binding constraint is often power or networking rather than accelerators. |
| "Where does λ₀ come from?" | Nowhere — there is no CDS curve on a Series-B lab. That is why the archetype table is on screen as judgement and why the quote carries a reserve. |
| "Is 0.40 vol right?" | The published index realises 0.20, but it is smoothed — lag-1 autocorrelation of daily returns is −0.33. The unsmoothed hyperscaler series realises 0.31, and σ = 0.40 reproduces both the 3-month and 1-year measured anchors. |
| "Why CVaR not VaR?" | A quantile says where the tail starts and nothing about how far it runs; on a jump-driven underlying that difference is most of the charge. |
| "How fast is it, really?" | Each panel prints its own recompute time. Warm: curve 8 ms, quote 110 ms, swing 275 ms. Common random numbers are cached by shape and seed, so a parameter change moves the output through the model rather than through fresh sampling error — curves slide instead of jittering. |
| "Is the Polymarket number reliable?" | Treat it as thin and biased, not as truth: $2.5M of resting liquidity, cent-wide books, and classic longshot bias on the penny rungs, which inflates the implied mean more than the median. It is a snapshot committed to the repo, dated, re-pullable with one command. I use it to check the model, never to fit it. |
| "Why not calibrate to it?" | I do, and I keep both. The defaults stay bottom-up so the uncalibrated view remains a genuine out-of-sample test; the fit sits beside it as a labelled mode. That is deliberate: fitting *silently* would destroy the only independent check I have, and a prediction-market measure is still not the measure a book is marked in. |
| "How do I know the fit isn't just flexible enough to hit anything?" | Three ways, all on screen. Four market-wide parameters for thirty-two contracts, with the eight per-generation ones profiled out in closed form rather than searched. Every searched parameter carries a prior whose width is its evidence tier, and the posterior column shows which ones the curve actually pinned. And each generation's back month is held out and predicted: 17.5% against 19.5% for the same levels and slopes with the cycle deleted. |
| "What does the market actually disagree with you about?" | Two things. Demand growth: it prices 68%/yr halving every three months against my 42% halving every two years — the adoption surge already over. And the cross-section: it prices the B200 retiring at 18%/yr of its own while the B300 barely decays, where I had assumed one rate for all compute. |
| "A half-life of three months is implausible." | It may well be, and it is pinned at the bottom of my declared range, which the panel flags rather than hides. Two readings: either the range is wrong and I should go and find out, or the model is absorbing something else — most likely that the front months carry a scarcity premium my supply curve cannot reach — through the only parameter that can bend the front. I would not trade on it before separating those. |
| "Why do all four of your model curves look parallel?" | They do not, any more. That was the old default — every generation's own obsolescence at zero, so the shared cost floor and shared cycle were all that was left and the log shape had to be identical. Two tests pin that property, but it is now a null you construct by zeroing four sliders rather than the state you land in. The shipped defaults are +15, +18, +27 and +9 %/yr, each read off that generation's own ladder; the joint fit, which frees the cycle as well, reads +1.8, +4.5, +18.3 and −0.7. |
| "Why is cost deflation not fitted?" | Because four free per-generation decays absorb a common decay exactly, so deflation is not identified by this cross-section. It has a clean external measurement and per-generation obsolescence has none, so the measured one keeps its slider and the search is only asked what it can answer. Fitting it anyway would produce a number that looks like evidence and is not. |
| "Your B300 capex looks wrong." | Probably. No public invoice pins a 2026 B300, so the panel reports what the traded curve implies it would have to be — $142k — rather than asserting one, and the H100 row reproduces its own input as the identity check. If your desk has the real number, that is the input I want most. |
| "What's in the stack?" | `compute_markets/` is pure NumPy/SciPy with no UI import. Flask serves it as JSON, React draws it. The browser computes nothing. |

## If you are running short

Cut, in this order: the structured panel (say one sentence instead), the size
ladder, the P&L distribution, then readings 2 and 3 of the first traded-market
panel (**keep the four-chip cross-section** — if only one thing survives from
screen 2's lower half, it is the fitted cross-section and the Apply click)
(keep reading 1 — it is eight seconds and it is the only external validation in
the whole deck). **Never cut** the three statements on screen 2, the traded
front-month agreement, or the wrong-way drag on screen 3 — those are the pieces
of the job spec this work exists to answer.
