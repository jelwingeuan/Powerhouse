import { ticks, tickStep } from "d3-array";
import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState, ViewTransition, type ReactElement, type ReactNode, type RefObject } from "react";
import { Button, Keyboard } from "react-aria-components";
import { runTimeMachine, stampCopy } from "../core";
import { inspector, licenceText } from "../inspect";
import { ChartFrame, valueText } from "../kit/ChartFrame";
import { fmt, toneOf, toSec, when } from "../kit/format";
import { Icon } from "../kit/Icon";
import { stack, textWidth } from "../kit/labels";
import { barOf } from "../kit/overlays";
import { pointAge, pointSource, Value } from "../kit/Provenance";
import { read, type RailRow } from "../kit/railmath";
import { Ring } from "../kit/Ring";
import { selection, useSelection } from "../kit/selection";
import { PAD, spanOf, TimeChart } from "../kit/TimeChart";
import { FLAG, type Analysis, type Chart, type Desk, type Level, type Marker, type Series } from "../kit/types";
import { MORPH, planName } from "../motion";
import { planSheet } from "../PlanSheet";
import { SkipSheet, TookItSheet } from "../Sheets";
import { windows } from "../Shell";
import type { Need } from "../today/words";
import { useAnalysis } from "../usePosture";
import type { TodayModel } from "../useToday";
import "./plan.css";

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
  /** The gate that blocks it, as Today's Needs you has it: every place calls the same plans blocked. */
  gate?: Need;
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
const Facts = ({ of }: { of: ReactNode[] }) =>
  of.filter(Boolean).map((fact, i) => (
    <Fragment key={i}>
      {i > 0 && <span className="sep"> · </span>}
      <span>{fact}</span>
    </Fragment>
  ));

/** The price series: the one with closes, else the first. */
const priceOf = (chart: Chart): Series | undefined => chart.series.find((s) => s.c) ?? chart.series[0];

/** Its closes: only the points that are ok, a gap for the rest. */
const closesOf = (s: Series) => (s.c ?? s.v ?? []).map((v, i) => (typeof v === "number" && (s.flag?.[i] ?? FLAG.ok) === FLAG.ok ? v : null));

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** When a marker is from: "8 Dec, 09:42" in the view's zone, or a day alone ("Tue 8 Dec") as that day. */
const dated = (a: Analysis, m: Marker) => when(m.t, typeof m.t === "string" && m.t.length === 10 ? "day" : "time", a.tz);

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

/** The chart with the words its frame shows: its days, then what is wrong with them. The header has the symbol. */
export function framed({ plan }: Analysis, chart: Chart): Chart {
  const [said, days] = chart.headline!.split(`${plan!.symbol}: `);
  const words = [days, said.replace(/ · $/, "").replace(" · ", ": ")].filter(Boolean).map((s) => cap(s.replace(/ · /g, ", ")));
  return { ...chart, headline: words.join(". "), state_text: null };
}

/* ---- The price, and what stands beside it ---- */

/** The price now, as a row of kit/Rail on the chart's own levels: /today's, or the last close on your
 *  record (`record`, never called live) while the plan isn't among today's closest. */
export function priceNow(a: Analysis, row: Row | null) {
  const { id: plan_id, symbol } = a.plan!;
  const side = a.plan!.side as Row["side"];
  const level = (k: Level["kind"]) => a.levels!.find((l) => l.kind === k);
  const zone = { lo: level("entry_zone")!.lo!, hi: level("entry_zone")!.hi! };
  const chart = a.charts![0];
  const s = priceOf(chart)!;
  const closes = closesOf(s);
  const i = closes.length - 1;
  const [stale, blind] = [s.flag?.[i] === FLAG.stale, s.flag?.[i] === FLAG.blind];
  const [last, age] = [closes[i] ?? null, i < 0 ? "never" : pointAge(a, s, i)];
  const text = last !== null ? fmt(last, s.unit, s.precision ?? 2) : stale ? `stale ${age}` : blind ? "feed blind" : (chart.state_text ?? "no price yet");
  const price = row?.price ?? { value: last, text, source: pointSource(a, s, i), age, ring: a.sources[s.src]?.ring ?? 1, stale, blind };

  // Since the close before the price's own day: that is the last bar's, unless a live price is past it.
  const past = row && /^\d+[smh]$/.test(price.age) && toSec(s.t?.[i] ?? 0) + 86400 <= toSec(a.as_of);
  const was = past ? i : i - 1;
  const move = price.value !== null && closes[was] != null ? price.value - closes[was]! : null;
  const plus = (v: number, unit?: string, p = 2) => `${v > 0 && fmt(v, unit, p) !== fmt(0, unit, p) ? "+" : ""}${fmt(v, unit, p)}`;
  return {
    row: { plan_id, symbol, side, stop: level("stop")!.value!, entry: side === "SHORT" ? zone.lo : zone.hi, target: level("target")?.value ?? null, zone, price, rail: { pos: null, entry_lo: 0, entry_hi: 0 } } as RailRow,
    record: !row && last !== null,
    change: move === null ? null : { text: `${plus(move, s.unit, s.precision)} (${plus((move / closes[was]!) * 100, "pct")})`, day: when(s.t![was]) },
  };
}
export type PriceNow = ReturnType<typeof priceNow>;

