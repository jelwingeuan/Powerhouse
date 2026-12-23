import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState, ViewTransition, type ReactElement, type ReactNode, type RefObject } from "react";
import { Button, Keyboard } from "react-aria-components";
import { runTimeMachine, stampCopy } from "../core";
import { inspector, licenceText } from "../inspect";
import { ChartFrame, valueText } from "../kit/ChartFrame";
import { fmt, toSec, when } from "../kit/format";
import { inRows, LINE, textWidth } from "../kit/labels";
import { barOf } from "../kit/overlays";
import { pointAge, pointSource, Value } from "../kit/Provenance";
import { selection, useSelection } from "../kit/selection";
import { PAD, spanOf, TimeChart } from "../kit/TimeChart";
import { FLAG, type Analysis, type Chart, type Desk, type Level, type Marker, type Series } from "../kit/types";
import { MORPH, planName } from "../motion";
import { planSheet } from "../PlanSheet";
import { SkipSheet, TookItSheet } from "../Sheets";
import { windows } from "../Shell";
import { useAnalysis } from "../usePosture";
import type { TodayModel } from "../useToday";

/**
 * Plan detail's pieces, the same in both looks: what they say, do and announce. A layout
 * (PlanGauge, PlanApproach) only arranges them, under headings of its own.
 */

/** The plan's row in /today, with its live price. */
export type Row = TodayModel["closest"][number];

/** What PlanDetail.tsx hands a layout, which returns the children of <main class="today plan plan-…">. */
export type PlanLayoutProps = {
  /** The id the plan was opened by. */
  id: string;
  /** Null while the plan is read and when it can't be: `back`, the h1, `status` and the disclaimer still show. */
  a: Analysis | null;
  /** Null when the plan isn't among today's closest: no live price. */
  row: Row | null;
  /** The link back to Your plans, which takes the focus when a plan opens. */
  back?: ReactNode;
  /** "Reading your plan…", or why it wasn't read. */
  status?: ReactNode;
  /** The Time Machine's section, for a plan with a trigger. */
  timeMachine?: ReactNode;
};

/** What Plans.tsx hands a layout, which returns the children of <main class="today plans-…">. A row
 *  opens its plan through today/parts' PlanLink, which takes the focus back when the plan closes. */
export type PlansLayoutProps = { model: TodayModel | null; onOpen: (id: string, keyboard: boolean) => void };

/** Around the h1 a row's ticker morphs into. Keep that h1 mounted while the plan is read:
 *  removing it would cut the running transition short. */
export const PlanName = ({ id, children }: { id: string; children: ReactElement }) => (
  <ViewTransition name={planName(id)} share={MORPH} default="none">
    {children}
  </ViewTransition>
);

/** Facts on one line, each in its own span; the dots between are .sep, so a look can use space instead. */
export const Facts = ({ of }: { of: ReactNode[] }) =>
  of.filter(Boolean).map((fact, i) => (
    <Fragment key={i}>
      {i > 0 && <span className="sep"> · </span>}
      <span>{fact}</span>
    </Fragment>
  ));

/** A source and its age: "your journal ◔ 1h". */
export const sourceOf = (a: Analysis, key: string) => `${a.sources[key]?.label ?? key} ◔ ${a.sources[key]?.age ?? a.sources[key]?.state ?? ""}`;

/** The price series: the one with closes, else the first. */
const priceOf = (chart: Chart): Series | undefined => chart.series.find((s) => s.c) ?? chart.series[0];

/** Your plan in words, every one yours: what a layout puts in its own cells. */
export function planOf(a: Analysis) {
  const plan = a.plan!;
  const chart = a.charts?.[0];
  const p = chart && priceOf(chart);
  const f = (v: number) => fmt(v, p?.unit, p?.precision ?? 2);
  return {
    plan,
    chart,
    /** "20 Nov, 16:10" */
    written: when(plan.written, "time", a.tz),
    /** "edited once" */
    edited: plan.edited ? `edited ${plan.edited === 1 ? "once" : `${plan.edited} times`}` : null,
    /** "Thu 10 Dec" */
    expires: plan.expires ? when(plan.expires) : null,
    /** An invalidation in words, not a price: said, never drawn. */
    invalidation: a.levels?.find((l) => l.kind === "invalidation" && typeof l.value !== "number" && l.text),
    text: planText(a, f),
    source: sourceOf(a, "plan"),
    f,
  };
}

