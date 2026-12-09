/* Tab 1 -- the live board.  Thirty-two traded contracts against the model.
 *
 * Every other tab on this dashboard is the model talking to itself.  This one
 * is the only place where something that is not mine sets the price, and it is
 * deliberately the first thing you see: the argument for the whole stack is
 * that structure prices compute better than curve-fitting does, and that claim
 * is worth exactly as much as the market says it is.
 *
 * Polymarket runs ladders of "monthly average above $k" binaries on four
 * published GPU rental indices, out to December 2028.  A ladder of digitals is
 * a distribution, so each one is a dated, two-sided, cash-settled observable
 * on the exact quantity being modelled.  Thirty-two of them is a term
 * structure across four generations, which is the closest thing to a compute
 * forward curve that exists.
 *
 * Two comparisons, and the distinction is the point of the tab:
 *
 *   SHAPE  each generation's level is pinned to its own front contract, so
 *          what is being tested is the term structure -- the thing a forward
 *          curve has to get right.
 *   LEVEL  nothing is pinned.  Each generation's fair value is its own cost
 *          stack carried by the shared scarcity cycle, rent multiple one.  No
 *          traded price enters it, so the gap is a measurement rather than a
 *          residual -- and the market rejects that restriction decisively.
 *
 * The feed never blocks a render and the committed snapshot is always
 * underneath it, so the worst case on a bad network is a dated board that says
 * it is dated.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { postJSON, useEndpoint } from "../api";
import type {
  MarketChip, MarketFit, MarketPoint, Markets as Board, Vals,
} from "../api";
import { XY } from "../charts/XY";
import type { Series } from "../charts/XY";
import { money, num, pct } from "../charts/kit";
import { Card, Chip, Lede, Note, Say, Stat, Stats, Table } from "../components/ui";

/** One colour per generation, used only on this tab's overlay chart. */
const CHIP_COLOR: Record<string, string> = {
  H100: "var(--s1)", H200: "var(--s3)", B200: "var(--s4)", B300: "var(--s5)",
};

type Mode = "pin" | "level";