/** Beside the price: its change, signed and naming the close it is from, then its source and age. */
export function Since({ now: { row, record, change } }: { now: PriceNow }) {
  const { source, age, ring, blind } = row.price;
  return (
    <div className="since">
      {change && (
        <p>
          <b className={`move ${toneOf(change.text)}`}>{change.text}</b> since {change.day}’s close
        </p>
      )}
      <p className="src meta">
        <Ring fill={ring} blind={blind} /> {source} <span className="age">{age}</span>
        {record && <span className="age">Last on your record, not live</span>}
      </p>
    </div>
  );
}

/** "2 of 3 rules pass", from the core's "rule check, rules 2/3". */
const verdictOf = (m: Marker) => cap(m.label.replace("rule check, ", "").replace(/^rules (\d+)\/(\d+)$/, "$1 of $2 rules pass"));
/** The rule checks on record, the oldest first. */
const checksOf = (a: Analysis) => (a.charts?.[0]?.markers ?? []).filter((m) => m.kind === "journal" && m.label.startsWith("rule check"));
/** What a check found: how many rules passed, and which failed (its reasons change by the day). */
const foundOf = (m?: Marker) => m && [m.label, ...(m.failed ?? []).map((rule) => rule.split(" · ")[0])].join();
/** One runs every morning: those that found what the one before them did, but for the latest. */
const routineOf = (a: Analysis) => new Set(checksOf(a).filter((m, i, all) => foundOf(m) === foundOf(all[i - 1]) && i < all.length - 1));

/** The plan at a glance, a figure each: the gate that blocks it or its latest rule check, what you
 *  overrode, and its last day. A figure with a record opens it. With `now`, also what a layout may
 *  say elsewhere: the price's distance, the stage and when you wrote it. */
