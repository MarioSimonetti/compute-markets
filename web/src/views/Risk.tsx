/* Screen 4 -- how much of the number is actually known.
 *
 * Five minutes, and the screen that answers the part of the job spec that is
 * about temperament rather than technique: state the assumption, own it, and
 * change it when the evidence moves.  The reserve is a function of stated
 * priors, so the route to a tighter spread is evidence, not optimism.
 */

import { useEndpoint } from "../api";
import type { Implied, Risk as R, Vals } from "../api";
import { XY } from "../charts/XY";
import type { Series } from "../charts/XY";
import { BarsH, Hist } from "../charts/Bars";
import { money, num, pct, tenor, yr } from "../charts/kit";
import { Card, Chip, Eqn, Lede, Note, Say, Stat, Stats } from "../components/ui";

export function Risk({ vals }: { vals: Vals }) {
  const { data: d, error } = useEndpoint<R>("/api/risk", vals, 140);
  // The traded ladders are the only external evidence about how wide the
  // distribution should be, so they belong on the screen that sets the
  // reserve -- not only on the one that draws the curve.
  const { data: mk } = useEndpoint<Implied>("/api/implied", vals, 300);
  const yrs = d?.years ?? [];

  const fan: Series[] = d ? [
    ...d.fan.sample.map((c, i) => ({
      id: `s${i}`, name: "draw", color: "var(--c-param)", x: yrs, y: c,
      width: 0.8, opacity: 0.3, quiet: true, hideLegend: true,
    })),
    { id: "band", name: "5–95% across draws", color: "var(--c-param)",
      kind: "band" as const, x: yrs, y: d.fan.q95, y2: d.fan.q05, quiet: true,
      opacity: 0.14 },
    { id: "med", name: "Median curve", color: "var(--c-param)", x: yrs,
      y: d.fan.median, width: 2.2 },
    { id: "base", name: "Calibrated curve", color: "var(--c-forward)",
      kind: "dash", x: yrs, y: d.fan.base, width: 2.2 },
  ] : [];

  return (
    <>
      <Lede title="Past the front of the curve, most of the uncertainty is not market risk — it is not knowing the model."
        tag="model risk" id="sec-risk">
        Var[S<sub>T</sub>] = E<sub>θ</sub>[Var(S<sub>T</sub>|θ)] +
        Var<sub>θ</sub>[E(S<sub>T</sub>|θ)]. The first term is the market
        moving; the second is me not knowing the parameters. A
        single-calibration model shows you only the first — and the second term
        <i> is</i> the model reserve in the quote.
      </Lede>

      {error && <div className="err">API error: {error}</div>}

      <Stats>
        <Stat k="Parameter share, 3m" v={pct(d?.share_at["3m"], 0)}
          s="of total variance" />
        <Stat k="At 1 year" v={pct(d?.share_at["1y"], 0)} s="of total variance"
          color="var(--c-param)" />
        <Stat k="At 3 years" v={pct(d?.share_at["3y"], 0)}
          s="not knowing the model dominates" color="var(--c-param)" />
        <Stat k="Model reserve" v={money(d?.reserve.reserve, 3)}
          s={`${pct(d?.reserve.rel, 0)} of mid at ${num(d?.reserve.z, 2)}σ`}
          color="var(--warn)" />
        <Stat k="Strip dispersion" v={money(d?.reserve.sd, 3)}
          s={`${money(d?.reserve.p05, 2)} – ${money(d?.reserve.p95, 2)} (5–95%)`} />
        <Stat k="Market-implied 1y" v={num(mk?.summary.sigma_1y_market, 2)}
          s={`sd[ln] on traded ladders vs ${num(mk?.summary.sigma_1y_model, 2)} modelled`}
          color="var(--c-ceiling)" />
      </Stats>

      <div className="g-7-5">
        <Card title="One curve per parameter draw"
          claim="the same common random numbers in every draw, so the spread is parameter effect and not sampling noise"
          chip={<Chip ms={d?.ms} extra={`uq cache ${d?.cache.uq_hits}/${d?.cache.uq_total}`} />}>
          <XY w={660} h={238} series={fan} yMin={0}
            xLabel="Years forward" yLabel="Forward price (USD/GPU-hr)"
            yFmt={(v) => money(v, 2)} xFmt={(v) => tenor(v)}
            tipTitle={(v) => `${(v * 12).toFixed(0)} months`} />
          <Say>
            Common random numbers are shared across the ensemble, so the
            between-draw spread is <i>entirely</i> parameter effect rather than
            contaminated by inner Monte Carlo error. The outer design is a
            scrambled Sobol sequence, snapped to a power of two — an arbitrary
            prefix forfeits exactly the balance property it was chosen for.
          </Say>
        </Card>

        <Card title="The variance budget" chip={<Chip ms={d?.ms} />}
          claim="share of total variance that is parameter uncertainty, by tenor">
          <XY w={480} h={180} legend={false} series={d ? [{
            id: "share", name: "Parameter share", color: "var(--c-param)",
            kind: "area", x: yrs, y: d.variance.share, width: 2.2,
          }] : []}
            yMin={0} yMax={100}
            hLines={[{ y: 50, label: "half the variance" }]}
            xLabel="Years forward" yLabel="Parameter share of variance (%)"
            yFmt={(v) => `${v.toFixed(0)}%`} xFmt={(v) => tenor(v)}
            tipTitle={(v) => `${(v * 12).toFixed(0)} months`} />
          <Eqn>
            {"Var[S_T] = E_θ[Var(S_T|θ)]  +  Var_θ[E(S_T|θ)]\n"}
            {"           market moves        I do not know the model"}
          </Eqn>
          <Say warn>
            {pct(d?.share_at["3m"], 0)} at three months,{" "}
            {pct(d?.share_at["1y"], 0)} at one year,{" "}
            {pct(d?.share_at["3y"], 0)} at three. <b>Widen the priors and the
            reserve widens with them</b> — which is the honest statement that the
            route to a tighter spread is evidence, not optimism. And there is
            now evidence pointing the other way: the traded ladders imply{" "}
            {num(mk?.summary.sigma_1y_market, 2)} of one-year log-dispersion
            against {num(mk?.summary.sigma_1y_model, 2)} here, so widening is
            what the only observable asks for.
          </Say>
        </Card>
      </div>

      <div className="grid2">
        <Card title="What actually drives a one-year strip"
          claim={`standardised log-linear attribution, R² = ${num(d?.attribution.r2, 2)}`}
          chip={<Chip ms={d?.ms} />}>
          <BarsH w={600} barH={22} color="var(--c-param)"
            fmt={(v) => `${v.toFixed(0)}%`}
            rows={(d?.attribution.names ?? []).map((n, i) => ({
              label: n, value: d!.attribution.share[i],
              note: `β ${num(d!.attribution.beta[i], 2)}`,
            }))} />
          <Say>
            Demand growth and capacity additions account for{" "}
            {pct((d?.attribution.share?.[0] ?? 0) + (d?.attribution.share?.[1] ?? 0), 0)}{" "}
            of the variance, at R² = {num(d?.attribution.r2, 2)}, so the linear
            reading is valid. Note what is <i>not</i> there: spot volatility
            contributes almost nothing to a one-year strip.{" "}
            <b>The risk is structural, not stochastic</b> — an argument for
            spending research effort on the capacity pipeline rather than on a
            better volatility model.
          </Say>
        </Card>

        <Card title="The strip price across draws"
          claim="this dispersion is the reserve, and the reserve is a policy choice on top of it"
          chip={<Chip ms={d?.ms} />}>
          {d && (
            <Hist w={600} h={180} edges={d.strips.edges} counts={d.strips.counts}
              color="var(--c-param)"
              markers={[
                { x: d.reserve.p05, label: "5%", color: "var(--muted)" },
                { x: d.reserve.mid, label: "median", color: "var(--c-forward)" },
                { x: d.reserve.p95, label: "95%", color: "var(--muted)" },
              ]}
              fmt={(v) => money(v, 2)}
              xLabel={`Strip ${yr(d.window.t1)}–${yr(d.window.t2)} across ${d.n_draws} draws`} />
          )}
          <Note title="Say the limitation first" items={[
            <><b>This is a sensitivity budget over stated priors, not a
              posterior.</b> There is no likelihood in it. Parameters are drawn
              independently when they are not — fast demand growth co-occurs
              with an aggressive pipeline, which is risk-reducing — so the
              budget is conservative in that specific direction.</>,
            <><b>Log-uniform priors have no tails.</b> This covers parameter
              error, not model error: the deepest uncertainty is whether
              scarcity pricing is the right functional form at all, and varying
              its parameters cannot express that. A genuine regime break sits
              outside every prior range here.</>,
            <><b>Invoice-checkable inputs are deliberately excluded</b> from the
              budget — capex, power price, PUE. They belong in the cost stack,
              where they can be verified, not in a model-risk charge.</>,
          ]} />
        </Card>
      </div>
    </>
  );
}
