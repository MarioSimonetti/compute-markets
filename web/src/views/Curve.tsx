/* Screen 2 -- the forward curve, which is the job.
 *
 * Ten minutes, and the only screen that needs that long.  Three separable
 * statements, each falsifiable on its own: a physical expectation from the
 * structural model, a Sharpe-scaled discount for warehousing the risk, and two
 * production bounds that replace the arbitrage band a storable commodity
 * would give.
 */

import { useEndpoint } from "../api";
import type { Core, Vals } from "../api";
import { XY } from "../charts/XY";
import type { Series } from "../charts/XY";
import { money, num, pct, tenor, yr } from "../charts/kit";
import { Card, Chip, Eqn, Lede, Note, Say, Stat, Stats } from "../components/ui";
import { ImpliedCard } from "./Implied";
import { CrossSectionCard } from "./Cross";
import { CeilingSweepCard } from "./Sweep";

export function Curve({ vals, onApply }: {
  vals: Vals; onApply: (patch: Vals) => void;
}) {
  const { data: d, error } = useEndpoint<Core>("/api/core", vals, 60);
  const h = d?.head;
  const yrs = d?.years ?? [];
  const nViol = (d?.violations ?? []).filter(Boolean).length;
  const flags = yrs.filter((_, i) => d?.violations[i]);

  const fan: Series[] = d ? [
    { id: "p90", name: "spot 5–95%", color: "var(--c-spot)", kind: "band",
      x: yrs, y: d.bands.p95, y2: d.bands.p05, quiet: true, opacity: 0.07 },
    { id: "p50", name: "spot 25–75%", color: "var(--c-spot)", kind: "band",
      x: yrs, y: d.bands.p75, y2: d.bands.p25, quiet: true, opacity: 0.11 },
    { id: "ceil", name: "Self-build ceiling", color: "var(--c-ceiling)",
      kind: "dash", x: yrs, y: d.curve.self_build, width: 1.6 },
    { id: "exp", name: "E[S_T] physical", color: "var(--c-expected)",
      kind: "dash", x: yrs, y: d.curve.expected, width: 2 },
    { id: "fwd", name: "F(0,T) forward", color: "var(--c-forward)",
      x: yrs, y: d.curve.forward, width: 2.6, label: true },
    { id: "cost", name: "Levelised cost", color: "var(--c-cost)",
      x: yrs, y: d.curve.cost_floor, width: 1.8 },
    { id: "cash", name: "Cash-cost floor", color: "var(--c-cash)", kind: "dash",
      x: yrs, y: d.curve.cash_floor, width: 1.6 },
  ] : [];

  const decomp: Series[] = d ? [
    { id: "d1", name: "Production cost", color: "var(--c-cost)", kind: "band",
      x: yrs, y: d.curve.cost_floor, y2: yrs.map(() => 0), opacity: 0.4 },
    { id: "d2", name: "Scarcity rent", color: "var(--c-rent)", kind: "band",
      x: yrs, y: d.curve.forward, y2: d.curve.cost_floor, opacity: 0.4 },
    { id: "d3", name: "Risk premium", color: "var(--c-premium)", kind: "band",
      x: yrs, y: d.curve.expected, y2: d.curve.forward, opacity: 0.4 },
    { id: "d4", name: "Forward", color: "var(--c-forward)", x: yrs,
      y: d.curve.forward, width: 2.2 },
  ] : [];

  return (
    <>
      <Lede title="No cash-and-carry, so no arbitrage band. The forward is pinned by production economics instead."
        tag="forward curve" id="sec-curve">
        F(0,T) = E<sup>P</sup>[S<sub>T</sub>]·e<sup>−λv(T)</sup>, bounded below by
        the incumbent's cash cost and above by what the buyer could build for.
        λ is a <b>Sharpe ratio</b>, so its plausible range is knowable a priori
        in a way an unexplained discount rate is not, and the premium scales
        automatically with the risk being laid off.
      </Lede>

      {error && <div className="err">API error: {error}</div>}

      <Stats>
        <Stat k="Strip mid" v={money(d?.strip.mid, 3)}
          s={`${yr(d?.strip.t1 ?? 0)}–${yr(d?.strip.t2 ?? 0)} delivery`}
          color="var(--c-mid)" />
        <Stat k="1-year forward" v={money(h?.f_1y, 3)}
          s={`${pct(h?.disc_1y, 0)} to spot`} color="var(--c-forward)" />
        <Stat k="Risk premium" v={money(h?.premium_1y, 3)}
          s={`${pct(h?.premium_1y_pct, 1)} of expectation, at 1y`}
          color="var(--c-premium)" />
        <Stat k="Total log-vol" v={num(h?.vol_1y, 3)} s="at 1 year, sd[ln S]" />
        <Stat k="Slope to 1y" v={num((h?.f_1y ?? 0) / (h?.spot ?? 1) - 1, 3)}
          s="backwardated" />
        <Stat k="Bound breaches" v={nViol} s="months outside the band"
          color={nViol ? "var(--warn)" : "var(--good)"} />
      </Stats>

      <div className="grid2">
      <CeilingSweepCard vals={vals} />

      <Card title="Forward curve, with the bounds that replace arbitrage"
        chip={<Chip ms={d?.ms} extra={`solve cache ${d?.cache.solve_rate ?? 0}%`} />}
        claim="expectation, premium, and two production bounds — the shaded fan is the physical spot distribution">
        <XY w={620} h={300} series={fan} flags={flags}
          regions={d ? [{ x0: d.strip.t1, x1: d.strip.t2, label: "delivery window",
            color: "var(--s1)" }] : []}
          hLines={[{ y: h?.spot, label: "spot", color: "var(--c-spot)" }]}
          xLabel="Years forward" yLabel="USD per GPU-hour"
          yFmt={(v) => money(v, 2)} xFmt={(v) => tenor(v)}
          tipTitle={(v) => `${(v * 12).toFixed(0)} months`} />
        <Eqn>
          {"F(0,T) = E[S_T] · exp(−λ·v(T)),   v(T) = sd[ln S_T]\n"}
          {"c_cash(T)  ≤  F(0,T)  ≤  LCOC(r + s_buyer, u_buyer)(T)"}
        </Eqn>
        <Say>
          <b>Three statements, each falsifiable on its own.</b> The expectation
          comes from the structural model, not from a trend. The premium is a
          Sharpe ratio times the risk actually being laid off — positive λ
          asserts that capacity owners dominate hedging flow; flip the sign and
          you are asserting buyers do. The bounds are production facts, and the
          curve is flagged, not clipped, where it leaves them.
        </Say>
        <Note title="What I would own in this room" items={[
          <><b>The one-year forward sits at the tight end of the only
            comparable.</b> {money(h?.f_1y, 2)} against {money(h?.spot, 2)} spot
            is a {pct(Math.abs(h?.disc_1y ?? 0), 0)} discount; vendor benchmarks
            put 1-year reserved contracts 20–50% below on-demand, and
            SemiAnalysis's reserved index was $2.35 in March 2026. Either the
            risk premium is too small, or a reserved rate is not a forward — it
            bundles availability and a service level and should trade below one.
            I have not resolved it and the dashboard does not choose.</>,
          <><b>The self-build ceiling does not bind at the front, by
            construction.</b> A buyer faces the same ~18-month facility build
            the operator does, so there is nothing to build into for six
            quarters and the ceiling is infinite there. Drop the lead time to
            zero and watch where it starts to bite.</>,
          <><b>One risk-neutral shape, not an implied one.</b> With no liquid
            compute options the measure change fixes the drift to the curve and
            takes the distribution's shape from the physical model. Nothing
            observable pins that shape, which matters most for the swing, since
            optionality is priced off shape rather than off the mean.</>,
          <><b>Delivery convention follows power, not metals.</b> Compute trades
            as a strip, so the tradeable object is the average forward over the
            window; the quadrature runs on a resampled sub-grid so the price
            does not step as the window edge crosses a monthly node.</>,
        ]} />
      </Card>
      </div>

      <ImpliedCard vals={vals} />

      <CrossSectionCard vals={vals} onApply={onApply} />

      <div className="grid2">
        <Card title="Where the level comes from"
          claim="cost + scarcity rent = forward; + risk premium = physical expectation"
          chip={<Chip ms={d?.ms} />}>
          <XY w={620} h={216} series={decomp} yMin={0}
            xLabel="Years forward" yLabel="USD per GPU-hour"
            yFmt={(v) => money(v, 2)} xFmt={(v) => tenor(v)}
            tipTitle={(v) => `${(v * 12).toFixed(0)} months`} />
          <Say>
            The level is never asserted. Of {money(h?.f_1y, 2)} at one year,{" "}
            {money(d?.curve.cost_floor?.[12], 2)} is production cost and the rest
            is rent the structural model has to earn from utilisation — and the
            gap to the dashed line is the only piece that is a *preference*
            rather than a fact.
          </Say>
        </Card>

        <Card title="The capacity cycle that is not there"
          claim="the supply ceiling binds before the investment response does"
          chip={<Chip ms={d?.ms} />}>
          <XY w={620} h={216} series={d ? [{
            id: "util", name: "Utilisation", color: "var(--c-rent)", kind: "area",
            x: yrs, y: d.eq.utilisation.map((u) => (u == null ? null : u * 100)),
            width: 2.2,
          }] : []}
            hLines={[{ y: (vals["struct.util_threshold"] ?? 0.85) * 100,
              label: "rent threshold", color: "var(--c-cost)" }, { y: 100 }]}
            xLabel="Years forward" yLabel="Billable utilisation (%)"
            yFmt={(v) => `${v.toFixed(0)}%`} xFmt={(v) => tenor(v)}
            tipTitle={(v) => `${(v * 12).toFixed(0)} months`} legend={false} />
          <Say warn>
            <b>A calibrated conclusion that reverses the uncalibrated one.</b>{" "}
            Utilisation never leaves {pct((h?.util_min ?? 0) * 100, 0)}–
            {pct((h?.util_max ?? 0) * 100, 0)}: the HBM and packaging ceiling
            binds first, so the classic overshoot does not appear. Zero the
            investment response and the three-year price gets <i>worse</i>, not
            flatter, because nothing then absorbs 42%/yr demand growth. The
            cycle needs the ceiling lifted first.
          </Say>
        </Card>
      </div>
    </>
  );
}