/** Your fields as plain text, the way you'd type them: not an order, and nothing added. */
function planText(a: Analysis, f: (v: number) => string): string {
  const p = a.plan!;
  const at = (k: Level["kind"]) => a.levels?.find((l) => l.kind === k);
  const zone = at("entry_zone");
  const v = (k: Level["kind"]) => (typeof at(k)?.value === "number" ? f(at(k)!.value!) : null);
  return [
    `${p.side} ${p.symbol}${zone ? ` LIMIT ${f(zone.lo!)}-${f(zone.hi!)}` : ""}`,
    [v("stop") && `STOP ${v("stop")}`, v("target") && `TARGET ${v("target")}`].filter(Boolean).join("  "),
    at("invalidation") && `INVALID ${at("invalidation")!.text ?? v("invalidation")}`,
  ]
    .filter(Boolean)
    .join("\n");
}

/* ---- The price chart ---- */

/** The width of the element `ref` is on, in px, kept up to date. */
function useWidth(): [RefObject<HTMLDivElement | null>, number] {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(600);
  useLayoutEffect(() => {
    const el = box.current!;
    const measure = () => el.clientWidth && setWidth(el.clientWidth);
    measure();
    const ro = typeof ResizeObserver === "function" ? new ResizeObserver(measure) : null;
    ro?.observe(el);
    return () => ro?.disconnect();
  }, []);
  return [box, width];
}

/** A record's rows the screen already has: its source, as of, age and licence. */
function sourceRows(a: Analysis, o: { src: string; srcs?: string[] | null; asof?: unknown }, i = 0): [string, string][] {
  const key = o.srcs?.[i] || o.src;
  const s = a.sources[key];
  const at = Array.isArray(o.asof) ? o.asof[i] : o.asof;
  return [
    ["Source", pointSource(a, o as never, i)],
    ["Feed", s?.feed ?? "—"],
    ["As of", at != null ? String(at) : (s?.as_of ?? "—")],
    ["Age", pointAge(a, o as never, i)],
    ["Licence", licenceText(s?.licence)],
  ];
}

const WORD: Record<Level["kind"], string> = { entry_zone: "entry", stop: "stop", target: "target", invalidation: "invalid" };

/** A level or the last price beside the plot: `y` is its true place, `h` its height, in px. */
export type Label = { y: number; h: number; text: string; word: string; src: string; age: string; breached?: boolean; blank?: boolean; sub?: string };

/** The px a label takes, in 11 px text. */
export const labelWidth = (l: Label) => Math.max(textWidth(l.text, true) + textWidth(` ${l.breached ? "✕ " : ""}${l.word}`), textWidth(l.sub ?? ""));

/**
 * The price chart as numbers: one price scale for its line, your levels, the rail and their
 * labels, one time scale for the plot and the markers under it, and the zoom. `height` is the
 * TimeChart's; the element under the plot that is exactly as wide as it takes `box`.
 */