export function Markets({ vals }: { vals: Vals }) {
  // The board can change with no parameter moving, so it is re-asked on a
  // heartbeat as well as on a drag.  The interval is longer than the feed's
  // own TTL: the server decides when to go to the network, this only decides
  // when to look.
  const [beat, setBeat] = useState(0);
  const { data: d, error } = useEndpoint<Board>("/api/markets", vals, 220, beat);
  const [pick, setPick] = useState<string>("H100");
  const [mode, setMode] = useState<Mode>("pin");
  const [rung, setRung] = useState(0);
  const [busy, setBusy] = useState(false);
  // The calibration is asked for, not polled: a search over four parameters
  // costs a few hundred milliseconds and the board costs three.  It is also
  // deliberately *stale-able* -- it keeps showing the fit it got until a new
  // one is asked for, with the weight it was asked at, so nothing on screen
  // silently changes underneath a sentence being said about it.
  const [fit, setFit] = useState<MarketFit | null>(null);
  const [pw, setPw] = useState(1.0);
  const [fitting, setFitting] = useState(false);

  useEffect(() => {
    const t = setInterval(() => setBeat((b) => b + 1), 30_000);
    return () => clearInterval(t);
  }, []);

  // The refresh button is the one path that waits for the network. It posts
  // the same parameter vector, so the response it gets back is a whole board
  // and not just a feed -- then the bump makes the subscription agree with it.
  const refresh = useCallback(async () => {
    setBusy(true);
    try {
      await postJSON("/api/markets/refresh", vals);
    } catch {
      /* The endpoint always answers with a board; a failure here is the
         network between this page and Python, and the next poll will say so. */
    } finally {
      setBusy(false);
      setBeat((b) => b + 1);
    }
  }, [vals]);

  const calibrate = useCallback(async (w: number) => {
    setFitting(true);
    setPw(w);
    try {
      const r = await postJSON<Board>("/api/markets/calibrate",
        { ...vals, prior_weight: w });
      setFit(r.fit ?? null);
    } catch {
      setFit(null);
    } finally {
      setFitting(false);
    }
  }, [vals]);

  // A slider the fit depends on invalidates it.  Rather than guess which ones
  // those are, any parameter change drops the fit: a stale calibration
  // labelled as current is the one failure mode worth engineering away.  Keyed
  // on the serialised vector and not on the object, which is rebuilt on every
  // render and would clear the fit the moment it arrived.
  const key = JSON.stringify(vals);
  useEffect(() => { setFit(null); }, [key]);

  const chips = d?.chips ?? [];
  const s = d?.summary;
  const fd = d?.feed;
  const sel = chips.find((c) => c.chip === pick) ?? chips[0];
  const all = pick === "ALL";

  const pts: MarketPoint[] = useMemo(
    () => (all ? chips.flatMap((c) => c.points) : sel?.points ?? []),
    [all, chips, sel]);
  const own = sel?.points ?? [];
  const contract = own[Math.min(rung, Math.max(own.length - 1, 0))];

  return (
    <>
      <Lede title="The only traded compute curve there is, against mine"
        tag={fd ? feedTag(fd.mode, fd.age_s) : "…"}>
        Thirty-two cash-settled contracts across four accelerator generations,
        read live off the book. Each one is a ladder of digitals, so each one is
        a <b>distribution</b> rather than a quote — which means the comparison
        below is not just level against level, but the whole shape of the
        market's view against the whole shape of mine.
      </Lede>

      {error && <div className="err">
        Cannot reach the board ({error}). The pricing tabs are unaffected —
        they read the committed snapshot.
      </div>}

      <Card title="Market against model, contract by contract"
        chip={<Chip ms={d?.ms} extra={fd ? `${fd.n_ladders} ladders · rev ${fd.rev}` : undefined} />}
        claim={claim(d)}>
        <Stats>
          <Stat k="Feed" v={fd ? fd.mode.toUpperCase() : "…"}
            color={fd?.live ? "var(--good)" : "var(--warn)"}
            s={fd?.live
              ? `pulled ${age(fd.age_s)} ago in ${num(fd.elapsed_ms, 0)} ms`
              : `committed snapshot, ${fd?.snapshot_as_of ?? "—"}`} />
          <Stat k="Contracts priced" v={num(s?.n_points, 0)}
            s={`${num(s?.n_rungs, 0)} rungs across ${num(s?.n_chips, 0)} generations`} />
          <Stat k="Resting liquidity" v={`$${num((s?.liquidity ?? 0) / 1e6, 1)}M`}
            s={`$${num((s?.volume ?? 0) / 1e6, 0)}M traded`}
            color="var(--c-ceiling)" />
          <Stat k="Mean |basis|, shape" v={pct(s?.mean_abs, 1)}
            color={(s?.mean_abs ?? 99) < 10 ? "var(--good)" : "var(--warn)"}
            s={`RMS ${pct(s?.rms_basis, 1)} over all ${num(s?.n_points, 0)}`} />
          <Stat k="Inside the model's IQR" v={pct(s?.hit_pin, 0)}
            color={(s?.hit_pin ?? 0) > 75 ? "var(--good)" : "var(--warn)"}
            s={`${pct(s?.hit, 0)} with nothing pinned`} />
          <Stat k="Repriced since the snapshot"
            v={`${num(s?.n_moved, 0)}/${num(s?.n_points, 0)}`}
            s={s?.move_mean_abs != null
              ? `mean ${pct(s.move_mean_abs, 1)}, largest ${pct(s.move_max, 1)}`
              : "nothing to compare against"}
            color="var(--c-expected)" />
        </Stats>

        <div style={{ height: 10 }} />
        <div className="seg">
          {chips.map((c) => (
            <button key={c.chip} onClick={() => setPick(c.chip)}
              aria-pressed={pick === c.chip}>{c.chip}</button>
          ))}
          <button onClick={() => setPick("ALL")} aria-pressed={all}>
            ALL FOUR
          </button>
          <span style={{ width: 10 }} />
          <button onClick={() => setMode("pin")} aria-pressed={mode === "pin"}>
            SHAPE
          </button>
          <button onClick={() => setMode("level")}
            aria-pressed={mode === "level"}>LEVEL · κ=1</button>
          <span style={{ width: 10 }} />
          <button onClick={refresh} disabled={busy}>
            {busy ? "PULLING…" : "REFRESH FEED"}
          </button>
        </div>

        <div className="g-7-5">
          <div>
            {all
              ? <XY w={660} h={300} series={overlay(chips, mode)} xLog={false}
                  xLabel="Delivery month, years forward" yLabel="USD per GPU-hour"
                  yFmt={(v) => money(v, 2)} xFmt={(v) => num(v, 1)}
                  tipTitle={(v) => `${num(v, 2)} years forward`} />
              : <XY w={660} h={300} series={single(sel, mode)}
                  xLabel="Delivery month, years forward" yLabel="USD per GPU-hour"
                  yFmt={(v) => money(v, 2)} xFmt={(v) => num(v, 1)}
                  tipTitle={(v) => label(sel, v)} />}
            <Say>
              {mode === "pin" ? (
                <>
                  <b>Level pinned, shape free: the model tracks
                  the {sel?.chip} curve to {pct(sel?.mean_abs, 1)} on average,
                  and {pct(s?.hit_pin, 0)} of all {num(s?.n_points, 0)}{" "}
                  contracts across every generation land inside its
                  interquartile range.</b>{" "}
                  Where it breaks is specific, and it is at the back: inside a
                  year the basis is {pct(sel?.basis_1y, 1)},
                  and at {sel?.points.at(-1)?.label} it
                  is {pct(sel?.basis_back, 1)}. {decayLine(sel)}
                </>
              ) : (
                <>
                  <b>Nothing pinned, and the model is wrong by
                  {" "}{pct(s?.rms_level, 0)} RMS.</b> That is the honest state
                  of the restriction κ=1 — every generation earning the same
                  rent over its own production cost. The market says the H200
                  earns {num(chips.find((c) => c.chip === "H200")?.kappa_implied, 2)}×
                  what the H100 does over cost and the B300
                  {" "}{num(chips.find((c) => c.chip === "B300")?.kappa_implied, 2)}×,
                  a spread of {num(s?.kappa_spread, 1)}×. I would rather show
                  that number than hide it in four free parameters.
                </>
              )}
            </Say>
          </div>
          <div>
            <XY w={520} h={186} series={basisSeries(chips, pick, mode)}
              hLines={[{ y: 0, label: "agreement", color: "var(--muted)" }]}
              xLabel="Delivery month, years forward"
              yLabel="Market over model, %"
              yFmt={(v) => `${v > 0 ? "+" : ""}${v.toFixed(0)}%`}
              xFmt={(v) => num(v, 1)}
              tipTitle={(v) => `${num(v, 2)} years forward`} />
            <div style={{ height: 10 }} />
            <div className="seg">
              {(sel?.points ?? []).map((p, i) => (
                <button key={p.month} onClick={() => setRung(i)}
                  aria-pressed={i === Math.min(rung, (sel?.points.length ?? 1) - 1)}>
                  {p.label}
                </button>
              ))}
            </div>
            <XY w={520} h={168} series={ladder(contract, mode)}
              yMin={0} yMax={1}
              xLabel={`Strike on the ${sel?.chip ?? ""} ${contract?.label ?? ""} average (USD/GPU-hr)`}
              yLabel="P[average > strike]"
              yFmt={(v) => `${(100 * v).toFixed(0)}%`}
              xFmt={(v) => money(v, 1)}
              tipTitle={(v) => `strike ${money(v, 2)}`} />
          </div>
        </div>
      </Card>

      <Card title="Every contract on the board"
        claim={`${all ? "all four generations" : (sel?.chip ?? "")} · market median against ${mode === "pin" ? "the model with its level pinned to the front month" : "the model standing on its own, κ=1"}`}>
        <Table
          head={["Contract", "Rungs", "Market", "Book width", "Since snapshot",
            "Model", "Forward", "Basis", "In IQR", "λ", "Liquidity"]}
          rows={pts.map((p) => {
            const mdl = mode === "pin" ? p.model_pin : p.model;
            const fwd = mode === "pin" ? p.forward_pin : p.forward;
            const b = mode === "pin" ? p.basis_pin : p.basis;
            const inside = mode === "pin" ? p.inside_pin : p.inside;
            return [
              <>{all ? <b style={{ color: CHIP_COLOR[chipOf(chips, p)] }}>
                {chipOf(chips, p)} </b> : null}{p.label}</>,
              num(p.n_rungs, 0),
              money(p.market, 3),
              `${money(p.market_bid, 3)}–${money(p.market_ask, 3)}`,
              <span style={{ color: p.move == null ? "var(--muted)"
                : p.move > 0 ? "var(--s3)" : "var(--s8)" }}>
                {p.move == null ? "—"
                  : `${p.move > 0 ? "+" : ""}${p.move.toFixed(1)}%`}</span>,
              money(mdl, 3),
              money(fwd, 3),
              <span style={{ color: Math.abs(b) < 10 ? "var(--good)"
                : Math.abs(b) < 25 ? "var(--warn)" : "var(--bad)" }}>
                {`${b > 0 ? "+" : ""}${b.toFixed(1)}%`}</span>,
              <span style={{ color: inside ? "var(--good)" : "var(--muted)" }}>
                {inside ? "yes" : "no"}</span>,
              num(p.lam, 2),
              `$${num(p.liquidity / 1e3, 0)}k`,
            ];
          })}
        />
        <Say warn>
          <b>The column to argue with is the last-but-four.</b> A basis inside
          the book's own width is not a disagreement at all — it is two
          estimates of the same number. A basis of {pct(s?.worst?.basis_pin, 0)}
          {" "}at {s?.worst?.chip} {s?.worst?.label}, which is the worst on the
          board, is a real one, and it is about obsolescence rather than about
          cost.
        </Say>
      </Card>

      <Card title="What the market pays over production cost, generation by generation"
        claim="κ = market front price ÷ (own cost floor × shared scarcity multiplier). The restriction κ=1 is the null; this is the rejection."
        note={<Note title="What this board is, and what it is not" items={[
          <><b>It is a prediction market, not a futures exchange.</b> Fully
            collateralised, cash-settled, zero-fee, and the payoff is
            idiosyncratic to the people trading it — so there is no hedging flow
            to tilt it into a risk-neutral measure. That is precisely why it is
            comparable to my <i>physical</i> distribution rather than to my
            forward, and why the distance down to the forward is readable as the
            risk premium I charge: λ ≈ {num(s?.lam_1y, 2)} at a year against
            the {num(d?.sharpe, 2)} on the slider.</>,
          <><b>It settles on a different index.</b> These resolve on Ornn's
            OCPI prints; the model is calibrated to Silicon Data's. The
            front-month gap is an upper bound on that basis <i>plus</i> my own
            error together, which is the useful way to read it — it cannot be
            larger than it looks.</>,
          <><b>κ ≈ 1 for the H100 is a basis check, not a structural one.</b>{" "}
            That generation's level at t = 0 <i>is</i> the spot index the model
            is calibrated to, so agreeing with its traded front month tests the
            index basis and the monthly-average convention — not the
            cost-plus-scarcity argument. The structural content is in the other
            three, whose levels come from their own cost stacks with no traded
            price anywhere in the calculation, and that is exactly where κ
            leaves one.</>,
          <><b>The decay rates are fitted, not differenced.</b> Both are
            precision-weighted log-linear slopes over all{" "}
            {num(sel?.n_points, 0)} traded months of that generation, each
            month weighted by the width of its own book. End-to-end would be
            simpler and worse: the far contract is the thinnest quote here —{" "}
            {pct(100 * (sel?.points.at(-1)?.assumed_share ?? 0), 0)} of its
            implied mean rests on a fitted lognormal tail — and differencing
            puts about 3× more weight on it, which overstates the disagreement
            by roughly ten points a year. Both versions are in the payload so
            they can be reconciled against the cross-section tab, which
            differences.</>,
          <><b>The level comparison is the one I would be challenged on.</b>{" "}
            κ=1 says a B300-hour and an H100-hour earn the same rent over their
            own production costs. They plainly do not, and the board says by how
            much. Four free κs would fit better and measure nothing; the
            cross-section tab fits them properly, against held-out contracts.</>,
          <><b>Thin months carry longshot bias.</b> The mean of a ladder leans
            on a fitted lognormal tail past the top rung — on the back months
            that is a double-digit share of the mean, which is why every number
            on this screen is the <i>median</i> of the implied distribution and
            the mean is shown only in the detail column.</>,
          <><b>The feed is live and the pricing tabs are not, on purpose.</b>{" "}
            This board pulls the book on a {num(fd?.ttl_s, 0)}-second TTL and
            falls back to the dated snapshot the moment the network fails. The
            annex and forward-curve tabs always read the committed file, so
            every number in them is reproducible from this repository rather
            than from somebody else's uptime. <code>POLYMARKET_LIVE=0</code>{" "}
            pins this tab to the file too.</>,
          <><b>The market prices its own listing.</b> Polymarket also quotes
            whether exchange-listed GPU compute futures trade in the US by a
            date: {pct(100 * (futures(d) ?? 0), 0)} by June 2027. If that
            resolves yes, this entire dashboard stops being a thought
            experiment about a market that does not exist.</>,
        ]} />}>
        <Table
          head={["Generation", "Launched", "Capex", "LCOC", "Model κ=1",
            "Market front", "κ implied", "Rent share", "Market decay",
            "Model decay", "RMS basis"]}
          rows={chips.map((c) => [
            <b style={{ color: CHIP_COLOR[c.chip] }}>{c.chip}</b>,
            c.launched,
            `$${num(c.capex / 1e3, 0)}k`,
            money(c.lcoc, 3),
            money(c.anchor, 2),
            money(c.anchor_market, 2),
            <span style={{ color: Math.abs(c.kappa_implied - 1) < 0.1
              ? "var(--good)" : "var(--warn)" }}>
              {num(c.kappa_implied, 2)}×</span>,
            pct(c.rent_share, 0),
            `${num(c.market_decay, 0)}%/yr`,
            `${num(c.model_decay, 0)}%/yr`,
            pct(c.rms_basis, 1),
          ])}
        />
        <Say>
          <b>Two findings, and they point in opposite directions.</b> The shape
          holds: pin the level and the structural curve tracks four independent
          term structures to {pct(s?.mean_abs, 1)}. The level does not: the
          market pays a {num(s?.kappa_spread, 1)}× spread of rent-over-cost
          across generations, which is the assumption in this stack I am least
          comfortable with and the one the traded board is most useful for
          breaking. Both of those are measurements I did not have before these
          contracts listed.
        </Say>
      </Card>

      <Card title="Calibration: what the board says my parameters should be"
        chip={<Chip ms={fit ? undefined : d?.ms}
          extra={fit ? `prior weight ${num(fit.prior_weight, 2)} · ${fit.evals} evaluations`
            : "not fitted"} />}
        claim="Penalised least squares on all 32 contracts at once: four shared structural parameters searched, eight per-generation level and decay parameters profiled out in closed form."
        note={<Note title="How to break this fit" items={[
          <><b>It is a posterior mode, not a least-squares fit.</b> The
            objective is the weighted sum of squares <i>plus</i> a quadratic
            penalty on each parameter's distance from the value I put on the
            slider, scaled by the width I am willing to defend. That is the MAP
            estimate under Gaussian priors, and the prior weight is how
            seriously those priors are taken — at zero it is a pure fit and the
            parameters go wherever thirty-two numbers push them.</>,
          <><b>The posterior width is the number to read, not the fitted
            value.</b> A parameter whose posterior is as wide as its prior was
            not measured, it was assumed — the fit handed the slider back. The
            ones that shrink are the ones this board identifies.</>,
          <><b>A parameter at its bound is a misspecification, not a
            measurement.</b> If the growth half-life pins to the bottom of its
            range, the honest reading is that the board wants a demand path
            fading faster than this parameterisation can express. That is a
            statement about my functional form, and I would rather say it than
            quietly widen the box.</>,
          <><b>Twelve parameters against thirty-two contracts will fit
            something.</b> Which is why the benchmark is there: an unrestricted
            level and log-linear slope per generation spends eight parameters
            and contains no economics at all. The structural fit has to beat
            it, and on the four December 2028 contracts held out of the search
            it barely does — the far end of this curve is not predictable from
            the near end by either, which is the honest finding and not a
            footnote.</>,
          <><b>It cannot see the cost side.</b> Per-generation rent multiples
            are profiled out in closed form and they absorb every market-wide
            cost parameter exactly — utilisation, capex, WACC, deflation. The
            cross-section identifies the <i>cycle</i>. The lower table is the
            only reading of the cost stack available here, and it is an
            inversion rather than an estimate.</>,
        ]} />}>
        <div className="seg">
          <button onClick={() => calibrate(pw)} disabled={fitting}>
            {fitting ? "SEARCHING…" : "FIT TO THE BOARD"}
          </button>
          <span style={{ width: 10 }} />
          {[1.0, 0.25, 0.0].map((w) => (
            <button key={w} onClick={() => calibrate(w)} disabled={fitting}
              aria-pressed={!!fit && Math.abs(pw - w) < 1e-9}>
              {w === 0 ? "PRIORS OFF" : `PRIOR × ${w}`}
            </button>
          ))}
        </div>

        {!fit && <Say>
          <b>Nothing is fitted yet, on purpose.</b> Every number above this is
          the model at the assumptions on the rail — no traded price enters any
          of them except the single level the pinning uses. Press the button and
          the board gets to choose the four parameters of the supply-and-demand
          cycle, and then the same thirty-two contracts score the result against
          an unrestricted line and against four contracts held back.
        </Say>}

        {fit && <>
          <Stats>
            <Stat k="RMS basis, as assumed" v={pct(fit.rmse_uncalibrated, 1)}
              color="var(--warn)"
              s={`${fit.n_obs} contracts, each weighted by its own book`} />
            <Stat k="RMS basis, fitted" v={pct(fit.rmse, 1)}
              color={fit.rmse < fit.rmse_free ? "var(--good)" : "var(--bad)"}
              s={`${fit.n_params} parameters, four of them searched`} />
            <Stat k="Unrestricted benchmark" v={pct(fit.rmse_free, 1)}
              color="var(--c-ceiling)"
              s={`${fit.n_params_free} parameters, no economics at all`} />
            <Stat k="χ² per contract" v={num(fit.chi2, 2)}
              color={fit.chi2 < 2 ? "var(--good)" : "var(--warn)"}
              s={`in units of the book's own width · was ${num(fit.chi2_prior, 2)}`} />
            <Stat k="Held out: Dec 2028"
              v={fit.holdout ? pct(fit.holdout.error, 0) : "—"}
              color={fit.holdout && fit.holdout.error < fit.holdout.error_free
                ? "var(--good)" : "var(--bad)"}
              s={fit.holdout
                ? `${fit.holdout.n} contracts never in the search · the line gets ${pct(fit.holdout.error_free, 0)}`
                : "—"} />
            <Stat k="Parameters the board moved"
              v={`${fit.params.filter((q) => q.post_sd < 0.8 * q.prior_sd).length}/${fit.params.length}`}
              s={`${fit.params.filter((q) => q.pinned).length} pinned at a bound`}
              color="var(--c-expected)" />
          </Stats>

          <div style={{ height: 10 }} />
          <Table
            head={["Shared parameter", "On the rail", "Fitted", "Move",
              "Prior width", "Posterior width", "Identified?"]}
            rows={fit.params.map((q) => {
              const shr = q.post_sd / Math.max(q.prior_sd, 1e-12);
              return [
                <b>{q.label}</b>,
                `${num(q.prior, 2)} ${q.unit}`,
                <b style={{ color: q.pinned ? "var(--bad)" : "var(--s3)" }}>
                  {num(q.value, 2)} {q.unit}
                </b>,
                <span style={{ color: Math.abs(q.value - q.prior)
                  > 0.5 * q.prior_sd ? "var(--warn)" : "var(--muted)" }}>
                  {`${q.value > q.prior ? "+" : ""}${num(q.value - q.prior, 2)}`}
                  {" "}({num((q.value - q.prior) / Math.max(q.prior_sd, 1e-9), 1)}σ)
                </span>,
                `± ${num(q.prior_sd, 2)}`,
                `± ${num(q.post_sd, 2)}`,
                q.pinned
                  ? <span style={{ color: "var(--bad)" }}>at the bound</span>
                  : <span style={{ color: shr < 0.6 ? "var(--good)"
                      : shr < 0.8 ? "var(--warn)" : "var(--muted)" }}>
                      {shr < 0.8
                        ? `yes — ${pct(100 * shr, 0)} of prior width`
                        : "no — prior handed back"}</span>,
              ];
            })}
          />

          <div className="g-7-5">
            <div>
              <XY w={660} h={278} series={fitSeries(chips, fit, pick)}
                xLabel="Delivery month, years forward"
                yLabel="USD per GPU-hour" yFmt={(y) => money(y, 2)}
                tipTitle={(x) => label(sel, x)} />
              <Say>
                <b>{fitWord(fit)}</b> The search moves the cycle and not the
                cost stack: each generation's level and its own obsolescence
                rate are profiled out, so what the thirty-two contracts are
                choosing is the <i>shape</i> of the supply response. They choose
                {" "}{num(100 * (fit.params[0]?.value ?? 0), 0)}% initial demand
                growth fading on a {num(fit.params[1]?.value, 2)}-year
                half-life, against the {num(fit.params[1]?.prior, 2)} years I
                assumed — a market that expects this squeeze to resolve sooner
                than I do.
              </Say>
            </div>
            <div>
              <XY w={520} h={186} series={obsSeries(fit, obsOrder(chips, fit))}
                xLabel="Generation, oldest first"
                yLabel="Fitted obsolescence, %/yr"
                xFmt={(i) => (Math.abs(i - Math.round(i)) < 1e-6
                  ? obsOrder(chips, fit)[Math.round(i)] ?? "" : "")}
                yFmt={(y) => `${num(y, 0)}%`} />
              <Say>
                <b>The parameter I had set to zero.</b> I assumed a generation's
                own value decays only through the shared cycle. The board
                disagrees: it wants{" "}
                {num(Math.max(...Object.values(fit.obsolescence)), 1)}%/yr on
                the steepest and{" "}
                {num(nil(Math.min(...Object.values(fit.obsolescence))), 1)}% on
                the flattest. Setting all four to fifteen per cent by hand
                reproduces most of the improvement on its own, which is the
                version of this finding I would actually defend.
              </Say>
            </div>
          </div>
        </>}

        <div style={{ height: 10 }} />
        <Table
          head={["Generation", "κ implied", "LCOC now", "LCOC needed",
            "Capex that does it", "Utilisation that does it", "Reading"]}
          rows={(d?.cost_side.rows ?? []).map((r) => [
            <b style={{ color: CHIP_COLOR[r.chip] }}>{r.chip}</b>,
            <span style={{ color: Math.abs(r.kappa - 1) < 0.1
              ? "var(--good)" : "var(--warn)" }}>{num(r.kappa, 2)}×</span>,
            money(r.lcoc, 3),
            money(r.target, 3),
            <span>{`$${num(r.implied_capex / 1e3, 0)}k`}{" "}
              <span style={{ color: "var(--muted)" }}>
                ({r.capex_lift == null ? "—"
                  : `${r.capex_lift > 0 ? "+" : ""}${num(r.capex_lift, 0)}%`})
              </span></span>,
            <span style={{ color: !r.feasible ? "var(--bad)"
              : (r.util_drop ?? 0) < -20 ? "var(--warn)" : "var(--good)" }}>
              {r.implied_util == null ? "impossible"
                : `${num(100 * r.implied_util, 0)}%`}
              {" "}<span style={{ color: "var(--muted)" }}>
                ({r.util_drop == null ? "—"
                  : `${r.util_drop > 0 ? "+" : ""}${num(r.util_drop, 0)} pp`})
              </span></span>,
            <span style={{ color: "var(--muted)" }}>
              {Math.abs(r.kappa - 1) < 0.1 ? "on the model"
                : (r.util_drop ?? 0) < -20 ? "half the year idle, or rent"
                  : "scarcity rent"}</span>,
          ])}
        />
        <Say warn>
          <b>Lower utilisation is the right instinct about the level and the
          wrong one about the curve, and the board separates the two.</b>{" "}
          Only energy — about three per cent of this stack — is independent of
          how many hours get sold, so everything else is a fixed annual charge
          divided by however many hours do. Run the newer parts at{" "}
          {num(100 * Math.min(...(d?.cost_side.rows ?? [{ implied_util: 1 }])
            .map((r) => r.implied_util ?? 1)), 0)}% instead of{" "}
          {pct(100 * (d?.cost_side.util ?? 0.85), 0)} and their traded levels
          come out of the cost stack alone, with no scarcity rent in them at
          all. Take that seriously and the level error falls by about a
          quarter. Two things it does not buy. It does not fix the term
          structure — it bends it slightly the wrong way, because a dearer floor
          feeds back through the equilibrium. And it leaves the{" "}
          {num(d?.cost_side.kappa_spread, 2)}× spread of rent multiples across
          generations where it was, to within a fifth of a per cent, because it
          is a near-common scaling of all four stacks. So this board can tell me
          my cycle is wrong, and it cannot tell me whether the level gap is idle
          silicon or scarcity rent. I would want an operator's actual occupancy
          figures to settle that, and I would not claim to have settled it from
          prices.
        </Say>
      </Card>
    </>
  );
}

