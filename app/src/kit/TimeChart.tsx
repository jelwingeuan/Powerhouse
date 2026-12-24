import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import type uPlot from "uplot";
import { MIN_N, valueText } from "./ChartFrame";
import { fmt, ringFill, toSec, when } from "./format";
import { textWidth, xLabels, yTicks } from "./labels";
import { barOf, tailEnd, tailOf, TailOverlay } from "./overlays";
import { pointAge, pointSource, said, Tip, type TipRow } from "./Provenance";
import { Ring } from "./Ring";
import { selection, useSelection, type Selection } from "./selection";
import { onTokens, tokens } from "./tokens";
import { FLAG, type Analysis, type Chart } from "./types";
import "./kit.css";

export const PAD = { top: 10, right: 56, bottom: 22 }; // y labels on the right, x labels below

/** The room right of the plot that y labels need: the widest value, in the series or at an end
 *  of a fixed y domain. Charts stacked on one time axis pass the widest of theirs as `right`. */
export function yRoom(chart: Chart, y: number[] = []): number {
  const s = chart.series[0];
  const w = (vs: unknown[]) => Math.max(0, ...vs.map((v) => (typeof v === "number" ? textWidth(fmt(v, s.unit, s.precision)) : 0)));
  return Math.max(PAD.right, 6 + Math.max(w(y), ...chart.series.map((q) => w([...(q.c ?? q.v ?? []), ...(q.h ?? []), ...(q.l ?? [])]))));
}

/** The whole x span: the data, out to `from` and `to`; one lone point gets a bar's width, so it has a place. */
export function spanOf(chart: Chart, xs: number[], from?: number, to?: number): [number, number] {
  const lo = Math.min(xs[0], from ?? Infinity);
  const hi = Math.max(xs[xs.length - 1], to ?? -Infinity);
  const half = lo === hi ? (barOf(chart) || 86400) / 2 : 0;
  return [lo - half, hi + half];
}

/** The series on one x (epoch seconds): each value where the point is ok and its group n 30 or more, else a gap. */
function align(chart: Chart) {
  const series = chart.series.filter((s) => s.t?.length && (s.c ?? s.v));
  const xs = [...new Set(series.flatMap((s) => s.t!.map(toSec)))].sort((p, q) => p - q);
  const at = new Map(xs.map((x, i) => [x, i]));
  const index = series.map(() => new Array<number>(xs.length).fill(-1)); // x index -> point index
  const ys = series.map((s, k) =>
    s.t!.reduce<(number | null)[]>((out, t, i) => {
      const v = (s.c ?? s.v)![i];
      index[k][at.get(toSec(t))!] = i;
      if (typeof v === "number" && (s.flag?.[i] ?? FLAG.ok) === FLAG.ok && (s.n?.[i] ?? MIN_N) >= MIN_N) out[at.get(toSec(t))!] = v;
      return out;
    }, new Array(xs.length).fill(null)),
  );
  // Daily ranges: the first series with highs and lows, at its ok points only.
  const r = series.find((s) => s.h && s.l);
  const ranges = r
    ? r.t!.flatMap((t, i) => ((r.flag?.[i] ?? FLAG.ok) === FLAG.ok && r.h![i] != null && r.l![i] != null ? [[toSec(t), r.l![i], r.h![i]]] : []))
    : [];
  return { series, xs, ys, index, ranges };
}

const nearest = (xs: number[], v: number) => {
  let best = 0;
  xs.forEach((x, i) => {
    if (Math.abs(x - v) < Math.abs(xs[best] - v)) best = i;
  });
  return best;
};

/**
 * A time series on uPlot, loaded with the first chart that needs it. The canvas draws marks
 * only; axes, labels, the tooltip and the live tail are DOM. Its cursor and zoom are the
 * shared selection, so every chart moves together. Drag to zoom, double-click to reset.
 * Keyboard (mockup A): focus starts the cursor on the newest point and reads it; ←/→ move a
 * point, with Shift five; Home, End; + and − zoom, 0 resets; T shows the table; Esc or
 * leaving clears. Only keyboard moves are read aloud. A click without a drag picks the
 * nearest point (onPick). Optional: a fixed y domain, an x start or end past the data (`from`,
 * `to`: a plan's expiry, or lanes on one shared axis), a wider right margin, no x labels
 * or the days to label when they aren't its own (`xAxis`, for lanes), DOM children drawn over the plot area, and `alone`:
 * a cursor and zoom of its own, for one session on its own clock (a replay's minutes, so its labels are times).
 */