export function usePlanChart(a: Analysis, chart: Chart, row: Row | null, height: number) {
  const plan = a.plan!;
  const { range } = useSelection();
  const [box, width] = useWidth();
  const s = priceOf(chart)!;
  const levels = a.levels ?? [];
  const live = row && row.price.value !== null && !row.price.stale && !row.price.blind ? row.price.value : null;
  const xs = (s.t ?? []).map(toSec);
  const closes = (s.c ?? s.v ?? []).map((v, i) => (typeof v === "number" && (s.flag?.[i] ?? FLAG.ok) === FLAG.ok ? v : null));
  const lastBar = xs[xs.length - 1];
  const end = plan.expires ? toSec(plan.expires) : lastBar;
  const full = spanOf(chart, xs, undefined, end);
  const [lo, hi] = range ?? full;

  // The y domain holds the ranges, your levels and the last price.
  const domain = useMemo<[number, number]>(() => {
    const vals = [...(s.l ?? []), ...(s.h ?? []), ...closes, ...levels.flatMap((l) => [l.value, l.lo, l.hi]), live].filter(
      (v): v is number => typeof v === "number",
    );
    const [mn, mx] = [Math.min(...vals), Math.max(...vals)];
    const pad = (mx - mn || 1) * 0.07;
    return [mn - pad, mx + pad];
  }, [a, row?.price.value]);
  const plot = height - PAD.top - PAD.bottom;
  const y = (v: number) => ((domain[1] - v) / (domain[1] - domain[0])) * plot;
  const f = (v: number) => fmt(v, s.unit, s.precision ?? 2);

  const zone = levels.find((l) => l.kind === "entry_zone" && l.lo != null && l.hi != null);
  const lines = levels.filter((l) => l.kind !== "entry_zone" && typeof l.value === "number");
  const labels: Label[] = [
    ...lines.map((l) => ({ y: y(l.value!), h: LINE, text: f(l.value!), word: l.breached ? "stop breached" : WORD[l.kind], src: pointSource(a, l), age: pointAge(a, l), breached: l.breached })),
    ...(zone ? [{ y: (y(zone.lo!) + y(zone.hi!)) / 2, h: LINE, text: `${f(zone.lo!)}–${f(zone.hi!)}`, word: "entry", src: pointSource(a, zone), age: pointAge(a, zone) }] : []),
    ...(row
      ? [
          {
            y: live !== null ? y(live) : plot / 2,
            h: live === null || a.rail?.distance ? 2 * LINE : LINE, // its sub line
            text: live !== null ? row.price.text : row.price.blind ? "— feed blind" : row.price.text,
            word: live !== null ? "last" : "",
            src: row.price.source,
            age: row.price.age,
            blank: live === null,
            sub: live === null ? "distance not shown" : a.rail?.distance ? `${a.rail.distance} from your entry zone` : undefined,
          },
        ]
      : []),
  ];

  return {
    a, chart, plan, box, width, height, domain, y, f, live, zone, lines, labels, xs, closes, full, lo, hi, end, lastBar,
    /** The plot area's height, in px. */
    plot,
    /** A time as a percentage of the plot's width. */
    x: (t: number) => ((t - lo) / (hi - lo || 1)) * 100,
    /** Where nothing is drawn yet: after now and after the last bar, where any live tail ends. */
    ahead: Math.max(toSec(a.as_of), lastBar + barOf(chart)),
    /** A day picked on the chart, in the inspector. */
    pick(t: number) {
      const i = xs.indexOf(t);
      if (i < 0) return;
      inspector.show({ title: `${s.label} · ${when(t, chart.x?.kind, a.tz)}`, ref: s.refs?.[i], rows: [["Value", valueText(s, i)], ...sourceRows(a, s, i)] });
    },
  };
}
export type PlanChart = ReturnType<typeof usePlanChart>;

/** Over the plot: your entry zone and levels, when the plan was written and expires, and the days
 *  ahead. Their words sit above the plot, where no level or marker line runs, and may use the
 *  `right` px beside it. */
export function Marks({ c, right }: { c: PlanChart; right: number }) {
  const px = (t: number) => (c.x(t) / 100) * c.width;
  // "plan written" ends at its line, the others start at theirs.
  const written = toSec(c.plan.written);
  const words = inRows(
    [
      { text: "plan written", x: written, left: px(written) - textWidth("plan written") },
      ...(c.plan.expires ? [{ text: "expires", x: c.end, left: px(c.end) }] : []),
      ...(c.ahead < c.hi ? [{ text: "Ahead · nothing drawn", x: Math.max(c.lo, c.ahead), left: px(Math.max(c.lo, c.ahead)) }] : []),
    ].filter((w) => w.x >= c.lo && w.x <= c.hi),
    [0, c.width + right],
  );
  const word = (w: (typeof words)[number]) => (
    <span className="meta" style={{ left: w.left - px(w.x), bottom: `calc(100% + ${LINE / 2 + w.row * LINE}px)` }}>
      {w.text}
    </span>
  );
  return (
    <div className="plan-marks" aria-hidden="true">
      {words.filter((w) => w.text.startsWith("Ahead")).map((w) => (
        <div key={w.text} className="plan-ahead" style={{ left: `${c.x(w.x)}%` }} data-from={c.ahead}>
          {word(w)}
        </div>
      ))}
      <Zone c={c} />
      {c.lines.map((l) => (
        <div key={l.kind} className={`plan-lv ${l.kind}${l.breached ? " breached" : ""}`} style={{ top: c.y(l.value!) }} />
      ))}
      {words.filter((w) => !w.text.startsWith("Ahead")).map((w) => (
        <div key={w.text} className="plan-rule" style={{ left: `${c.x(w.x)}%` }}>
          {word(w)}
        </div>
      ))}
    </div>
  );
}

