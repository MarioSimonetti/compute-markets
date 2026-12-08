/* Screen 1 -- the argument, in one screen.
 *
 * Five minutes: why a compute forward cannot be quoted as spot plus carry,
 * what a GPU-hour is actually made of, the chain that turns an invoice line
 * into a quote, and the one comparative static that matters more than any
 * demand forecast.
 */

import { useEndpoint } from "../api";
import type { Core, Implied, Vals } from "../api";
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
  const mkt = useEndpoint<Implied>("/api/implied", vals, 300);
  const d = core.data;
  const h = d?.head;

  return (
    <>
      <Lede title="Compute is manufactured, not stored — so the forward is a production problem, not a carry problem."
        tag="thesis" id="sec-thesis">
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

      <div className="g-6-4-3">
        <Card title="What a GPU-hour is made of" chip={<Chip ms={d?.ms} />}
          claim="55% production cost, 45% scarcity rent — and the cost half is 86% capital">
          <div style={{ fontSize: 11, color: "var(--muted)", margin: "2px 0 4px" }}>
            Spot, decomposed
          </div>
          <Segmented barH={52} segments={[
            { name: "Cash cost", value: d?.cost.cash ?? 0, color: "var(--c-cash)" },
            { name: "Capital recovery", value: (d ? d.cost.lcoc - d.cost.cash : 0),
              color: "var(--c-cost)" },
            { name: "Scarcity rent", value: (d ? (h?.spot ?? 0) - d.cost.lcoc : 0),
              color: "var(--c-rent)" },
          ]} />
          <div style={{ fontSize: 11, color: "var(--muted)", margin: "10px 0 4px" }}>
            Levelised cost, decomposed
          </div>
          <Segmented barH={52} segments={Object.entries(d?.cost.components ?? {})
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

        <Card title="The stack, in one direction"
          claim="nothing downstream invents a level the layer above cannot account for"
          chip={<Chip ms={d?.ms} />}>
          <Chain core={d} />
          <Eqn>
            {"LCOC\n"}
            {"  → clearing price θ(t)\n"}
            {"  → dlnS = κ(lnθ−lnS)dt\n"}
            {"         + σdW + jumps\n"}
            {"  → F(0,T) = E[S_T]·e^(−λv(T))\n"}
            {"  → bid / offer"}
          </Eqn>
        </Card>
      </div>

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
  // Stood on its end: it lives in the narrow third column now, where five
  // boxes abreast would be 40px each. Vertical also happens to read better --
  // the chain is a sequence of dependencies, not a timeline.
  const w = 260, bh = 42, gap = 13;
  const h = boxes.length * bh + (boxes.length - 1) * gap;
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${w} ${h}`} role="img">
        {boxes.map((b, i) => {
          const y = i * (bh + gap);
          return (
            <g key={b.t}>
              <rect x={0} y={y} width={w} height={bh}
                fill="var(--sunk)" stroke="var(--border)" />
              <rect x={0} y={y} width={2} height={bh} fill={b.c} />
              <text x={8} y={y + 13} fill="var(--cyan)" fontSize={9}
                fontFamily="var(--mono)" letterSpacing="0.04em">
                {b.t.toUpperCase()}
              </text>
              <text x={8} y={y + 32} fill={b.c} fontSize={16}
                fontFamily="var(--mono)">{b.v}</text>
              <text x={w - 8} y={y + 13} fill="var(--muted)" fontSize={9}
                fontFamily="var(--mono)" textAnchor="end">{b.m}</text>
              <text x={w - 8} y={y + 31} fill="var(--muted)" fontSize={9}
                fontFamily="var(--mono)" textAnchor="end">{b.s}</text>
              {i < boxes.length - 1 && (
                <path d={`M${w / 2} ${y + bh + 2}v${gap - 5}m-4 -4l4 4l4 -4`}
                  stroke="var(--muted)" strokeWidth={1} fill="none" />
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
