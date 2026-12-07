/* Shell: four pricing screens, plus the cover-letter annex and a standalone
 * Monte Carlo exhibit, on one shared parameter vector.  "Screen N" counts the
 * pricing screens, which are keys 3-6.
 *
 * The parameter vector lives here and is posted whole to whichever endpoints
 * the visible screen needs, so moving the accelerator-capex slider on screen 1 (key 3)
 * changes the cost floor, the clearing price, the forward curve, the swing
 * value, the CVA and the quoted spread -- because they are all downstream of
 * that one number.  Being able to walk that chain live, in one direction, is
 * the point of the whole thing.
 *
 * Keyboard: 1-6 switch screens, P opens every parameter, R resets to the
 * calibrated set.  On a shared screen that is faster than hunting for a tab.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { getSchema, useEndpoint } from "./api";
import type { Core, ParamSpec, Vals } from "./api";
import { Drawer, Rail } from "./components/Controls";
import { money, num, pct } from "./charts/kit";
import { Thesis } from "./views/Thesis";
import { Curve } from "./views/Curve";
import { Quote } from "./views/Quote";
import { Risk } from "./views/Risk";
import { MonteCarlo } from "./views/MonteCarlo";
import { Annex } from "./views/Annex";

const VIEWS = [
  { id: "annex", label: "Annex", key: "1" },
  { id: "mc", label: "Monte Carlo", key: "2" },
  { id: "thesis", label: "Thesis", key: "3" },
  { id: "curve", label: "Forward curve", key: "4" },
  { id: "quote", label: "Reservation quote", key: "5" },
  { id: "risk", label: "Model risk", key: "6" },
] as const;

type ViewId = (typeof VIEWS)[number]["id"];

const RAIL_ORDER: Record<ViewId, string[]> = {
  thesis: ["Cost floor", "Supply & demand", "Forward curve"],
  curve: ["Forward curve", "Supply & demand", "Spot dynamics", "Delivery window"],
  quote: ["Delivery window", "Quote policy", "Credit", "Structured deal"],
  risk: ["Model risk", "Supply & demand", "Quote policy"],
  mc: ["GBM model", "Simulation"],
  annex: ["Full-cost anchor", "Cash cost", "Two-factor dynamics",
          "Obsolescence", "Calibration"],
};

function fromHash(): ViewId {
  const h = location.hash.replace("#", "");
  return (VIEWS.find((v) => v.id === h)?.id ?? "annex") as ViewId;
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

  // Each screen has its own URL, so a presentation can jump straight to one
  // and the browser's back button behaves.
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
          <b>Compute Markets</b>
          <span>structural pricing for compute capacity as a tradeable asset</span>
        </div>
        <nav className="nav">
          {VIEWS.map((v) => (
            <button key={v.id} onClick={() => setView(v.id)}
              aria-current={view === v.id ? "page" : undefined}>
              {v.label}<span className="kbd">{v.key}</span>
            </button>
          ))}
        </nav>
        <div className="head-right">
          {ready && <Readout vals={vals} />}
          <button className="ghost" onClick={() => setDrawer(true)}>
            Parameters{dirty ? ` · ${dirty} moved` : ""}
          </button>
          {dirty > 0 && (
            <button className="ghost" onClick={reset}>Reset</button>
          )}
        </div>
      </header>

      {fail && <div className="body"><div className="err">
        Cannot reach the pricing API ({fail}). Is the Python server running?
      </div></div>}

      {ready && (
        <div className="body">
          <aside className="rail">
            <Rail params={params!} view={view} vals={vals} onChange={onChange}
              order={RAIL_ORDER[view]} />
            <div className="group" style={{ fontSize: 11, color: "var(--muted)" }}>
              Every parameter is declared once in Python and rendered from the
              API schema. The badge on each control is its evidence tier —
              <b> M</b>easured, <b>D</b>erived, <b>F</b>itted,
              <b> J</b>udgement. Click a label for its source.
            </div>
          </aside>
          <main className="main">
            {view === "thesis" && <Thesis vals={vals} />}
            {view === "curve" && <Curve vals={vals} onApply={onApply} />}
            {view === "quote" && <Quote vals={vals} />}
            {view === "risk" && <Risk vals={vals} />}
            {view === "mc" && <MonteCarlo vals={vals} />}
            {view === "annex" && <Annex vals={vals} />}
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

/** The header numbers, live on every screen: the three that matter. */
function Readout({ vals }: { vals: Vals }) {
  const { data } = useEndpoint<Core>("/api/core", vals, 60);
  const h = data?.head;
  return (
    <div className="readout">
      <div>spot <b>{money(h?.spot, 2)}</b></div>
      <div>cost <b>{money(h?.lcoc, 2)}</b></div>
      <div>1y fwd <b>{money(h?.f_1y, 2)}</b></div>
      <div>mid <b>{money(data?.strip.mid, 3)}</b></div>
      <div>rent <b>{pct(h?.rent_share, 0)}</b></div>
      <div>{data ? `${num(data.ms, 0)} ms` : "…"}</div>
    </div>
  );
}
