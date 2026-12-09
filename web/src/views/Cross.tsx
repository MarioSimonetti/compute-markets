/* Four generations, four cost stacks, one scarcity cycle -- and the arrow
 * turned round.
 *
 * The market does not price "compute": it prices an H100-hour, an H200-hour, a
 * B200-hour and a B300-hour, separately, out to December 2028.  That is thirty
 * two traded contracts, and this card does two things with them.
 *
 * *As assumed* draws the model straight off the sliders against those prices.
 * It is the honest starting point and it does not fit: the model has one
 * obsolescence rate for all compute and therefore predicts four parallel
 * curves, which the market plainly does not price.
 *
 * *Fitted* asks the inverse question -- what would the parameters have to be
 * for this model to have printed those prices? -- and draws the answer.  Five
 * market-wide numbers are searched, two per generation are profiled out in
 * closed form, and every one of them is a slider you can then carry into the
 * rest of the app.  That is the point of the button: the fitted scenario is
 * not a picture, it is the parameter vector, and the quote screen will price
 * off it.
 *
 * Chip hues are local to this card: inside it the entity is the generation
 * rather than the curve, so the four validated adjacent slots are used in
 * price order and every line is direct-labelled, so identity never rests on
 * colour alone.
 */

import { useState } from "react";
import { useEndpoint } from "../api";
import type { Cross, CrossChip, FitParam, Vals } from "../api";
import { XY } from "../charts/XY";
import type { Series } from "../charts/XY";
import { money, num } from "../charts/kit";
import { Card, Chip, Note, Say, Stat, Stats, Table } from "../components/ui";

const CHIP_COLOR: Record<string, string> = {
  H100: "var(--s1)", H200: "var(--s2)", B200: "var(--s3)", B300: "var(--s4)",
};

/** Prior weight: how much the evidence already in hand gets to say. */
const WEIGHTS = [
  { w: 0, label: "Market only", hint: "no prior — show me the overfit" },
  { w: 1, label: "Balanced", hint: "one prior width costs one contract" },
  { w: 4, label: "Evidence-led", hint: "the measurements hold their ground" },
];

/** Worst single-contract miss for one generation, in per cent. */
function worst(c: CrossChip): number {
  return 100 * Math.max(...c.points.map((p) => Math.abs(p.model / p.market - 1)));
}

/** What the traded curve actually did to a parameter's uncertainty. */
function verdict(p: FitParam): { text: string; color?: string } {
  if (p.post_sd === null || !isFinite(p.post_sd))
    return { text: "flat direction — not identified", color: "var(--warn)" };
  const r = p.post_sd / p.prior_sd;
  if (p.pinned) return { text: "at the edge of its range", color: "var(--warn)" };
  if (r < 0.4) return { text: "pinned by the curve", color: "var(--c-rent)" };
  if (r < 0.85) return { text: "narrowed" };
  return { text: "the prior, not the market", color: "var(--warn)" };
}

