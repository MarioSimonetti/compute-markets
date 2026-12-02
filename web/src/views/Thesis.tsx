/* Screen 1 -- the argument, in one screen.
 *
 * Five minutes: why a compute forward cannot be quoted as spot plus carry,
 * what a GPU-hour is actually made of, the chain that turns an invoice line
 * into a quote, and the one comparative static that matters more than any
 * demand forecast.
 */

import { useEndpoint } from "../api";
import type { Core, Implied, Sweep, Vals } from "../api";
import { XY } from "../charts/XY";
import { Segmented, Tornado } from "../charts/Bars";
import { money, num, pct } from "../charts/kit";
import { Card, Chip, Eqn, Lede, Note, Say, Stat, Stats } from "../components/ui";

/** The side market that prices the premise of the whole exercise. */
function futuresProb(d: Implied | null): number | undefined {
  return (d?.extras ?? []).find((e) => /jun/i.test(e.outcome))?.probability;
}

/** One colour per cost component, by name -- so the segment order can change
 *  without the reader's colour memory breaking. */
const COMPONENT: Record<string, string> = {
  "Accelerator capital": "var(--s1)",
  "Facility capital": "var(--s7)",
  "O&M": "var(--s4)",
  Energy: "var(--s3)",
};

export function Thesis({ vals }: { vals: Vals }) {
  const core = useEndpoint<Core>("/api/core", vals, 60);
  const sweep = useEndpoint<Sweep>("/api/sweep", vals, 220);
  const mkt = useEndpoint<Implied>("/api/implied", vals, 300);
  const d = core.data;
  const h = d?.head;

  return (
    <>
      <Lede title="Compute is manufactured, not stored — so the forward is a production problem, not a carry problem."
        tag="screen 1 of 4">
        An unsold GPU-hour is destroyed, not inventoried, so the cash-and-carry
        argument that pins a commodity forward to spot is unavailable. Quoting a
        compute forward as spot plus carry is not a simplification, it is a
        category error. What replaces it is four layers of production economics,
        each one defensible on its own.
      </Lede>

      <Stats>
        <Stat k="Spot" v={money(h?.spot, 2)} s="H100 index, 30 Nov 2026"
          color="var(--c-spot)" />
        <Stat k="Levelised cost" v={money(h?.lcoc, 2)} s="cost to produce one hour"
          color="var(--c-cost)" />
        <Stat k="Cash cost" v={money(h?.cash, 2)} s="where capacity switches off"
          color="var(--c-cash)" />
        <Stat k="Scarcity rent" v={pct(h?.rent_share, 0)} s="of spot, above full cost"
          color="var(--c-rent)" />
        <Stat k="1-year forward" v={money(h?.f_1y, 2)}
          s={`${pct(h?.disc_1y, 0)} to spot`} color="var(--c-forward)" />
        <Stat k="Energy" v={pct(h?.energy_share, 0)}
          s="of cost — it is a capital problem" />
        <Stat k="Listed futures" v={pct(100 * (futuresProb(mkt.data) ?? 0), 0)}
          s="market-implied, by June 2027" color="var(--c-ceiling)" />
      </Stats>

      <div className="g-7-5">
        <Card title="What a GPU-hour is made of" chip={<Chip ms={d?.ms} />}
          claim="55% production cost, 45% scarcity rent — and the cost half is 86% capital">
          <div style={{ fontSize: 11, color: "var(--muted)", margin: "2px 0 4px" }}>
            Spot, decomposed
          </div>
          <Segmented segments={[
            { name: "Cash cost", value: d?.cost.cash ?? 0, color: "var(--c-cash)" },
            { name: "Capital recovery", value: (d ? d.cost.lcoc - d.cost.cash : 0),
              color: "var(--c-cost)" },
            { name: "Scarcity rent", value: (d ? (h?.spot ?? 0) - d.cost.lcoc : 0),
              color: "var(--c-rent)" },
          ]} />
          <div style={{ fontSize: 11, color: "var(--muted)", margin: "10px 0 4px" }}>
            Levelised cost, decomposed
          </div>
          <Segmented segments={Object.entries(d?.cost.components ?? {})
            .sort((a, b) => b[1] - a[1])
            .map(([name, value]) => ({ name, value, color: COMPONENT[name] ?? "var(--s1)" }))} />
          <Say>
            <b>Say this out loud:</b> energy is {pct(h?.energy_share, 0)} of the
            cost of a GPU-hour. Compute is a capital cost problem, not an energy
            cost problem — until power goes above roughly $150/MWh, which is one
            drag of the power slider.
          </Say>
          <Note items={[
            <><b>One homogeneous unit of compute.</b> Capacity is segmented by
              generation, interconnect and region, and those do not substitute
              freely. In practice the binding constraint is often power or
              networking rather than accelerators.</>,
            <><b>Economic life does two jobs at once</b> — physical retirement
              and obsolescence. The honest version splits them, with a residual
              value that is itself stochastic. It is the weakest input in the
              cost stack.</>,
          ]} />
        </Card>

        <Card title="Which invoice line has to be right" claim="±20% on each input, one at a time"
          chip={<Chip ms={d?.ms} />}>
          <Tornado base={d?.cost.lcoc ?? 0} w={430}
            rows={(d?.cost.sensitivity ?? []).slice(0, 7).map((s) => ({
              label: s.label, low: s.low, high: s.high,
            }))} />
          <Say>
            Utilisation is the most violent input in the stack: every term but
            energy scales as 1/u, so halving it doubles the fixed cost. That is
            also why a buyer's self-build ceiling sits so far above an
            operator's cost — a lab cannot pool demand across tenants.
          </Say>
        </Card>
      </div>

      <Card title="The stack, in one direction"
        claim="nothing downstream invents a level the layer above it cannot account for"
        chip={<Chip ms={d?.ms} />}>
        <Chain core={d} />
        <Eqn>
          {"LCOC  →  clearing price θ(t)  →  dlnS = κ(lnθ − lnS)dt + σdW + jumps  →  F(0,T) = E[S_T]·e^(−λ·v(T))  →  bid / offer"}
        </Eqn>
      </Card>

      <Card title="The one number that moves the curve more than any forecast"
        claim="three-year forward against the HBM and advanced-packaging ceiling, everything else held"
        chip={<Chip ms={sweep.data?.ms} />}>
        <XY w={980} h={240}
          series={[{
            id: "f3", name: "3-year forward", color: "var(--c-forward)",
            kind: "dots", width: 2,
            x: (sweep.data?.rows ?? []).map((r) => r.cap),
            y: (sweep.data?.rows ?? []).map((r) => r.f_3y),
          }, {
            id: "f1", name: "1-year forward", color: "var(--c-expected)",
            kind: "dots", width: 2,
            x: (sweep.data?.rows ?? []).map((r) => r.cap),
            y: (sweep.data?.rows ?? []).map((r) => r.f_1y),
          }]}
          vLines={[{ x: sweep.data?.current_cap, label: "calibrated", color: "var(--ink-2)" }]}
          hLines={[{ y: d?.cost.lcoc, label: "levelised cost", color: "var(--c-cost)" }]}
          xLabel="Supply-chain ceiling on additions (M GPU/yr)"
          yLabel="USD per GPU-hour"
          yFmt={(v) => money(v, 2)} xFmt={(v) => num(v, 0)}
          tipTitle={(v) => `${num(v, 0)} M GPU/yr`} />
        <Say>
          Hold everything else and move the ceiling alone: the three-year price
          goes {money(sweep.data?.rows?.[1]?.f_3y, 2)} at 8 M GPU/yr to{" "}
          {money(sweep.data?.rows?.[3]?.f_3y, 2)} at 14 and{" "}
          {money(sweep.data?.rows?.[5]?.f_3y, 2)} at 30.{" "}
          <b>Allocation is worth more to this curve than any demand forecast.</b>{" "}
          That is where I would spend research effort.
        </Say>
      </Card>

    </>
  );
}

