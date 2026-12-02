/* The traded market -- the only thing on any screen the model did not produce.
 *
 * Polymarket runs ladders of "monthly average above $k" binaries on published
 * GPU rental indices.  A ladder of digitals is a distribution, so this is a
 * dated, two-sided, cash-settled observable on the exact quantity being
 * modelled: thin, on a different index, and not a futures exchange -- but the
 * only external check this curve has.
 *
 * What it is compared against matters.  A prediction-market price carries
 * essentially no systematic risk premium, so the comparable model object is
 * the physical distribution, not the forward; the gap between the two is the
 * premium being charged, which this panel turns into a measured number.
 */

import { useState } from "react";
import { useEndpoint } from "../api";
import type { Implied, Vals } from "../api";
import { XY } from "../charts/XY";
import type { Series } from "../charts/XY";
import { money, num, pct } from "../charts/kit";
import { Card, Chip, Note, Say, Stat, Stats } from "../components/ui";

export function ImpliedCard({ vals }: { vals: Vals }) {
  const { data: d } = useEndpoint<Implied>("/api/implied", vals, 160);
  const [pick, setPick] = useState(0);
  const lads = d?.ladders ?? [];
  const s = d?.summary;
  const sel = lads[Math.min(pick, Math.max(lads.length - 1, 0))];
  const x = lads.map((l) => l.tmid);

  const curve: Series[] = lads.length ? [
    { id: "mband", name: "Market 25–75%", color: "var(--c-ceiling)", kind: "band",
      x, y: lads.map((l) => l.market.q75), y2: lads.map((l) => l.market.q25),
      quiet: true, opacity: 0.16 },
    { id: "mkt", name: "Market median", color: "var(--c-ceiling)", kind: "dots",
      x, y: lads.map((l) => l.market.median), width: 2.2 },
    { id: "mmean", name: "Market mean (tail-carried)", color: "var(--c-ceiling)",
      kind: "dash", x, y: lads.map((l) => l.market.mean), width: 1.4,
      opacity: 0.6 },
    { id: "mdl", name: "Model median, same month", color: "var(--c-expected)",
      kind: "dots", x, y: lads.map((l) => l.model.median), width: 2 },
    { id: "fwd", name: "Model forward, this strip", color: "var(--c-forward)",
      kind: "dots", x, y: lads.map((l) => l.forward), width: 2 },
  ] : [];

  const ladder: Series[] = sel ? [
    { id: "ms", name: "Market P[avg > k]", color: "var(--c-ceiling)", kind: "dots",
      x: sel.strikes, y: sel.market_surv, width: 2 },
    { id: "qs", name: "Model P[avg > k]", color: "var(--c-expected)",
      x: sel.strikes, y: sel.model_surv, width: 2 },
  ] : [];

  const stale = d?.as_of ?? "";

  return (
    <Card title="The only forward-looking prices that exist"
      chip={<Chip ms={d?.ms} extra={`snapshot ${stale}`} />}
      claim={`${s?.n_ladders ?? 0} monthly ladders on the ${d?.chip ?? "H100"} rental index, out to ${lads[lads.length - 1]?.label ?? "—"} · $${num((s?.liquidity ?? 0) / 1e6, 1)}M resting liquidity`}>
      <Stats>
        <Stat k={`Basis, ${s?.front_label ?? "front"}`} v={pct(s?.front_basis, 1)}
          s={`market ${money(s?.front_market, 2)} vs model ${money(s?.front_model, 2)}`}
          color={Math.abs(s?.front_basis ?? 0) < 3 ? "var(--good)" : "var(--warn)"} />
        <Stat k="Implied 1y dispersion" v={num(s?.sigma_1y_market, 2)}
          s={`model ${num(s?.sigma_1y_model, 2)} — ${num((s?.sigma_1y_market ?? 0) / Math.max(s?.sigma_1y_model ?? 1, 1e-9), 1)}× wider`}
          color="var(--warn)" />
        <Stat k="Implied decay" v={`${num(s?.decline_market_pa, 0)}%/yr`}
          s={`model ${num(s?.decline_model_pa, 0)}%/yr on the same months`}
          color="var(--c-ceiling)" />
        <Stat k="Implied λ at 1y" v={num(s?.lambda_1y_median, 2)}
          s={`on the median; ${num(s?.lambda_1y_mean, 2)} on the mean`} />
        <Stat k="Listed futures" v={pct(100 * (futures(d) ?? 0), 0)}
          s="market-implied, by Jun 2027" color="var(--c-forward)" />
      </Stats>

      <div style={{ height: 12 }} />
      <div className="g-7-5">
        <div>
          <XY w={660} h={300} series={curve}
            yMin={Math.max(0.6 * Math.min(...lads.map((l) => l.market.q25), 9e9), 0)}
            xLabel="Delivery month, years forward" yLabel="USD per GPU-hour"
            yFmt={(v) => money(v, 2)} xFmt={(v) => num(v, 1)}
            tipTitle={(v) => lads.find((l) => l.tmid === v)?.label ?? num(v, 2)} />
          <Say>
            <b>The front month agrees to {pct(Math.abs(s?.front_basis ?? 0), 1)}.</b>{" "}
            That is the structural layer validated against a traded price — on a
            different index, by a market that has never seen this model. Past a
            year the two part company, and the disagreement is specific: the
            market prices the {d?.chip} generation decaying at{" "}
            {num(s?.decline_market_pa, 0)}%/yr against my {num(s?.decline_model_pa, 0)}%/yr.
          </Say>
        </div>
        <div>
          <div className="seg">
            {lads.map((l, i) => (
              <button key={l.label} onClick={() => setPick(i)}
                aria-pressed={i === Math.min(pick, lads.length - 1)}>{l.label}</button>
            ))}
          </div>
          <XY w={520} h={236} series={ladder} yMin={0} yMax={1}
            xLabel={`Strike on the ${sel?.label ?? ""} average (USD/GPU-hr)`}
            yLabel="P[average > strike]"
            yFmt={(v) => `${(100 * v).toFixed(0)}%`} xFmt={(v) => money(v, 1)}
            tipTitle={(v) => `strike ${money(v, 2)}`} />
        </div>
      </div>

      <Say warn>
        <b>The market's distribution is {num((s?.sigma_1y_market ?? 0) / Math.max(s?.sigma_1y_model ?? 1, 1e-9), 1)}× wider than mine at a year,
        and the gap grows with tenor.</b> Some of that is longshot bias on
        penny rungs. The rest is the thing my own model-risk screen says it
        cannot express: log-uniform priors have no tails, so a regime break
        sits outside every prior range. This is the strongest evidence I have
        that <b>the model reserve is a floor, not a conservative number</b> —
        and it is evidence, which is the only thing that should move it.
      </Say>

      <Note title="What this is, and what it is not" items={[
        <><b>It is not a futures price.</b> It is a prediction market on a
          published index, fully collateralised, cash-settled and zero-fee. That
          is exactly why it is comparable to my <i>physical</i> distribution:
          the payoff is idiosyncratic to the people trading it, so there is no
          hedging flow to tilt it into a risk-neutral one. The distance from it
          down to my forward is the risk premium I charge, and at one year that
          is λ = {num(s?.lambda_1y_median, 2)} on the median against the{" "}
          {num(vals["curve.sharpe"], 2)} I assume. On the mean it is{" "}
          {num(s?.lambda_1y_mean, 2)}, which no plausible premium justifies —
          the market's mean is carried by a right tail my model does not have,
          so the median is the honest comparison and I say which one I am using.</>,
        <><b>It settles on a different index.</b> These resolve on the Ornn
          OCPI index; the model is calibrated to Silicon Data's. The front-month
          gap of {pct(Math.abs(s?.front_basis ?? 0), 1)} is an upper bound on
          that basis plus my own error together, which is the useful way to read
          it — it cannot be large.</>,
        <><b>The mean leans on an assumption, and the panel says how much.</b>{" "}
          Rungs are quoted over a finite range, so the mean is a trapezoid over
          what is quoted plus a fitted lognormal tail. On the front month{" "}
          {pct(100 * (lads[0]?.market.assumed_share ?? 0), 1)} of the mean comes
          from that tail; on the last month it is{" "}
          {pct(100 * (lads[lads.length - 1]?.market.assumed_share ?? 0), 0)},
          which is why the long end is quoted on the median instead.</>,
        <><b>It is a snapshot, not a feed.</b> Taken {stale} and committed to
          the repository, so every number here is reproducible from a file
          rather than from someone else's uptime. <code>python -m
          server.polymarket --refresh</code> re-pulls it.</>,
        <><b>Four generations, one market.</b> H100, H200, B200 and B300 trade
          separately and their ratios move, which is the cheapest available
          evidence against my own "one homogeneous unit of compute"
          assumption. The panel below re-solves the stack against all four.</>,
        <><b>The vendor's own page prints a slightly different number.</b> It
          shows a single central estimate per month, a few per cent above the
          ladder median at the back of the curve, and its method is not stated.
          This panel computes the median of the implied distribution from the
          full ladder and says so — at the front the two agree to a cent, and
          where they diverge it is in the thin months whose top rungs carry
          longshot bias.</>,
      ]} />
    </Card>
  );
}

function futures(d: Implied | null): number | undefined {
  const row = (d?.extras ?? []).find((e) => /jun/i.test(e.outcome));
  return row?.probability;
}
