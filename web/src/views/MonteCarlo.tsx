/* Screen 5 -- Monte Carlo: geometric Brownian motion, simulated and checked.
 *
 * A modelling exhibit and nothing else.  It reads only its own `mc.*`
 * parameters, so it can be shown without the structural model behind it.  The
 * order is the argument: the picture, the numbers that check the picture
 * against the closed form, then the explanation, the assumptions and the ways
 * it goes wrong.
 */

import { useEndpoint } from "../api";
import type { MCRow, MonteCarlo as MC, Vals } from "../api";
import { XY } from "../charts/XY";
import type { Series } from "../charts/XY";
import { money, pct } from "../charts/kit";
import { Card, Chip, Eqn, Lede, Say, Table } from "../components/ui";

function fmt(r: MCRow, v: number): string {
  return r.fmt === "pct" ? pct(v * 100, 2) : money(v, 3);
}

export function MonteCarlo({ vals }: { vals: Vals }) {
  const { data: d, error } = useEndpoint<MC>("/api/mc", vals, 80);
  const t = d?.t ?? [];
  const s0 = vals["mc.s0"], mu = vals["mc.mu"], sg = vals["mc.sigma"];
  const T = vals["mc.horizon"];

  const series: Series[] = d ? [
    { id: "b90", name: "5–95% (simulated)", color: "var(--c-spot)", kind: "band",
      x: t, y: d.fan.p95, y2: d.fan.p05, quiet: true, opacity: 0.08 },
    { id: "b50", name: "25–75% (simulated)", color: "var(--c-spot)", kind: "band",
      x: t, y: d.fan.p75, y2: d.fan.p25, quiet: true, opacity: 0.13 },
    ...d.sample.map((y, i): Series => ({
      id: `path${i}`, name: `path ${i + 1}`, color: "var(--muted)", x: t, y,
      width: 0.7, opacity: 0.35, quiet: true, hideLegend: true,
    })),
    { id: "p95x", name: "5% / 95% exact", color: "var(--c-ceiling)", kind: "dash",
      x: t, y: d.exact_fan.p95, width: 1.2, quiet: true },
    { id: "p05x", name: "5% / 95% exact", color: "var(--c-ceiling)", kind: "dash",
      x: t, y: d.exact_fan.p05, width: 1.2, quiet: true, hideLegend: true },
    { id: "med", name: "Median (exact)", color: "var(--c-cost)", kind: "dash",
      x: t, y: d.exact_median, width: 1.6 },
    { id: "exp", name: "E[S_t] (exact)", color: "var(--c-expected)", kind: "dash",
      x: t, y: d.exact_mean, width: 2 },
    { id: "mean", name: "Simulated mean", color: "var(--c-forward)", x: t,
      y: d.mean, width: 2.4 },
  ] : [];

  return (
    <>
      <Lede title="Geometric Brownian motion, simulated — and checked against its closed form."
        tag="standalone model">
        dS = μS dt + σS dW. The simulator is only trusted because every
        statistic it estimates also has an exact answer, so the table beside the
        chart reports each gap in <b>Monte Carlo standard errors</b>. This
        screen is independent of the structural pricing model.
      </Lede>

      {error && <div className="err">API error: {error}</div>}

      <div className="g-7-5">
        <Card title={`${(d?.n_paths ?? vals["mc.n_paths"]).toLocaleString()} simulated price paths`}
          claim="forty of them drawn; every quantile and the mean use all of them"
          chip={<Chip ms={d?.ms} />}>
          <XY w={660} h={330} series={series}
            hLines={[{ y: s0, label: "S₀", color: "var(--cyan)" }]}
            xLabel="Years" yLabel="USD per GPU-hour"
            yFmt={(v) => money(v, 2)} xFmt={(v) => `${+v.toFixed(2)}y`}
            tipTitle={(v) => `t = ${v.toFixed(2)} years`} />
        </Card>

        <Card title={`Terminal distribution at T = ${T} year${T === 1 ? "" : "s"}`}
          claim="estimate, exact lognormal value, and the gap in standard errors">
          <Table
            head={["Statistic", "Monte Carlo", "Exact", "Std. error", "Gap (σ_MC)"]}
            rows={(d?.rows ?? []).map((r) => [
              r.name, fmt(r, r.mc), fmt(r, r.exact), fmt(r, r.se),
              <span key="z" style={{
                color: Math.abs(r.z) > 3 ? "var(--warn)" : undefined }}>
                {r.z >= 0 ? "+" : "−"}{Math.abs(r.z).toFixed(2)}
              </span>])} />
          <Say>
            The last column is the check. Each gap is in <b>Monte Carlo standard
            errors</b>, so it should sit within about ±2 on nearly every row —
            that is the simulator agreeing with the closed form it is being
            graded against, rather than a claim that it does.
          </Say>
        </Card>
      </div>

      <Card title="How to read this" claim="the model, what it assumes, and where it fails">
        <div className="prose">
          <div>
            <h4>The model and the method</h4>
            <p>Price changes are <b>multiplicative</b>: a 10% move costs the
              same fraction of a $1 price as of a $4 one, and the price can
              never go negative. The equations, and the role of every symbol
              in them, are set out in the guide below.</p>
            <p>Solving the equation shows ln S_T is Gaussian, so S_T is
              <b> lognormal</b>. Monte Carlo
              draws many Z, builds each path by compounding exact log-steps
              (not an Euler approximation, which is biased and can go
              negative), and replaces expectations by sample averages.</p>
            <p>The error of any average falls as <b>σ/√N</b>. That rate does
              not depend on the dimension of the problem, which is why the
              method is used where closed forms do not exist — and why, here
              where one does, it is a clean test of the code: the last column
              should sit within about ±2 on nearly every row.</p>
          </div>
          <div>
            <h4>Assumptions</h4>
            <ul>
              <li><b>Constant drift and volatility.</b> μ = {mu.toFixed(2)} and
                σ = {sg.toFixed(2)} hold at every date and every price level.</li>
              <li><b>Continuous, Gaussian shocks.</b> No jumps: a 30% overnight
                repricing is a many-sigma event under this model.</li>
              <li><b>Independent increments.</b> Returns have no memory — no
                momentum, no mean reversion, no volatility clustering.</li>
              <li><b>Log-returns are normal</b>, so the price distribution is
                lognormal: right-skewed, with mean above median.</li>
              <li><b>Frictionless, continuously observed price</b> with no
                floor and no ceiling.</li>
              <li><b>Seeded pseudo-random numbers.</b> Same seed, same paths;
                the fan is one realisation of a random experiment.</li>
            </ul>
          </div>
          <div>
            <h4>Pitfalls</h4>
            <ul>
              <li><b>Mean ≠ median.</b> The typical path grows at μ − σ²/2 =
                {" "}{(mu - (d?.ito_drag ?? sg * sg / 2)).toFixed(3)}, not μ.
                The Itô drag is {pct((d?.ito_drag ?? 0) * 100, 1)} a year here;
                the mean is pulled up by a thin right tail.</li>
              <li><b>Uncertainty widens without limit.</b> The relative sd of
                S_T is {pct((d?.terminal_cv ?? 0) * 100, 0)} at this horizon
                and grows with it. Real prices tied to production cost do not
                wander off like this; this model has no anchor.</li>
              <li><b>Thin tails.</b> Fat tails and jumps are absent, so
                tail quantiles (the 5th and 95th above) understate real
                risk — the further out, the worse.</li>
              <li><b>Physical vs risk-neutral.</b> μ here is an expected
                growth rate. To price a derivative, μ becomes the funding rate
                and σ must come from the market, not from history.</li>
              <li><b>Sampling noise is not model error.</b> A 1% gap closes
                with more paths; a wrong σ does not.</li>
            </ul>
          </div>
        </div>
      </Card>

      <Card title="Equations, and what every parameter does"
        claim="role in the equation · what it measures · what happens when it rises or falls">
        <div className="prose">
          <div>
            <h4>1 · The price process</h4>
            <Eqn>{"dS = μ · S · dt + σ · S · dW"}</Eqn>
            <ul>
              <li><b>S</b> — <i>Role:</i> the price, multiplying both terms, so
                moves are proportional to the level. <i>Measures:</i> USD per
                GPU-hour. <i>Higher S:</i> larger dollar moves, identical %
                moves. <i>Lower S:</i> smaller dollar moves; it approaches but
                never reaches zero.</li>
              <li><b>μ</b> (drift, now {mu.toFixed(2)}/yr) — <i>Role:</i> the
                deterministic term. <i>Measures:</i> the expected growth rate of
                the price. <i>Higher μ:</i> the whole fan tilts up and
                E[S<sub>T</sub>] rises as e<sup>μT</sup>. <i>Lower or negative
                μ:</i> the fan tilts down. It moves the centre only; it does not
                change the width in log terms.</li>
              <li><b>σ</b> (volatility, now {sg.toFixed(2)}/yr) — <i>Role:</i>{" "}
                scales the random term. <i>Measures:</i> the annualised standard
                deviation of log-returns. <i>Higher σ:</i> a wider fan, a fatter
                right tail, a larger gap between mean and median, and more paths
                ending below S₀ even when μ is positive. <i>Lower σ:</i> paths
                hug the smooth curve S₀e<sup>μt</sup>; at σ→0 the model is
                deterministic.</li>
              <li><b>dt</b> — <i>Role:</i> one small time step. <i>Measures:</i>{" "}
                elapsed time in years. <i>Longer dt:</i> more drift and more
                noise accumulate per step (noise grows as √dt). <i>Shorter
                dt:</i> smaller nudges; the continuous limit.</li>
              <li><b>dW</b> — <i>Role:</i> the random shock, a Brownian
                increment distributed N(0, dt). <i>Measures:</i> pure noise with
                no memory of earlier shocks. It is the only source of
                randomness, and σ decides how much of it reaches the price.</li>
            </ul>
          </div>
          <div>
            <h4>2 · The exact solution (what the code steps with)</h4>
            <Eqn>{"S_T = S₀ · exp[ (μ − σ²/2)·T\n          + σ·√T·Z ]"}</Eqn>
            <ul>
              <li><b>S₀</b> (now {s0.toFixed(2)}) — <i>Role:</i> the starting
                level that scales the whole result. <i>Measures:</i> today's
                price. <i>Higher:</i> every path and quantile scales up in
                proportion. <i>Lower:</i> scales down. The % shape of the
                distribution is unchanged.</li>
              <li><b>μ − σ²/2</b> — <i>Role:</i> the drift of ln S, not of S.{" "}
                <i>Measures:</i> the growth rate of the <i>typical</i> (median)
                path. <i>Higher μ:</i> raises it one for one. <i>Higher σ:</i>{" "}
                lowers it, because volatility drags compounded growth below
                average growth.</li>
              <li><b>σ²/2</b> (Itô correction, now {(d?.ito_drag ?? 0).toFixed(3)}/yr)
                — <i>Role:</i> the term that makes E[S<sub>T</sub>] =
                S₀e<sup>μT</sup> exactly. <i>Measures:</i> the cost of
                volatility to compounded growth. <i>Higher σ:</i> it grows with
                the square, so doubling σ quadruples the drag. <i>Lower σ:</i>{" "}
                mean and median converge.</li>
              <li><b>T</b> (horizon, now {T} yr) — <i>Role:</i> scales the drift
                linearly and the noise by √T. <i>Measures:</i> how far ahead we
                look. <i>Longer T:</i> the fan widens without bound and the
                mean–median gap grows. <i>Shorter T:</i> the distribution
                tightens around S₀.</li>
              <li><b>Z</b> — <i>Role:</i> a standard-normal draw per path (per
                step in the simulator). <i>Measures:</i> luck. <i>Large positive
                Z:</i> a path in the upper tail. <i>Large negative Z:</i> the
                lower tail. The seed fixes it.</li>
              <li><b>√T</b> — <i>Role:</i> scales the noise. <i>Measures:</i>{" "}
                that variance grows linearly in time, so the spread of ln S
                grows like the square root of time, not linearly.</li>
            </ul>
          </div>
          <div>
            <h4>3 · The Monte Carlo estimator and its error</h4>
            <Eqn>{"Ê[S_T] = (1/N) · Σᵢ S_T⁽ⁱ⁾\nSE = s / √N"}</Eqn>
            <ul>
              <li><b>N</b> (paths, now {(d?.n_paths ?? vals["mc.n_paths"]).toLocaleString()})
                — <i>Role:</i> the sample size in the average and in the error.{" "}
                <i>Measures:</i> how many independent futures were drawn.{" "}
                <i>Higher N:</i> error shrinks as 1/√N, so four times the paths
                halves it. <i>Lower N:</i> noisy estimates; the table's gap
                column swings.</li>
              <li><b>S<sub>T</sub><sup>(i)</sup></b> — <i>Role:</i> the quantity
                being averaged. <i>Measures:</i> the terminal price on path i,
                one simulated outcome.</li>
              <li><b>s</b> — <i>Role:</i> the sample standard deviation of
                S<sub>T</sub>, the numerator of the error. <i>Measures:</i> how
                spread out the outcomes are. <i>Higher σ or T:</i> larger s, so
                more paths are needed for the same precision. <i>Lower:</i> a
                tighter estimate for the same N.</li>
              <li><b>SE</b> — <i>Role:</i> the output. <i>Measures:</i> how far
                the simulated average typically sits from the true mean. It is
                the yardstick for the table's last column: a gap inside ±2 is
                sampling noise, a larger one points to a bug or a wrong formula.</li>
              <li><b>Time steps n</b> (now {d?.n_steps ?? vals["mc.n_steps"]}, Δt =
                T/n) — <i>Role:</i> how many points of each path are recorded.{" "}
                <i>Higher n:</i> smoother paths, which matters for anything
                path-dependent. <i>Lower n:</i> coarser paths. Terminal
                statistics do <i>not</i> change, because the exact step is used.</li>
              <li><b>Seed</b> (now {d?.seed ?? vals["mc.seed"]}) — <i>Role:</i>{" "}
                fixes the pseudo-random sequence that generates Z.{" "}
                <i>Measures:</i> nothing about the market. <i>Changing it:</i>{" "}
                redraws the sampling error only, the quickest way to see how big
                that error is.</li>
            </ul>
          </div>
        </div>
      </Card>
    </>
  );
}