const Zone = ({ c: { zone, y } }: { c: PlanChart }) => (zone ? <div className="plan-zone" style={{ top: y(zone.hi!), height: y(zone.lo!) - y(zone.hi!) }} /> : null);

/** Stop to target on the chart's own price scale, `left` px right of the plot, with the live price. */
export function ScaleRail({ c, left }: { c: PlanChart; left: number }) {
  const { a, y, f, live, zone, lines } = c;
  const [stop, target] = (["stop", "target"] as const).map((k) => lines.find((l) => l.kind === k));
  const where = live === null || !zone ? null : live < zone.lo! ? "below" : live > zone.hi! ? "above" : "inside";
  const name = [
    where && a.rail?.distance ? `${a.rail.distance} ${where} your entry zone` : "distance not shown",
    stop && `stop ${f(stop.value!)}${stop.breached ? ", breached" : ""}`,
    target && `target ${f(target.value!)}`,
  ]
    .filter(Boolean)
    .join(", ");
  return (
    <div className="plan-rail" role="img" aria-label={name} style={{ left: `calc(100% + ${left}px)` }}>
      {target && stop && <div className="track" style={{ top: Math.min(y(target.value!), y(stop.value!)), height: Math.abs(y(stop.value!) - y(target.value!)) }} />}
      {lines.map((l) => (
        <div key={l.kind} className={`cap ${l.kind}${l.breached ? " breached" : ""}`} style={{ top: y(l.value!) }} />
      ))}
      <Zone c={c} />
      {live !== null && <div className="dot" style={{ top: y(live) }} />}
    </div>
  );
}

/** Your levels and the last price in figures, `left` px right of the plot. A layout stacks them
 *  first (kit/labels' stack), so none touches another. */
export function LevelLabels({ labels, left, width }: { labels: Label[]; left: number; width: number }) {
  return (
    <div className="plan-labels" style={{ left: `calc(100% + ${left}px)`, width }}>
      {labels.map((l) => (
        <p key={l.word + l.text} className={l.breached ? "critical" : l.word === "last" ? "last" : undefined} style={{ top: l.y }}>
          {l.blank ? <span className="blank">{l.text}</span> : <Value text={l.text} src={l.src} age={l.age} className="strong" />}{" "}
          {l.breached && <span aria-hidden="true">✕ </span>}
          {l.word}
          {l.sub && <span className="meta sub">{l.sub}</span>}
        </p>
      ))}
    </div>
  );
}

/* ---- The markers ---- */

/** A marker's record in the inspector: what the view knows at once, then GET /record. */
const openMarker = (a: Analysis, m: Marker) =>
  inspector.show({ title: m.label, ref: m.ref, rows: [["When", when(m.t, "time", a.tz)], ["Kind", m.kind], ...sourceRows(a, m)] });

/** One marker opens its record; several zoom the chart to them (a little either side) and list them in the inspector. */
export function openMarkers({ a, full }: PlanChart, ms: Marker[]) {
  if (ms.length === 1) return openMarker(a, ms[0]);
  const ts = ms.map((m) => toSec(m.t));
  const pad = Math.max(3 * 86400, (Math.max(...ts) - Math.min(...ts)) / 2);
  selection.set({ range: [Math.max(full[0], Math.min(...ts) - pad), Math.min(full[1], Math.max(...ts) + pad)] });
  inspector.show({ title: `${ms.length} markers`, rows: ms.map((m) => [when(m.t, "time", a.tz), `${m.label} · ${pointSource(a, m)} · ${pointAge(a, m)}`]) });
}

