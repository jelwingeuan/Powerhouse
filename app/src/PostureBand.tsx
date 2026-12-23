import { useState, type KeyboardEvent, type PointerEvent } from "react";
import { ChartFrame } from "./kit/ChartFrame";
import { dir, fmt, ringFill, toSec, when } from "./kit/format";
import { pastSaid, tailOf, TailOverlay } from "./kit/overlays";
import { pointAge, pointSource, said, Tip, Value, type TipRow } from "./kit/Provenance";
import { Ring } from "./kit/Ring";
import { linear } from "./kit/scale";
import { selection, useSelection } from "./kit/selection";
import { FLAG, type Analysis, type Chart } from "./kit/types";
import { usePosture } from "./usePosture";
import type { TodayModel } from "./useToday";

const H = 68; // the band; the verdict words sit in its top 18
const TOP = 20;
const BASE = H - 1;
const DAY = 86400;
const LABEL = "Posture";

/** The band's words, as both looks show them: the verdict is the headline, so it repeats no finding. What it says is
 *  which sessions were worked out from past prices, or its state when it's partial, stale or blind. */
export function framed(chart: Chart): Chart {
  if (chart.state === "empty") return chart;
  const past = pastSaid(chart);
  if (past && chart.state === "partial") return { ...chart, headline: null, state: "ok", state_text: past };
  return { ...chart, headline: null, state_text: chart.state === "ok" ? null : chart.state_text };
}

/** The last index whose time is at or before `v`, or −1. */
const atOrBefore = (t: number[], v: number) => {
  let i = t.length - 1;
  while (i >= 0 && t[i] > v) i--;
  return i;
};

/**
 * Today's one chart: the exposure ceiling as a 90-day step band, under the verdict. Plain
 * SVG marks from the kit, so Today never loads uPlot; every text is DOM. The verdict is
 * Today's headline, so the band repeats no finding of its own unless it has nothing to draw.
 */
export function PostureBand({ today }: { today: TodayModel }) {
  const got = usePosture(today);
  const chart = got && "data" in got ? got.data.charts?.find((c) => c.id === "posture.ceiling") : undefined;
  if (got && "data" in got && chart) {
    return (
      <ChartFrame analysis={got.data} chart={framed(chart)} caption={<Flips a={got.data} chart={chart} />} explain={false}>
        <Band a={got.data} chart={chart} />
      </ChartFrame>
    );
  }
  return (
    <section className="kit-frame">
      <h2 className="label">{LABEL}</h2>
      <p className="kit-blank">{!got ? "" : "error" in got && got.error === "core not reachable" ? "Waiting for the background service…" : `not shown · ${"error" in got ? got.error : "no posture chart"}`}</p>
    </section>
  );
}

