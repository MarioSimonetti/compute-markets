/* Small presentational pieces.
 *
 * The text discipline is deliberate and it is the reason these exist:
 *
 *   `claim`  one line per panel, always visible -- what the panel asserts.
 *   `Say`    the sentence to say out loud, at most two, highlighted.
 *   `Note`   the objections and the weaknesses, collapsed by default.
 *
 * So the screen carries the argument and the detail is one click away rather
 * than on screen competing with it.
 */

import { useState } from "react";
import type { ReactNode } from "react";

export function Card({ title, claim, chip, children, note, className }: {
  title?: string;
  claim?: string;
  chip?: ReactNode;
  children: ReactNode;
  note?: ReactNode;
  className?: string;
}) {
  return (
    <section className={`card${className ? ` ${className}` : ""}`}>
      {(title || claim || chip) && (
        <header className="card-head">
          <div className="card-titles">
            {title && <h3>{title}</h3>}
            {claim && <div className="claim">{claim}</div>}
          </div>
          {chip && <div className="chip">{chip}</div>}
        </header>
      )}
      {children}
      {note}
    </section>
  );
}

export function Stat({ k, v, s, color }: {
  k: string; v: ReactNode; s?: ReactNode; color?: string;
}) {
  return (
    <div className="stat" style={color ? { ["--accent" as string]: color } : undefined}>
      <div className="k">{k}</div>
      <div className="v">{v}</div>
      {s && <div className="s">{s}</div>}
    </div>
  );
}

export function Stats({ children }: { children: ReactNode }) {
  return <div className="stats">{children}</div>;
}

/** The line to say out loud when this panel is on screen. */
export function Say({ children, warn }: { children: ReactNode; warn?: boolean }) {
  return <div className={`say${warn ? " warn" : ""}`}>{children}</div>;
}

/** Objections, weaknesses and the things worth volunteering -- collapsed. */
export function Note({ title = "Assumptions, and where they bite", items }: {
  title?: string; items: ReactNode[];
}) {
  return (
    <details className="note">
      <summary>{title}</summary>
      <ul>{items.map((t, i) => <li key={i}>{t}</li>)}</ul>
    </details>
  );
}

export function Table({ head, rows, total }: {
  head: string[];
  rows: (ReactNode)[][];
  total?: ReactNode[];
}) {
  return (
    <table>
      <thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>
        ))}
        {total && (
          <tr className="total">{total.map((c, j) => <td key={j}>{c}</td>)}</tr>
        )}
      </tbody>
    </table>
  );
}

export function Eqn({ children }: { children: ReactNode }) {
  return <div className="eqn">{children}</div>;
}

export function Lede({ title, children, tag, id }: {
  title: string; children?: ReactNode; tag?: string; id?: string;
}) {
  return (
    <div className="lede" id={id}>
      <div style={{ minWidth: 0 }}>
        <h2>{title}</h2>
        {children && <p>{children}</p>}
      </div>
      {tag && <div className="tag">{tag}</div>}
    </div>
  );
}

/** A latency / cache chip. `null` data means nothing has arrived yet. */
export function Chip({ ms, extra }: { ms?: number | null; extra?: string }) {
  const [on, setOn] = useState(false);
  if (ms == null) return <span>…</span>;
  return (
    <span onMouseEnter={() => setOn(true)} onMouseLeave={() => setOn(false)}
      style={{ cursor: extra ? "help" : undefined }}>
      {on && extra ? extra : `${ms < 1 ? "<1" : ms.toFixed(0)} ms`}
    </span>
  );
}