/* ------------------------------------------------------------- the charts */

/** One generation: the market's points and interval, and the model's curve. */
function single(c: MarketChip | undefined, mode: Mode): Series[] {
  if (!c) return [];
  const x = c.points.map((p) => p.t);
  const pin = mode === "pin";
  return [
    { id: "mkt-iqr", name: "Market 25–75%", color: "var(--c-ceiling)",
      kind: "band", quiet: true, opacity: 0.15, x,
      y: c.points.map((p) => p.market_q75),
      y2: c.points.map((p) => p.market_q25) },
    { id: "mkt-spline", name: "Traded curve", color: "var(--c-ceiling)",
      kind: "dash", width: 1.3, opacity: 0.55, quiet: true,
      x: c.market_years, y: c.market_curve, hideLegend: true },
    { id: "mkt", name: "Market median", color: "var(--c-ceiling)",
      kind: "dots", width: 2.2, x, y: c.points.map((p) => p.market) },
    { id: "mdl", name: "Model fair value", color: "var(--c-expected)",
      width: 2, x: c.years, y: pin ? c.curve_pin : c.curve, label: true },
    { id: "fwd", name: "Model forward", color: "var(--c-forward)",
      kind: "dash", width: 1.6, x: c.years,
      y: pin ? c.forward_pin : c.forward_curve },
    { id: "floor", name: "Production cost", color: "var(--c-cost)",
      kind: "dash", width: 1.2, opacity: 0.7, x: c.years, y: c.floor_curve },
  ];
}