/** The layer chain, with live numbers in it. */
function Chain({ core }: { core: Core | null }) {
  const boxes = [
    { t: "Cost floor", m: "lcoc.py", v: money(core?.cost.lcoc, 2),
      s: "per GPU-hour", c: "var(--c-cost)" },
    { t: "Equilibrium", m: "structure.py", v: money(core?.eq.price?.[12], 2),
      s: `utilisation ${num((core?.head.util_max ?? 0) * 100, 0)}%`,
      c: "var(--c-rent)" },
    { t: "Spot dynamics", m: "spot.py", v: num(core?.head.vol_1y, 2),
      s: "1-year log-vol", c: "var(--c-spot)" },
    { t: "Forward curve", m: "curve.py", v: money(core?.head.f_1y, 2),
      s: "1-year forward", c: "var(--c-forward)" },
    { t: "Reservation quote", m: "quote.py", v: money(core?.strip.mid, 2),
      s: "strip mid", c: "var(--c-premium)" },
  ];
  const w = 980, bw = 176, gap = (w - boxes.length * bw) / (boxes.length - 1);
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${w} 84`} role="img">
        {boxes.map((b, i) => {
          const x = i * (bw + gap);
          return (
            <g key={b.t}>
              <rect x={x} y={4} width={bw} height={74} rx={6}
                fill="var(--sunk)" stroke="var(--border)" />
              <rect x={x} y={4} width={bw} height={2} fill={b.c} />
              <text x={x + 11} y={23} fill="var(--ink)" fontSize={11.5}
                fontFamily="var(--sans)" fontWeight={600}>{b.t}</text>
              <text x={x + 11} y={48} fill={b.c} fontSize={17}
                fontFamily="var(--mono)" fontWeight={600}>{b.v}</text>
              <text x={x + 11} y={64} fill="var(--ink-2)" fontSize={10}
                fontFamily="var(--sans)">{b.s}</text>
              <text x={x + bw - 11} y={23} fill="var(--muted)" fontSize={9.5}
                fontFamily="var(--mono)" textAnchor="end">{b.m}</text>
              {i < boxes.length - 1 && (
                <path d={`M${x + bw + 4} 41h${gap - 14}l-5 -4m5 4l-5 4`}
                  stroke="var(--muted)" strokeWidth={1.2} fill="none" />
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
