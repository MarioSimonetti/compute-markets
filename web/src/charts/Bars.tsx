/* Bar family: waterfall, horizontal bars, tornado, a segmented total, and a
 * histogram.  All share the same mark spec -- the data end of a bar is rounded
 * by 4px and the baseline end is square, adjacent fills are separated by a 2px
 * gap in the surface colour rather than by a stroke, and labels are placed on
 * the bars that carry the argument rather than on every bar.
 */

import { Axes, Tip, linear, money, ticks } from "./kit";
import type { Frame, TipRow } from "./kit";
import { useState } from "react";

const R = 4;

/** A rect with only its data end rounded. */
function barPath(x: number, y: number, w: number, h: number,
                 dir: "up" | "right" | "left" | "down"): string {
  const r = Math.min(R, dir === "up" || dir === "down" ? h : w, Math.min(w, h) / 2);
  if (r <= 0.5) return `M${x} ${y}h${w}v${h}h${-w}Z`;
  if (dir === "up")
    return `M${x} ${y + h}V${y + r}a${r} ${r} 0 0 1 ${r} ${-r}h${w - 2 * r}` +
      `a${r} ${r} 0 0 1 ${r} ${r}V${y + h}Z`;
  if (dir === "down")
    return `M${x} ${y}V${y + h - r}a${r} ${r} 0 0 0 ${r} ${r}h${w - 2 * r}` +
      `a${r} ${r} 0 0 0 ${r} ${-r}V${y}Z`;
  if (dir === "right")
    return `M${x} ${y}h${w - r}a${r} ${r} 0 0 1 ${r} ${r}v${h - 2 * r}` +
      `a${r} ${r} 0 0 1 ${-r} ${r}H${x}Z`;
  return `M${x + w} ${y}H${x + r}a${r} ${r} 0 0 0 ${-r} ${r}v${h - 2 * r}` +
    `a${r} ${r} 0 0 0 ${r} ${r}h${w - r}Z`;
}

/* ------------------------------------------------------------- waterfall */
export interface WaterItem {
  label: string;
  value: number;
  kind: "abs" | "rel" | "total";
  color?: string;
}

