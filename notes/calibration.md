# Calibration record — 1 December 2026

Every default in this repository, where the number comes from, and how hard it
is standing on. Written so that an interviewer can pick any slider and be told
immediately whether it is **measured**, **derived**, **fitted**, or
**judgement** — and so that it can be re-run when the evidence moves.

The four tiers matter more than the numbers:

| Tier | Meaning | Count |
|---|---|---|
| **Measured** | read off a published series or filing | 13 |
| **Derived** | arithmetic on measured quantities, shown below | 6 |
| **Fitted** | solved so the model reproduces an observed price | 2 |
| **Judgement** | no observable pins it; stated and owned | 12 |

Everything not listed here is a numerical or desk-policy setting (path counts,
risk aversion, CVaR level, ticket size, book limit) and is not a claim about
the world.

Sources are secondary wherever a primary one is paywalled or does not exist;
that is flagged each time. Nothing here is audited data, and the market itself
is three years old, so the honest claim is **"this is the best number available
on 1 December 2026"**, not "this is the number".

---

## 1. Spot level — measured

| Parameter | Value | Basis |
|---|---|---|
| `spot.s0` | **$3.05**/GPU-hr | Silicon Data H100 rental index (SDH100RT, neo-cloud) printed **$3.04 on 30 November 2026**, inside a $2.93–3.13 range for the month |