/** All four generations at once: traded curve against model curve. */
function overlay(chips: MarketChip[], mode: Mode): Series[] {
  const pin = mode === "pin";
  return chips.flatMap((c): Series[] => [
    { id: `m${c.chip}`, name: `${c.chip} market`, color: CHIP_COLOR[c.chip],
      kind: "dots", width: 2, x: c.points.map((p) => p.t),
      y: c.points.map((p) => p.market) },
    { id: `d${c.chip}`, name: `${c.chip} model`, color: CHIP_COLOR[c.chip],
      kind: "dash", width: 1.5, opacity: 0.75, x: c.years,
      y: pin ? c.curve_pin : c.curve, hideLegend: true },
  ]);
}

/** The disagreement, in per cent, on the same x axis as the board. */
function basisSeries(chips: MarketChip[], pick: string, mode: Mode): Series[] {
  const pin = mode === "pin";
  const want = pick === "ALL" ? chips : chips.filter((c) => c.chip === pick);
  return want.map((c): Series => ({
    id: `b${c.chip}`, name: `${c.chip} basis`,
    color: pick === "ALL" ? CHIP_COLOR[c.chip] : "var(--c-premium)",
    kind: "dots", width: 1.8,
    x: c.points.map((p) => p.t),
    y: c.points.map((p) => (pin ? p.basis_pin : p.basis)),
  }));
}

