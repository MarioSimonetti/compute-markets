/* Screen 0 -- the cover-letter annex, productionised.
 *
 * The annex proposed a framework in seven sections; this screen is that
 * framework running, with every equation it quoted evaluated live rather than
 * described.  It is deliberately independent of the structural stack on the
 * screens that follow: same question, a different answer, so the two can be
 * compared instead of being quietly merged.
 */

import { useEndpoint } from "../api";
import type { Annex as A, Vals } from "../api";
import { XY } from "../charts/XY";
import type { Series } from "../charts/XY";
import { Segmented, Waterfall } from "../charts/Bars";
import { money, num, pct, tenor } from "../charts/kit";
import { Card, Chip, Eqn, Lede, Note, Say, Stat, Stats } from "../components/ui";

export function Annex({ vals }: { vals: Vals }) {
  const { data: d, error } = useEndpoint<A>("/api/annex", vals, 260);
  const an = d?.anchor;
  const q = d?.quote;

  // Figure 1: the synthetic history, then the fan and the median.
  const fig1: Series[] = d ? [
    { id: "b90", name: "5–95% projection", color: "var(--c-spot)", kind: "band",
      x: d.t, y: d.fan.p95, y2: d.fan.p05, quiet: true, opacity: 0.08 },
    { id: "b50", name: "25–75% projection", color: "var(--c-spot)", kind: "band",
      x: d.t, y: d.fan.p75, y2: d.fan.p25, quiet: true, opacity: 0.13 },
    ...d.sample.map((y, i): Series => ({
      id: `p${i}`, name: `path ${i + 1}`, color: "var(--muted)", x: d.t, y,
      width: 0.8, opacity: 0.4, quiet: true, hideLegend: true,
    })),
    { id: "hist", name: "Spot index (synthetic history)", color: "var(--ink-2)",
      x: d.hist_t, y: d.hist_s, width: 1.4 },
    { id: "med", name: "Median path", color: "var(--c-forward)", x: d.t,
      y: d.fan.p50, width: 2.6, label: true },
  ] : [];

  // Figure 2: prior band, posterior band, the curve, and the indications.
  const fig2: Series[] = d ? [
    { id: "pri", name: "90% prior band", color: "var(--muted)", kind: "band",
      x: d.tau, y: d.prior.hi, y2: d.prior.lo, quiet: true, opacity: 0.09 },
    { id: "pos", name: "90% posterior band", color: "var(--c-param)",
      kind: "band", x: d.tau, y: d.post.hi, y2: d.post.lo, quiet: true,
      opacity: 0.18 },
    { id: "f", name: "F(0,T), closed form", color: "var(--c-forward)",
      x: d.tau, y: d.curve, width: 2.6, label: true },
    { id: "pm", name: "Posterior median", color: "var(--c-param)", kind: "dash",
      x: d.tau, y: d.post.median, width: 1.6 },
    // width 0 leaves the markers and drops the joining line: these are
    // scattered observations, not a curve.
    { id: "ind", name: "Bilateral indications", color: "var(--c-rent)",
      kind: "dots", x: d.ind.tau, y: d.ind.price, width: 0 },
    { id: "ilo", name: "±2σ on each indication", color: "var(--c-rent)",
      kind: "dots", x: d.ind.tau, y: d.ind.lo, width: 0, opacity: 0.5 },
    { id: "ihi", name: "±2σ", color: "var(--c-rent)", kind: "dots",
      x: d.ind.tau, y: d.ind.hi, width: 0, opacity: 0.5, hideLegend: true },
  ] : [];

  return (
    <>
      <Lede title="The annex, running. A first-principles forward on an asset with no forward market."
        tag="annex · the cover letter">
        Seven sections of the application annex, evaluated rather than
        described: a full-cost anchor and a cash-cost floor from production
        economics, Schwartz–Smith dynamics with obsolescence modelled
        <i> explicitly</i> rather than absorbed into a volatility number, a
        closed-form forward, and a quote whose width splits into unhedgeable
        risk and model ignorance. <b>Illustrative parameters and synthetic
        market evidence throughout</b> — this is the working sketch, not the
        calibrated stack on the screens that follow.
      </Lede>

      {error && <div className="err">API error: {error}</div>}

      <Stats>
        <Stat k="Full-cost anchor" v={money(an?.full_cost, 2)}
          s="where new supply gets built" color="var(--c-cost)" />
        <Stat k="Cash-cost floor" v={money(an?.cash, 2)}
          s="where renting stops" color="var(--c-cash)" />
        <Stat k="Parity cap" v={money(d?.parity_cap, 2)}
          s="what the successor allows" color="var(--c-ceiling)" />
        <Stat k="Strip fair value" v={money(q?.fair, 3)}
          s="E^Q[Π], closed form" color="var(--c-forward)" />
        <Stat k="Half-spread" v={money(q?.half_spread, 3)}
          s={`${pct(q?.spread_pct, 0)} of mid, two-sided`} color="var(--warn)" />
        <Stat k="CVA now" v={`${num(d?.cva.now_bp, 0)} bp`}
          s={`of notional at ρ = ${num(vals["annex.rho_hs"], 2)}`}
          color="var(--c-offer)" />
      </Stats>

      <div className="g-5-7">
        <Card title="(1) What a delivered GPU-hour costs to make"
          claim="capital recovery over billable hours, plus cash cost — the anchor and the floor"
          chip={<Chip ms={d?.ms} />}>
          <Segmented segments={[
            { name: "Capital recovery", value: an?.recovery ?? 0, color: "var(--c-cost)" },
            { name: "Energy", value: an?.energy ?? 0, color: "var(--s3)" },
            { name: "Opex", value: (an ? an.cash - an.energy : 0), color: "var(--c-cash)" },
          ]} />
          <Eqn>
            {"S̄_FC = C₀·a(r,n) / (8760·u)  +  P·PUE·p_e + c_op\n"}
            {"a(r,n) = r / (1 − (1+r)^(−n))"}
          </Eqn>
          <Say>
            <b>Two bounds, not one.</b> {money(an?.full_cost, 2)} is where new
            supply gets built, so it is the long-run attractor. {money(an?.cash, 2)}{" "}
            is where an owner stops renting at all — once capex is sunk, spot
            can trade far below full cost in a glut, exactly as in shipping and
            power. The annuity factor is {num(an?.annuity, 4)}.
          </Say>
          <Note items={[
            <><b>Equation (2) is the third bound.</b> A buyer will not pay more
              per unit of work for the old part than for the new one, so{" "}
              {money(d?.parity_cap, 2)} caps this generation given the
              successor's price, the throughput ratio and a switching cost.
              That is the channel through which a launch reprices the
              incumbent overnight.</>,
            <><b>Utilisation is the violent input.</b> Capital recovery scales
              as 1/u while cash cost does not, so halving utilisation nearly
              doubles the anchor and leaves the floor where it is.</>,
          ]} />
        </Card>

        <Card title="Figure 1 — synthetic history and the projection"
          claim="(3)–(6) simulated: two factors, smooth erosion, and a Poisson ladder of launches"
          chip={<Chip ms={d?.ms} />}>
          <XY w={660} h={238} series={fig1}
            hLines={[
              { y: an?.full_cost, label: `full-cost anchor ${money(an?.full_cost, 2)}`,
                color: "var(--c-cost)" },
              { y: an?.cash, label: `cash-cost floor ${money(an?.cash, 2)}`,
                color: "var(--c-cash)" },
            ]}
            vLines={[{ x: 0, label: "today" }]}
            xLabel="Years from today" yLabel="USD per GPU-hour" yMin={0}
            yFmt={(v) => money(v, 2)} xFmt={(v) => num(v, 1)}
            tipTitle={(v) => `${num(v, 2)} years`} />
          <Eqn>
            {"ln S_t = ln D_t + χ_t + ξ_t,   dχ = −κχ dt + σ_χ dW^χ,   dξ = μ_ξ dt + σ_ξ dW^ξ\n"}
            {"D_t = e^(−δt) (1−J)^(N_t),   N_t ~ Poisson(λt)"}
          </Eqn>
          <Say>
            The median drifts <i>through</i> the full-cost anchor as
            obsolescence bites, and the cash-cost floor bounds the downside.
            Neither is imposed: the drift is δ plus λJ, and the floor is drawn,
            not clipped, so a projection that violates it is visible rather
            than hidden.
          </Say>
        </Card>
      </div>

      <Card title="Figure 2 — structure is the prior, the market is the likelihood"
        claim="(7)–(9): closed-form forward, Bayesian band, and what each indication buys"
        chip={<Chip ms={d?.ms} extra={`ESS ${num(d?.ess, 0)}/${d?.n_post ?? 0}`} />}>
        <XY w={1020} h={230} series={fig2} yMin={0}
          hLines={[
            { y: an?.full_cost, label: "full-cost anchor", color: "var(--c-cost)" },
            { y: an?.cash, label: "cash-cost floor", color: "var(--c-cash)" },
          ]}
          xLabel="Delivery tenor T (years)" yLabel="USD per GPU-hour"
          yFmt={(v) => money(v, 2)} xFmt={(v) => tenor(v)}
          tipTitle={(v) => `${tenor(v)} forward`} />
        <Eqn>
          {"F(t,T) = D_t e^(−δτ) e^(−λ^Q J τ) exp( e^(−κτ)χ_t + ξ_t + A(τ) )\n"}
          {"y_i = ln F(t_i,T_i;Θ) + ε_i,   ε_i ~ N(0, s_i²)"}
        </Eqn>
        <Say>
          <b>The band is the deliverable, not the line.</b> With no indications
          the 1-year band is {pct(100 * (d?.prior_1y ?? 0), 0)} wide; the{" "}
          {num(vals["annex.n_ind"], 0)} synthetic indications pull it to{" "}
          {pct(100 * (d?.band_1y ?? 0), 0)}, with an effective sample size of{" "}
          {num(d?.ess, 0)} out of {d?.n_post ?? 0} draws. The likelihood is
          doing the work — drag the indication count to zero and the posterior
          collapses back onto the prior, because nothing else is holding it in.
        </Say>
        <Note items={[
          <><b>No model switch as the market arrives.</b> Each quote is just
            another observation with its own variance: wide for a one-off
            bilateral indication, tight for an exchange print. The curve hands
            over from structural to market-implied continuously, which is the
            whole reason for putting structure in the prior rather than in a
            hard constraint.</>,
          <><b>Error bars widen with tenor by construction.</b> s_i is set to
            grow with T, so a three-year indication moves the posterior far
            less than a six-month one. That is an assumption on screen, not a
            fitted result.</>,
          <><b>This is parameter uncertainty, not model uncertainty.</b> Every
            draw is still Schwartz–Smith with a Poisson ladder. If that
            functional form is wrong, nothing in this band says so.</>,
        ]} />
      </Card>

      <div className="grid2">
        <Card title="(10) The width, decomposed"
          claim="unhedgeable risk and model ignorance — each defensible on its own terms"
          chip={<Chip ms={d?.ms} />}>
          <Waterfall w={600} h={209} yLabel="USD per GPU-hour"
            items={[
              { label: "E^Q[Π]", value: q?.fair ?? 0, kind: "abs" },
              { label: "Unhedgeable risk", value: q?.risk_charge ?? 0, kind: "rel" },
              { label: "Model ignorance", value: q?.model_charge ?? 0, kind: "rel" },
              { label: "Offer", value: 0, kind: "total" },
            ]} />
          <Eqn>
            {"p^(ask/bid) = E^Q[Π] ± ( γ/2 · Var^P[Π − h*H] + M_α )\n"}
            {"h* = Cov^P(Π,H) / Var^P(H)"}
          </Eqn>
          <Say>
            Hedging with the index at delivery start removes{" "}
            {pct(100 * (q?.hedge_r2 ?? 0), 0)} of the variance at h* ={" "}
            {num(q?.h_star, 2)}; the rest is what the desk actually warehouses.{" "}
            <b>Model ignorance is {pct(100 * ((q?.model_charge ?? 0) / Math.max(q?.half_spread ?? 1, 1e-9)), 0)} of
            the half-spread here</b> — so the route to a tighter quote is more
            evidence, not more courage. Bid {money(q?.bid, 3)} / offer{" "}
            {money(q?.offer, 3)}.
          </Say>
        </Card>

        <Card title="Figure 3 — CVA against wrong-way correlation"
          claim="(11) by joint Monte Carlo: hazard and price shocks driven together"
          chip={<Chip ms={d?.ms} />}>
          <XY w={600} h={209} series={d ? [{
            id: "cva", name: "CVA", color: "var(--c-offer)", kind: "dots",
            x: d.cva.rho, y: d.cva.bp, width: 2,
          }] : []}
            vLines={[{ x: -(vals["annex.rho_hs"] ?? 0), label: "current" },
              { x: 0, label: "independence", color: "var(--muted)" }]}
            xLabel="Wrong-way correlation −ρ(h,S)   (price falls ⇒ hazard rises)"
            yLabel="CVA (bp of notional)" yMin={0}
            yFmt={(v) => num(v, 0)} xFmt={(v) => num(v, 1)}
            tipTitle={(v) => `−ρ = ${num(v, 2)}`} />
          <Eqn>
            {"CVA = (1−R) ∫₀^T E^Q[ B(0,t) V_t⁺ h_t e^(−∫₀^t h_s ds) ] dt"}
          </Eqn>
          <Say warn>
            We are <i>short</i> the forward, so exposure is positive exactly
            when the price falls — and that is when a GPU-collateralised
            borrower's revenue and collateral fall together. Moving from mild
            right-way to strong wrong-way lifts CVA by{" "}
            <b>{pct(100 * (d?.cva.lift ?? 0), 0)}</b>. Ignoring the correlation
            systematically under-prices precisely the trades most likely to go
            wrong.
          </Say>
        </Card>
      </div>

      <Card title="(7) A valuation model that survives due diligence"
        claim="the part of the job that is process rather than mathematics"
        chip={<Chip ms={d?.ms} />}>
        <Note title="Four controls, and what each one catches" items={[
          <><b>Documented assumptions.</b> Every structural input in (1)–(2)
            carries a source, an owner and a review date. On this dashboard
            that is the evidence badge on each slider — measured, derived,
            fitted or judgement — so a reader can see which numbers are
            evidence and which are opinion without opening the code.</>,
          <><b>Independent price verification.</b> The curve is checked monthly
            against every observable: index prints, bilateral indications,
            broker runs, later exchange settlements, with exceptions tracked to
            resolution. Equation (9) is already the machinery for it.</>,
          <><b>P&amp;L explain.</b> Daily P&amp;L attributes to Δχ, Δξ, decay
            (δ, theta), launch events (J), parameter re-estimation and credit.
            The unexplained residual is the first model-health metric.</>,
          <><b>Reserves from uncertainty.</b> Valuation reserves come from the
            posterior band, so prudence is quantified and falls mechanically as
            the market matures — M_α in (10) is that reserve.</>,
        ]} />
        <Say>
          <b>Open questions I would settle first:</b> the exact contract
          specification of the index (generation, region, interruptibility);
          whether reserved and on-demand capacity are one underlying with a
          basis or two; and how quickly listed futures change the hedge set H
          in (10) — which is the one term above that a real market would
          shrink fastest.
        </Say>
      </Card>
    </>
  );
}
