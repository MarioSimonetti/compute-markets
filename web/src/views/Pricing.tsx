/* Tab 3 -- the pricing stack, end to end, on one surface.
 *
 * This was four screens.  Splitting it that way cost more than it bought: the
 * argument runs thesis -> curve -> quote -> reserve in one direction, and
 * making the reader hop tabs to follow it hid the fact that each layer is
 * downstream of the one before.  So the four are stacked here in reading
 * order, every panel kept, with a jump bar that says where you are.
 *
 * The bar navigates; it does not filter.  Hiding sections behind it would
 * rebuild the tabs this screen exists to remove, and the whole point of the
 * chain is that you can see it joined up.
 */

import { useEffect, useRef, useState } from "react";
import type { Vals } from "../api";
import { Thesis } from "./Thesis";
import { Curve } from "./Curve";
import { Quote } from "./Quote";
import { Risk } from "./Risk";

const SECTIONS = [
  { id: "sec-thesis", label: "THESIS" },
  { id: "sec-curve", label: "CURVE" },
  { id: "sec-quote", label: "QUOTE" },
  { id: "sec-struct", label: "STRUCTURED" },
  { id: "sec-risk", label: "MODEL RISK" },
] as const;

export function Pricing({ vals, onApply }: {
  vals: Vals; onApply: (patch: Vals) => void;
}) {
  const [active, setActive] = useState<string>(SECTIONS[0].id);
  const barRef = useRef<HTMLDivElement | null>(null);

  // Which section is on screen. `rootMargin` pulls the trigger line down past
  // the sticky bar, so the highlight changes when a heading reaches the bar
  // rather than when it reaches the top of the viewport behind it.
  useEffect(() => {
    const nodes = SECTIONS
      .map((s) => document.getElementById(s.id))
      .filter((n): n is HTMLElement => n !== null);
    if (!nodes.length) return;
    const seen = new Map<string, boolean>();
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) seen.set(e.target.id, e.isIntersecting);
        const first = SECTIONS.find((s) => seen.get(s.id));
        if (first) setActive(first.id);
      },
      { rootMargin: "-26px 0px -72% 0px", threshold: 0 },
    );
    nodes.forEach((n) => io.observe(n));
    return () => io.disconnect();
  }, []);

  const jump = (id: string) => {
    const el = document.getElementById(id);
    const scroller = barRef.current?.parentElement;
    if (!el || !scroller) return;
    const bar = barRef.current!.offsetHeight;
    const top = el.getBoundingClientRect().top
      - scroller.getBoundingClientRect().top + scroller.scrollTop - bar;
    scroller.scrollTo({ top, behavior: "smooth" });
    setActive(id);
  };

  return (
    <>
      <div className="secbar" ref={barRef}>
        <span className="lbl">SECTION</span>
        {SECTIONS.map((s) => (
          <button key={s.id} onClick={() => jump(s.id)}
            aria-current={active === s.id}>
            {s.label}
          </button>
        ))}
        <span className="spacer" />
        <span className="note-hint">
          COST FLOOR → CLEARING PRICE → FORWARD → QUOTE → RESERVE
        </span>
      </div>

      <Thesis vals={vals} />
      <Curve vals={vals} onApply={onApply} />
      <Quote vals={vals} />
      <Risk vals={vals} />
    </>
  );
}