/** The board before and after the fit, against the traded points.
 *
 *  Three curves and one set of dots, which is the smallest honest version of
 *  "we calibrated it": the market, the model that was never shown the market,
 *  and the model after thirty-two contracts got a vote.  Both model curves are
 *  pinned, so the only thing changing between them is the shape -- the level
 *  was never in the search.
 */
function fitSeries(chips: MarketChip[], fit: MarketFit,
                   pick: string): Series[] {
  const out: Series[] = [];
  const want = pick === "ALL" ? chips.map((c) => c.chip) : [pick];
  for (const name of want) {
    const c = chips.find((q) => q.chip === name);
    const g = fit.fitted.chips.find((q) => q.chip === name);
    if (!c || !g) continue;
    const col = CHIP_COLOR[name] ?? "var(--s1)";
    out.push(
      { id: `m${name}`, name: `${name} traded`, color: col,
        x: c.points.map((p) => p.t), y: c.points.map((p) => p.market),
        kind: "dots", width: 3 },
      { id: `a${name}`, name: `${name} as assumed`, color: "var(--muted)",
        x: c.years, y: c.curve_pin, kind: "dash" },
      { id: `f${name}`, name: `${name} fitted`, color: col,
        x: g.years, y: g.curve_pin, label: want.length === 1 },
    );
  }
  return out;
}

