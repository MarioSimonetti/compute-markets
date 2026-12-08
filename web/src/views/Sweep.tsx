/* The supply-ceiling comparative static.
 *
 * It belongs to the thesis -- allocation moves the curve further than any
 * demand forecast -- but it is read against the forward curve itself, so it
 * is drawn beside it rather than a screen earlier.  Its own card, in its own
 * file, so either side can move without dragging the other along.
 */

import { useEndpoint } from "../api";
import type { Core, Sweep as S, Vals } from "../api";
import { XY } from "../charts/XY";
import { money, num } from "../charts/kit";
import { Card, Chip, Say } from "../components/ui";

export function CeilingSweepCard({ vals }: { vals: Vals }) {
  const { data: sw } = useEndpoint<S>("/api/sweep", vals, 220);
  const { data: core } = useEndpoint<Core>("/api/core", vals, 60);
  const rows = sw?.rows ?? [];

  return (
    <Card title="The one number that moves the curve more than any forecast"
      claim="three-year forward against the HBM and advanced-packaging ceiling, everything else held"
      chip={<Chip ms={sw?.ms} />}>
      <XY w={620} h={250}
        series={[{
          id: "f3", name: "3-year forward", color: "var(--c-forward)",
          kind: "dots", width: 2,
          x: rows.map((r) => r.cap), y: rows.map((r) => r.f_3y),
        }, {
          id: "f1", name: "1-year forward", color: "var(--c-expected)",
          kind: "dots", width: 2,
          x: rows.map((r) => r.cap), y: rows.map((r) => r.f_1y),
        }]}
        vLines={[{ x: sw?.current_cap, label: "calibrated", color: "var(--ink-2)" }]}
        hLines={[{ y: core?.cost.lcoc, label: "levelised cost", color: "var(--c-cost)" }]}
        xLabel="Supply-chain ceiling on additions (M GPU/yr)"
        yLabel="USD per GPU-hour"
        yFmt={(v) => money(v, 2)} xFmt={(v) => num(v, 0)}
        tipTitle={(v) => `${num(v, 0)} M GPU/yr`} />
      <Say>
        Hold everything else and move the ceiling alone: the three-year price
        goes {money(rows[1]?.f_3y, 2)} at 8 M GPU/yr to{" "}
        {money(rows[3]?.f_3y, 2)} at 14 and {money(rows[5]?.f_3y, 2)} at 30.{" "}
        <b>Allocation is worth more to this curve than any demand forecast.</b>{" "}
        That is where I would spend research effort.
      </Say>
    </Card>
  );
}
