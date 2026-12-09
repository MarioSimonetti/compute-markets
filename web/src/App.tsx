/* Shell: four tabs on one shared parameter vector.
 *
 * It was six screens.  One claim per screen is a good rule for a deck and a
 * bad one for a terminal: six tabs meant six sparse pages, a lot of chrome per
 * unit of information, and a pricing argument chopped into four pieces that
 * only make sense in sequence.  So the four pricing screens are now one
 * scrolling tab with a jump bar, and the two standalone exhibits -- the Monte
 * Carlo and the annex -- keep a tab each because they genuinely read nothing
 * from the rest of the stack.
 *
 * The parameter vector lives here and is posted whole to whichever endpoints
 * the visible tab needs, so moving the accelerator-capex slider changes the
 * cost floor, the clearing price, the forward curve, the swing value, the CVA
 * and the quoted spread -- because they are all downstream of that one number.
 * Being able to walk that chain live, in one direction, is the point of the
 * whole thing, and it is easier to see now that the chain is on one surface.
 *
 * The markets tab came last and sits first.  Everything else here is the
 * model talking to itself; that one is the only screen where a price I did not
 * make sets the terms, and it reads a live feed rather than the committed
 * snapshot the pricing tabs use.  If one screen has to survive the walk to the
 * interview room, it is that one.
 *
 * Keyboard: 1-4 switch tabs, P opens every parameter, R resets to the
 * calibrated set.  On a shared screen that is faster than hunting for a tab.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { getSchema, useEndpoint } from "./api";
import type { Core, ParamSpec, Vals } from "./api";
import { Drawer, Rail } from "./components/Controls";
import { money, num, pct } from "./charts/kit";
import { Markets } from "./views/Markets";
import { MonteCarlo } from "./views/MonteCarlo";
import { Annex } from "./views/Annex";
import { Pricing } from "./views/Pricing";

const VIEWS = [
  { id: "markets", label: "MARKETS", key: "1" },
  { id: "mc", label: "MONTE CARLO", key: "2" },
  { id: "annex", label: "ANNEX", key: "3" },
  { id: "pricing", label: "FORWARD CURVE", key: "4" },
] as const;

type ViewId = (typeof VIEWS)[number]["id"];

/** The parameter groups each tab claims, in the order they should be read.
 *  The pricing tab inherits the four original screens' rails at once, so its
 *  order is the chain: cost first, quote last. */
const RAIL_VIEWS: Record<ViewId, readonly string[]> = {
  markets: ["markets"],
  mc: ["mc"],
  annex: ["annex"],
  pricing: ["thesis", "curve", "quote", "risk"],
};

const RAIL_ORDER: Record<ViewId, string[]> = {
  markets: ["Cost floor", "Chip cross-section", "Spot dynamics",
            "Forward curve"],
  mc: ["GBM model", "Simulation"],
  annex: ["Full-cost anchor", "Cash cost", "Two-factor dynamics",
          "Obsolescence", "Calibration"],
  pricing: ["Cost floor", "Supply & demand", "Spot dynamics", "Forward curve",
            "Delivery window", "Quote policy", "Credit", "Structured deal",
            "Model risk"],
};

const HINT: Record<ViewId, string> = {
  markets: "LIVE FEED · 32 TRADED CONTRACTS · THE ONLY PRICES I DID NOT MAKE",
  mc: "STANDALONE EXHIBIT · READS ONLY ITS OWN mc.* INPUTS",
  annex: "THE COVER-LETTER FRAMEWORK · ILLUSTRATIVE PARAMETERS",
  pricing: "INVOICE LINE → CLEARING PRICE → FORWARD → TWO-SIDED QUOTE",
};

function fromHash(): ViewId {
  const h = location.hash.replace("#", "");
  return (VIEWS.find((v) => v.id === h)?.id ?? "markets") as ViewId;
}

