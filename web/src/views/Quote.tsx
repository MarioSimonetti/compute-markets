/* Screen 3 -- the two-sided quote, and why it is asymmetric.
 *
 * Eight minutes.  A quote has to be a waterfall from an auditable mid, so that
 * "why 2.57?" has six answers, each challengeable on its own.  The credit
 * charge is the one that makes the quote asymmetric, and the structured panel
 * at the bottom is there because the deals actually being negotiated are not
 * forwards.
 */

import { useEndpoint } from "../api";
import type { Quote as Q, Structured, Vals } from "../api";
import { XY } from "../charts/XY";
import { Hist, Waterfall } from "../charts/Bars";
import { money, num, pct, signed, tenor, yr } from "../charts/kit";
import { Card, Chip, Eqn, Lede, Note, Say, Stat, Stats, Table } from "../components/ui";

export function Quote({ vals }: { vals: Vals }) {
  const { data: d, error } = useEndpoint<Q>("/api/quote", vals, 110);
  const st = useEndpoint<Structured>("/api/structured", vals, 420);
  const q = d?.quote;
  const c = d?.credit;
  const s = st.data;

  return (
    <>
      <Lede title="A reservation quote is a waterfall from an auditable mid — six answers to “why that price?”"
        tag="reservation quote" id="sec-quote">
        Offer = strip forward + CVA + φ·CVaR<sub>α</sub> + FVA + η·√(Q/ADV) +
        z·σ<sub>θ</sub>. There is no liquid forward to hedge in — that is the
        premise of the business — so the risk charge is for capital genuinely at
        risk to delivery, not for hedging slippage.
      </Lede>

      {error && <div className="err">API error: {error}</div>}

      <Stats>
        <Stat k="Bid" v={money(q?.bid, 3)} s="DRW buys compute forward"
          color="var(--c-bid)" />
        <Stat k="Mid" v={money(q?.mid, 3)}
          s={`strip ${yr(d?.window.t1 ?? 0)}–${yr(d?.window.t2 ?? 0)}`}
          color="var(--c-mid)" />
        <Stat k="Offer" v={money(q?.offer, 3)} s="DRW sells compute forward"
          color="var(--c-offer)" />
        <Stat k="Spread" v={pct(q?.spread_pct, 0)}
          s={`${money(q?.spread, 3)} per GPU-hour`} color="var(--warn)" />
        <Stat k="Notional" v={`$${num((q?.notional_usd ?? 0) / 1e6, 1)}M`}
          s={`${num((q?.notional_hours ?? 0) / 1e6, 1)}M GPU-hours`} />
        <Stat k="Limit used" v={pct((q?.limit_use ?? 0) * 100, 0)}
          s="of the book risk limit"
          color={(q?.limit_use ?? 0) > 1 ? "var(--bad)" : undefined} />
      </Stats>

      <div className="g-7-5">
        <Card title="Mid to offer, charge by charge" chip={<Chip ms={d?.ms} />}
          claim="each block is a separate argument, and each can be challenged on its own">
          <Waterfall w={660} h={266} yLabel="USD per GPU-hour"
            items={[
              { label: "Strip mid", value: q?.mid ?? 0, kind: "abs" },
              ...(q?.parts ?? []).map((p) => ({
                label: p.name.replace(/ \(.*\)/, ""), value: p.offer,
                kind: "rel" as const,
              })),
              { label: "Offer", value: 0, kind: "total" as const },
            ]} />
          <Say warn>
            <b>The spread is {pct(q?.spread_pct, 0)} of mid, and that is the
            finding.</b> It is not a bug to tune away — the model is saying this
            risk is close to unquotable two-sided at size, which is precisely
            the economic argument for structured and credit-linked deals rather
            than market-making. The way to narrow it is narrower priors, with
            evidence, not a smaller charge.
          </Say>
          <Note items={[
            <><b>The charges are added independently and they are not
              independent.</b> The same adverse scenario drives the credit charge
              and the risk charge together, so the sum double-counts part of the
              tail. A joint tail measure across both would be the honest
              aggregation, and it would come out somewhat below this. That is
              the next thing I would build.</>,
            <><b>P&amp;L settles against the window average</b>, not terminal
              spot. Averaging is strongly variance-reducing under mean
              reversion; charging off terminal spot would overstate the risk
              badly on a long window.</>,
            <><b>Size is charged twice, for two reasons.</b> Impact is concave
              (√(Q/ADV), working into a thin market); the capital charge is
              linear in limit usage. The ladder shows where capital overtakes
              impact — above that size it is a balance-sheet decision, not a
              trading one.</>,
            <><b>Observable daily volume is a stand-in.</b> There is no real ADV
              for a market with no listed liquidity, so the impact term is a
              shape with a free scale rather than a calibrated cost. There is
              also no capital charge for the balance sheet itself, and no
              allowance for the operational cost of sourcing and delivering
              physical compute.</>,
          ]} />
        </Card>

        <Card title="Quote sheet" claim="what gets sent internally, with the module behind each line"
          chip={<Chip ms={d?.ms} />}>
          <Table head={["Component", "Bid", "Offer", "Source"]}
            rows={[
              ["Mid — strip forward",
                <span>{money(q?.mid, 4).replace("$", "")}</span>,
                <span>{money(q?.mid, 4).replace("$", "")}</span>,
                <span className="src">curve.py</span>],
              ...(q?.parts ?? []).map((p) => [
                p.name,
                <span className="neg">{signed(-p.bid)}</span>,
                <span className="pos">{signed(p.offer)}</span>,
                <span className="src">{p.source}</span>,
              ]),
            ]}
            total={["Quote", num(q?.bid, 4), num(q?.offer, 4),
              <span className="src">{pct(q?.spread_pct, 0)} wide</span>]} />
          <div style={{ height: 10 }} />
          <Table head={["Counterparty archetype", "Hazard", "CVA sell", "Spread"]}
            rows={(c?.archetypes ?? []).map((r) => [
              r.name, pct(r.hazard * 100, 1), money(r.cva, 4).replace("$", ""),
              `${num(r.spread_bp, 0)} bp`,
            ])} />
          <Say>
            No CDS curve exists on a Series-B lab, so the archetype table is on
            screen as judgement rather than buried in code — and it is why the
            quote carries a model reserve at all.
          </Say>
        </Card>
      </div>

      <div className="grid2">
        <Card title="Credit: the sign is the whole story"
          claim="DRW short the forward is exposed when prices fall — exactly when the buyer's next round does not close"
          chip={<Chip ms={d?.ms} />}>
          <Stats>
            <Stat k="CVA, selling" v={money(c?.cva_sell, 4)}
              s="wrong-way, pathwise" color="var(--c-offer)" />
            <Stat k="Independence" v={money(c?.cva_ind, 4)}
              s="the standard shortcut" color="var(--c-forward)" />
            <Stat k="Understatement" v={`${num(c?.ratio, 2)}×`}
              s={`${pct(((c?.ratio ?? 1) - 1) * 100, 0)} vs pathwise`}
              color={(c?.ratio ?? 1) > 1.15 ? "var(--bad)" : undefined} />
            <Stat k="CVA, buying" v={money(c?.cva_buy, 4)}
              s={`right-way, ${num(c?.ratio_buy, 2)}×`} color="var(--c-bid)" />
          </Stats>
          <div style={{ height: 10 }} />
          <XY w={620} h={180} series={d ? [
            { id: "pfe975", name: "PFE 97.5%", color: "var(--c-offer)",
              x: c!.profile.dates, y: c!.profile.pfe975, width: 1.8 },
            { id: "pfe95", name: "PFE 95%", color: "var(--c-rent)",
              x: c!.profile.dates, y: c!.profile.pfe95, width: 1.8 },
            { id: "ee", name: "Expected exposure", color: "var(--c-forward)",
              kind: "area", x: c!.profile.dates, y: c!.profile.ee, width: 2.2 },
          ] : []}
            xLabel="Years forward" yLabel="USD per GPU-hour" yMin={0}
            yFmt={(v) => money(v, 2)} xFmt={(v) => tenor(v)}
            tipTitle={(v) => `${tenor(v)} forward`} />
          <Eqn>
            {"λ_t = λ₀ · (S_t/S₀)^(−b) · exp(σ_λZ − ½σ_λ²)\n"}
            {"CVA = (1−R)·E[ Σ_k e^(−r t_k) (V_t_k)⁺ (Q_{t_{k−1}} − Q_{t_k}) ]"}
          </Eqn>
          <Say>
            <b>Set the wrong-way elasticity to zero and you have exactly the
            independence assumption.</b> At b = {num(c?.wrong_way, 1)} the
            pathwise charge is {num(c?.ratio, 2)}× it, because averaging exposure
            and default probability separately throws away the covariance.
            Selling is wrong-way, buying is right-way — same counterparty, same
            notional, {num((c?.ratio ?? 1) / (c?.ratio_buy ?? 1), 1)}× the
            charge. <b>That is why the bid-offer is asymmetric</b> rather than a
            symmetric band around mid.
          </Say>
          <Note items={[
            <><b>Margin period of risk is not modelled.</b> With a CSA threshold
              the residual exposure is capped at the threshold exactly, with no
              allowance for the gap between the last margin call and close-out,
              so the mitigation shown is optimistic — and on a jumpy underlying
              the add-on would not be small.</>,
            <><b>One wrong-way channel, a power law in spot.</b> Real correlation
              runs through funding markets and through concentration in a handful
              of counterparties who would fail together. A single elasticity is
              the cleanest defensible first pass, not a complete account.</>,
            <><b>No DVA, and recovery is a constant</b> on an unsecured claim
              against a company whose only real asset is depreciating hardware —
              another wrong-way channel this leaves out.</>,
          ]} />
        </Card>

        <Card title="CVA against the assumption, and the quote against size"
          claim="the elasticity nothing observable pins, swept end to end"
          chip={<Chip ms={d?.ms} />}>
          <XY w={620} h={151} series={d ? [{
            id: "cva", name: "Pathwise CVA", color: "var(--c-offer)", kind: "dots",
            x: c!.sweep.b, y: c!.sweep.cva, width: 2,
          }] : []}
            hLines={[{ y: c?.cva_ind, label: "independence approximation",
              color: "var(--c-forward)" }]}
            vLines={[{ x: c?.wrong_way, label: "current" }]}
            xLabel="Wrong-way elasticity b" yLabel="CVA (USD/GPU-hr)" yMin={0}
            yFmt={(v) => v.toFixed(4)} xFmt={(v) => num(v, 1)}
            tipTitle={(v) => `b = ${num(v, 2)}`} />
          <div style={{ height: 12 }} />
          <XY w={620} h={151} xLog series={d ? [
            { id: "offer", name: "Offer", color: "var(--c-offer)",
              x: d.ladder.sizes, y: d.ladder.offer, width: 2 },
            { id: "bid", name: "Bid", color: "var(--c-bid)",
              x: d.ladder.sizes, y: d.ladder.bid, width: 2 },
          ] : []}
            hLines={[{ y: q?.mid, label: "mid", color: "var(--c-mid)" }]}
            vLines={[{ x: (q?.notional_hours ?? 0) / 1e6, label: "this ticket" }]}
            xLabel="Ticket size (M GPU-hours, log)" yLabel="USD per GPU-hour"
            yFmt={(v) => money(v, 2)} xFmt={(v) => num(v, v < 1 ? 1 : 0)}
            tipTitle={(v) => `${num(v, 2)}M GPU-hours`} />
        </Card>
      </div>

      <Card title="What the risk charge is defending against"
        claim="the realised strip average, path by path, with the CVaR tail shaded"
        chip={<Chip ms={d?.ms} />}>
        {d && (
          <Hist w={1020} h={173} edges={d.pnl.hist.edges} counts={d.pnl.hist.counts}
            tail={{ x: d.pnl.var, label: `${pct(d.pnl.tail_pct, 1)} tail · CVaR ${money(q?.cvar_sell, 2)}` }}
            markers={[
              { x: q?.bid ?? 0, label: "bid", color: "var(--c-bid)" },
              { x: q?.mid ?? 0, label: "mid", color: "var(--c-mid)" },
              { x: q?.offer ?? 0, label: "offer", color: "var(--c-offer)" },
            ]}
            xLabel="Realised average spot over the delivery window (USD/GPU-hr)" />
        )}
        <Say>
          CVaR, not VaR: a quantile says where the tail starts and nothing about
          how far it runs, and on a jump-driven underlying that distinction is
          most of the charge.
        </Say>
      </Card>

      <Lede title="The deals being negotiated are not forwards — they are take-or-pay with a volume band."
        tag="structured" id="sec-struct">
        A buyer wants the right to draw between a floor and a cap each period,
        with a contractual minimum over the whole term. That is a swing option,
        and it is the same object a gas desk has priced for thirty years. The
        cumulative constraints couple the periods, so it is a stochastic control
        problem rather than a strip of independent calls.
      </Lede>

      <div className="g-5-7">
        <Card title="Where the value is" chip={<Chip ms={s?.ms} />}
          claim="measured against the best deterministic schedule, not against a flat forward">
          <Stats>
            <Stat k="Contract value" v={money(s?.swing, 3)}
              s="to the buyer, per nominal GPU-hour" color="var(--c-forward)" />
            <Stat k="Intrinsic" v={money(s?.intrinsic, 3)}
              s="best fixed schedule on today's curve" color="var(--c-expected)" />
            <Stat k="Extrinsic" v={money(s?.optionality, 3)}
              s={`${pct(s?.opt_share, 0)} of value — the right to react`}
              color="var(--c-rent)" />
            <Stat k="Lattice" v={`${s?.n_levels ?? "—"}×${s?.n_decisions ?? "—"}`}
              s="exact: grid and decisions share a quantum" />
          </Stats>
          <Eqn>
            {"V₀ = sup_q E^Q[ Σ e^(−r t_i) q_i (S_t_i − K) − e^(−r t_n) K (Q_min − Σ q_i)⁺ ]"}
          </Eqn>
          <Say>
            <b>Almost all of a structured deal's value is flexibility</b> —{" "}
            {pct(s?.opt_share, 0)} of it here. Set the maximum draw equal to the
            minimum and optionality collapses to zero <i>by construction</i>:
            that identity is the built-in correctness check, and it is a test
            that reproduces the closed-form forward to 9×10⁻¹⁵.
          </Say>
          <Note items={[
            <><b>Accuracy is decided by the volume grid, not the regression.</b>{" "}
              A uniform grid with linear interpolation lost 40% of the contract
              value on the zero-flex benchmark, because the per-period offtake
              does not land on a node and twelve interpolations of a kink bleed
              value downward. Letting the grid and the decision set share a
              quantum makes the continuation lookup an index shift with no
              interpolation — exact, bounded in size, and faster.</>,
            <><b>Measuring optionality against a flat forward is wrong.</b> A
              1.3× draw band against a 1.0× cumulative cap can take more total
              volume than the minimum obliges, so that comparison mixes timing
              flexibility with a larger volume entitlement and overstates
              optionality by more than 2×. The benchmark is the intrinsic value:
              the best deterministic schedule under the same constraints.</>,
            <><b>The extrinsic value depends on a distribution nothing
              observes.</b> The measure change fixes the mean to the curve, but
              with no liquid compute options nothing pins the shape, and a swing
              is far more shape-sensitive than a forward. That is the largest
              model risk in a structured book.</>,
          ]} />
        </Card>

        <Card title="Every unit of flexibility granted is value handed over"
          chip={<Chip ms={s?.ms} />}
          claim="contract value, intrinsic and extrinsic against the per-period cap">
          <XY w={660} h={209} series={s ? [
            { id: "val", name: "Contract value", color: "var(--c-forward)",
              kind: "dots", x: s.flex.q_max, y: s.flex.value, width: 2 },
            { id: "int", name: "Intrinsic", color: "var(--c-expected)",
              kind: "dash", x: s.flex.q_max, y: s.flex.intrinsic, width: 2 },
            { id: "opt", name: "Extrinsic (optionality)", color: "var(--c-rent)",
              kind: "dots", x: s.flex.q_max, y: s.flex.optionality, width: 2 },
          ] : []}
            hLines={[{ y: 0 }]}
            vLines={[{ x: s?.q_max, label: "current" },
              { x: s?.total_min, label: "zero flex", color: "var(--muted)" }]}
            xLabel="Max offtake per period (× nominal)"
            yLabel="USD per nominal GPU-hour"
            yFmt={(v) => money(v, 2)} xFmt={(v) => num(v, 1)}
            tipTitle={(v) => `q̄ = ${num(v, 2)}×`} />
          <div style={{ height: 8 }} />
          <XY w={660} h={140} legend={false} series={s ? [{
            id: "pol", name: "Mean optimal draw", color: "var(--c-forward)",
            kind: "dots", x: s.decision_years, y: s.policy_mean, width: 2,
          }] : []}
            hLines={[{ y: s?.q_max, label: "cap", color: "var(--c-rent)" },
              { y: s?.total_min, label: "take-or-pay", color: "var(--c-cash)" }]}
            xLabel="Decision date" yLabel="Draw (× nominal)" yMin={0}
            yFmt={(v) => `${num(v, 1)}×`} xFmt={(v) => tenor(v)}
            tipTitle={(v) => `${tenor(v)} forward`} />
          <Say>
            The policy above is the mean optimal draw through the window. Near
            the take-or-pay floor with little time left the contract takes volume
            <i> at a loss</i>, because the deficiency payment is worse than a
            small negative spread — which is exactly the behaviour a strip of
            calls cannot express.
          </Say>
        </Card>
      </div>
    </>
  );
}
