import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { createPortal } from "react-dom";
import type uPlot from "uplot";
import { ticks } from "d3-array";
import { MIN_N, valueText } from "./ChartFrame";
import { fmt, ringFill, toSec, when } from "./format";
import { tailOf, TailOverlay } from "./overlays";
import { pointAge, pointSource, said, Tip, type TipRow } from "./Provenance";
import { Ring } from "./Ring";
import { linear } from "./scale";
import { selection, useSelection } from "./selection";
import { onTokens, tokens } from "./tokens";
import { FLAG, type Analysis, type Chart } from "./types";
import "./kit.css";

const PAD: uPlot.Padding = [10, 56, 22, 0]; // top, right (y labels), bottom (x labels), left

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
  return { series, xs, ys, index };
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
 * leaving clears. Only keyboard moves are read aloud.
 */
export function TimeChart({ analysis, chart, height = 220 }: { analysis: Analysis; chart: Chart; height?: number }) {
  const box = useRef<HTMLDivElement>(null);
  const [u, setU] = useState<uPlot | null>(null);
  const [, drawn] = useState(0);
  const [drag, setDrag] = useState<[number, number] | null>(null);
  const [heard, setHeard] = useState("");
  const { cursor, range } = useSelection();
  const { series, xs, ys, index } = useMemo(() => align(chart), [chart]);
  const tail = tailOf(chart);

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
          padding: PAD,
          legend: { show: false },
          cursor: { show: false },
          select: { show: false, left: 0, top: 0, width: 0, height: 0 },
          scales: { x: { time: false } },
          axes: [{ show: false }, { show: false }],
          series: [
            {},
            ...series.map((s) => ({
              stroke: () => tokens().ink,
              width: 1.5,
              points: { show: false },
              paths: s.mark === "step" ? UPlot.paths.stepped?.({ align: 1 }) : undefined,
            })),
          ],
          hooks: { draw: [() => drawn((n) => n + 1)] },
        },
        [xs, ...ys] as uPlot.AlignedData,
        el,
      );
      setU(made);
    });
    const offTokens = onTokens(() => made?.redraw());
    const resize = typeof ResizeObserver === "function" ? new ResizeObserver(() => made?.setSize({ width: el.clientWidth, height })) : null;
    resize?.observe(el);
    return () => {
      dead = true;
      offTokens();
      resize?.disconnect();
      made?.destroy();
      setU(null);
    };
  }, [series, xs, ys, height]);

  // The shared range is the zoom.
  useEffect(() => {
    if (u && xs.length) u.setScale("x", range ? { min: range[0], max: range[1] } : { min: xs[0], max: xs[xs.length - 1] });
  }, [u, range, xs]);

  const full: [number, number] = [xs[0], xs[xs.length - 1]];
  const [lo, hi] = range ?? full;
  const visible = xs.map((_, i) => i).filter((i) => xs[i] >= lo && xs[i] <= hi);
  const i = cursor === null || !xs.length ? -1 : nearest(xs, cursor);
  const width = u ? u.over.clientWidth || 1 : 1;
  const px = (v: number) => (u ? u.valToPos(v, "x") : 0);
  const pick = (clientX: number, el: HTMLElement) => u!.posToVal(clientX - el.getBoundingClientRect().left, "x");

  const setRange = (a: number, b: number) => {
    const span = Math.min(b - a, full[1] - full[0]);
    const start = Math.max(full[0], Math.min(a, full[1] - span));
    selection.set({ range: span >= full[1] - full[0] ? null : [start, start + span] });
  };
  const rowsAt = (j: number): TipRow[] =>
    series.flatMap((s, k) => {
      const p = index[k][j];
      return p < 0 ? [] : [{ label: s.label, value: valueText(s, p), src: pointSource(analysis, s, p), age: pointAge(analysis, s, p) }];
    });
  const go = (j: number) => {
    selection.set({ cursor: xs[j] });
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
    else if (e.key === "0") selection.set({ range: null });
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
    else selection.set({ cursor: xs[nearest(xs, pick(e.clientX, e.currentTarget))] });
  };
  const up = () => {
    if (drag && Math.abs(drag[1] - drag[0]) > 4) {
      const [a, b] = [u!.posToVal(Math.min(...drag), "x"), u!.posToVal(Math.max(...drag), "x")];
      setRange(a, b);
    }
    setDrag(null);
  };

  const y = u ? linear([u.scales.y.min ?? 0, u.scales.y.max ?? 1], [0, 1]) : null;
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
        selection.set({ cursor: null });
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
            onPointerLeave={() => !drag && selection.set({ cursor: null })}
            onDoubleClick={() => selection.set({ range: null })}
          >
            {y?.ticks(4).map((v) => (
              <span key={v} className="kit-ytick meta" style={{ top: u.valToPos(v, "y") }}>
                {fmt(v, first?.unit, first?.precision)}
              </span>
            ))}
            {(visible.length ? ticks(0, visible.length - 1, 5) : [])
              .filter(Number.isInteger)
              .map((k) => xs[visible[k]])
              .map((x) => (
                <span key={x} className="kit-xtick meta" style={{ left: px(x) }}>
                  {when(x, chart.x?.kind, analysis.tz)}
                </span>
              ))}
            {tail && <TailOverlay tail={tail} left={`${px(tail.from)}px`} />}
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
            {drag && <div className="kit-brush" style={{ left: Math.min(...drag), width: Math.abs(drag[1] - drag[0]) }} />}
          </div>,
          u.over,
        )}
    </div>
  );
}