export default function App() {
  const [params, setParams] = useState<ParamSpec[] | null>(null);
  const [vals, setVals] = useState<Vals>({});
  const [view, setView] = useState<ViewId>(fromHash());
  const [drawer, setDrawer] = useState(false);
  const [fail, setFail] = useState<string | null>(null);

  useEffect(() => {
    getSchema()
      .then((s) => {
        setParams(s.params);
        setVals(Object.fromEntries(s.params.map((p) => [p.key, p.default])));
      })
      .catch((e: unknown) => setFail(e instanceof Error ? e.message : String(e)));
  }, []);

  // Each tab has its own URL, so a presentation can jump straight to one and
  // the browser's back button behaves.
  useEffect(() => {
    if (location.hash.slice(1) !== view) history.replaceState(null, "", `#${view}`);
  }, [view]);
  useEffect(() => {
    const onHash = () => setView(fromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const onChange = useCallback((key: string, v: number) => {
    setVals((prev) => (prev[key] === v ? prev : { ...prev, [key]: v }));
  }, []);

  // A calibration moves several parameters at once, and it has to move them
  // in one update: applied one at a time the app would re-solve the whole
  // stack against five inconsistent intermediate scenarios on the way.
  const onApply = useCallback((patch: Vals) => {
    setVals((prev) => ({ ...prev, ...patch }));
  }, []);

  const reset = useCallback(() => {
    if (params) setVals(Object.fromEntries(params.map((p) => [p.key, p.default])));
  }, [params]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      const hit = VIEWS.find((v) => v.key === e.key);
      if (hit) setView(hit.id);
      else if (e.key.toLowerCase() === "p") setDrawer((d) => !d);
      else if (e.key.toLowerCase() === "r") reset();
      else if (e.key === "Escape") setDrawer(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [reset]);

  const ready = params !== null && Object.keys(vals).length > 0;
  const dirty = useMemo(
    () => (params ?? []).filter((p) => vals[p.key] !== undefined &&
      Math.abs(vals[p.key] - p.default) > p.step / 2).length,
    [params, vals]);

  return (
    <div className="app">
      <header className="head">
        <div className="brand">
          <b>COMPUTE MARKETS</b>
          <span>structural pricing for compute capacity as a tradeable asset</span>
        </div>
        <div className="head-right">
          {ready && <Readout vals={vals} />}
          <button className="ghost" onClick={() => setDrawer(true)}>
            Params{dirty ? ` · ${dirty}` : ""}
          </button>
          {dirty > 0 && <button className="ghost" onClick={reset}>Reset</button>}
        </div>
      </header>

      <nav className="nav">
        {VIEWS.map((v) => (
          <button key={v.id} onClick={() => setView(v.id)}
            aria-current={view === v.id ? "page" : undefined}>
            {v.label}<span className="kbd">{v.key}</span>
          </button>
        ))}
        <span className="nav-spacer" />
        <span className="nav-hint">{HINT[view]}</span>
      </nav>

      {fail && <div className="body"><div className="err">
        Cannot reach the pricing API ({fail}). Is the Python server running?
      </div></div>}

      {ready && (
        <div className="body">
          <aside className="rail">
            <Rail params={params!} view={RAIL_VIEWS[view]} vals={vals}
              onChange={onChange} order={RAIL_ORDER[view]} />
            <div className="group">
              <h4>Evidence tiers</h4>
              <div className="hint">
                Every parameter is declared once in Python and rendered from the
                API schema. The badge on each control is its evidence tier —
                <b> M</b>easured, <b>D</b>erived, <b>F</b>itted,
                <b> J</b>udgement. Click a label for its source.
              </div>
            </div>
          </aside>
          <main className="main">
            {view === "markets" && <Markets vals={vals} />}
            {view === "mc" && <MonteCarlo vals={vals} />}
            {view === "annex" && <Annex vals={vals} />}
            {view === "pricing" && <Pricing vals={vals} onApply={onApply} />}
          </main>
        </div>
      )}

      {drawer && params && (
        <Drawer params={params} vals={vals} onChange={onChange}
          onClose={() => setDrawer(false)} onReset={reset} />
      )}
    </div>
  );
}

/** The header numbers, live on every tab: the six that matter. */
function Readout({ vals }: { vals: Vals }) {
  const { data } = useEndpoint<Core>("/api/core", vals, 60);
  const h = data?.head;
  return (
    <div className="readout">
      <div>SPOT<b>{money(h?.spot, 2)}</b></div>
      <div>COST<b>{money(h?.lcoc, 2)}</b></div>
      <div>1Y FWD<b>{money(h?.f_1y, 2)}</b></div>
      <div>MID<b>{money(data?.strip.mid, 3)}</b></div>
      <div>RENT<b>{pct(h?.rent_share, 0)}</b></div>
      <div>{data ? `${num(data.ms, 0)} ms` : "…"}</div>
    </div>
  );
}
