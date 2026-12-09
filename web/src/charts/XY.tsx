/* The workhorse: lines, bands and areas on a shared x axis, with a crosshair.
 *
 * Series carry an entity colour rather than a slot index, so the forward curve
 * is the same blue on every screen and adding a series never repaints the
 * others.  Every series is listed in the legend; up to four are also labelled
 * at the right-hand end, so identity never rests on colour alone.
 */

import {
  Axes, Legend, Tip, bandPath, linePath, linear, log, nearest, ticks,
  useTrack,
} from "./kit";
import type { Arr, Frame, LegendEntry, Scale, TipRow } from "./kit";

export interface Series {
  id: string;
  name: string;
  color: string;
  x: number[];
  y: Arr;
  /** Lower edge, for `kind: "band"`. */
  y2?: Arr;
  kind?: "line" | "dash" | "band" | "area" | "dots";
  width?: number;
  /** Omit from the crosshair tooltip (bands usually). */
  quiet?: boolean;
  /** Draw the series name at its right-hand end. */
  label?: boolean;
  /** Keep it off the legend -- for the many thin curves of an ensemble. */
  hideLegend?: boolean;
  opacity?: number;
}

export interface Marker {
  x?: number;
  y?: number;
  label?: string;
  color?: string;
  dash?: boolean;
}

export interface Region { x0: number; x1: number; label?: string; color?: string }