/** The generations in launch order, which is the order this chart reads in.
 *
 *  The board's own order is whatever the fit profiled them in; obsolescence is
 *  a story about age, so it is plotted against age.
 */
function obsOrder(chips: MarketChip[], fit: MarketFit): string[] {
  return [...fit.chips].sort((a, b) => {
    const ya = chips.find((c) => c.chip === a)?.launched ?? "";
    const yb = chips.find((c) => c.chip === b)?.launched ?? "";
    return ya === yb ? a.localeCompare(b) : ya.localeCompare(yb);
  });
}

/** Fitted obsolescence per generation, oldest first.
 *
 *  A four-point scatter is a poor chart and an excellent exhibit: the prior is
 *  a flat line at zero and the fit is not, so the picture is the finding.
 */
function obsSeries(fit: MarketFit, order: string[]): Series[] {
  const x = order.map((_, i) => i);
  return [
    { id: "prior", name: "assumed", color: "var(--muted)",
      x, y: order.map(() => 0), kind: "dash" },
    { id: "fit", name: "fitted", color: "var(--s3)",
      x, y: order.map((n) => fit.obsolescence[n] ?? 0), kind: "dots",
      width: 4 },
  ];
}

/** A fitted number small enough that its sign is noise, read as zero.
 *
 *  Only for prose: a profiled obsolescence of -0.04 per cent a year is zero,
 *  and "-0.0%" in a sentence looks like a bug rather than a measurement.  The
 *  table above it is unrounded.
 */