Read directly from [Silicon Data's index page](https://www.silicondata.com/products/silicon-index/h100).
Two caveats worth raising before someone else does:

- That page's FAQ states $2.53 while its header and table both state $3.04 for
  the same date. The table is used. **The headline number in this market is
  internally inconsistent on the vendor's own page** — which is the single best
  one-line argument for why a desk needs its own curve.
- Cross-provider dispersion is enormous: the same silicon rents from $1.38 to
  $12.29 ([emma.ms](https://www.emma.ms/blog/nvidia-h100-cloud-gpu)), so any
  "the price of compute" is an index convention, not an observation.

## 2. Cost stack — measured and derived

| Parameter | Value | Tier | Basis |
|---|---|---|---|
| `cost.gpu_capex` | **$35,000**/GPU | derived | 8-GPU HGX H100 system ~$285k ⇒ $35.6k/GPU with server, NVLink and networking; a bare card is $25–31k ([mercatus-ai](https://www.mercatus-ai.com/blog/h100-server-price), [intuitionlabs](https://intuitionlabs.ai/articles/data-center-gpu-prices)) |
| `cost.gpu_life` | **6.0** yr | measured | the life hyperscalers disclose: Alphabet 6, Oracle 6, Microsoft 2–6, Meta ~5.5, Amazon 5–6; CoreWeave depreciates GPUs over 6 ([useluminix](https://www.useluminix.com/reports/industry-analysis/gpu-depreciation-debate), [capefearadvisors](https://capefearadvisors.substack.com/p/coreweave-twenty-seven-years)) |
| `cost.dc_capex` | **$12,500**/GPU | derived | Goldman puts next-generation AI facilities at **$15–20M per MW** including $2,500/kW of new power ([Goldman Sachs](https://www.goldmansachs.com/insights/articles/tracking-trillions-the-assumptions-shaping-scale-of-the-ai-build-out)). At 0.700 kW × PUE 1.20 = **0.84 kW of grid draw per GPU**, $15M/MW ⇒ $12,600. JLL's shell-only $11.3M/MW ⇒ $9,492 |
| `cost.dc_life` | **15** yr | measured | power and cooling plant stays productive 10–15 years, and that is what this capex mostly is; Microsoft is extending the *shell* to 25 years from FY27 ([Baxtel](https://baxtel.com/news/microsoft-extends-data-center-useful-life-to-25-years-as-cloud-revenue-rises-30), [DCK](https://www.datacenterknowledge.com/investing/ai-is-redefining-data-center-ownership-multiple-assets-multiple-timelines)) |
| `cost.wacc` | **0.13**/yr | derived | CoreWeave's GPU term loans price at **~9.4% dollar-weighted** and its unsecured paper has traded near **18%**; a 70/30 debt/equity structure blends to ~13% ([CCIR](https://ccir.io/research/coreweave-debt-by-entity), [exent](https://www.exent.ai/resources/coreweave-debt-explained)) |
| `cost.gpu_power_w` | **700** W | measured | H100 SXM board power |
| `cost.pue` | **1.20** | measured | Uptime's 2026 industry average is **1.52** and has barely moved in seven years, but new builds "routinely report 1.3 or lower" and Goldman's AI-datacentre baseline assumes 1.2; Google's fleet runs 1.09 ([Uptime 2026](https://intelligence.uptimeinstitute.com/resource/uptime-institute-global-data-center-survey-2026), [Google](https://www.datacenters.google/efficiency)) |
| `cost.power_price` | **$65**/MWh | measured | EIA industrial average ~$87/MWh; ERCOT sleeved PPA $45–58; LevelTen North American solar PPA index ~$64, wind ~$79; S&P newbuild ERCOT solar $40.6–41.3 ([LevelTen via epignosis](https://epignosisinsights.com/blog/data-center-renewable-energy-ppas-trends-opportunities), [S&P](https://www.spglobal.com/energy/en/news-research/blog/electric-power/033026-north-americas-ppa-market-beyond-volumes)) |
| `cost.om_rate` | **0.04** /yr | measured | data-centre maintenance benchmarks run **1.8–4% of capex a year**; critical-equipment contracts alone are quoted at 5–8% of that equipment's capex ([caeled](https://www.caeled.com/blog/data-center-lighting/data-center-maintenance-budgeting-cost-benchmarks-predictive-strategies-and-modeling-tools/), [Thunder Said Energy](https://thundersaidenergy.com/downloads/data-centers-the-economics/)) |
| `cost.utilisation` | **0.85** | measured | Meta's Research SuperCluster reports **83–85%** average cluster utilisation; neocloud revenue is contracted (CoreWeave backlog **$104.2bn at 30 Jun 2026**), so billable hours track contracted hours ([CoreWeave 8-K](https://www.sec.gov/Archives/edgar/data/0001769628/000176962826000362/coreweave2q26earningspress.htm)) |

**Result: LCOC = $1.678/GPU-hr**, of which 70% is accelerator capital recovery,
15% facility capital, 11% O&M and **3% energy**. Cash cost is **$0.243**.

Against the $3.05 index this says **55% of the spot price is production cost
and 45% is scarcity rent** — and the 13× gap between levelised and cash cost is
the number that matters in a downturn, because it is the price below which
capacity actually switches off.

## 3. Market structure

| Parameter | Value | Tier | Basis |
|---|---|---|---|
| `struct.capacity0` | **11.0** M GPU | derived | Epoch AI counts ~**4M Hopper + 3M Blackwell shipped through October 2025**, consistent with NVIDIA's own statement; 2026 adds ~**6.5M** data-centre accelerator units across all vendors, against ~18%/yr retirement ([Epoch](https://epoch.ai/data/ai-chip-sales-documentation/methodology), [presenc](https://presenc.ai/research/gpu-shipment-tracker-blackwell-rubin-2026)) |
| `struct.demand0` | **10.1** M GPU | derived | set so utilisation starts at **0.918** — the market is physically tight: HBM is allocated out through 2026, CoWoS is booked past mid-2027, and CoreWeave has 1.5 GW live against 3.7–4.2 GW contracted |
| `struct.pipeline` | **6.5** M GPU/yr | measured | the 2026 shipment run-rate across NVIDIA, AMD, Intel and hyperscaler custom silicon |
| `struct.pipeline_cap` | **14.0** M GPU/yr | judgement | the four largest designers took **over 90% of global CoWoS capacity and HBM supply in 2025** while using only 12% of advanced logic; HBM is "fully allocated through 2026" and CoWoS "through at least mid-2027". One upside 2027 model implies ~34M units of *all* silicon types ([404k](https://404kresearch.substack.com/p/gpu-and-ai-accelerators-move-toward), [fusionww](https://www.fusionww.com/insights/inside-the-ai-bottleneck-cowos-hbm-and-2-3nm-capacity-constraints-through-2027)) |
| `struct.demand_cagr` | **0.42**/yr | **derived** | see below |
| `struct.build_lag_months` | **18** | measured | JLL puts a 50 MW facility at **~18 months**; hyperscale builds run 18–24 and concept-to-commissioning 18–30. GPU servers themselves ship in weeks — the lag is concrete and switchgear, not silicon ([JLL via archdesk](https://archdesk.com/blog/global-ai-data-center-construction-2026), [gr1d](https://gr1d.us/insights/how-a-data-center-is-built)) |
| `struct.obsolescence` | **0.18**/yr | derived | 1/5.5 years, matching the disclosed server lives above |
| `struct.util_threshold` | **0.85** | judgement | the ~15% reserve margin at which power markets start pricing scarcity |
| `struct.scarcity_alpha` | **1.10** | **fitted** | solved so the structural clearing price reproduces $3.05 |
| `struct.scarcity_beta` | **1.60** | judgement | convexity borrowed from power-market supply stacks |
| `struct.demand_elasticity` | **0.35** | judgement | short-run only: within a quarter the workloads are already committed |
| `struct.invest_elasticity` | **1.4** | judgement | at these defaults the supply ceiling binds first, so this **saturates above ~1.4** |
| `struct.demand_growth_terminal` | **0.15**/yr | judgement | Counterpoint has the AI-ASIC market compounding at 34% to 2027; this is the slower world beyond it |
| `struct.demand_growth_halflife` | **2.0** yr | judgement | nothing observable pins it, and it carries most of the risk premium |

### Demand growth is identified off the supply side, not off a forecast

Published demand forecasts are useless for this purpose. They disagree by an
order of magnitude: Deloitte says compute demand rises **4–5× a year** to 2030;
one token-demand survey reports a measured **7–30× a year** with ~10× as the
central estimate; a more conservative model has demand at **2.4×** end-2026
levels by end-2027 ([Deloitte](https://www.deloitte.com/us/en/insights/industry/technology/technology-media-and-telecom-predictions/2026/compute-power-ai.html),
[umans](https://blog.umans.ai/blog/the-token-gap/), [TMT Analyst](https://thetmtanalyst1.substack.com/p/ai-compute-will-grow-fivefold-by)).
Picking one is a coin toss.

So the model does not pick one. It identifies demand growth from quantities and
one price fact:

$$g_{\text{demand}} \;=\; \underbrace{\frac{\text{pipeline}}{\text{fleet}} - \delta}_{\text{net supply growth}} \;=\; \frac{6.5}{11.0} - 0.18 \;=\; 0.41/\text{yr}$$

because the rental index has been **range-bound for two and a half years** —
Silicon Data's neo-cloud medians run $2.99 (2024 H2), $3.50 (2025 H1), $3.33
(2025 H2), $3.04 (Nov 2026) — and a market that absorbs 41%/yr of net new
supply at a flat price is a market whose demand is growing at about 41%/yr.

`demand_cagr = 0.42` is that number. It is an **equilibrium restriction, not a
view**, and it is the single step in the calibration most worth being
challenged on.

## 4. Spot dynamics

| Parameter | Value | Tier | Basis |
|---|---|---|---|
| `spot.sigma` | **0.40**/yr | derived | set so **total 1-year log-vol = 0.31**; see below |
| `spot.kappa` | **1.4**/yr | judgement | ~6-month half-life. On-demand capacity reallocates in days, but the level that matters re-anchors only as 1-year reserved contracts roll |
| `spot.jump_intensity` | **2.0**/yr | derived | 2023–2026 supplies roughly two *named* repricing events a year: AWS cutting H100 ~30% in June 2025, a documented +10% index spike, each export-control round |
| `spot.jump_mean` | **−0.06** log | judgement | the documented down-moves are larger than the up-moves |
| `spot.jump_vol` | **0.20** log | judgement | |
| `spot.obs_intensity` | **1.00**/yr | measured | NVIDIA is on an annual cadence: Hopper 2022, Blackwell 2024, Blackwell Ultra 2025, **Vera Rubin shipping November 2026** |
| `spot.obs_depth` | **0.15** | measured | A100 rents eroded **~15–18%/yr** on the Ornn index; a vendor retention curve puts the A100 at 95/85/70/55/40% of launch value in years one to five ([xenospectrum](https://xenospectrum.com/en/a16z-gpu-rental-premium-ornn-index/), [Spheron](https://www.spheron.network/blog/gpu-depreciation-in-2026-how-fast-h100s-and-h200s-lose-value/)) |

### The published index understates volatility, and by how much is measurable

Taking the 30 daily SDH100RT prints for November 2026 and annualising the
standard deviation of daily log returns gives **19.9%** (13.5% from weekly
sampling). That is a *floor*, not an estimate, and the index itself says why:
the lag-1 autocorrelation of its daily returns is **−0.33**, and an independent
comparison of GPU indices found Silicon Data has "the most aggressive data
smoothing" and the lowest dispersion of the four — a $0.21 standard deviation
against Ornn's $1.19 ([Hyperbolic](https://www.hyperbolic.ai/blog/gpu-rental-indices-challenges)).

The unsmoothed evidence is larger. Silicon Data's own *hyperscaler* series
(medians $7.76 → $7.92 → $9.34 → $8.96 → $6.94 → $6.26 over 2023 H2 to 2025 H2)
realises **31%** annualised across its six-monthly steps.

`sigma = 0.40` reproduces both anchors at once:

| Tenor | Model total log-vol | Measured |
|---|---|---|
| 3 months | **0.229** | 0.199 (smoothed daily index) |
| 1 year | **0.313** | 0.31 (unsmoothed hyperscaler series) |
| 3 years | **0.323** | — |

Note that long-dated vol barely exceeds one-year vol. That is mean reversion at
work, and it is the reason a three-year forward is *not* three times as risky as
a one-year one — a conclusion a lognormal model would get badly wrong.

## 5. Forward curve

| Parameter | Value | Tier | Basis |
|---|---|---|---|
| `curve.deflation` | **0.30**/yr | measured | Epoch AI: hardware performance per dollar improves **~30% a year** for leading data-centre GPUs, so hardware at fixed performance gets ~30% cheaper each year; purchase-weighted since 2023 the rate is **49%/yr** (90% CI 36–66%) ([Epoch](https://epoch.ai/data-insights/price-performance-hardware), [Epoch](https://epoch.ai/data-insights/chip-performance-per-dollar)) |
| `curve.sharpe` | **0.35** | measured | the commodity futures risk premium has a Sharpe ratio of **~0.40** over 1959–2004 (Gorton–Rouwenhorst) and **0.36** over 1871–2018 ([NBER w10595](https://www.nber.org/system/files/working_papers/w10595/w10595.pdf), [Summerhaven](https://summerhavenim.com/wp-content/uploads/2020/03/Commodity-Risk-Premium-1871-to-2018.pdf)) |
| `curve.buyer_wacc_spread` | **0.10**/yr | derived | unsecured AI-infrastructure paper near **18%** against secured GPU loans at **7–9%** |
| `curve.buyer_utilisation` | **0.50** | measured | surveys put **81–86% of enterprises** running AI workloads at 50% utilisation or less; Cast AI's 23,000-cluster study reports an average nearer 5% ([SDxCentral](https://www.sdxcentral.com/news/kubernetes-efficiency-is-going-backwards-as-ai-drives-gpu-waste/)) |
| `curve.buyer_build_lag` | **1.50** yr | measured | the same ~18-month facility build the operator faces |

### An out-of-sample check on the curve

The model forward at one year is **$2.54** against a $3.05 spot — a 17%
discount. There is one semi-observable comparable: SemiAnalysis's 1-year H100
*reserved* index, which rose from **$1.70/hr in October 2025 to $2.35/hr by
March 2026**, and vendor benchmarks put 1-year reserved contracts at **20–50%
below on-demand** ([apex36tech](https://www.apex36tech.com/blog/h100-gpu-prices-just-reset-ai-feature-unit-economics),
[Compute Exchange](https://compute.exchange/blogs/reserved-gpus-contract-length)).

So the model's 17% sits at the **tight end** of the observed 20–50% band. Two
honest readings, and the dashboard will not choose between them: either the
risk premium is too small, or a reserved rate is not a forward at all — it
bundles availability, support and a service level, and should trade below one.
This is the comparison to put in front of a client, not to hide from them.

## 6. Credit

| Parameter | Value | Tier | Basis |
|---|---|---|---|
| `credit.hazard0` | **0.035**/yr | measured | Moody's Q1-2026 forward-looking 1-year PD for US high-yield is **3.2%** ([Moody's](https://www.moodys.com/web/en/us/insights/credit-risk/private-credit/lend-extend-and-then.html)) |
| `credit.recovery` | **0.40** | measured | Moody's ultimate-recovery data puts senior unsecured bonds at **38%** (36.7% over 1982–2010), and 40% is the standard CDS convention |
| `credit.rate` | **0.040**/yr | derived | SOFR implied by 2026 GPU-loan pricing: SOFR+225bp printed at ~5.9%, SOFR+325bp at 7–7.5% ⇒ SOFR ≈ 3.6–4.2% |
| `credit.wrong_way` | **1.5** | judgement | nothing observable pins it; this is the assumption the tab exists to stress |
| `credit.frailty_vol` | **0.45** | judgement | |

Counterparty archetypes, anchored to S&P's 1981–2024 one-year averages
(investment grade **0.08%**, BB 0.56%, B **2.93%**, CCC/C **26.1%**) and
grossed up where a risk-neutral intensity is wanted rather than a
through-the-cycle frequency:

| Archetype | hazard | Anchor |
|---|---|---|
| Hyperscaler (IG) | 0.002 | S&P 1-yr IG 0.08%, grossed up for the spread/default wedge |
| Listed neocloud (HY) | 0.035 | Moody's Q1-26 US HY 1-yr PD 3.2% |
| Funded AI lab (late stage) | 0.070 | between HY and venture |
| Series-B AI lab | 0.180 | **75%** of VC-backed firms never return capital (HBS, ~2,000 companies); over a seven-year window that is 17.8%/yr |
| Crypto/GPU reseller | 0.260 | S&P 1-yr CCC/C 26.1%, 1981–2024 |

The honest caveat, stated on the tab: CoreWeave's **CDS has traded past 855bp**
and its unsecured bonds near 18% yield, which on a 40% recovery implies a
risk-neutral intensity nearer **14%** — four times the rated-universe 3.2%.
Where a traded spread exists it should beat a default study, and for CVA the
risk-neutral measure is the correct one. That substitution is a slider move.

## 7. Deal terms — conventions, not calibration

`swing.strike` defaults to **$2.55**, which is at the money on the one-year
strip ($2.55 against a decision-grid average of $2.54), so the panel's opening
read is pure optionality. The take-or-pay band (70–100% of nominal, 0–130% per
period) follows gas and LNG practice — annual contract quantity with upward and
downward quantity tolerances — but **no public source gives a standard minimum
percentage of ACQ**, so these are stated deal terms rather than market data.

---

## What changed at the headline level

| Finding | Old defaults | Calibrated |
|---|---|---|
| Levelised cost of compute | $1.37 | **$1.68** |
| Scarcity rent share of spot | 38% | **45%** |
| Energy share of cost | 4% | **3%** |
| 1-year forward | — | **$2.54** vs $3.05 spot |
| 1-year total log-vol | 0.38 | **0.313** (measured) |
| Parameter share of variance at 3y | 53% | **70%** |
| Top-2 drivers of the 1-year strip | 84% | **88%** (demand growth 46%, additions 42%), R² 0.97 |
| Two-sided spread | 43% of mid | **39% of mid** (bid $2.11 / mid $2.57 / offer $3.11) |
| Self-build ceiling breached | yes, beyond ~3y | **no** — an 18-month buyer build lag means there is nothing to build into at the front of the curve |

### Three conclusions that reversed

1. **The capacity cycle is no longer the story.** At the calibrated parameters
   the supply-chain ceiling binds before the investment response does, so
   utilisation never leaves 0.92–0.94 and the curve's shape is **cost deflation
   at 30%/yr**, not an overshoot. Setting the investment response to zero now
   makes prices *worse*, not flatter — $5.87 at three years instead of $2.15 —
   because without a response nothing absorbs 42%/yr demand growth.
2. **The supply-chain ceiling is the most consequential number in the model.**
   Hold everything else and move it alone: at 8 M GPU/yr the three-year price
   is **$4.63**; at 14 it is **$2.15**; at 30 it is **$1.20**. HBM allocation
   is worth more to this curve than any demand forecast.
3. **The "+0.4% Longstaff–Schwartz in-sample bias" was misattributed, and the
   recalibration is what exposed it.** Moving the delivery window off zero
   turned the residual into +1.34%, which a genuine estimator bias would not
   do. The cause: `swing_value` was discounted to the first decision date
   while `forward_equivalent` and `intrinsic` were discounted to time zero, so
   their ratio was exactly $e^{r t_1}$. **Now fixed** — `price()` applies the
   stub discount $e^{-r\,t_{\text{dec}[0]}}$ — and the zero-flex contract
   reproduces its closed-form value to **9×10⁻¹⁵ at every lattice resolution**.
   The swing value at defaults falls 1.34% to $2.695 and optionality to $2.514,
   still 93% of contract value.

   Two lessons worth stating out loud. First, *resolution independence was the
   wrong test*: a constant multiplicative offset is also resolution
   independent, so that check could never have distinguished a missing
   discount factor from estimator bias. Second, *the tolerance was the bug's
   hiding place* — the zero-flex assertion allowed 2% of contract value, and
   the error was 1.34%. It is now an equality to nine places, which is what an
   identity deserves.

## Reproducing this

```bash
./run.sh                 # dashboard on :8050
python -m unittest discover -s tests   # 55 invariant tests
```

The fitted and derived numbers are solved, not typed. `scarcity_alpha` comes
from a Brent solve on the clearing price against $3.05; `sigma` from matching
total log-vol to 0.31; `demand_cagr` from the net-supply-growth identity above;
`dc_capex` from $15M/MW × 0.84 kW/GPU. Re-deriving any of them is a few lines
against the modules in `compute_markets/`.