export function XY({
  series, w = 660, h = 300, xLabel, yLabel, yFmt, xFmt, tipTitle,
  hLines = [], vLines = [], regions = [], flags = [], yMin, yMax, xLog = false,
  legend = true, padLeft, padRight,
}: {
  series: Series[];
  w?: number;
  h?: number;
  xLabel?: string;
  yLabel?: string;
  yFmt?: (n: number) => string;
  xFmt?: (n: number) => string;
  tipTitle?: (x: number) => string;
  hLines?: Marker[];
  vLines?: Marker[];
  regions?: Region[];
  flags?: number[];
  yMin?: number;
  yMax?: number;
  xLog?: boolean;
  legend?: boolean;
  padLeft?: number;
  padRight?: number;
}) {
  const labelled = series.filter((s) => s.label);

  let xlo = Infinity, xhi = -Infinity, ylo = Infinity, yhi = -Infinity;
  for (const s of series) {
    for (let i = 0; i < s.x.length; i++) {
      const xv = s.x[i];
      if (isFinite(xv)) { if (xv < xlo) xlo = xv; if (xv > xhi) xhi = xv; }
      for (const v of [s.y[i], s.y2?.[i]]) {
        if (v == null || !isFinite(v)) continue;
        if (v < ylo) ylo = v;
        if (v > yhi) yhi = v;
      }
    }
  }
  for (const m of hLines) if (m.y != null && isFinite(m.y)) {
    ylo = Math.min(ylo, m.y); yhi = Math.max(yhi, m.y);
  }
  if (!isFinite(xlo)) { xlo = 0; xhi = 1; }
  if (!isFinite(ylo)) { ylo = 0; yhi = 1; }
  const span = yhi - ylo || Math.abs(yhi) || 1;
  const lo = yMin ?? ylo - span * 0.08;
  const hi = yMax ?? yhi + span * 0.08;

  // Leave room for the widest y tick label the formatter will actually print,
  // so a chart with "$-20.00" on the axis does not run its axis title over it.
  const widest = Math.max(...ticks(lo, hi, 5).map(
    (t) => (yFmt ?? ((n: number) => String(+n.toFixed(2))))(t).length), 3);
  // Same trick on the right as on the left: an end-of-series label is drawn
  // outside the plot area, so the gutter has to be measured from the longest
  // name that will actually be printed.  A fixed reserve silently truncated
  // the longer ones ("F(0,T), closed form") against the panel edge.
  const widestLabel = labelled.length
    ? Math.max(...labelled.map((s) => (s.name ?? "").length)) : 0;
  const pad = {
    t: 10,
    r: padRight ?? (labelled.length
      ? Math.min(150, Math.round(12 + widestLabel * 6.2)) : 14),
    b: xLabel ? 32 : 20, l: padLeft ?? Math.round(20 + widest * 6.1),
  };

  const sx: Scale = xLog
    ? log([xlo, xhi], [pad.l, w - pad.r])
    : linear([xlo, xhi], [pad.l, w - pad.r]);
  const sy: Scale = linear([lo, hi], [h - pad.b, pad.t]);
  const f: Frame = { w, h, pad, sx, sy };
  const { ref, at, onMove, onLeave } = useTrack(f);

  // Series do not have to share one x grid: Figure 1 draws a history over
  // [-1, 0] beside a projection over [0, 3].  So the cursor is resolved
  // against each series' own x by value, never by position in the first
  // series' array -- that read the median off the history's index and pinned
  // the readout to 0.00 years for the whole projection.  A series that does
  // not reach the cursor is left out rather than clamped to its last point,
  // so the history stops being quoted once the cursor passes today.
  const hits: { s: Series; j: number; v: number }[] = [];
  if (at) {
    for (const s of series) {
      if (s.quiet || s.x.length === 0) continue;
      const xs = s.x;
      // True extent, not the endpoints: a "dots" series is scattered
      // observations and need not arrive sorted.
      let a = Infinity, b = -Infinity;
      for (const v of xs) { if (v < a) a = v; if (v > b) b = v; }
      // Half a step of slack, so the endpoints stay reachable.
      const tol = (b - a) / Math.max(xs.length - 1, 1) / 2;
      if (at.x < a - tol || at.x > b + tol) continue;
      const j = nearest(xs, at.x);
      const v = s.y[j];
      if (v == null || !isFinite(v)) continue;
      hits.push({ s, j, v });
    }
  }
  const rows: TipRow[] = hits.map(({ s, v }) => ({
    name: s.name, color: s.color, value: (yFmt ?? String)(v),
  }));
  // Title the readout with the snapped x of whichever series the cursor is
  // closest to, falling back to the raw cursor position when none is in range.
  let tipX = at ? at.x : 0;
  if (at && hits.length) {
    const near = hits.reduce((best, k) =>
      Math.abs(k.s.x[k.j] - at.x) < Math.abs(best.s.x[best.j] - at.x)
        ? k : best);
    tipX = near.s.x[near.j];
  }

  const legendItems: LegendEntry[] = series.filter((s) => !s.hideLegend).map((s) => ({
    name: s.name, color: s.color, dash: s.kind === "dash",
    box: s.kind === "band" || s.kind === "area",
  }));

  return (
    <div className="chart">
      {legend && <Legend items={legendItems} />}
      <svg ref={ref} viewBox={`0 0 ${w} ${h}`} onMouseMove={onMove}
        onMouseLeave={onLeave} role="img">
        {regions.map((r, i) => (
          <g key={`r${i}`}>
            <rect x={sx(r.x0)} y={pad.t} width={Math.max(sx(r.x1) - sx(r.x0), 1)}
              height={h - pad.b - pad.t} fill={r.color ?? "var(--s1)"}
              opacity={0.09} />
            {r.label && (
              <text className="ax" x={(sx(r.x0) + sx(r.x1)) / 2} y={pad.t + 11}
                textAnchor="middle" fill="var(--ink-2)">{r.label}</text>
            )}
          </g>
        ))}

        <Axes f={f} xLabel={xLabel} yLabel={yLabel} xFmt={xFmt} yFmt={yFmt}
          xTicks={xLog ? logTicks(sx.domain) : undefined} />

        {series.filter((s) => s.kind === "band").map((s) => (
          <path key={s.id} d={bandPath(s.x, s.y, s.y2 ?? s.y, sx, sy)}
            fill={s.color} opacity={s.opacity ?? 0.16} />
        ))}
        {series.filter((s) => s.kind === "area").map((s) => (
          <g key={s.id}>
            <path d={bandPath(s.x, s.y, s.y.map(() => lo), sx, sy)}
              fill={s.color} opacity={s.opacity ?? 0.14} />
            <path d={linePath(s.x, s.y, sx, sy)} fill="none" stroke={s.color}
              strokeWidth={s.width ?? 2} />
          </g>
        ))}

        {hLines.map((m, i) => m.y == null ? null : (
          <g key={`h${i}`}>
            <line x1={pad.l} x2={w - pad.r} y1={sy(m.y)} y2={sy(m.y)}
              stroke={m.color ?? "var(--muted)"} strokeWidth={1}
              strokeDasharray="4 3" />
            {m.label && (
              <text className="mark-label" x={w - pad.r - 3} y={sy(m.y) - 4}
                textAnchor="end" fill={m.color ?? "var(--muted)"}>{m.label}</text>
            )}
          </g>
        ))}
        {vLines.map((m, i) => m.x == null ? null : (
          <g key={`v${i}`}>
            <line x1={sx(m.x)} x2={sx(m.x)} y1={pad.t} y2={h - pad.b}
              stroke={m.color ?? "var(--ink-2)"} strokeWidth={1}
              strokeDasharray="2 3" />
            {m.label && (
              <text className="mark-label" x={sx(m.x) + 4} y={pad.t + 10}
                fill={m.color ?? "var(--ink-2)"}>{m.label}</text>
            )}
          </g>
        ))}

        {series.filter((s) => s.kind !== "band" && s.kind !== "area").map((s) => (
          <g key={s.id}>
            <path d={linePath(s.x, s.y, sx, sy)} fill="none" stroke={s.color}
              strokeWidth={s.width ?? 2}
              strokeDasharray={s.kind === "dash" ? "5 4" : undefined}
              strokeLinecap="round" opacity={s.opacity ?? 1} />
            {s.kind === "dots" && s.x.map((xv, i) => {
              const v = s.y[i];
              return v == null || !isFinite(v) ? null : (
                <circle key={i} cx={sx(xv)} cy={sy(v)} r={3.6} fill={s.color}
                  stroke="var(--raised)" strokeWidth={2} />
              );
            })}
          </g>
        ))}

        {flags.map((xv, i) => (
          <circle key={`f${i}`} cx={sx(xv)} cy={pad.t + 4} r={2.6}
            fill="var(--warn)" />
        ))}

        {labelled.map((s) => {
          let j = s.y.length - 1;
          while (j >= 0 && (s.y[j] == null || !isFinite(s.y[j] as number))) j--;
          if (j < 0) return null;
          return (
            <text key={`l${s.id}`} className="mark-label" x={sx(s.x[j]) + 5}
              y={sy(s.y[j] as number)} dominantBaseline="middle" fill={s.color}>
              {s.name}
            </text>
          );
        })}

        {at && hits.length > 0 && (
          <g>
            <line x1={at.px} x2={at.px} y1={pad.t} y2={h - pad.b}
              stroke="var(--ink-2)" strokeWidth={1} opacity={0.5} />
            {hits.map(({ s, j, v }) => (
              <circle key={`p${s.id}`} cx={sx(s.x[j])} cy={sy(v)} r={3.8}
                fill={s.color} stroke="var(--raised)" strokeWidth={2} />
            ))}
          </g>
        )}
      </svg>
      {at && rows.length > 0 && (
        <Tip xPct={(at.px / w) * 100} yPct={(at.py / h) * 100}
          title={(tipTitle ?? ((v: number) => String(+v.toFixed(2))))(tipX)}
          rows={rows} />
      )}
    </div>
  );
}

function logTicks([lo, hi]: [number, number]): number[] {
  const out: number[] = [];
  for (let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) {
    for (const m of [1, 2, 5]) {
      const v = m * 10 ** e;
      if (v >= lo * 0.999 && v <= hi * 1.001) out.push(v);
    }
  }
  return out.length ? out : ticks(lo, hi, 4);
}