/** The band's series share one t: the ceiling, and the verdict words if the core gives them. */
function Band({ a, chart }: { a: Analysis; chart: Chart }) {
  const { cursor } = useSelection();
  const [heard, setHeard] = useState("");
  const s = chart.series.find((x) => x.id === "ceiling") ?? chart.series[0];
  const words = chart.series.find((x) => x.mark === "state");
  const t = (s?.t ?? []).map(toSec);
  if (!t.length) return <p className="kit-blank">{chart.state_text || "no data"}</p>;
  const x = linear([toSec(chart.x?.from ?? t[0]), toSec(chart.x?.to ?? t[t.length - 1]) + DAY], [0, 100]);
  const y = linear([0, 100], [BASE, TOP]);
  const tail = tailOf(chart);
  const end = Math.min(tail?.from ?? Infinity, x.invert(100));
  const before = t.filter((v) => v < end).length; // points before the live tail
  const value = (i: number) => s.v?.[i];
  const shown = (i: number) => i < before && (s.flag?.[i] ?? FLAG.ok) === FLAG.ok && typeof value(i) === "number";

  // Each value holds until the next point, the tail or the right edge. What was worked out from
  // past prices has marks of its own, which the live calls carry on from.
  const [past, live] = [{ line: "", area: "" }, { line: "", area: "" }];
  for (let i = 0; i < before; i++) {
    if (!shown(i)) continue;
    const [x0, x1, yy] = [x(t[i]), x(Math.min(t[i + 1] ?? end, end)), y(value(i) as number)];
    const marks = s.past?.[i] ? past : live;
    const from = i > 0 && shown(i - 1) ? (value(i - 1) as number) : null;
    marks.line += from === null ? `M${x0} ${yy}H${x1}` : `${!!s.past?.[i - 1] === !!s.past?.[i] ? "" : `M${x0} ${y(from)}`}V${yy}H${x1}`;
    marks.area += `M${x0} ${BASE}V${yy}H${x1}V${BASE}Z`;
  }
  const latest = before - 1;
  const src = a.sources[s?.src ?? ""];
  const flips = (chart.markers ?? []).filter((m) => m.kind === "flip" && x(toSec(m.t)) >= 0 && x(toSec(m.t)) <= 100);
  // The verdict word at each segment's start, where it fits (about 1.3% of the band a character at Today's width).
  let free = 0;
  const segments = t.flatMap((ti, i) => {
    const w = words?.v?.[i];
    const at = x(ti);
    if (i >= before || typeof w !== "string" || w === words?.v?.[i - 1] || at < free || at + w.length * 1.3 > 100) return [];
    free = at + w.length * 1.3 + 2;
    return [{ at, w, i }];
  });

  const index = cursor === null ? -1 : Math.min(atOrBefore(t, cursor), before - 1);
  const go = (i: number, aloud = false) => {
    const k = Math.max(0, Math.min(before - 1, i));
    selection.set({ cursor: t[k] });
    if (aloud) setHeard(said(when(t[k], chart.x?.kind, a.tz), rowsAt(a, chart, k)));
  };
  const point = (e: PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const at = x.invert(((e.clientX - r.left) / (r.width || 1)) * 100);
    go(Math.max(0, atOrBefore(t, at)));
  };
  // Keyboard (mockup A): focus starts on the newest day and reads it; ←/→ a day, with Shift
  // five; Home, End; T shows the table (the frame's); Esc or leaving clears.
  const key = (e: KeyboardEvent) => {
    const step = (e.shiftKey ? 5 : 1) * (e.key === "ArrowRight" ? 1 : -1);
    const arrow = e.key === "ArrowLeft" || e.key === "ArrowRight";
    const to = arrow ? (index < 0 ? before - 1 : index + step) : e.key === "Home" ? 0 : e.key === "End" ? before - 1 : null;
    if (to === null || !before) return;
    e.preventDefault();
    go(to, true);
  };

  return (
    <div className="kit-band">
      <div
        className="kit-plot"
        style={{ height: H }}
        tabIndex={0}
        role="group"
        aria-label={`${chart.title}: arrows read each day, with Shift five, Home and End; T shows the table`}
        onPointerMove={point}
        onPointerLeave={() => selection.set({ cursor: null })}
        onKeyDown={key}
        onFocus={() => index < 0 && before > 0 && go(before - 1, true)}
        onBlur={() => {
          selection.set({ cursor: null });
          setHeard("");
        }}
      >
        <p className="sr-only" aria-live="polite">
          {heard}
        </p>
        <svg viewBox={`0 0 100 ${H}`} preserveAspectRatio="none" aria-hidden="true">
          {past.area && <path className="kit-area past" d={past.area} />}
          <path className="kit-area" d={live.area} />
          {flips.map((m) => (
            <line key={m.ref} className="kit-rule" x1={x(toSec(m.t))} x2={x(toSec(m.t))} y1={TOP - 4} y2={BASE} />
          ))}
          <line className="kit-base" x1={0} x2={100} y1={BASE} y2={BASE} />
          {past.line && <path className="kit-line past" d={past.line} />}
          <path className="kit-line live" d={live.line} />
          {index >= 0 && <line className="kit-cursor" x1={x(t[index])} x2={x(t[index])} y1={TOP - 4} y2={BASE} />}
        </svg>
        {segments.map(({ at, w, i }) => (
          <Value key={i} className="kit-word meta" text={w} src={pointSource(a, words!, i)} age={pointAge(a, words!, i)} style={{ left: `${at}%` }} />
        ))}
        {tail && <TailOverlay tail={tail} left={`${x(tail.from)}%`} />}
        {index >= 0 && <PointTip a={a} chart={chart} i={index} at={x(t[index])} title={when(t[index], chart.x?.kind, a.tz)} />}
      </div>
      <div className="kit-end" style={{ height: H }}>
        {tail || latest < 0 || !shown(latest) ? (
          // Stale or blind: a hatched or fogged blank, never a frozen number.
          <span className={`kit-now ${tail?.kind === "blind" ? "fog" : "hatch"}`} style={{ top: H / 2 - 8 }}>
            {tail && <Ring fill={1} blind={tail.kind === "blind"} />}
            {tail?.kind === "blind" ? "blind" : tail ? `stale ${src?.age ?? ""}`.trim() : "no data"}
          </span>
        ) : (
          <span className="kit-now" style={{ top: y(value(latest) as number) - 8 }}>
            <Ring fill={src?.ring ?? ringFill(src?.age, src?.limit)} />
            <Value text={fmt(value(latest) as number, s.unit, s.precision)} src={pointSource(a, s, latest)} age={pointAge(a, s, latest)} />
          </span>
        )}
      </div>
      <div className="kit-dates meta" aria-hidden="true">
        {t.length > 0 && <span style={{ left: `${x(t[0])}%` }}>{when(t[0])}</span>}
        {flips.map((m) => (
          <span key={m.ref} style={{ left: `${x(toSec(m.t))}%` }}>
            {when(m.t)}
          </span>
        ))}
      </div>
    </div>
  );
}

/** Day i: its ceiling (▲/▼ when it changed), its verdict, each with source and age. */
function rowsAt(a: Analysis, chart: Chart, i: number): TipRow[] {
  return chart.series.map((s) => {
    const v = s.v?.[i];
    const flag = s.flag?.[i] ?? FLAG.ok;
    let text = flag === FLAG.ok ? (typeof v === "number" ? fmt(v, s.unit, s.precision) : String(v ?? "—")) : (a.flags?.[flag] ?? "no data");
    const prev = s.v?.[i - 1];
    if (typeof v === "number" && typeof prev === "number" && v !== prev && flag === FLAG.ok)
      text += ` ${dir(v - prev)} from ${fmt(prev, s.unit, s.precision)}`;
    return { label: s.label, value: text, src: pointSource(a, s, i), age: pointAge(a, s, i) };
  });
}

/** The day under the cursor. */
function PointTip({ a, chart, i, at, title }: { a: Analysis; chart: Chart; i: number; at: number; title: string }) {
  return <Tip at={at} title={title} rows={rowsAt(a, chart, i)} />;
}

/** The flips under the band, in the core's words (with ▲/▼), each with source and age. */
function Flips({ a, chart }: { a: Analysis; chart: Chart }) {
  const flips = (chart.markers ?? []).filter((m) => m.kind === "flip");
  if (!flips.length) return null;
  return (
    <span className="kit-flips">
      {flips.map((m) => (
        <Value key={m.ref} text={`${when(m.t)} · ${m.label}`} src={pointSource(a, m)} age={pointAge(a, m)} />
      ))}
    </span>
  );
}