function nil(x: number): number {
  return Math.abs(x) < 0.05 ? 0 : x;
}

/** The verdict sentence, chosen by the numbers rather than written in.
 *
 *  The fit either beats the unrestricted line or it does not, and the screen
 *  should say which without me editing it between demos.
 */
function fitWord(fit: MarketFit): string {
  const a = fit.rmse_prior.toFixed(1), b = fit.rmse.toFixed(1);
  const free = fit.rmse_free.toFixed(1);
  const cut = (100 * (1 - fit.rmse / Math.max(fit.rmse_prior, 1e-9)))
    .toFixed(0);
  if (fit.rmse >= fit.rmse_free) {
    return `The cycle re-fit does not earn its parameters here: ${b}% against ${free}% for an unrestricted line per generation, so the structure is costing accuracy rather than buying it.`;
  }
  if (fit.rmse_prior < fit.rmse_free) {
    return `The parameters on the rail already beat an unrestricted line — ${a}% against ${free}% — and re-fitting the cycle takes a further ${cut}% off, to ${b}%.`;
  }
  return `The decays on the rail do not get there alone: ${a}% against the ${free}% an unrestricted line per generation manages with no economics in it. Re-fitting the cycle as well does, at ${b}% — so the cross-section needs both halves, and the half no single ladder can give up is the cycle.`;
}