/** The accessible name of the button that opens them. */
export function sayMarkers({ a, chart }: PlanChart, ms: Marker[]): string {
  const at = (m: Marker) => `${m.label}, ${when(m.t, chart.x?.kind, a.tz)}`;
  return ms.length > 1
    ? `${ms.length} markers, ${ms.map(at).join("; ")}. Zooms to them and lists them in the inspector.`
    : `${at(ms[0])}, ${pointSource(a, ms[0])}, ${pointAge(a, ms[0])} old. Opens its record in the inspector.`;
}

const pillWidth = (label: string) => label.length * 6.2 + 18; // 11 px text, 7 px padding a side

/** Markers as neutral pills under the plot, never on the price; a pill opens its record. Each
 *  sits at its time, or in the next of three rows, or nudged by at most its own width; the
 *  markers of a cluster that still don't fit are one count pill at their time, which zooms to
 *  them and lists them in the inspector. A lead line runs from each pill to its time, behind
 *  any pill in between: the leads come first, and a pill is opaque. */
export function Pills({ c, right }: { c: PlanChart; right: number }) {
  const { chart, lo, hi, width } = c;
  const marks = (chart.markers ?? [])
    .map((m) => ({ m, x: toSec(m.t), at: (c.x(toSec(m.t)) / 100) * width, w: pillWidth(m.label) }))
    .filter(({ x }) => x >= lo && x <= hi)
    .sort((p, q) => p.x - q.x);
  // Clusters: markers whose pills would overlap at their own times.
  const clusters: (typeof marks)[] = [];
  marks.forEach((k, i) => {
    const prev = marks[i - 1];
    if (prev && k.at - prev.at < (prev.w + k.w) / 2 + 3) clusters[clusters.length - 1].push(k);
    else clusters.push([k]);
  });
  type Placed = { ms: Marker[]; x: number; at: number; left: number; row: number; label: string };
  const ends = [-Infinity, -Infinity, -Infinity]; // each row's right edge, px
  const fit = (at: number, w: number, force = false) => {
    const want = Math.min(Math.max(at, w / 2), width - w / 2);
    let row = ends.findIndex((end) => want - w / 2 >= end + 3);
    let left = want;
    if (row < 0) {
      row = ends.indexOf(Math.min(...ends));
      left = ends[row] + 3 + w / 2;
      if (!force && (left - at > w || left + w / 2 > width)) return null;
    }
    ends[row] = left + w / 2;
    return { left, row };
  };
  // Per cluster: as many pills as fit in order, the rest one count pill; fewer singles if
  // the count pill doesn't fit either.
  const placed: Placed[] = clusters.flatMap((group) => {
    const saved = [...ends];
    for (let k = group.length; k >= 0; k--) {
      ends.splice(0, 3, ...saved);
      const out: Placed[] = [];
      for (const m of group.slice(0, k)) {
        const p = fit(m.at, m.w);
        if (!p) break;
        out.push({ ms: [m.m], x: m.x, at: m.at, label: m.m.label, ...p });
      }
      if (out.length < k) continue;
      const rest = group.slice(k);
      if (!rest.length) return out;
      const label = `${rest.length} markers`;
      const at = (rest[0].at + rest[rest.length - 1].at) / 2;
      const p = fit(at, pillWidth(label), k === 0);
      if (p) return [...out, { ms: rest.map((m) => m.m), x: (rest[0].x + rest[rest.length - 1].x) / 2, at, label, ...p }];
    }
    return [];
  });
  const rows = Math.max(1, ...placed.map((p) => p.row + 1));
  const key = (ms: Marker[]) => ms.map((m) => `${m.ref}${m.t}`).join();
  return (
    <div ref={c.box} className="plan-pills" style={{ marginRight: right, height: 8 + 24 * rows }}>
      {placed.map(({ ms, at, row }) => (
        <span key={key(ms)} className="lead" style={{ left: at, height: 4 + row * 24 }} />
      ))}
      {placed.map(({ ms, x, at, left, row, label }) => (
        <Button
          key={key(ms)}
          className={`pill${x > c.lastBar ? " ahead" : ""}${ms.length > 1 ? " count" : ""}`}
          style={{ left, top: 4 + row * 24 }}
          data-at={at}
          aria-label={sayMarkers(c, ms)}
          onPress={() => openMarkers(c, ms)}
        >
          {label}
        </Button>
      ))}
    </div>
  );
}