export function Figures({ a, gate, now }: { a: Analysis; gate?: Need; now?: PriceNow }) {
  const [check] = checksOf(a).slice(-1);
  const [override] = (a.charts?.[0]?.markers ?? []).filter((m) => m.kind === "override").slice(-1);
  const from = (o: Pick<Marker, "src" | "asof">) => ({ src: pointSource(a, o), age: pointAge(a, o) });
  const mine = { src: now ? "your plan" : a.sources.plan.label.replace(` ${a.plan!.id}`, ""), age: a.sources.plan.age ?? "" };
  const { written, edited } = planOf(a);
  const { distance, detail } = now ? read(now.row) : {};
  const figures: { word: string; value: string; src: string; age: string; of?: Marker }[] = [
    ...(now ? [{ word: "Distance", value: [distance, detail].filter(Boolean).join(", "), src: now.row.price.source, age: now.row.price.age }] : []),
    ...(now && a.plan!.stage ? [{ word: "Stage", value: cap(a.plan!.stage), ...mine }] : []),
    gate
      ? { word: "Blocked", value: gate.gate!, src: gate.source, age: gate.age }
      : { word: "Latest rule check", value: check ? verdictOf(check) : "None yet", ...(check ? from(check) : { src: "your journal", age: "" }), of: check },
    ...(override ? [{ word: "Override", value: cap(override.label.replace("override, ", "")), ...from(override), of: override }] : []),
    ...(now ? [{ word: "Written by you", value: [written.split(",")[0], edited].filter(Boolean).join(", "), ...mine }] : []),
    ...(a.plan!.expires ? [{ word: "Expires", value: when(a.plan!.expires), ...mine }] : []),
  ];
  return (
    <dl className="figures">
      {figures.map(({ word, value, src, age, of }) => (
        <div key={word}>
          <dt>{word}</dt>
          <dd className={word === "Blocked" ? "blocked" : undefined}>
            {word === "Blocked" && <Icon name="circle-x" />}
            {of ? (
              <Button className="kit-link" aria-label={`${value}, opens its record in the inspector`} onPress={() => openMarker(a, of)}>
                {value}
              </Button>
            ) : (
              value
            )}
          </dd>
          <dd className="src meta">
            {src} <span className="age">{age}</span>
          </dd>
        </div>
      ))}
    </dl>
  );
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
  const closes = closesOf(s);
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
  const plot = height - 2 * PAD.top; // as TimeChart pads a chart with no labels under it
  const y = (v: number) => ((domain[1] - v) / (domain[1] - domain[0])) * plot;
  const f = (v: number) => fmt(v, s.unit, s.precision ?? 2);
  const count = Math.max(2, Math.floor(plot / 100));
  const whole = Math.max(0, Math.ceil(-Math.log10(tickStep(...domain, count)))); // the decimals a round price takes

  const zone = levels.find((l) => l.kind === "entry_zone" && l.lo != null && l.hi != null);
  const lines = levels.filter((l) => l.kind !== "entry_zone" && typeof l.value === "number");
  return {
    a, chart, plan, box, width, height, domain, y, f, zone, lines, xs, closes, full, lo, hi, end, lastBar,
    /** The plot area's height, in px. */
    plot,
    /** Round prices up the axis, in as few figures as they take: "62,000". */
    ticks: ticks(...domain, count).map((v) => ({ y: y(v), text: fmt(v, s.unit, whole) })),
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

/** The window's height, kept up to date: a plan's chart takes its share of it. */
export function useWindowHeight(): number {
  const [height, set] = useState(innerHeight);
  useEffect(() => {
    const read = () => set(innerHeight);
    window.addEventListener("resize", read);
    return () => window.removeEventListener("resize", read);
  }, []);
  return height;
}

/** The plot itself, for a layout to put under the price line: the days ahead, the round prices (none
 *  beside a level's own line), your entry zone and your levels. Their figures are LevelNotes'. */
export function Grid({ c }: { c: PlanChart }) {
  const taken = [...c.lines.map((l) => l.value!), ...(c.zone ? [c.zone.lo!, c.zone.hi!] : [])].map(c.y);
  return (
    <div className="plan-grid" aria-hidden="true">
      {c.ahead < c.hi && <div className="plan-ahead" style={{ left: `${Math.max(0, c.x(c.ahead))}%` }} data-from={c.ahead} />}
      {c.ticks
        .filter(({ y }) => taken.every((t) => Math.abs(t - y) >= 10))
        .map(({ y, text }) => (
          <p key={text} style={{ top: y }}>
            <span>{text}</span>
          </p>
        ))}
      <Zone c={c} />
      {c.lines.map((l) => (
        <div key={l.kind} className={`plan-lv ${l.kind}${l.breached ? " breached" : ""}`} style={{ top: c.y(l.value!) }} />
      ))}
    </div>
  );
}

/** The px text takes at `size` px: --body is 14 at most. */
export const wide = (text: string, size = 14, bold = false) => Math.ceil((textWidth(text, bold) * size) / 11);

/** The days to say under the plot: your plan's last, the first in view, then each month's, or every
 *  few days once zoomed in. One that would touch another before it here is left out. */
export function daysOf(c: PlanChart): { t: number; x: number; left: number; text: string }[] {
  const px = (t: number) => (c.x(t) / 100) * c.width;
  const DAY = 86400;
  const from = Math.ceil(c.lo / DAY) * DAY;
  const days = Array.from({ length: Math.max(1, Math.floor((c.hi - from) / DAY) + 1) }, (_, i) => from + i * DAY);
  const months = days.filter((t) => new Date(t * 1000).getUTCDate() === 1);
  const [text, mid] = [(t: number) => when(t).split(" ").slice(1).join(" "), (t: number) => ({ t, x: px(t), half: true })]; // "4 Aug"
  const want = [
    ...(c.plan.expires && c.end <= c.hi && c.end >= c.lo ? [{ t: c.end, x: px(c.end), text: `${text(c.end)}, expires`, half: false }] : []),
    { t: days[0], x: px(days[0]), text: text(days[0]), half: false },
    ...(months.length > 1 ? months.map((t) => ({ ...mid(t), text: text(t).split(" ")[1] })) : days.filter((_, i) => i % Math.ceil(days.length / 6) === 0).map((t) => ({ ...mid(t), text: text(t) }))),
  ];
  const out: { t: number; x: number; left: number; text: string; w: number }[] = [];
  for (const { t, x, text, half } of want) {
    const w = wide(text);
    const left = half ? x - w / 2 : x;
    if (out.every((o) => left + w + 8 <= o.left || o.left + o.w + 8 <= left)) out.push({ t, x, left, text, w });
  }
  return out;
}

/** A level or the price in two parts, its figure then whose it is, `h` px tall: `at` is its true place on
 *  the axis (null when the price has none), `y` where it goes so that none touches another. */
export type Note = { key: string; at: number | null; y: number; h: number; text: string; word: string; src: string; age: string; critical?: boolean };

export function notesOf(c: PlanChart, now: PriceNow): Note[] {
  const { a, y, f, lines, zone, plot } = c;
  const { price } = now.row;
  const r = read(now.row);
  const one = r.far === r.entry;
  const mine = (l: Level) => ({ src: pointSource(a, l), age: pointAge(a, l) });
  const notes: Omit<Note, "y">[] = [
    ...lines.map((l) => ({ key: l.kind, at: y(l.value!), h: 44, text: f(l.value!), word: l.breached ? "✕ Your stop, breached" : `Your ${l.kind}`, ...mine(l), critical: l.breached })),
    ...(zone ? [{ key: "entry", at: (y(zone.lo!) + y(zone.hi!)) / 2, h: 44, text: one ? f(zone.lo!) : `${f(zone.lo!)} to ${f(zone.hi!)}`, word: one ? "Your entry" : "Your entry zone", ...mine(zone) }] : []),
    {
      key: r.v === null ? "none" : "last",
      at: r.v === null ? null : y(r.v),
      h: 48,
      text: r.where === "out" ? `${r.distance} ${r.v! > r.edge ? "above" : "below"} ${one ? "entry" : "zone"}` : r.where === "in" || r.v === null ? r.distance : `${r.distance} past ${r.where}`,
      word: r.v === null ? `Distance to your ${one ? "entry" : "zone"}` : `${r.price}, last ${now.record ? "close" : "price"}`,
      src: price.source,
      age: price.age,
      critical: r.where === "stop",
    },
  ];
  return stack(notes.map((n) => ({ ...n, y: n.at ?? plot / 2 })), plot);
}

/** The notes, `left` px right of the plot, each with a lead from its true place. */
export function LevelNotes({ notes, left }: { notes: Note[]; left: number }) {
  return (
    <div className="plan-labels" style={{ left: `calc(100% + ${left}px)` }}>
      <svg className="leads" aria-hidden="true">
        {notes.map((n) => n.at !== null && <path key={n.key} d={`M0 ${n.at}L8 ${n.y}`} />)}
      </svg>
      {notes.map((n) => (
        <p key={n.key} className={`${n.key}${n.critical ? " critical" : ""}`} style={{ top: n.y }}>
          <Value text={n.text} src={n.src} age={n.age} className="strong" />
          <span className="word">{n.word}</span>
        </p>
      ))}
    </div>
  );
}

const Zone = ({ c: { zone, y } }: { c: PlanChart }) => (zone ? <div className="plan-zone" style={{ top: y(zone.hi!), height: y(zone.lo!) - y(zone.hi!) }} /> : null);

/* ---- The markers ---- */

/** A marker's record in the inspector: what the view knows at once, then GET /record. */
const openMarker = (a: Analysis, m: Marker) =>
  inspector.show({ title: m.label, ref: m.ref, rows: [["When", dated(a, m)], ["Kind", m.kind], ...sourceRows(a, m)] });

/** The range that shows several markers and a little either side, or null when the chart is already that close. */
function closer({ full, lo, hi }: PlanChart, ms: Marker[]): [number, number] | null {
  const ts = ms.map((m) => toSec(m.t));
  const [from, to] = [Math.min(...ts), Math.max(...ts)];
  const pad = Math.max(3 * 86400, (to - from) / 2);
  const range: [number, number] = [Math.max(full[0], from - pad), Math.min(full[1], to + pad)];
  return range[1] - range[0] < 0.9 * (hi - lo) ? range : null;
}

/** One marker opens its record; several zoom the chart to them, as far as it goes, and are listed in the inspector to open. */
function openMarkers(c: PlanChart, ms: Marker[]) {
  const { a } = c;
  if (ms.length === 1) return openMarker(a, ms[0]);
  const range = closer(c, ms);
  if (range) selection.set({ range });
  inspector.show({ title: `${ms.length} markers`, rows: [], links: ms.map((m) => ({ at: dated(a, m), text: cap(m.label.replace(" · ", ", ")), open: () => openMarker(a, m) })) });
}

/** The accessible name of the button that opens them. */
function sayMarkers(c: PlanChart, ms: Marker[]): string {
  const { a } = c;
  const at = (m: Marker) => `${m.label}, ${dated(a, m)}`;
  return ms.length > 1
    ? `${ms.length} markers, ${ms.map(at).join("; ")}. ${closer(c, ms) ? "Zooms to them and lists" : "Lists"} them in the inspector.`
    : `${at(ms[0])}, ${pointSource(a, ms[0])}, ${pointAge(a, ms[0])} old. Opens its record in the inspector.`;
}

/** What a marker is, in a word or two: its lane, its place and its record say the rest. */
const nounOf = (m: Marker) => (m.kind === "filing" ? m.label.split(" item")[0] : m.label.startsWith("plan edited") ? "edit" : m.label.split(/ · |, /)[0]);

/** "Edit, 2 rule checks, override", or for one that is still to come, "Earnings 8 Dec". */
function wordsOf(ms: Marker[], ahead: boolean): string {
  const nouns = ms.map(nounOf);
  const all = [...new Set(nouns)].map((n) => [n, nouns.filter((x) => x === n).length] as const);
  return cap(all.map(([n, k]) => (k > 1 ? `${k} ${n}s` : n)).join(", ")) + (ahead && ms.length === 1 ? ` ${when(ms[0].t).split(" ").slice(1).join(" ")}` : "");
}

type Spot = { ms: Marker[]; at: number };
const SPOT = 24; // px across a mark, the least a pointer needs

/** Marks on one lane, none on another: two that would touch move apart by at most half a mark each,
 *  and any other crowd is one count in its middle. The closest join first, only while they touch, so
 *  a long run of marks is several counts along the lane, never one for all of it. */
function gather(marks: Spot[]): Spot[] {
  const crowds = marks.map((m) => [m]);
  const mid = (c: Spot[]) => (c[0].at + c[c.length - 1].at) / 2;
  for (;;) {
    const gaps = crowds.slice(1).map((c, i) => mid(c) - mid(crowds[i]));
    const least = Math.min(...gaps);
    if (!(least < SPOT)) break;
    const i = gaps.indexOf(least);
    crowds.splice(i, 2, [...crowds[i], ...crowds[i + 1]]);
  }
  return crowds.flatMap((crowd, i) => {
    const [p, q] = [crowd[0], crowd[crowd.length - 1]];
    if (crowd.length === 1) return crowd;
    const [before, after] = [crowds[i - 1], crowds[i + 1]];
    const room = (!before || p.at - before[before.length - 1].at >= 2 * SPOT) && (!after || after[0].at - q.at >= 2 * SPOT);
    const by = (SPOT - (q.at - p.at)) / 2;
    if (crowd.length === 2 && room) return [{ ...p, at: p.at - by }, { ...q, at: q.at + by }];
    return [{ ms: crowd.flatMap((m) => m.ms), at: (p.at + q.at) / 2 }];
  });
}

/** The markers on two lanes of the chart's own time axis: what the market did, and what you did. A mark
 *  opens its record; a count zooms the chart to its markers and lists them. Its words stand beside it
 *  when there is room, right first, and may use the `right` px past the plot. A morning's rule check
 *  that changed nothing is a dot, so it never crowds out what you did: RuleChecks has its record. */
export function Lanes({ c, right }: { c: PlanChart; right: number }) {
  const { a, chart, lo, hi, width, box } = c;
  const routine = routineOf(a);
  const px = (m: Marker) => (c.x(toSec(m.t)) / 100) * width;
  const seen = (chart.markers ?? []).filter((m) => toSec(m.t) >= lo && toSec(m.t) <= hi);
  const lane = (mine: boolean) => {
    const spots = gather(
      seen
        .filter((m) => (m.src === "journal") === mine && !routine.has(m))
        .map((m) => ({ ms: [m], at: px(m) }))
        .sort((p, q) => p.at - q.at),
    );
    let free = 0; // where the words before end
    return spots.map(({ ms, at }, i) => {
      const ahead = ms.every((m) => toSec(m.t) > toSec(a.as_of));
      const text = wordsOf(ms, ahead);
      const w = wide(text);
      const [start, end] = [at - 16 - w, at + 16 + w];
      const side = end <= (spots[i + 1]?.at ?? width + right + 12) - 12 ? "after" : start >= free ? "before" : null;
      free = side === "after" ? end + 8 : at + 12;
      return { ms, at, ahead, text, left: side && (side === "after" ? at + 16 : start) };
    });
  };
  return (
    <div className="plan-lanes" ref={box} style={{ marginRight: right }}>
      {["Market", "You"].map((name) => (
        <div key={name} className="lane" role="group" aria-label={name}>
          <span className="name" aria-hidden="true">
            {name}
          </span>
          {name === "You" && seen.filter((m) => routine.has(m)).map((m) => <span key={m.ref} className="dot" aria-hidden="true" style={{ left: px(m) }} />)}
          {lane(name === "You").map(({ ms, at, ahead, text, left }) => (
            <Fragment key={ms.map((m) => `${m.ref}${m.t}`).join()}>
              {left !== null && (
                <span className="word" aria-hidden="true" style={{ left }}>
                  {text}
                </span>
              )}
              <Button className={`mark${ahead ? " ahead" : ""}${ms.length > 1 ? " count" : ""}`} style={{ left: at }} aria-label={sayMarkers(c, ms)} onPress={() => openMarkers(c, ms)}>
                <i title={left === null ? text : undefined}>{ms.length > 1 && ms.length}</i>
              </Button>
            </Fragment>
          ))}
        </div>
      ))}
    </div>
  );
}

/** With no price to draw them on, the markers as a plain list, each opening its record. */
export function OnRecord({ a }: { a: Analysis }) {
  const markers = a.charts?.[0]?.markers;
  return !markers?.length ? null : (
    <section>
      <h2 className="section-title">
        On your record <span className="sub">No price to draw them on yet.</span>
      </h2>
      <ul>
        {markers.map((m) => (
          <li key={`${m.ref}${m.t}`} className="row" data-item tabIndex={-1}>
            <span className="time">{dated(a, m)}</span>
            <Button className="kit-link text" onPress={() => openMarker(a, m)} aria-label={`${m.label}, opens its record in the inspector`}>
              {cap(m.label.replace(" · ", ", "))}
            </Button>
            <From a={a} m={m} />
          </li>
        ))}
      </ul>
    </section>
  );
}

/** A marker's source and age; its record's id is read aloud, and seen while Option is held. */
const From = ({ a, m }: { a: Analysis; m: Marker }) => (
  <span className="src meta">
    <span>{pointSource(a, m)}</span> <span className="age">{pointAge(a, m)}</span>
    {m.ref && <span className="rec"> {m.ref}</span>}
  </span>
);

/* ---- Under the chart ---- */

/** The rule checks on record, the latest first, each with the rules it failed; J and K stop on each,
 *  which shows it in the inspector. The latest three and those whose result changed, until you ask for all. */
function RuleChecks({ a }: { a: Analysis }) {
  const [all, setAll] = useState(false);
  const checks = checksOf(a).reverse();
  const routine = routineOf(a);
  const shown = checks.filter((m, i) => all || i < 3 || !routine.has(m));
  if (!checks.length) return <p className="kit-blank">None on record yet. One runs at 08:30 New York, and when you change the plan.</p>;
  return (
    <>
      <ul>
        {shown.map((m) => (
          <li key={m.ref} className="row" data-item tabIndex={-1} data-ref={m.ref} data-title={m.label}>
            <span className="time">{dated(a, m)}</span>
            <span className="text">
              {verdictOf(m)}
              {m.failed?.map((rule) => {
                const [gate, ...why] = rule.split(" · ");
                return <span key={gate}>{`${cap(gate)}: ${why.join(", ")}`}</span>;
              })}
            </span>
            <From a={a} m={m} />
          </li>
        ))}
      </ul>
      {(all || shown.length < checks.length) && (
        <Button className="kit-link" aria-expanded={all} onPress={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${checks.length}, the rest changed nothing`}
        </Button>
      )}
    </>
  );
}

/** What code judged: the rule checks, and the trigger of a plan that has one. */
export const Judged = ({ a }: { a: Analysis }) => (
  <>
    <section>
      <h2 className="section-title">Rule checks</h2>
      <RuleChecks a={a} />
    </section>
    {a.desk && (
      <section className="plan-desk">
        <h2 className="section-title">
          Trigger {a.desk.trigger && <span className="sub">{a.desk.trigger.setup} rule, judged by code</span>}
        </h2>
        <TriggerState desk={a.desk} f={planOf(a).f} />
      </section>
    )}
  </>
);

/** Your own words: the plan as text to copy, when you wrote it and until when it stands, and your thesis. */
export function Words({ a }: { a: Analysis }) {
  const { plan, text, written, edited, expires } = planOf(a);
  const yours = (
    <p className="src meta">
      {a.sources.plan.label} <span className="age">{a.sources.plan.age}</span>
    </p>
  );
  return (
    <>
      <section>
        <h2 className="section-title">Plan text, not an order</h2>
        <pre className="plantext">{text}</pre>
        <p>
          Written by you {written}
          {edited && `, ${edited}`}.{expires && ` Expires ${expires}, then scored as “not taken”.`}
        </p>
        {yours}
      </section>
      {plan.thesis && (
        <section>
          <h2 className="section-title">Your thesis</h2>
          <p className="thesis">{plan.thesis}</p>
          {yours}
        </section>
      )}
    </>
  );
}

/** Why there is no line to draw, and when there will be. */
export const noLine = (chart: Chart, symbol: string) =>
  chart.state_text === "no price source" ? `The line needs a price source that has ${symbol}: Health lists yours.` : "The line starts with the first day on your tape.";

/** The trigger's state in words: colour never carries it alone. */
function triggerText(t: NonNullable<Desk["trigger"]>, f: (v: number) => string): string {
  if (t.status === "fired") return `Fired ${t.at_ny?.slice(11, 16) ?? ""} at ${t.price != null ? f(t.price) : "—"}`;
  return { waiting: "Waiting", expired: "Expired", "no-data": "No data" }[t.status];
}

/** Your trigger as code judged it at the bar's close, and once it fired, the ticket: plain text you copy, sent nowhere. */
function TriggerState({ desk, f }: { desk: Desk; f: (v: number) => string }) {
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
            explain={false}
            aside={`${fmt(tm.replays ?? 0, "count", 0)} replays, ${fmt(fan.n, "count", 0)} paths drawn`}
            caption={
              <span>
                <Facts of={[`entry ${f(tm.entry!)} at ${clock(tm.at!, a!.tz)}`, `stop ${f(tm.stop!)}`, `target ${f(tm.target!)}`]} />
              </span>
            }
          >
            <Fan a={a!} chart={fan} stop={tm.stop!} target={tm.target!} />
          </ChartFrame>
          {!!tm.notes?.length && <p className="meta">{tm.notes.join(" ")}</p>}
          <dl className="tm-shares">
            {([["Target first", tm.p_target!], ["Stop first", tm.p_stop!], [`Neither by ${clock(tm.until!, a!.tz)}`, tm.p_neither!]] as const).map(([word, p]) => (
              <div key={word}>
                <dt>{word}</dt>
                <dd>{pct(p)}</dd>
              </div>
            ))}
          </dl>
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
