# Talking points, model by model

The long reference. For the 40-minute call itself use
**[talk-track.md](talk-track.md)**, which is the script; this file is what to
read beforehand and what to open if a question goes deeper than the script.

Prep notes for driving the dashboard live. Each section gives the one-sentence
claim, the equation to point at, the **parameter → effect** levers to
demonstrate on screen, and the objection to expect.

A general move that works on every screen: *state the assumption, show the slider
that encodes it, move it, and say what would make you change it.*

---

## 1. Cost floor (`lcoc.py`)

**Claim.** A GPU-hour is manufactured, so it has a production cost, and that
cost is the only number in the stack checkable against invoices rather than
argued about. Everything else hangs from it.

$$\mathrm{LCOC} = \frac{C_{\mathrm{gpu}}\mathrm{CRF}(r,L)}{8760u}
+ \frac{C_{\mathrm{dc}}\mathrm{CRF}(r,L_{dc})}{8760u}
+ \frac{P\,\mathrm{PUE}\,p_e}{10^6}
+ \frac{\phi_{om}C_{\mathrm{gpu}}}{8760u}$$

**Levers.**
- `utilisation` ↓ → every term except energy scales as $1/u$. Halve it and the
  fixed stack exactly doubles. **This is the most violent input in the model**
  and the reason the self-build ceiling on the forward-curve screen sits where it does.
- `wacc` ↑ → capital recovery factor rises; at a 4-year life, capital is ~76% of
  the stack, so financing cost is nearly a pure multiplier on the floor.
- `power_price` ↑ → energy is only ~4% of cost at $60/MWh. **Say this out loud**:
  compute is a *capital* cost problem, not an energy cost problem, at current
  power prices. It becomes an energy problem above roughly $150/MWh, which the
  slider shows.

**Expect.** "Isn't the 4-year life arbitrary?" Yes — and it is doing two jobs at
once: physical retirement and economic obsolescence. The honest version splits
them, with a residual value that is itself stochastic. That is the single
weakest input in the cost stack.

---

## 2. Supply & scarcity (`structure.py`)

**Claim.** Cost says what it costs; it does not say what it clears at. Compute is
non-storable off a short-run-fixed fleet, so the clearing price is a scarcity
price — the same shape as a power supply stack, for the same reason.

$$m(u) = 1 + \alpha\left(\frac{\max(u-u^*,0)}{\max(1-u,\epsilon)}\right)^{\beta}$$

**Levers.**
- `util_threshold` → where rent starts. Below it, competition holds price at cost.
- `scarcity_beta` → convexity. This is the difference between a market that
  grinds and one that spikes.
- **`pipeline_cap` → the number that matters most.** At the calibrated
  defaults the HBM/CoWoS ceiling binds *before* the investment response does,
  so utilisation never leaves 0.92–0.94 and the investment slider saturates
  above ~1.4. Move the ceiling alone and the three-year price goes $4.63 (8 M
  GPU/yr) → $2.15 (14) → $1.20 (30). Allocation beats any demand forecast.