/** With no price to draw them on, the markers as a plain list, each opening its record. */
export function MarkerList({ a, markers }: { a: Analysis; markers: Marker[] }) {
  return (
    <ul>
      {markers.map((m) => (
        <li key={`${m.ref}${m.t}`} className="row" data-item tabIndex={-1}>
          <Button className="kit-link" onPress={() => openMarker(a, m)} aria-label={`${m.label}, opens its record in the inspector`}>
            {m.label}
          </Button>
          <From a={a} m={m} />
        </li>
      ))}
    </ul>
  );
}

/** When a marker was, its source, age and record. */
const From = ({ a, m }: { a: Analysis; m: Marker }) => (
  <span className="meta">
    <Facts of={[when(m.t, "time", a.tz), pointSource(a, m), pointAge(a, m), m.ref]} />
  </span>
);

/* ---- Under the chart ---- */

/** The rule checks on record; J and K stop on each, which shows it in the inspector. */
export function RuleChecks({ a }: { a: Analysis }) {
  const checks = (a.charts?.[0]?.markers ?? []).filter((m) => m.kind === "journal" && m.label.startsWith("rule check"));
  if (!checks.length) return <p className="kit-blank">No rule check on record for this plan yet.</p>;
  return (
    <ul>
      {checks.map((m) => (
        <li key={m.ref} className="row" data-item tabIndex={-1} data-ref={m.ref} data-title={m.label}>
          <span className="text">{m.label}</span>
          <From a={a} m={m} />
        </li>
      ))}
    </ul>
  );
}

/** The trigger's state in words: colour never carries it alone. */
function triggerText(t: NonNullable<Desk["trigger"]>, f: (v: number) => string): string {
  if (t.status === "fired") return `Fired ${t.at_ny?.slice(11, 16) ?? ""} at ${t.price != null ? f(t.price) : "—"}`;
  return { waiting: "Waiting", expired: "Expired", "no-data": "No data" }[t.status];
}

/** Your trigger as code judged it at the bar's close, and once it fired, the ticket: plain text you copy, sent nowhere. */
export function TriggerState({ desk, f }: { desk: Desk; f: (v: number) => string }) {
  const t = desk.trigger;
  return (
    <>
      <p className="row">
        {t && <span className={`text status ${t.status}`}>{triggerText(t, f)}</span>}
        <span className="meta">
          <Facts of={[t?.why, desk.flat_by && `flat by ${desk.flat_by}`]} />
        </span>
      </p>
      {desk.ticket && <pre className="plantext ticket">{desk.ticket}</pre>}
    </>
  );
}

const typingIn = (t: EventTarget | null) => t instanceof HTMLElement && !!t.closest("input, textarea, select, [contenteditable]");
const hhmm = (d: Date) => d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

/**
 * Copy Plan Text ⌘C · Edit… · Took it… · Skip…. Copying puts your text (the ticket, once a
 * trigger fired) on the clipboard and stamps the plan: it is not taking it, and 16:15 asks
 * "Did you enter it?". Took it and Skip journal what you did in your own broker; nothing here reaches a broker.
 */
