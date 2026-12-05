import { toSec } from "./format";
import { FLAG, type Chart } from "./types";

export type Tail = { from: number; kind: "stale" | "blind" };

const STEP: Record<string, number> = { day: 86400, week: 7 * 86400 };

/**
 * The live tail: the trailing points flagged stale or blind, or, when the whole chart is
 * stale or blind, the span after its last point. Points before it stay as they are.
 */
export function tailOf(chart: Chart): Tail | null {
  let from = Infinity;
  let last = -Infinity;
  let blind = chart.state === "blind";
  for (const s of chart.series) {
    const t = s.t ?? [];
    let i = t.length;
    while (i > 0 && (s.flag?.[i - 1] === FLAG.stale || s.flag?.[i - 1] === FLAG.blind)) i--;
    if (i < t.length) {
      from = Math.min(from, toSec(t[i]));
      blind ||= s.flag!.slice(i).includes(FLAG.blind);
    }
    if (t.length) last = Math.max(last, toSec(t[t.length - 1]));
  }
  if (from === Infinity && (chart.state === "stale" || chart.state === "blind") && last > -Infinity)
    from = last + (STEP[chart.x?.kind ?? ""] ?? 0);
  return from === Infinity ? null : { from, kind: blind ? "blind" : "stale" };
}

/** Hatches (stale) or fogs (blind) from `left` to the plot's right edge, with the word; at least 12 px wide. */
export function TailOverlay({ tail, left }: { tail: Tail; left: string }) {
  return (
    <div className={`kit-tail ${tail.kind === "blind" ? "fog" : "hatch"}`} style={{ left: `min(${left}, calc(100% - 12px))` }} data-tail={tail.kind}>
      <span className="meta">{tail.kind}</span>
    </div>
  );
}
