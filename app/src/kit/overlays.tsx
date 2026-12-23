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

/** The core's sentence about the points it worked out from past prices, out of its state text; null when every one was called live. */
export const pastSaid = (chart: Chart) =>
  chart.series.some((s) => s.past?.includes(true)) ? (chart.state_text?.split(" · ").find((t) => /worked out from past prices/i.test(t)) ?? null) : null;

/** One bar of the chart's x, in seconds (0 for time charts with no bucket). */
export const barOf = (chart: Chart) => STEP[chart.x?.kind ?? ""] ?? chart.x?.bucket_s ?? 0;

/** Where the live tail ends: at the view's as_of, and at least one bar after it starts. Past
 *  that the plot may run on (a plan's ahead area), which is never hatched or fogged. */
export const tailEnd = (chart: Chart, tail: Tail, asOf: string) => Math.max(toSec(asOf), tail.from + barOf(chart));

/** Hatches (stale) or fogs (blind) from `left` to the plot's right edge, or for `width` when
 *  given, with the word; at least 12 px wide. */
export function TailOverlay({ tail, left, width, end }: { tail: Tail; left: string; width?: string; end?: number }) {
  const style = { left: `min(${left}, calc(100% - 12px))`, ...(width && { right: "auto", width: `max(12px, ${width})` }) };
  return (
    <div className={`kit-tail ${tail.kind === "blind" ? "fog" : "hatch"}`} style={style} data-tail={tail.kind} data-end={end}>
      <span className="meta">{tail.kind}</span>
    </div>
  );
}