export function TimeChart({
  analysis,
  chart,
  height = 220,
  y: yDomain,
  from,
  to,
  xAxis = true,
  right: room = PAD.right,
  onPick,
  alone = false,
  children,
}: {
  analysis: Analysis;
  chart: Chart;
  height?: number;
  y?: [number, number];
  from?: number;
  to?: number;
  xAxis?: boolean | number[];
  right?: number;
  onPick?: (x: number) => void;
  alone?: boolean;
  children?: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [u, setU] = useState<uPlot | null>(null);
  const [, drawn] = useState(0);
  const [drag, setDrag] = useState<[number, number] | null>(null);
  const [heard, setHeard] = useState("");
  const shared = useSelection();
  const [own, setOwn] = useState<Pick<Selection, "cursor" | "range">>({ cursor: null, range: null });
  const { cursor, range } = alone ? own : shared;
  const put = (p: Partial<Selection>) => (alone ? setOwn((o) => ({ ...o, ...p })) : selection.set(p));
  const { series, xs, ys, index, ranges } = useMemo(() => align(chart), [chart]);
  const tail = tailOf(chart);
  const right = useMemo(() => Math.max(room, yRoom(chart, yDomain)), [chart, room, yDomain?.[0], yDomain?.[1]]);
  const size = useRef({ height, right }); // the chart reads it as it sizes itself
  size.current = { height, right };

  useEffect(() => {
    let dead = false;
    let made: uPlot | undefined;
    const el = box.current!;
    void import("uplot").then(({ default: UPlot }) => {
      if (dead) return;
      made = new UPlot(
        {
          width: el.clientWidth || 600,
          height,
          padding: [PAD.top, () => size.current.right, xAxis ? PAD.bottom : PAD.top, 0],
          legend: { show: false },
          cursor: { show: false },
          select: { show: false, left: 0, top: 0, width: 0, height: 0 },
          scales: { x: { time: false }, ...(yDomain && { y: { range: yDomain } }) },
          axes: [{ show: false }, { show: false }],
          series: [
            {},
            ...series.map((s) => ({
              stroke: () => tokens().ink,
              width: 1.5,
              points: { show: false },
              ...(s.mark === "area" && { width: 0, fill: () => tokens().shade }), // down from 0
              paths: s.mark === "step" || s.mark === "band" ? UPlot.paths.stepped?.({ align: 1 }) : undefined,
            })),
          ],
          hooks: {
            // Ranges under the close line, as plain vertical marks.
            drawAxes: [
              (p: uPlot) => {
                if (!ranges.length) return;
                const ctx = p.ctx;
                ctx.save();
                ctx.strokeStyle = tokens().inkOff;
                ctx.lineWidth = devicePixelRatio || 1;
                ctx.beginPath();
                for (const [x, l, h] of ranges) {
                  const px = Math.round(p.valToPos(x, "x", true)) + 0.5;
                  ctx.moveTo(px, p.valToPos(h, "y", true));
                  ctx.lineTo(px, p.valToPos(l, "y", true));
                }
                ctx.stroke();
                ctx.restore();
              },
            ],
            draw: [() => drawn((n) => n + 1)],
          },
        },
        [xs, ...ys] as uPlot.AlignedData,
        el,
      );
      setU(made);
    });
    const offTokens = onTokens(() => made?.redraw());
    const resize = typeof ResizeObserver === "function" ? new ResizeObserver(() => made?.setSize({ width: el.clientWidth, height: size.current.height })) : null;
    resize?.observe(el);
    return () => {
      dead = true;
      offTokens();
      resize?.disconnect();
      made?.destroy();
      setU(null);
    };
  }, [series, xs, ys, ranges, !xAxis, yDomain?.[0], yDomain?.[1]]);
  // A new height or margin sizes the chart there is: making another would blank it, and remount what is drawn over it.
  useEffect(() => u?.setSize({ width: box.current!.clientWidth || 600, height }), [u, height, right]);

  const full = spanOf(chart, xs, from, to);
  // The shared range is the zoom.
  useEffect(() => {
    if (u && xs.length) u.setScale("x", range ? { min: range[0], max: range[1] } : { min: full[0], max: full[1] });
  }, [u, range, xs, full[0], full[1]]);

  const [lo, hi] = range ?? full;
  const visible = xs.map((_, i) => i).filter((i) => xs[i] >= lo && xs[i] <= hi);
  // Zoomed inside two of the days or hours it was given, it dates its own points instead.
  const given = Array.isArray(xAxis) ? xAxis.filter((x) => x >= lo && x <= hi) : [];
  const dated = given.length > 1 ? given : visible.map((k) => xs[k]);
  const dateOf = (x: number) => (alone ? when(x, chart.x?.kind, analysis.tz).replace(/^.*, /, "") : when(x, chart.x?.kind, analysis.tz)); // its title has the day
  const i = cursor === null || !xs.length ? -1 : nearest(xs, cursor);
  const px = (v: number) => (u ? u.valToPos(v, "x") : 0);
  const width = u?.over.clientWidth || px(hi) || 1;
  const pick = (clientX: number, el: HTMLElement) => u!.posToVal(clientX - el.getBoundingClientRect().left, "x");

  const setRange = (a: number, b: number) => {
    const span = Math.min(b - a, full[1] - full[0]);
    const start = Math.max(full[0], Math.min(a, full[1] - span));
    put({ range: span >= full[1] - full[0] ? null : [start, start + span] });
  };
  const rowsAt = (j: number): TipRow[] =>
    series.flatMap((s, k) => {
      const p = index[k][j];
      return p < 0 ? [] : [{ label: s.label, value: valueText(s, p), src: pointSource(analysis, s, p), age: pointAge(analysis, s, p) }];
    });
  const go = (j: number) => {
    put({ cursor: xs[j] });
    setHeard(said(when(xs[j], chart.x?.kind, analysis.tz), rowsAt(j)));
  };
  const key = (e: KeyboardEvent) => {
    if (!visible.length) return;
    const [first, last] = [visible[0], visible[visible.length - 1]];
    const at = i >= first && i <= last ? i : last;
    const span = hi - lo;
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      const step = (e.shiftKey ? 5 : 1) * (e.key === "ArrowRight" ? 1 : -1);
      go(at === i ? Math.max(first, Math.min(last, at + step)) : at); // first the latest
    } else if (e.key === "Home") go(first);
    else if (e.key === "End") go(last);
    else if (e.key === "+" || e.key === "=") setRange(xs[at] - span / 4, xs[at] + span / 4);
    else if (e.key === "-") setRange(xs[at] - span, xs[at] + span);
    else if (e.key === "0") put({ range: null });
    else if (e.key === "Escape" && alone) put({ cursor: null, range: null });
    else return;
    e.preventDefault();
  };
  const down = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture?.(e.pointerId);
    const x = e.clientX - e.currentTarget.getBoundingClientRect().left;
    setDrag([x, x]);
  };
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (drag) setDrag([drag[0], e.clientX - e.currentTarget.getBoundingClientRect().left]);
    else put({ cursor: xs[nearest(xs, pick(e.clientX, e.currentTarget))] });
  };
  const up = () => {
    if (drag && Math.abs(drag[1] - drag[0]) > 4) {
      const [a, b] = [u!.posToVal(Math.min(...drag), "x"), u!.posToVal(Math.max(...drag), "x")];
      setRange(a, b);
    } else if (drag && onPick && xs.length) onPick(xs[nearest(xs, u!.posToVal(drag[0], "x"))]);
    setDrag(null);
  };

  const first = series[0];
  let lastOk = first ? xs.length - 1 : -1; // the latest value carries the ring
  while (lastOk >= 0 && ys[0][lastOk] === null) lastOk--;
  const src = first ? analysis.sources[first.src] : undefined;

  return (
    <div
      ref={box}
      className="kit-time"
      style={{ height }}
      tabIndex={0}
      role="group"
      aria-label={`${chart.title}: arrows move a point, with Shift five, Home and End; plus and minus zoom, 0 resets; T shows the table; Esc clears`}
      onKeyDown={key}
      onFocus={() => i < 0 && visible.length > 0 && go(visible[visible.length - 1])}
      onBlur={() => {
        put({ cursor: null });
        setHeard("");
      }}
    >
      <p className="sr-only" aria-live="polite">
        {heard}
      </p>
      {u &&
        createPortal(
          <div
            className="kit-hit"
            onPointerDown={down}
            onPointerMove={move}
            onPointerUp={up}
            onPointerLeave={() => !drag && put({ cursor: null })}
            onDoubleClick={() => put({ range: null })}
          >
            {/* a short lane gets fewer labels, so none collide */}
            {yTicks([u.scales.y.min ?? 0, u.scales.y.max ?? 1], height, first?.precision).map((v) => (
              <span key={v} className="kit-ytick meta" style={{ top: u.valToPos(v, "y") }}>
                {fmt(v, first?.unit, first?.precision)}
              </span>
            ))}
            {xAxis &&
              xLabels(dated.length, (k) => ({ x: px(dated[k]), text: dateOf(dated[k]) }), [0, width + right]).map((l) => (
                <span key={l.key} className="kit-xtick meta" style={{ left: l.left }}>
                  {l.text}
                </span>
              ))}
            {tail && (
              <TailOverlay
                tail={tail}
                left={`${px(tail.from)}px`}
                width={`min(${px(tailEnd(chart, tail, analysis.as_of)) - px(tail.from)}px, calc(100% - ${px(tail.from)}px))`}
                end={tailEnd(chart, tail, analysis.as_of)}
              />
            )}
            {lastOk >= 0 && !tail && (
              <span className="kit-ring" style={{ left: px(xs[lastOk]), top: u.valToPos(ys[0][lastOk]!, "y") }}>
                <Ring fill={src?.ring ?? ringFill(src?.age, src?.limit)} />
              </span>
            )}
            {i >= 0 && xs[i] >= lo && xs[i] <= hi && (
              <>
                <div className="kit-xhair" style={{ left: px(xs[i]) }} data-x={xs[i]} />
                <Tip at={(px(xs[i]) / width) * 100} title={when(xs[i], chart.x?.kind, analysis.tz)} rows={rowsAt(i)} />
              </>
            )}
            {children}
            {drag && <div className="kit-brush" style={{ left: Math.min(...drag), width: Math.abs(drag[1] - drag[0]) }} />}
          </div>,
          u.over,
        )}
    </div>
  );
}
