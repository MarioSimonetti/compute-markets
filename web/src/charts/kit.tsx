/* Chart primitives: scales, ticks, axes, legend, tooltip.
 *
 * Hand-rolled SVG rather than a charting library, for two reasons that matter
 * here: every mark obeys the same spec (thin strokes, recessive grid, a 2px
 * surface gap between adjacent fills, selective direct labels) without
 * fighting a library's defaults, and a crosshair tooltip over a shared x axis
 * is three lines of arithmetic rather than a plugin.
 */

import { useCallback, useRef, useState } from "react";

export type Arr = (number | null)[];

/* ------------------------------------------------------------ formatting */
export const money = (x: number | null | undefined, d = 2): string =>
  x == null || !isFinite(x) ? "—" : `$${x.toFixed(d)}`;
export const num = (x: number | null | undefined, d = 2): string =>
  x == null || !isFinite(x) ? "—" : x.toFixed(d);
export const pct = (x: number | null | undefined, d = 0): string =>
  x == null || !isFinite(x) ? "—" : `${x.toFixed(d)}%`;
export const yr = (x: number): string => `${x.toFixed(x < 1 ? 2 : 1)}y`;
/** Tenor on an axis: months at the front, years further out. */
export const tenor = (x: number): string =>
  x < 1 / 24 ? "now" : x < 1 ? `${Math.round(x * 12)}m` : `${+x.toFixed(1)}y`;
export const signed = (x: number, d = 4): string =>
  `${x >= 0 ? "+" : "−"}${Math.abs(x).toFixed(d)}`;

/* ---------------------------------------------------------------- scales */
export interface Scale {
  (v: number): number;
  invert: (p: number) => number;
  domain: [number, number];
  range: [number, number];
}

export function linear(domain: [number, number], range: [number, number]): Scale {
  let [d0, d1] = domain;
  if (!isFinite(d0) || !isFinite(d1)) [d0, d1] = [0, 1];
  if (d1 === d0) d1 = d0 + (Math.abs(d0) || 1) * 0.1;
  const [r0, r1] = range;
  const k = (r1 - r0) / (d1 - d0);
  const s = ((v: number) => r0 + (v - d0) * k) as Scale;
  s.invert = (p: number) => d0 + (p - r0) / k;
  s.domain = [d0, d1];
  s.range = range;
  return s;
}

export function log(domain: [number, number], range: [number, number]): Scale {
  const lo = Math.max(domain[0], 1e-9), hi = Math.max(domain[1], lo * 1.0001);
  const base = linear([Math.log10(lo), Math.log10(hi)], range);
  const s = ((v: number) => base(Math.log10(Math.max(v, 1e-9)))) as Scale;
  s.invert = (p: number) => 10 ** base.invert(p);
  s.domain = [lo, hi];
  s.range = range;
  return s;
}

/** Tick values on a round step -- the usual 1/2/5 progression. */
export function ticks(lo: number, hi: number, count = 5): number[] {
  if (!isFinite(lo) || !isFinite(hi) || hi <= lo) return [lo];
  const raw = (hi - lo) / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const norm = raw / mag;
  const step = (norm >= 5 ? 5 : norm >= 2 ? 2 : norm >= 1 ? 1 : 0.5) * mag;
  const out: number[] = [];
  for (let t = Math.ceil(lo / step) * step; t <= hi + step * 1e-6; t += step)
    out.push(Math.abs(t) < step * 1e-9 ? 0 : t);
  return out;
}

export function extent(...arrays: (Arr | number[] | undefined)[]): [number, number] {
  let lo = Infinity, hi = -Infinity;
  for (const arr of arrays) {
    if (!arr) continue;
    for (const v of arr) {
      if (v == null || !isFinite(v)) continue;
      if (v < lo) lo = v;
      if (v > hi) hi = v;
    }
  }
  return isFinite(lo) ? [lo, hi] : [0, 1];
}

/* ------------------------------------------------------------------ paths */
export function linePath(x: number[], y: Arr, sx: Scale, sy: Scale): string {
  let d = "", pen = false;
  for (let i = 0; i < x.length; i++) {
    const v = y[i];
    if (v == null || !isFinite(v)) { pen = false; continue; }
    d += `${pen ? "L" : "M"}${sx(x[i]).toFixed(1)} ${sy(v).toFixed(1)}`;
    pen = true;
  }
  return d;
}

export function bandPath(x: number[], hi: Arr, lo: Arr, sx: Scale, sy: Scale): string {
  const top: string[] = [], bot: string[] = [];
  for (let i = 0; i < x.length; i++) {
    const a = hi[i], b = lo[i];
    if (a == null || b == null || !isFinite(a) || !isFinite(b)) continue;
    top.push(`${sx(x[i]).toFixed(1)} ${sy(a).toFixed(1)}`);
    bot.push(`${sx(x[i]).toFixed(1)} ${sy(b).toFixed(1)}`);
  }
  if (!top.length) return "";
  return `M${top.join("L")}L${bot.reverse().join("L")}Z`;
}