export function Waterfall({ items, w = 640, h = 300, fmt = (v: number) => money(v, 3),
                            yLabel }: {
  items: WaterItem[]; w?: number; h?: number; fmt?: (v: number) => string;
  yLabel?: string;
}) {
  const pad = { t: 16, r: 10, b: 54, l: 48 };
  let run = 0;
  const bars = items.map((it) => {
    const y0 = it.kind === "rel" ? run : 0;
    const y1 = it.kind === "total" ? run : it.kind === "abs" ? it.value : run + it.value;
    if (it.kind !== "total") run = it.kind === "abs" ? it.value : run + it.value;
    return { ...it, y0, y1 };
  });
  const hi = Math.max(...bars.map((b) => Math.max(b.y0, b.y1)), 0);
  const sy = linear([0, hi * 1.1], [h - pad.b, pad.t]);
  const bw = (w - pad.l - pad.r) / bars.length;
  const f: Frame = {
    w, h, pad, sx: linear([0, bars.length], [pad.l, w - pad.r]), sy,
  };
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${w} ${h}`} role="img">
        <Axes f={f} yLabel={yLabel} yFmt={(n) => n.toFixed(2)} xTicks={[]} />
        {bars.map((b, i) => {
          const x = pad.l + i * bw + bw * 0.16;
          const bwi = bw * 0.68;
          const top = Math.min(sy(b.y0), sy(b.y1));
          const hgt = Math.max(Math.abs(sy(b.y1) - sy(b.y0)), 1.5);
          const color = b.color ??
            (b.kind === "total" ? "var(--c-offer)" :
             b.kind === "abs" ? "var(--c-mid)" :
             b.value >= 0 ? "var(--s2)" : "var(--c-bid)");
          return (
            <g key={b.label}>
              {i > 0 && (
                <line x1={pad.l + (i - 1) * bw + bw * 0.84} x2={x}
                  y1={sy(bars[i - 1].y1)} y2={sy(bars[i - 1].y1)}
                  stroke="var(--border)" strokeWidth={1} />
              )}
              <path d={barPath(x, top, bwi, hgt, b.value >= 0 ? "up" : "down")}
                fill={color} />
              <text className="bar-label" x={x + bwi / 2} y={top - 5}
                textAnchor="middle" fill={b.kind === "rel" ? "var(--ink-2)" : "var(--ink)"}>
                {b.kind === "rel" ? (b.value >= 0 ? "+" : "−") + Math.abs(b.value).toFixed(3)
                  : fmt(b.kind === "total" ? b.y1 : b.value)}
              </text>
              <text className="ax" x={x + bwi / 2} y={h - pad.b + 13}
                textAnchor="end" transform={`rotate(-32 ${x + bwi / 2} ${h - pad.b + 13})`}
                fill="var(--ink-2)">{b.label}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/* ------------------------------------------------------ horizontal bars */
export interface BarRow {
  label: string;
  value: number;
  color?: string;
  note?: string;
}

export function BarsH({ rows, w = 420, barH = 20, fmt = (v: number) => v.toFixed(1),
                        color = "var(--c-forward)", max }: {
  rows: BarRow[]; w?: number; barH?: number; fmt?: (v: number) => string;
  color?: string; max?: number;
}) {
  const labelW = 132, valW = 56, noteW = rows.some((r) => r.note) ? 54 : 0;
  const h = rows.length * (barH + 6) + 4;
  const hi = max ?? Math.max(...rows.map((r) => Math.abs(r.value)), 1e-9);
  const plot = w - labelW - valW - noteW;
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${w} ${h}`} role="img">
        {rows.map((r, i) => {
          const y = i * (barH + 6) + 2;
          const len = Math.max((Math.abs(r.value) / hi) * plot, 1.5);
          return (
            <g key={r.label}>
              <text className="ax" x={labelW - 8} y={y + barH / 2} textAnchor="end"
                dominantBaseline="middle" fill="var(--ink-2)"
                fontFamily="var(--sans)" fontSize={11}>{r.label}</text>
              <path d={barPath(labelW, y + 3, len, barH - 6, "right")}
                fill={r.color ?? color} />
              <text className="bar-label" x={w - valW - noteW + 8} y={y + barH / 2}
                dominantBaseline="middle" fill="var(--ink)">{fmt(r.value)}</text>
              {r.note && (
                <text className="ax" x={w - 2} y={y + barH / 2} textAnchor="end"
                  dominantBaseline="middle">{r.note}</text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/* ------------------------------------------------------------- tornado */
export function Tornado({ rows, base, w = 420, fmt = (v: number) => money(v, 2) }: {
  rows: { label: string; low: number; high: number }[];
  base: number; w?: number; fmt?: (v: number) => string;
}) {
  const labelW = 132, barH = 19;
  const h = rows.length * (barH + 5) + 26;
  const lo = Math.min(...rows.map((r) => Math.min(r.low, r.high)), base);
  const hi = Math.max(...rows.map((r) => Math.max(r.low, r.high)), base);
  const sx = linear([lo - (hi - lo) * 0.04, hi + (hi - lo) * 0.04],
                    [labelW, w - 14]);
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${w} ${h}`} role="img">
        <line x1={sx(base)} x2={sx(base)} y1={2} y2={h - 22}
          stroke="var(--border)" strokeWidth={1} />
        {rows.map((r, i) => {
          const y = i * (barH + 5) + 2;
          const a = Math.min(r.low, r.high), b = Math.max(r.low, r.high);
          const down = Math.max(sx(base) - sx(a), 0);
          const up = Math.max(sx(b) - sx(base), 0);
          return (
            <g key={r.label}>
              <text className="ax" x={labelW - 8} y={y + barH / 2} textAnchor="end"
                dominantBaseline="middle" fill="var(--ink-2)"
                fontFamily="var(--sans)" fontSize={11}>{r.label}</text>
              {down > 1 && (
                <path d={barPath(sx(base) - down, y + 3, down - 1, barH - 6, "left")}
                  fill="var(--c-bid)" />
              )}
              {up > 1 && (
                <path d={barPath(sx(base) + 1, y + 3, up - 1, barH - 6, "right")}
                  fill="var(--c-offer)" />
              )}
            </g>
          );
        })}
        {ticks(sx.domain[0], sx.domain[1], 4).map((t) => (
          <text key={t} className="ax" x={sx(t)} y={h - 6} textAnchor="middle">
            {fmt(t)}
          </text>
        ))}
      </svg>
    </div>
  );
}

/* --------------------------------------------------- one segmented total */
export interface Segment { name: string; value: number; color: string; sub?: string }

export function Segmented({ segments, w = 560, barH = 30, fmt }: {
  segments: Segment[]; w?: number; barH?: number; fmt?: (v: number) => string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const total = segments.reduce((a, s) => a + Math.max(s.value, 0), 0) || 1;
  const gap = 2;
  const plot = w - gap * (segments.length - 1);
  let x = 0;
  const laid = segments.map((s) => {
    const len = (Math.max(s.value, 0) / total) * plot;
    const out = { ...s, x, len, pct: (100 * Math.max(s.value, 0)) / total };
    x += len + gap;
    return out;
  });
  const f = (v: number) => (fmt ?? ((n: number) => money(n, 2)))(v);
  const rows: TipRow[] = hover == null ? [] : [{
    name: laid[hover].name, color: laid[hover].color,
    value: `${f(laid[hover].value)} · ${laid[hover].pct.toFixed(0)}%`,
  }];
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${w} ${barH + 20}`} role="img"
        onMouseLeave={() => setHover(null)}>
        {laid.map((s, i) => (
          <g key={s.name} onMouseEnter={() => setHover(i)}>
            <path d={barPath(s.x, 0, Math.max(s.len, 1), barH,
              i === laid.length - 1 ? "right" : i === 0 ? "left" : "right")}
              fill={s.color} opacity={hover == null || hover === i ? 1 : 0.55} />
            {s.len > 52 && (
              <text className="bar-label" x={s.x + s.len / 2} y={barH / 2}
                textAnchor="middle" dominantBaseline="middle" fill="var(--sunk)"
                fontWeight={650}>{s.pct.toFixed(0)}%</text>
            )}
            {s.len > 34 && (
              <text className="ax" x={s.x + s.len / 2} y={barH + 12}
                textAnchor="middle" fill="var(--ink-2)" fontFamily="var(--sans)"
                fontSize={10.5}>{s.name}</text>
            )}
          </g>
        ))}
      </svg>
      {hover != null && (
        <Tip xPct={(laid[hover].x + laid[hover].len / 2) / w * 100} yPct={0}
          title="" rows={rows} />
      )}
    </div>
  );
}

/* ----------------------------------------------------------- histogram */
export function Hist({ edges, counts, w = 640, h = 230, color = "var(--c-spot)",
                       markers = [], tail, xLabel, fmt = (v: number) => money(v, 2) }: {
  edges: number[]; counts: number[]; w?: number; h?: number; color?: string;
  markers?: { x: number; label: string; color: string }[];
  tail?: { x: number; label: string };
  xLabel?: string; fmt?: (v: number) => string;
}) {
  const pad = { t: 14, r: 12, b: xLabel ? 32 : 22, l: 42 };
  const sx = linear([edges[0], edges[edges.length - 1]], [pad.l, w - pad.r]);
  const sy = linear([0, Math.max(...counts) * 1.08], [h - pad.b, pad.t]);
  const f: Frame = { w, h, pad, sx, sy };
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${w} ${h}`} role="img">
        <Axes f={f} xLabel={xLabel} yLabel="paths" xFmt={(n) => fmt(n)}
          yFmt={(n) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : n.toFixed(0))} />
        {tail && (
          <rect x={sx(edges[0])} y={pad.t} width={Math.max(sx(tail.x) - sx(edges[0]), 0)}
            height={h - pad.b - pad.t} fill="var(--bad)" opacity={0.13} />
        )}
        {counts.map((c, i) => {
          const x0 = sx(edges[i]), x1 = sx(edges[i + 1]);
          const hgt = Math.max(sy(0) - sy(c), 0);
          return hgt < 0.4 ? null : (
            <rect key={i} x={x0 + 0.6} y={sy(c)} width={Math.max(x1 - x0 - 1.2, 0.6)}
              height={hgt} fill={color} opacity={0.62} />
          );
        })}
        {tail && (
          <text className="ax" x={sx(edges[0]) + 4} y={h - pad.b - 6}
            fill="var(--bad)">{tail.label}</text>
        )}
        {markers.map((m) => (
          <g key={m.label}>
            <line x1={sx(m.x)} x2={sx(m.x)} y1={pad.t} y2={h - pad.b}
              stroke={m.color} strokeWidth={1.5} strokeDasharray="3 3" />
            <text className="mark-label" x={sx(m.x)} y={pad.t - 3}
              textAnchor="middle" fill={m.color}>{m.label}</text>
          </g>
        ))}
      </svg>
    </div>
  );
}