/** One contract's ladder: the quoted survival function, and the model's own on
 *  the same strikes.
 *
 *  This is the comparison that cannot be fudged.  Two models can agree on a
 *  mean and disagree about everything else; putting both distributions on the
 *  market's strikes tests the *shape*, which is the part of this model nothing
 *  else observes.  Both curves are computed in Python -- the browser is only
 *  drawing them. */
function ladder(p: MarketPoint | undefined, mode: Mode): Series[] {
  if (!p) return [];
  return [
    { id: "ms", name: "Market P[avg > k]", color: "var(--c-ceiling)",
      kind: "dots", width: 2, x: p.strikes, y: p.market_surv },
    { id: "qs", name: "Model P[avg > k]", color: "var(--c-expected)",
      width: 2, x: p.strikes,
      y: mode === "pin" ? p.model_surv_pin : p.model_surv },
  ];
}

/* ------------------------------------------------------------- the words */

/** The decay comparison, which is only a disagreement when it is one.
 *
 *  Both slopes are precision-weighted fits over that generation's own traded
 *  months, so they move with the book -- and on some generations, at some
 *  moments, they agree.  Asserting "the market prices it decaying faster" when
 *  the two read the same number is the sort of line that gets caught on a
 *  shared screen, so the sentence is chosen from the numbers rather than
 *  written around them. */
function decayLine(c: MarketChip | undefined) {
  if (!c) return null;
  const mkt = c.market_decay, mdl = c.model_decay;
  const gap = mdl - mkt;                 // both negative; positive = faster
  if (gap > 3) return (
    <>The market prices the {c.chip} decaying at {num(mkt, 0)}%/yr against
    my {num(mdl, 0)}%/yr over the same months — so the disagreement is one
    parameter, own obsolescence, and it is on the rail. Drag it up and watch the
    back month close.</>
  );
  if (gap < -3) return (
    <>And it runs the other way from what you would expect: the market has
    the {c.chip} decaying at {num(mkt, 0)}%/yr against my {num(mdl, 0)}%/yr, so
    I am the pessimistic one here. That is the own-obsolescence rate on the
    rail doing its job and slightly overdoing it — it was read off this
    generation's <i>levels</i> on every traded month, and a decay is a
    log-linear tilt, so it cannot also fix the curvature. My curve falls too
    steeply into the build lag and flattens too much after it. Worth knowing
    which way the error points before quoting it.</>
  );
  return (
    <>The slopes themselves agree — {num(mkt, 0)}%/yr traded
    against {num(mdl, 0)}%/yr modelled — so this is not a trend I am missing.
    It is concentrated in the single thinnest contract on the board,
    where {pct(100 * (c.points.at(-1)?.assumed_share ?? 0), 0)} of the implied
    mean rests on a fitted tail. I would not re-parameterise on one quote like
    that, and the note below says why.</>
  );
}

function claim(d: Board | null): string {
  const s = d?.summary;
  if (!s) return "reading the book…";
  return `${s.n_points} contracts, ${s.n_rungs} quoted rungs, `
    + `$${((s.liquidity ?? 0) / 1e6).toFixed(1)}M resting · `
    + `shape agrees to ${(s.mean_abs ?? 0).toFixed(1)}%, `
    + `level is out by ${(s.rms_level ?? 0).toFixed(0)}%`;
}

function feedTag(mode: string, age: number | null): string {
  if (mode === "live") return `LIVE · ${age == null ? "" : age < 60
    ? `${Math.round(age)}S` : `${Math.round(age / 60)}M`} OLD`;
  return mode === "off" ? "SNAPSHOT · FEED OFF" : "SNAPSHOT · NO FEED YET";
}

function age(s: number | null | undefined): string {
  if (s == null) return "—";
  return s < 90 ? `${Math.round(s)}s` : `${Math.round(s / 60)} min`;
}

function label(c: MarketChip | undefined, t: number): string {
  const pts = c?.points ?? [];
  if (!c || pts.length === 0) return `${num(t, 2)} years forward`;
  const hit = pts.reduce((best, p) =>
    Math.abs(p.t - t) < Math.abs(best.t - t) ? p : best, pts[0]);
  return Math.abs(hit.t - t) < 0.06
    ? `${c.chip} ${hit.label}` : `${num(t, 2)} years forward`;
}

function chipOf(chips: MarketChip[], p: MarketPoint): string {
  return chips.find((c) => c.points.includes(p))?.chip ?? "";
}

function futures(d: Board | null): number | undefined {
  return (d?.feed.extras ?? []).find((e) => /jun/i.test(e.outcome))?.probability;
}