export function CrossSectionCard({ vals, onApply }: {
  vals: Vals; onApply: (patch: Vals) => void;
}) {
  const [fitted, setFitted] = useState(true);
  const [weight, setWeight] = useState(1);
  const body: Vals = fitted ? { ...vals, fit: 1, prior_weight: weight } : vals;
  const { data: d } = useEndpoint<Cross>("/api/cross", body, 420);
  const chips = d?.chips ?? [];
  const fit = d?.fit;
  const on = Boolean(fit?.on);

  const head = (
    <div className="seg">
      <button aria-pressed={fitted} onClick={() => setFitted(true)}>
        Fitted to the market
      </button>
      <button aria-pressed={!fitted} onClick={() => setFitted(false)}>
        As assumed
      </button>
      <span style={{ width: 10 }} />
      {fitted && WEIGHTS.map((o) => (
        <button key={o.w} aria-pressed={weight === o.w} title={o.hint}
          onClick={() => setWeight(o.w)}>{o.label}</button>
      ))}
      {fitted && fit?.patch && (
        <button style={{ marginLeft: "auto", borderColor: "var(--c-rent)",
          color: "var(--c-rent)" }}
          onClick={() => onApply(fit.patch!)}>
          Apply to the whole model →
        </button>
      )}
    </div>
  );

  if (!chips.length) {
    return (
      <Card title="Four contracts, four cost stacks, one scarcity cycle"
        chip={<Chip ms={d?.ms} />} claim="reading the parameters off the traded curve…">
        {head}
        <div style={{ height: 160 }} />
      </Card>
    );
  }

  // Three marks per generation, same hue: the model as a solid line, the
  // traded months as a shape-preserving interpolant through them, and the
  // quoted points themselves so the interpolant never hides where the data is.
  const series: Series[] = chips.flatMap((c): Series[] => [
    { id: `k${c.chip}`, name: `${c.chip} traded`,
      color: CHIP_COLOR[c.chip] ?? "var(--s1)", kind: "dash",
      x: c.market_years, y: c.market_curve, width: 1.6, opacity: 0.85,
      hideLegend: true, quiet: true },
    { id: `m${c.chip}`, name: c.chip, color: CHIP_COLOR[c.chip] ?? "var(--s1)",
      x: c.years, y: c.curve, width: 2, label: true },
    { id: `t${c.chip}`, name: `${c.chip} quoted`,
      color: CHIP_COLOR[c.chip] ?? "var(--s1)", kind: "dots",
      x: c.points.map((p) => p.t), y: c.points.map((p) => p.market),
      width: 0, hideLegend: true, quiet: true },
  ]);

  const decays = chips.map((c) => c.market_decay);
  const depths = chips.map((c) => c.implied_depth ?? 0);
  const kappas = chips.map((c) => c.kappa);
  const newer = chips.slice(1);
  const growth = fit?.params?.find((p) => p.key === "struct.demand_cagr");
  const half = fit?.params?.find((p) => p.key === "struct.demand_growth_halflife");
  const build = fit?.params?.find((p) => p.key === "struct.invest_elasticity");

  return (
    <Card title="Four contracts, four cost stacks, one scarcity cycle"
      chip={<Chip ms={d?.ms} extra={`snapshot ${d?.as_of ?? ""}`} />}
      claim={on
        ? "one shared scarcity cycle, one obsolescence rate per generation, read off thirty-two traded contracts"
        : "the null: one shared cycle and no obsolescence of its own, each generation pinned to its traded front month"}>
      {head}

      {on ? (
        <Stats>
          <Stat k="Fit to the traded curve" v={`${num(fit?.rmse, 1)}%`}
            s={`${num(fit?.rmse_uncalibrated, 1)}% uncalibrated, ${num(fit?.rmse_free, 1)}% with no cycle at all`}
            color="var(--c-rent)" />
          <Stat k="Held-out back month" v={`${num(fit?.holdout?.error, 1)}%`}
            s={`vs ${num(fit?.holdout?.error_free, 1)}% for a free line per contract`} />
          <Stat k="Inside the book"
            v={`${num(fit?.chi2, 1)}× spread`}
            s={`the model sits this far outside the quoted bid-ask`} />
          <Stat k="Demand growth implied"
            v={`${num((growth?.value ?? 0) * 100, 0)}%/yr`}
            s={`halving every ${num(half?.value, 2)} yr — ${num((growth?.prior ?? 0) * 100, 0)}%/yr assumed`}
            color="var(--c-ceiling)" />
        </Stats>
      ) : (
        <Stats>
          <Stat k="Traded decay"
            v={`${num(Math.max(...decays), 0)} to ${num(Math.min(...decays), 0)}%/yr`}
            s="four generations, four different slopes" color="var(--c-ceiling)" />
          <Stat k="Model decay"
            v={`${num(Math.max(...chips.map((c) => c.model_decay)), 0)} to ${num(Math.min(...chips.map((c) => c.model_decay)), 0)}%/yr`}
            s="equal while every own-obsolescence slider sits at zero" />
          <Stat k="Step-down implied"
            v={`${num(Math.min(...depths), 2)}–${num(Math.max(...depths), 2)}`}
            s={`against ${num(d?.obs_depth, 2)} assumed`} color="var(--warn)" />
          <Stat k="Rent multiple"
            v={`${num(Math.min(...kappas), 1)}–${num(Math.max(...kappas), 1)}×`}
            s="price over production cost, vs the H100" color="var(--c-rent)" />
        </Stats>
      )}

      <div style={{ height: 12 }} />
      <XY w={1020} h={238} series={series} yMin={0}
        xLabel="Years forward" yLabel="USD per GPU-hour"
        yFmt={(v) => money(v, 0)} xFmt={(v) => num(v, 1)}
        tipTitle={(v) => `${num(v, 2)}y forward`} padRight={62} />
      <div style={{ fontSize: 11, color: "var(--muted)", marginTop: 2 }}>
        <b>Solid:</b> the median of this model's simulated paths, re-solved per
        generation. <b>Dashed with dots:</b> that generation's traded term
        structure — the median of each delivery month's ladder, interpolated by
        a shape-preserving cubic so eight months read as the curve they are.
        Like for like: both are medians of a physical distribution, so no risk
        premium stands between them.
      </div>

      {on && fit?.params && (
        <>
          <div style={{ height: 12 }} />
          <Table head={["Market-wide parameter", "Assumed", "Market-implied",
            "Posterior ±", "Prior ±", "What the curve did to it"]}
            rows={fit.params.map((p) => {
              const v = verdict(p);
              return [
                p.label,
                num(p.prior, p.prior < 1 ? 3 : 2),
                <b style={{ color: "var(--ink)" }}>
                  {num(p.value, p.value < 1 ? 3 : 2)}</b>,
                p.post_sd === null ? "—" : num(p.post_sd, 3),
                num(p.prior_sd, 3),
                <span style={v.color ? { color: v.color } : undefined}>{v.text}</span>,
              ];
            })} />
        </>
      )}

      <div style={{ height: 10 }} />
      <Table head={on
        ? ["Chip", "Traded front", "Model front", "Rent ×", "Traded decay",
          "Model decay", "Own obsolescence", "Worst miss"]
        : ["Chip", "Traded now", "Production cost", "Rent ×", "Traded decay",
          "Model decay", "Own obsolescence", "Step-down implied"]}
        rows={chips.map((c) => on ? [
          `${c.chip} · ${c.launched}`,
          money(c.points[0]?.market ?? 0, 2).replace("$", ""),
          money(c.points[0]?.model ?? 0, 2).replace("$", ""),
          `${num(c.kappa, 2)}×`,
          `${num(c.market_decay, 0)}%/yr`,
          `${num(c.model_decay, 0)}%/yr`,
          <b style={{ color: "var(--ink)" }}>
            {`${c.decay > 0 ? "+" : ""}${num(c.decay, 1)}%/yr`}</b>,
          `${num(worst(c), 1)}%`,
        ] : [
          `${c.chip} · ${c.launched}`,
          money(c.anchor, 2).replace("$", ""),
          money(c.lcoc, 2).replace("$", ""),
          `${num(c.kappa, 2)}×`,
          `${num(c.market_decay, 0)}%/yr`,
          `${num(c.model_decay, 0)}%/yr`,
          `${c.decay > 0 ? "+" : ""}${num(c.decay, 1)}%/yr`,
          `${c.depth_at_edge ? "≥" : ""}${num(c.implied_depth, 2)}`,
        ])} />

      {on ? (
        <>
          <Say>
            <b>This is the curve read backwards: the parameter values the
            market is pricing futures on.</b> Thirty-two contracts, four
            market-wide numbers and one obsolescence rate per generation, and
            the model lands {num(fit?.rmse, 1)}% from the traded term structures
            against {num(fit?.rmse_uncalibrated, 1)}% uncalibrated. The strip is
            priced as though demand growth is running at{" "}
            {num((growth?.value ?? 0) * 100, 0)}%/yr but halving every{" "}
            {num(half?.value, 2)} years — the adoption surge already rolling
            over — with additions chasing margin at only {num(build?.value, 2)}×.{" "}
            <b>Every one of those is a slider</b>, so "the market disagrees with
            me" becomes "the market disagrees with me about the demand decay, by
            this much", which is a position rather than an opinion.
          </Say>

          <Say>
            <b>And the four generations do not retire at the same speed — the
            market says so, and now so does the model.</b> Beyond what the
            shared cost floor and the shared scarcity cycle already explain, the
            traded curves imply own obsolescence of{" "}
            {chips.map((c) => `${c.chip} ${c.decay > 0 ? "+" : ""}${num(c.decay, 1)}%`).join(", ")}{" "}
            a year. The ordering is the economics: <b>the generation with a
            successor already shipping sheds the marginal workload fastest, and
            the frontier part barely decays at all</b> — nothing displaces a
            B300 inside this horizon. That is why four contracts trade rather
            than one, and it is a number a desk can carry into a term sheet.
          </Say>

          <Say warn>
            <b>Two honest caveats, and I would rather raise them than be asked.</b>{" "}
            First, giving every generation its own decay costs one parameter I
            can no longer identify: market-wide cost deflation is a decay common
            to all four, so four free decays absorb it exactly. It is therefore
            <i> removed from the search</i> and left on its slider at the
            published figure, rather than fitted and reported as though it had
            been measured. The posterior column says the same thing for the four
            that are fitted — a number whose posterior is as wide as its prior
            was assumed, not measured.{" "}
            Second, in-sample fit proves nothing when the structural model
            spends {fit?.n_params} parameters against{" "}
            {fit?.n_params_free} for the same levels and slopes with no cycle at
            all. So each generation's December-28 contract is held out, both are
            refitted, and both predict it:{" "}
            <b>{num(fit?.holdout?.error, 1)}% against{" "}
              {num(fit?.holdout?.error_free, 1)}%</b>. The shared cycle earns
            its keep on the one month a desk would actually have to mark.
          </Say>
        </>
      ) : (
        <>
          <Say>
            <b>With every own-obsolescence slider at zero the model gives four
            parallel curves, and the market prices four different slopes.</b>{" "}
            That is this view's whole job: it is the <i>null</i>, not a belief.
            Deflation is market-wide and the scarcity cycle is shared, so with
            nothing per generation left to differ the four can only decay at the
            same {num(chips[0].model_decay, 0)}%/yr — and the traded curves run
            from {num(Math.max(...decays), 0)}%/yr to {num(Math.min(...decays), 0)}%/yr.
            An H100 and a B300 obviously do not retire at the same speed;{" "}
            <b>the fact that four contracts trade rather than one is the market
            saying so</b>. Reconciling these slopes with a single shared
            step-down would need{" "}
            {num(Math.min(...depths), 2)}–{num(Math.max(...depths), 2)} against
            the {num(d?.obs_depth, 2)} assumed, which pegs that parameter's
            range — the wrong instrument. The four{" "}
            <i>own obsolescence</i> sliders carry what each generation's own
            ladder implies; press <i>Fitted</i> to let the traded curves set
            the shared cycle as well, or zero all four to see the null this
            replaced.
          </Say>

          <Say warn>
            <b>A question for the desk rather than for the model.</b> For the
            newer parts to earn the H100's rent over their own production cost
            they would have to have cost{" "}
            {newer.map((c) => `${c.chip} $${num(c.implied_capex / 1000, 0)}k`).join(", ")}{" "}
            against the{" "}
            {newer.map((c) => `$${num(c.capex / 1000, 0)}k`).join(", ")} assumed
            here. Either frontier silicon costs well over what I have assumed,
            or it earns materially more rent than a legacy part does. The market
            cannot separate those two — a desk with a quote sheet can, and that
            is the first question I would ask on day one.
          </Say>
        </>
      )}

      <Note title="What is fitted, what is profiled out, and what is left alone"
        items={[
          <><b>The cycle is shared; cost and obsolescence are not.</b> Every
            generation competes for the same HBM and advanced-packaging
            capacity and serves the same demand pool, so there is one scarcity
            multiplier and each generation's clearing path is its own cost floor
            carried by it, decaying at its own rate:{" "}
            <i>θ_c(t) = LCOC_c(t)·m(t)·κ_c·e^(−δ_c·t)</i>. Three inputs are per
            chip — capex, board power and <i>δ_c</i>; cost of capital, PUE,
            power price, O&amp;M and utilisation belong to the operator rather
            than to the silicon and are shared on purpose.</>,
          <><b>Two parameters per generation, and neither is searched.</b> The
            level <i>κ_c</i> and the obsolescence <i>δ_c</i> enter linearly in
            logs — a constant and a ramp on <i>ln θ</i> — so conditional on the
            four shared parameters they are an ordinary weighted least squares
            and are removed with a fixed projection. The search sees four
            economic dimensions, never twelve. The ramp column is the reversion
            operator applied to <i>t</i>, not <i>t</i> itself, so the profiled
            coefficient is exactly the parameter that would have gone into{" "}
            <i>θ</i> before simulating.</>,
          <><b>Each contract is weighted by its own book.</b> Every ladder is
            integrated three times — on the bid, the mid and the ask — and the
            spread between the outer two is the width the market puts on its own
            number. A contract quoted to a cent counts for more than one quoted
            to fifty; equal weighting would let the thin December-28 rung drag
            the whole curve.</>,
          <><b>What the cross-section cannot answer, it is not asked.</b> Cost
            deflation and the shared generational step-down are both a common
            log-linear tilt, and four free per-generation decays absorb a common
            tilt exactly — so neither is in the search. Both keep their
            published or declared values on the sliders. Only the quoted{" "}
            <i>distribution</i>, not the median, could separate them; fitting
            the ladder widths alongside their medians is the next build, and
            these same ladders already carry what it needs.</>,
          <><b>Reproducible, and fast enough to argue with.</b> The reversion
            operator is linear in the log clearing path, so the Monte Carlo
            block is simulated once and every later evaluation is a mat-vec;
            the equilibrium underneath stays an exact bisection, period by
            period. {num(fit?.evals, 0)} model evaluations, seeded, in the time
            this panel took to answer.</>,
        ]} />
    </Card>
  );
}