/* ------------------------------------------------------------------- axes */
export interface Frame {
  w: number; h: number;
  pad: { t: number; r: number; b: number; l: number };
  sx: Scale; sy: Scale;
}

export function Axes({ f, xLabel, yLabel, xFmt, yFmt, xTicks, yTicks, xGrid }: {
  f: Frame;
  xLabel?: string;
  yLabel?: string;
  xFmt?: (n: number) => string;
  yFmt?: (n: number) => string;
  xTicks?: number[];
  yTicks?: number[];
  xGrid?: boolean;
}) {
  const { pad, w, h, sx, sy } = f;
  const xs = xTicks ?? ticks(sx.domain[0], sx.domain[1], 6);
  const ys = yTicks ?? ticks(sy.domain[0], sy.domain[1], 5);
  const fx = xFmt ?? ((n: number) => String(+n.toFixed(2)));
  const fy = yFmt ?? ((n: number) => String(+n.toFixed(2)));
  return (
    <g>
      {ys.map((t) => (
        <g key={`y${t}`}>
          <line className="grid-line" x1={pad.l} x2={w - pad.r} y1={sy(t)} y2={sy(t)} />
          <text className="ax" x={pad.l - 6} y={sy(t)} textAnchor="end"
            dominantBaseline="middle">{fy(t)}</text>
        </g>
      ))}
      {xs.map((t) => (
        <g key={`x${t}`}>
          {xGrid && (
            <line className="grid-line" y1={pad.t} y2={h - pad.b} x1={sx(t)} x2={sx(t)} />
          )}
          <text className="ax" x={sx(t)} y={h - pad.b + 13} textAnchor="middle">
            {fx(t)}
          </text>
        </g>
      ))}
      <line className="axis-line" x1={pad.l} x2={w - pad.r} y1={h - pad.b} y2={h - pad.b} />
      {xLabel && (
        <text className="ax-title" x={(pad.l + w - pad.r) / 2} y={h - 2}
          textAnchor="middle">{xLabel}</text>
      )}
      {yLabel && (
        <text className="ax-title" x={10} y={(pad.t + h - pad.b) / 2}
          textAnchor="middle" transform={`rotate(-90 10 ${(pad.t + h - pad.b) / 2})`}>
          {yLabel}
        </text>
      )}
    </g>
  );
}

/* ----------------------------------------------------------------- legend */
export interface LegendEntry { name: string; color: string; dash?: boolean; box?: boolean }

export function Legend({ items }: { items: LegendEntry[] }) {
  if (items.length < 2) return null;
  return (
    <div className="legend">
      {items.map((it) => (
        <div className="legend-item" key={it.name}>
          <span className={`swatch${it.box ? " box" : ""}${it.dash ? " dash" : ""}`}
            style={{ background: it.dash ? undefined : it.color, color: it.color }} />
          {it.name}
        </div>
      ))}
    </div>
  );
}

/* ---------------------------------------------------------------- tooltip */
export interface TipRow { name: string; color: string; value: string }

/** Positioned in percentages of the chart box, because the SVG scales. */
export function Tip({ xPct, yPct, title, rows }: {
  xPct: number; yPct: number; title: string; rows: TipRow[];
}) {
  const flip = xPct > 62;
  return (
    <div className="tip" style={{
      left: flip ? undefined : `calc(${xPct}% + 14px)`,
      right: flip ? `calc(${100 - xPct}% + 14px)` : undefined,
      top: `calc(${Math.max(yPct, 0)}% - 10px)`,
    }}>
      <div className="tip-x">{title}</div>
      {rows.map((r) => (
        <div className="tip-row" key={r.name}>
          <span className="swatch" style={{ background: r.color }} />
          <span>{r.name}</span>
          <b>{r.value}</b>
        </div>
      ))}
    </div>
  );
}

/** Mouse tracking over a plot area, reported as a data-space x and a pixel. */
export function useTrack(f: Frame) {
  const ref = useRef<SVGSVGElement | null>(null);
  const [at, setAt] = useState<{ px: number; py: number; x: number } | null>(null);
  const onMove = useCallback((e: React.MouseEvent<SVGSVGElement>) => {
    const svg = ref.current;
    if (!svg) return;
    const r = svg.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * f.w;
    const py = ((e.clientY - r.top) / r.height) * f.h;
    if (px < f.pad.l - 4 || px > f.w - f.pad.r + 4) { setAt(null); return; }
    setAt({ px, py, x: f.sx.invert(px) });
  }, [f]);
  const onLeave = useCallback(() => setAt(null), []);
  return { ref, at, onMove, onLeave };
}

export function nearest(x: number[], v: number): number {
  let best = 0, bd = Infinity;
  for (let i = 0; i < x.length; i++) {
    const d = Math.abs(x[i] - v);
    if (d < bd) { bd = d; best = i; }
  }
  return best;
}