- **`build_lag_months` → the capacity cycle, if you want one.** At 18 months
  (JLL's figure for a 50 MW build) and a binding supply ceiling the classic
  overshoot does *not* appear — zeroing the investment response makes the
  three-year price $5.87, worse not flatter, because nothing then absorbs
  42%/yr demand growth. The cycle needs the ceiling lifted first. **That is a
  calibrated conclusion that reverses the uncalibrated one, and the slider is
  how you show it.**
- `demand_growth_halflife` → the single most consequential assumption on the
  supply side. Hold 45% growth flat and the fleet saturates, utilisation pins at the cap
  and the curve never comes back. Adoption decelerating is what makes the model
  well behaved, and it is also what the market disagrees about most.

**Expect.** "One homogeneous unit of compute?" Correct, and it is a real
weakness: capacity is segmented by generation, interconnect and region and those
do not substitute freely. The binding constraint in practice is often power or
networking, not accelerators.

---

## 3. Spot dynamics (`spot.py`)

**Claim.** Mean reversion is *to the structural clearing path*, not to a fitted
constant. That is what stops the time-series layer extrapolating a trend the
capacity pipeline makes impossible.

$$d\ln S_t = \kappa(\ln\theta_t - \ln S_t)dt + \sigma dW_t
+ \ln(1+J)dN_t - \delta_g dN^g_t$$

**Levers.**
- `kappa` → half-life. At 1.4/yr that is 5.9 months, which is why the *credit*
  panel marks the remaining strip off the conditional forward and not off spot: a
  dislocation has largely decayed by the time a 2-year strip delivers.
- `jump_intensity` → fattens the tail without moving the variance much. This is
  why the quote charges **CVaR, not VaR**: a quantile says where the tail starts
  and nothing about how far it runs.
- `obs_depth` → generational step-down. **Point at the one-sidedness.** Folding
  this into $\sigma$ would price a symmetric risk where the real one is strictly
  downward. Watch the mean/median gap widen — that gap is convexity, and the
  forward prices the mean while intuition anchors on the median.

**Two implementation points worth volunteering.**
1. The **exact** OU transition, not Euler. At monthly steps with $\kappa=1.8$,
   Euler misstates the stationary variance by several percent — same direction
   every time, straight into the quote, for no saving. There is a test for this.
2. **Jump counts come from fixed uniforms via the Poisson inverse CDF**, so
   raising $\lambda$ only ever *adds* jumps to a path. That is what makes the
   fan chart grow smoothly instead of flickering as you drag.

---

## 4. Forward curve (`curve.py`) — the headline

**Claim.** There is no cash-and-carry, so the forward is not pinned to spot by
arbitrage. It is pinned by production economics, in three separable statements.

$$F(0,T) = \mathbb{E}^{\mathbb{P}}[S_T]e^{-\lambda v(T)},
\qquad v(T) = \mathrm{sd}[\ln S_T]$$

**Why the premium is written this way.** $\lambda$ is a **Sharpe ratio**, so its
plausible range is knowable a priori (~0.1–0.5) in a way an unexplained discount
rate is not, and the premium automatically scales with the risk being laid off.
Positive $\lambda$ asserts that capacity owners — structurally long physical
compute — dominate hedging flow. Flip the sign and you are asserting buyers do.

**The bounds replace the arbitrage band.**

$$c_{\mathrm{cash}}(T) \le F(0,T) \le \mathrm{LCOC}(r+s_b, u_b)(T)$$

- Floor: capital is sunk, so a distressed operator sells to cash cost rather
  than idle. Far below LCOC — $0.18 vs $1.37.
- Ceiling: the buyer can build. **`buyer_utilisation` is the substantive
  assumption**: an operator pools demand across tenants and holds ~90%, one lab
  follows its own research calendar. Since fixed costs spread over billable
  hours, the buyer's levelised cost is much higher — and *that* is the actual
  economic reason renting beats building.

**The honest finding to lead with.** Past ~3 years the curve **violates its own
ceiling**: the structural rent persists while the deflating ceiling drags below
it. The dashboard flags it rather than clipping. Either the rent should decay
faster under competitive entry, or the ceiling's deflation is too aggressive.
I have not resolved it, and I would want data on realised entry rates to decide.

**Delivery convention follows power, not metals** — compute trades as a strip,
so the tradeable object is the average forward over the window, and the strip
quadrature is on a resampled sub-grid so the price does not step as the window
edge crosses a monthly node. (That was a visible artefact before it was fixed.)

---

## 5. Structured deal (`structured.py`)

**Claim.** The deals actually negotiated are not forwards. A buyer wants a right
to a *band* of capacity with a take-or-pay floor — that is a swing option, and
it is the same object a gas desk has priced for thirty years.

$$V_0 = \sup_{q\in\mathcal{A}}\mathbb{E}^{\mathbb{Q}}\left[
\sum_i e^{-rt_i}q_i(S_{t_i}-K) - e^{-rt_n}K\left(Q_{\min}-\sum_i q_i\right)^+\right]$$

**Why not a strip of options.** The cumulative constraints couple the periods, so
the decision depends on volume already taken: a stochastic control problem, not
a sum of independent exercise decisions. A strip of calls is a loose upper bound.

**Levers.**
- `q_max` → extrinsic value, monotonically. Set `q_max = q_min = total_min` and
  optionality collapses to zero **by construction** — that identity is the
  built-in correctness check, and it is a test.
- `total_min` → pushes the exercise boundary. Near the floor with little time
  left the contract takes volume *at a loss*, because the deficiency payment is
  worse than a small negative spread. Visible on the boundary heatmap.

**Two things to volunteer here, because they are the real work.**

1. **The accuracy is decided by the volume grid, not the regression.** A uniform
   grid with linear interpolation lost **40% of the contract value** on the
   zero-flex benchmark — the per-period offtake does not land on a node, and
   twelve interpolations of a kink bleed value downward. Recovering it needed
   121 levels and ~700 ms. The fix: let the grid and decision set share a
   quantum $q_0 = \bar q/R$, so $v_j + q_i$ is exactly node $j+i$ and the
   continuation lookup is an index shift with **no interpolation**. Exact on the
   lattice, bounded at $Rn+1$ levels, and *faster*. A test asserts the residual
   error is resolution-independent, which proves it is bias and not discretisation.
2. **Measuring optionality against a flat forward is wrong.** A 1.3× draw band
   against a 1.0× cumulative cap can take *more total volume* than the minimum
   obliges, so that difference mixes timing flexibility with a larger volume
   entitlement — overstating optionality by more than 2× at default terms. The
   benchmark is the **intrinsic** value: the best deterministic schedule under
   the same constraints on today's curve. Greedy in discounted margin is exactly
   optimal there, so it needs no solver.

**Expect.** "Your extrinsic value depends on a distribution you cannot observe."
Correct, and it is the largest model risk in the structured book: the measure
change fixes the *mean* to the curve, but with no liquid compute options nothing
pins the *shape*, and a swing is far more shape-sensitive than a forward.

---

## 6. Credit (`credit.py`)

**Claim.** Selling a fixed-price compute forward to a venture-funded AI lab is
wrong-way risk, and the sign is the whole story.

DRW short the forward ⇒ positive exposure when prices **fall**. The counterparty
is funded by sentiment that moves with compute demand ⇒ default intensity rises
when prices **fall**. Default becomes more likely exactly where the claim is
largest.

$$\lambda_t = \lambda_0\left(\frac{S_t}{S_0}\right)^{-b}
\exp(\sigma_\lambda Z^\lambda - \tfrac12\sigma_\lambda^2)$$

$$\mathrm{CVA} = (1-R)\mathbb{E}\left[\sum_k e^{-rt_k}(V_{t_k})^+
(Q_{t_{k-1}} - Q_{t_k})\right]$$

**Levers.**
- `wrong_way` → **set it to 0 and you have exactly the independence
  assumption.** At default $b = 1.5$ the pathwise charge is **1.75× ** the
  independence approximation. Averaging exposure and default probability
  separately discards the covariance term, and on this book that is not small.
- `direction` (via the quote screen) → selling is wrong-way, buying is
  **right-way**. Same counterparty, same notional, materially different charge.
  **This is why the bid-offer is asymmetric** — a symmetric quote around mid
  would be systematically mispriced on one side.
- `collateral_threshold` → caps residual exposure. Flag the caveat yourself:
  **margin period of risk is not modelled**, so this mitigation is optimistic,
  and on a jumpy underlying the MPoR add-on would not be small.

**Expect.** "Where does $\lambda_0$ come from?" Nowhere — there is no CDS curve
on a Series-B lab. That is why the archetype table is on screen as judgement
rather than buried in code, and why the quote carries a model reserve.

---

## 7. Reservation quote (`quote.py`)

**Claim.** A quote has to be a waterfall from an auditable mid, so that "why
2.71?" has six answers each challengeable on its own.

$$\mathrm{Offer} = F^{[T_1,T_2]} + \mathrm{CVA}
+ \phi\,\mathrm{CVaR}_\alpha + \mathrm{FVA}
+ \eta\sqrt{Q/\mathrm{ADV}} + z\sigma_\vartheta$$

**Three deliberate choices.**
1. **The risk charge is for warehoused risk, not hedging slippage.** There is no
   liquid forward to hedge in — that is the premise of the business. So the
   charge is on capital genuinely at risk to delivery.
2. **P&L settles against the window average**, not terminal spot. Averaging is
   strongly variance-reducing under mean reversion; using terminal spot would
   overstate the charge badly on a long window.
3. **Size is charged twice, for two reasons.** Impact is concave
   ($\sqrt{Q/\mathrm{ADV}}$, working into a thin market); the capital charge is
   linear in limit usage. The ladder shows where capital overtakes impact —
   above that size it is a balance-sheet decision, not a trading one.

**The finding to own.** The spread is **39% of mid** — bid $2.11, mid $2.57,
offer $3.11. That is not a bug to tune
away: the model is saying this risk is close to unquotable two-sided at size,
which is precisely the economic argument for structured and credit-linked deals
over market-making. **Narrow it by narrowing the priors, with evidence, not by
lowering the charge.**

**Volunteer the weakness.** The charges are added independently and they are not
independent — the same adverse scenario drives credit and risk together, so the
sum double-counts part of the tail. A joint tail measure across both would come
out somewhat below this, and that is the next thing I would build.

---

## 8. Model risk (`uq.py`)

**Claim.** In a market with thin history and no forward curve, parameter
uncertainty dominates diffusion uncertainty at every tenor past the front — and
that is computable, not a caveat.

$$\mathrm{Var}[S_T] =
\underbrace{\mathbb{E}_\vartheta[\mathrm{Var}(S_T|\vartheta)]}_{\text{market moves}}
+ \underbrace{\mathrm{Var}_\vartheta[\mathbb{E}(S_T|\vartheta)]}_{\text{I do not know the model}}$$

**The numbers to quote.** Parameter share of total variance: **1% at 3 months,
25% at 1 year, 70% at 3 years.** A single-calibration model shows you only the
first term. The second term *is* the model reserve — **13% of mid** at one
sigma.

**Levers.**
- `prior_width` → the whole point. The reserve is a function of stated priors,
  so the way to a tighter spread is evidence, not optimism.
- Variance shares: **demand growth 46%, capacity additions 42%** ($R^2 = 0.97$,
  so the linear reading is valid). Note what is *not* there: spot volatility
  contributes almost nothing to a one-year strip. **The risk is structural, not
  stochastic**, which is an argument for spending research effort on the
  capacity pipeline rather than on a better volatility model.

**Two method points.** The outer sample is a **scrambled Sobol** sequence — the
response is smooth in the parameters, so QMC converges near $O(N^{-1})$ instead
of $O(N^{-1/2})$, which is what makes 64 scenarios usable live. The sample size
snaps to a power of two, because a Sobol prefix of arbitrary length forfeits
exactly the balance property it was chosen for. And **common random numbers are
shared across the ensemble**, so the between-scenario spread is *entirely*
parameter effect rather than contaminated by inner Monte Carlo error.

**Say the limitation first.** This is a **sensitivity budget over stated priors,
not a posterior** — there is no likelihood in it. Parameters are drawn
independently when they are not (fast demand growth co-occurs with an aggressive
pipeline, which is risk-reducing). And log-uniform priors have no tails, so this
covers *parameter* error and not *model* error — the deepest uncertainty is
whether scarcity pricing is the right functional form at all, and varying its
parameters cannot express that.

---

## 9. The one observable (`implied.py`)

**Claim.** The premise — no observable forward market — is *almost* true. There
are traded ladders of "monthly average above $k" digitals on published GPU
rental indices, and a ladder of digitals is a distribution:

$$\mathbb{E}[X] = \int_0^\infty S(k)\,dk, \qquad q_\alpha = S^{-1}(1-\alpha)$$

**What it is comparable to.** A prediction-market price carries essentially no
systematic risk premium — idiosyncratic payoff, both sides fully collateralised,
zero fees — so it is comparable to the **physical** distribution, not to the
forward. The distance down to the forward is the premium being charged:
$\lambda_{\text{implied}} = \ln(\mathbb{E}^{\text{mkt}}[X]/F)/v$.

**The three readings.**
- **Front month agrees to 0.4%** ($3.04 market median vs $3.03 model, December
  2026). Structural stack validated against a traded price on a different
  index; also an upper bound on the index basis.
- **Implied one-year dispersion 0.79 vs 0.31 modelled.** Longshot bias explains
  part of it; the rest is the tail a log-uniform prior cannot express. The
  reserve is a floor.
- **Implied decay −25%/yr for H100 vs −7%/yr modelled**, and −16% to −28% across
  four generations. The obsolescence channel is too weak, and the cross-section
  is where to re-estimate it.

**Estimator, and why it is built this way.** Nonparametric over the quoted
rungs — a trapezoid on the survival function — with a fitted lognormal used
*only* outside them, and the panel reports the share of the mean that rests on
that fit (2% on the front month, 27% on the two-year one). Quantiles are
interpolated in probit space, so they are monotone by construction and degrade
to the fitted lognormal rather than running off the end of the ladder. The
probit fit is weighted by $\sqrt{S(1-S)}$: a penny of quote error moves the
probit of a 1% rung by half a sigma and that of a 50% rung by two hundredths,
so an unweighted fit is driven by the least informative rungs.

**Expect.** "Why not calibrate to it?" I do — in a mode that sits beside the
uncalibrated view rather than replacing it (§10). Calibrating *silently* is
what would destroy the only independent test; calibrating explicitly, with the
before and the after on the same axes and the posterior widths printed, spends
nothing. A prediction-market measure is still not the measure a book is marked
in, which is why the defaults stay bottom-up.

**The cross-section.** The ladders price four generations separately, so the
stack is re-solved per chip under one restriction: the scarcity cycle is
shared, cost and obsolescence are not. Each chip's clearing path is
$\theta_c(t) = \mathrm{LCOC}_c(t) m(t)\kappa_c e^{-\delta_c t}$, with
$\kappa_c$ the rent multiple relative to the H100 (1.00 / 1.99 / 1.59 / 1.57)
and $\delta_c$ that generation's own obsolescence. Set every $\delta_c$ to
zero — the null this view draws — and the log shape is identical across chips,
so **the four curves come out parallel**, and there is a test asserting they
do. The market prices −16% to −28% a year. Reconciling that with a *single
shared* step-down would need 0.35–0.50 against 0.15 assumed, which pegs the
parameter's range: the wrong instrument, and the clue that the missing channel
is per generation rather than market-wide. Inverting the other way: for the newer parts to earn the H100's rent over
cost they would have had to cost $88k / $118k / $142k against $40k / $70k /
$85k assumed — a question for a desk with a quote sheet, not for the model.

**Drawing the traded side.** Eight months per generation are a term structure,
so they are interpolated with a shape-preserving cubic (PCHIP) on log price
rather than left as a scatter. Not a natural cubic: the H100 rungs are not
monotone (2.74, 2.92, 1.86) and a natural spline dips below $2 between the last
two, inventing a quote the market never made. PCHIP hits every point and cannot
leave their hull. It is a reading aid — the fit consumes the points themselves,
with their own bid-ask weights, and never sees the interpolant.

**Expect.** "Is it real liquidity?" $2.5M resting across eight H100 months,
cent-wide books, $6.5M traded. Thin, and the far months are thinner. The
snapshot is dated and committed, so every number on screen traces to a file.

---

## 10. The curve, read backwards (`calibrate.py`)

**Claim.** Thirty-two traded contracts are enough to invert the model: *what
would the parameters have to be for this stack to have printed those prices?*
The answer turns a quote into an opinion, which is the only form a view can be
traded in.

**The model it fits.** Section 9's restriction, with the per-generation
channel the null showed was missing:

$$\theta_c(t) = \mathrm{LCOC}_c(t)\, m(t)\, \kappa_c\, e^{-\delta_c t}$$

$\delta_c$ is that generation's **own obsolescence**: the decline in its
clearing price beyond what the shared cost floor and the shared scarcity cycle
already explain. Nothing ties the four together, and nothing should — a
generation with a successor shipping sheds the marginal workload and the
frontier part does not, which is the reason four contracts trade rather than
one.

**The identification price, paid explicitly.** A decay common to every
generation *is* cost deflation, and four free $\delta_c$ absorb a common decay
exactly, so $\gamma$ and $\{\delta_c\}$ cannot both be identified from these
prices. $\gamma$ is therefore removed from the search and left at its published
value rather than fitted and reported as though it had been measured. That is
the right way round: deflation has a clean external measurement and
per-generation obsolescence has none at all. By the same argument the shared
generational step-down stays out too — the same common tilt, and only the
quoted distribution could separate it from deflation.

**The objective.** Penalised weighted least squares in logs — the posterior
mode under independent Gaussian priors:

$$\chi^2 = \sum_i \left(\frac{\ln \hat m_i - \ln m_i^{\text{mkt}}}{\sigma_i}\right)^2
+ \omega \sum_j \left(\frac{p_j - \mu_j}{\tau_j}\right)^2$$

$\sigma_i$ is half the log gap between the bid-side and ask-side integrated
ladder — the width the market puts on its own number — so a contract quoted to
a cent outvotes one quoted to fifty. $\mu_j$ is **whatever is on the slider**,
not a library default, so the fit always answers the question on screen.
$\tau_j$ is the evidence tier written as a number. The statistic matched is the
*median* on both sides: the mean would drag the risk premium into a comparison
that is supposed to be about the physical distribution.

**Separable least squares.** Both per-generation parameters are linear in logs
— $\ln\kappa_c$ is a constant on $\ln\theta$, $-\delta_c t$ is a ramp — so
conditional on the four shared parameters they are an ordinary WLS and are
removed by a projection built once. The search is four-dimensional, never
twelve. The ramp column is *not* $t$ but $At$, the reversion operator applied
to $t$, so the profiled $\delta_c$ is exactly the parameter that would have
gone into $\theta$ before simulating rather than an approximation of it. Every
searched parameter is therefore pure *curvature*: anything whose effect on a
log price is a straight line is absorbed by the $\delta_c$ and is not asked
about.

**Why it runs in half a second.** Writing the exact OU recursion out,
$x_t = \rho x_{t-1} + (1-\rho)\ln\theta_t + \varepsilon_t$, the solution
separates into $A\ln\theta$ plus an accumulated noise term that does not
involve $\theta$ at all. So the Monte Carlo block is simulated **once**, each
contract reduces to one constant $c_i = \ln\mathrm{median}_p\sum_t w_{it}
e^{e_{pt}}$, and every later evaluation is a mat-vec. A test asserts the
decomposition reproduces `spot.simulate` to 1e-12 and the window reduction to
two parts in ten thousand. The equilibrium underneath stays an exact bisection,
batched across a two-hundred-candidate population, so a cross-entropy search of
~2,000 evaluations costs about what one sequential simplex step used to.

**What it finds.** 3.1% from the traded term structures against 11.9%
uncalibrated. Demand growth 68%/yr halving every 3 months, against 42% halving
every 2 years. Investment response 0.58 against 1.4. Own obsolescence of +1.8 /
+4.5 / +18.3 / −0.7 %/yr across H100 / H200 / B200 / B300 — the generation with
a successor already shipping decaying fastest and the frontier part barely at
all, which is the right ordering and was not imposed. The residual decomposes:
11.9% uncalibrated, 5.0% with a free level and decay per generation and no
cycle at all, 3.1% with everything fitted. Most of the gap is per-generation
obsolescence; the shared cycle is worth the last two points.

**What it does not claim.** The posterior widths are printed beside the prior
widths, and the scarcity convexity comes back nearly as wide as it went in — so
it is an assumption that survived rather than a measurement. The growth
half-life pins at the bottom of its range and is reported as pinned rather than
hidden by widening the range.

**Expect.** "Isn't twelve parameters against thirty-two prices just an
interpolation?" Three answers on screen: four of the twelve are searched and
the rest are profiled; every searched one carries a prior and a reported
posterior; and each generation's December-28 contract is held out, both models
refitted, and both made to predict it — 17.5% for the structural model against
19.5% for the same levels and slopes with the shared cycle deleted, eight
parameters and no economics in them.

---

## Engineering points, if asked

- **Common random numbers everywhere.** Variates cached by `(shape, seed,
  stream)`; parameter changes re-run only the pathwise transformation. Makes it
  fast *and* makes curves slide instead of jitter — which is also what makes a
  finite-difference sensitivity meaningful at a small bump.
- **Batched equilibrium solver.** The time loop is irreducible (capacity at $t$
  depends on orders at $t-\ell$); the *scenario* loop is not. Batching gives 10×
  and is bit-identical to the scalar path — there is a test.
- **Memoisation split by dependency.** The nested Monte Carlo depends on the
  market scenario and priors, never on desk policy, so dragging risk aversion or
  ticket size is a cache hit: 83 ms instead of 450 ms.
- **Latency is displayed, not asserted.** Each panel prints its own recompute
  time. Cheap panels update on drag; the swing lattice updates on release,
  because a request per pixel makes the whole app feel slower than a clean redraw.


---

## Calibration — where every default comes from

`notes/calibration.md` is the parameter-by-parameter record: value, source,
and which of four tiers it sits in — **measured** (read off a published series
or filing, 13 of them), **derived** (arithmetic on measured quantities, 6),
**fitted** (solved so the model reproduces an observed price, 2) or
**judgement** (nothing observable pins it, 12).

Three things from it are worth having ready:

1. **Only one parameter is fitted to price.** `scarcity_alpha = 1.10` is solved
   so the structural clearing price reproduces Silicon Data's H100 index at
   $3.05 on 30 November 2026. Everything upstream of it is bottom-up. If asked
   "did you just curve-fit this?", that is the answer: one degree of freedom,
   on one observable, and it is labelled on the control.
2. **Demand growth is an equilibrium restriction, not a view.** Published
   forecasts span 2.4× to 30× a year, so none is used. Net supply growth is
   6.5/11.0 − 0.18 = 0.41/yr and the index has been range-bound for two and a
   half years, so demand must be growing at about 0.41/yr. `demand_cagr = 0.42`.
3. **The published index understates volatility, measurably.** Its own daily
   returns have lag-1 autocorrelation of −0.33 and realise 19.9% annualised;
   the unsmoothed hyperscaler series realises 31%. `sigma = 0.40` reproduces
   0.229 at three months and 0.313 at one year — both measured anchors at once.