export function Actions({ a }: { a: Analysis }) {
  const { plan, text } = planOf(a);
  const { id, symbol } = plan;
  const [sheet, setSheet] = useState<"took" | "skip" | null>(null);
  const [said, setSaid] = useState<{ text: string; failed?: boolean } | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(a.desk?.ticket ?? text);
    } catch (e) {
      return setSaid({ text: `Not copied: ${e}`, failed: true });
    }
    try {
      await stampCopy(id);
      setSaid({ text: `copied ${hhmm(new Date())}` });
    } catch (e) {
      setSaid({ text: `Copied, but not stamped: ${e}`, failed: true });
    }
  };
  // ⌘C (Ctrl+C) copies the plan text unless you've selected text, are typing, or a sheet is open.
  const latest = useRef(copy);
  latest.current = copy;
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      const mod = windows() ? e.ctrlKey : e.metaKey;
      if (!mod || e.altKey || e.shiftKey || e.key.toLowerCase() !== "c" || typingIn(e.target)) return;
      if (window.getSelection()?.toString() || document.querySelector("[role=dialog]")) return;
      e.preventDefault();
      latest.current();
    };
    window.addEventListener("keydown", down);
    return () => window.removeEventListener("keydown", down);
  }, []);
  const done = (s: string) => {
    setSheet(null);
    setSaid({ text: s });
  };
  const key = windows() ? "Ctrl+C" : "⌘C";
  return (
    <>
      <div className="plan-actions">
        <Button className="action" onPress={copy} aria-keyshortcuts={windows() ? "Control+C" : "Meta+C"}>
          Copy Plan Text <Keyboard className="kd">{key}</Keyboard>
        </Button>
        <Button className="action" onPress={() => planSheet.open({ id })}>
          Edit…
        </Button>
        <Button className="action" onPress={() => setSheet("took")}>
          Took it…
        </Button>
        <Button className="action" onPress={() => setSheet("skip")}>
          Skip…
        </Button>
      </div>
      <p className={`meta${said?.failed ? " why" : ""}`} role={said?.failed ? "alert" : "status"}>
        {said?.text}
      </p>
      {sheet === "took" && <TookItSheet plan={id} symbol={symbol} side={plan.side as Row["side"]} onClose={() => setSheet(null)} onDone={done} />}
      {sheet === "skip" && <SkipSheet plan={id} symbol={symbol} onClose={() => setSheet(null)} onDone={done} />}
    </>
  );
}

/* ---- The Time Machine ---- */

const TM_HEIGHT = 220;

/** "15:55" in the view's zone; a crypto day's 24:00 is its end. */
const clock = (t: string, tz = "UTC") => {
  const s = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: tz }).format(new Date(t));
  return s === "00:00" ? "the end of the day" : s;
};

/** The replay bands (p5 to p95 by bar) with your stop and target as lines, on a clock of their own. */
function Fan({ a, chart, stop, target }: { a: Analysis; chart: Chart; stop: number; target: number }) {
  const domain = useMemo<[number, number]>(() => {
    const vals = [...chart.series.flatMap((s) => (s.v ?? []).filter((v): v is number => typeof v === "number")), stop, target];
    const [mn, mx] = [Math.min(...vals), Math.max(...vals)];
    const pad = (mx - mn || 1) * 0.07;
    return [mn - pad, mx + pad];
  }, [chart, stop, target]);
  const plot = TM_HEIGHT - PAD.top - PAD.bottom;
  const yPx = (v: number) => ((domain[1] - v) / (domain[1] - domain[0])) * plot;
  const f = (v: number) => fmt(v, "", chart.series[0]?.precision ?? 2);
  return (
    <TimeChart analysis={a} chart={chart} height={TM_HEIGHT} y={domain} alone>
      <div className="plan-marks" aria-hidden="true">
        <div className="plan-lv stop" style={{ top: yPx(stop) }}>
          <span className="meta">stop {f(stop)}</span>
        </div>
        <div className="plan-lv target" style={{ top: yPx(target) }}>
          <span className="meta">target {f(target)}</span>
        </div>
      </div>
    </TimeChart>
  );
}

/**
 * The Time Machine: your plan replayed from its fired trigger on the stock's own recorded
 * bars (POST /timemachine/{id}), then read back (GET /analysis/timemachine/{id}). A
 * simulation, never a prediction; your plan is replayed as you wrote it, nothing added.
 */
