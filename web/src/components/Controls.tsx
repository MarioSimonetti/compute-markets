/* Parameter controls.
 *
 * Each parameter is a slider *and* a number box -- a slider to show an effect,
 * a box to land on a specific value when someone asks "what if it were 0.6?".
 *
 * Two things here are for the conversation rather than for the model.  The
 * badge on every control says which of four evidence tiers its default sits in
 * (measured / derived / fitted / judgement), and clicking a label pins that
 * parameter's provenance under it, so the answer to "where does that number
 * come from?" is on screen in one click instead of in a notebook.
 */

import { useState } from "react";
import type { ParamSpec, Tier, Vals } from "../api";

const TIER_LETTER: Record<Tier, string> = {
  measured: "M", derived: "D", fitted: "F", judgement: "J",
};
const TIER_WORD: Record<Tier, string> = {
  measured: "measured — read off a published series or filing",
  derived: "derived — arithmetic on measured quantities",
  fitted: "fitted — solved so the model reproduces an observed price",
  judgement: "judgement — nothing observable pins it",
};

export function TierBadge({ tier }: { tier: Tier }) {
  return (
    <i className={`tier tier-${tier}`} title={TIER_WORD[tier]}>
      {TIER_LETTER[tier]}
    </i>
  );
}

export function Slider({ p, value, onChange }: {
  p: ParamSpec; value: number; onChange: (key: string, v: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState<string | null>(null);
  const pctTrack = ((value - p.lo) / (p.hi - p.lo)) * 100;
  const shown = text ?? value.toFixed(p.decimals);

  const commit = (raw: string) => {
    const v = Number(raw);
    if (isFinite(v)) onChange(p.key, Math.min(Math.max(v, p.lo), p.hi));
    setText(null);
  };

  return (
    <div className="ctl">
      <div className="ctl-top">
        <label className="ctl-label" onClick={() => p.note && setOpen(!open)}
          style={{ cursor: p.note ? "help" : "default" }} title={p.note}>
          <TierBadge tier={p.tier} />
          <span>{p.label}</span>
        </label>
        <div className="ctl-val">
          <input value={shown} inputMode="decimal"
            onChange={(e) => setText(e.target.value)}
            onBlur={(e) => commit(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") commit(e.currentTarget.value); }} />
          {p.unit && <em>{p.unit}</em>}
        </div>
      </div>
      <input type="range" min={p.lo} max={p.hi} step={p.step} value={value}
        aria-label={p.label}
        style={{ ["--pct" as string]: `${pctTrack}%` }}
        onChange={(e) => onChange(p.key, Number(e.target.value))} />
      {open && p.note && (
        <div style={{ fontSize: 11, color: "var(--muted)", marginTop: 2 }}>
          {p.note}
        </div>
      )}
    </div>
  );
}

export function Group({ title, hint, params, vals, onChange }: {
  title: string; hint?: string; params: ParamSpec[]; vals: Vals;
  onChange: (key: string, v: number) => void;
}) {
  if (!params.length) return null;
  return (
    <div className="group">
      <h4>{title}</h4>
      {hint && <div className="hint">{hint}</div>}
      {params.map((p) => (
        <Slider key={p.key} p={p} value={vals[p.key] ?? p.default}
          onChange={onChange} />
      ))}
    </div>
  );
}

const HINTS: Record<string, string> = {
  "Cost floor": "The only layer checkable against invoices.",
  "Supply & demand": "Where it clears above that floor.",
  "Forward curve": "Expectation, risk premium, production bounds.",
  "Delivery window": "A deal term, not a model parameter.",
  "Credit": "Elasticity at zero IS the independence assumption.",
  "Quote policy": "Desk risk appetite, not the market.",
  "Structured deal": "Set max = min and the contract is a forward.",
  "Model risk": "The reserve is a function of stated priors.",
  "GBM model": "Textbook dS = μS dt + σS dW; independent of the pricing model.",
  "Simulation": "Sample size, resolution and seed -- sampling error, not model error.",
  "Spot dynamics": "Reversion is to the structural path, not to a constant.",
  "Full-cost anchor": "Equation (1): where new supply gets built.",
  "Cash cost": "The floor -- sunk capex does not enter it.",
  "Two-factor dynamics": "Schwartz-Smith: a transient factor and a drifting level.",
  "Obsolescence": "Modelled explicitly, not absorbed into a vol number.",
  "Calibration": "Structure is the prior, the market is the likelihood.",
  "Parity cap": "A buyer will not overpay per unit of work.",
  "Risk prices": "The measure change in (7).",
  "Annex quote": "Equation (10): unhedgeable risk plus model ignorance.",
  "Annex credit": "Negative correlation IS the wrong-way case.",
  "Annex simulation": "Sampling error, not model error.",
};

/** The rail for one screen: whichever parameters claim it as their home.
 *
 *  `view` takes a list because one tab can now carry several of the original
 *  screens -- the pricing tab is thesis, curve, quote and risk at once -- and
 *  its rail has to be the union of what those four claim. */
export function Rail({ params, view, vals, onChange, order }: {
  params: ParamSpec[]; view: string | readonly string[]; vals: Vals;
  onChange: (key: string, v: number) => void; order?: string[];
}) {
  const want = typeof view === "string" ? [view] : view;
  const mine = params.filter((p) => p.views.some((v) => want.includes(v)));
  const groups = [...new Set(mine.map((p) => p.group))];
  groups.sort((a, b) => {
    const i = order?.indexOf(a) ?? -1, j = order?.indexOf(b) ?? -1;
    return (i < 0 ? 99 : i) - (j < 0 ? 99 : j);
  });
  return (
    <>
      {groups.map((g) => (
        <Group key={g} title={g} hint={HINTS[g]} vals={vals} onChange={onChange}
          params={mine.filter((p) => p.group === g)} />
      ))}
    </>
  );
}

/** Every parameter, grouped, behind a button -- so nothing is hidden and
 *  nothing is in the way. */
export function Drawer({ params, vals, onChange, onClose, onReset }: {
  params: ParamSpec[]; vals: Vals; onChange: (key: string, v: number) => void;
  onClose: () => void; onReset: () => void;
}) {
  const groups = [...new Set(params.map((p) => p.group))];
  const counts = (["measured", "derived", "fitted", "judgement"] as Tier[])
    .map((t) => [t, params.filter((p) => p.tier === t).length] as const);
  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="drawer">
        <header className="drawer-head">
          <h3>All {params.length} parameters</h3>
          <button className="ghost" style={{ marginLeft: "auto" }} onClick={onReset}>
            Reset to calibrated
          </button>
          <button className="ghost" onClick={onClose}>Close</button>
        </header>
        <div className="drawer-body">
          <div className="tier-key">
            {counts.map(([t, n]) => (
              <div key={t}><TierBadge tier={t} />{t} · {n}</div>
            ))}
          </div>
          {groups.map((g) => (
            <Group key={g} title={g} vals={vals} onChange={onChange}
              params={params.filter((p) => p.group === g)} />
          ))}
        </div>
      </aside>
    </>
  );
}