export function TimeMachine({ id, asOf }: { id: string; asOf: string }) {
  const got = useAnalysis(`/analysis/timemachine/${encodeURIComponent(id)}`, asOf);
  const [ran, setRan] = useState<Analysis | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  useEffect(() => setRan(null), [got]); // a newer read wins
  const a = ran ?? (got && "data" in got ? got.data : null);
  const tm = a?.timemachine;
  const run = () => {
    setBusy(true);
    setFailed(null);
    runTimeMachine(id)
      .then(setRan, (e) => setFailed(`Not run: ${e}`))
      .finally(() => setBusy(false));
  };
  const fan = a?.charts?.find((c) => c.id === "timemachine.fan");
  const tape = a ? Object.keys(a.sources).filter((k) => k !== "plan" && k !== "run").map((k) => a.sources[k].label) : [];
  const f = (v: number) => fmt(v, "", 2);
  const pct = (p: number) => fmt(p * 100, "pct", 1);
  const h = tm?.history;
  return (
    <section className="plan-tm">
      <h2 className="label">
        Time Machine{" "}
        <span className="aside">{tm?.run ? <Facts of={[`run ${tm.run.ref}`, `${a!.sources.run?.label ?? "your journal"} ◔ ${a!.sources.run?.age ?? ""}`]} /> : "never run"}</span>
      </h2>
      <p className="meta">{tm?.label ?? "Simulation from your own recorded bars of this symbol, not a prediction."}</p>
      <div className="plan-actions">
        <Button className="action" onPress={run} isDisabled={busy}>
          Run Time Machine
        </Button>
      </div>
      <p className={`meta${failed ? " why" : ""}`} role={failed ? "alert" : "status"}>
        {busy ? "Replaying your plan on your own recorded bars…" : failed}
      </p>
      {!got && !ran && <p className="meta">Reading the last run…</p>}
      {got && "error" in got && !ran && <p className="kit-blank">Last run not read: {got.error}</p>}
      {tm && tm.state !== "ok" && <p className="kit-blank">{tm.refusal ?? fan?.state_text ?? "never run"}</p>}
      {tm?.state === "ok" && fan && (
        <>
          <ChartFrame
            analysis={a!}
            chart={fan}
            aside={`${fmt(tm.replays ?? 0, "count", 0)} replays · ${fmt(fan.n, "count", 0)} paths drawn`}
            caption={
              <span>
                <Facts of={[`entry ${f(tm.entry!)} at ${clock(tm.at!, a!.tz)}`, `stop ${f(tm.stop!)}`, `target ${f(tm.target!)}`]} />
              </span>
            }
          >
            <Fan a={a!} chart={fan} stop={tm.stop!} target={tm.target!} />
          </ChartFrame>
          {!!tm.notes?.length && <p className="meta">{tm.notes.join(" ")}</p>}
          <p className="tm-shares">
            <Facts of={[`Target first ${pct(tm.p_target!)}`, `Stop first ${pct(tm.p_stop!)}`, `Neither by ${clock(tm.until!, a!.tz)} ${pct(tm.p_neither!)}`]} />
          </p>
          {h && (
            <p className="tm-shares">
              {h.triggered ? (
                <Facts
                  of={[
                    `Your rule on ${h.sessions} past sessions fired ${h.triggered} times: ${h.target} target, ${h.stop} stop, ${h.close} neither`,
                    `average R ${h.avg_R == null ? "—" : fmt(h.avg_R, "", 3)}`,
                  ]}
                />
              ) : (
                `Your rule on ${h.sessions} past sessions never fired.`
              )}
              {h.note && <span className="meta">{` ${h.note}`}</span>}
            </p>
          )}
          {tm.sessions && (
            <p className="meta">
              <Facts
                of={[
                  `${tm.sessions.n} full sessions of ${tape.join(", ") || "your tape"} bars, ${when(tm.sessions.from)} to ${when(tm.sessions.to)}`,
                  !!tm.sessions.left_out.length && `left out ${tm.sessions.left_out.map((d) => when(d)).join(", ")}`,
                ]}
              />
            </p>
          )}
        </>
      )}
    </section>
  );
}
