import { useEffect, useLayoutEffect, useMemo, useRef, useState, ViewTransition, type RefObject } from "react";
import { Button, Keyboard } from "react-aria-components";
import { runTimeMachine, stampCopy } from "./core";
import { licenceText, inspector } from "./inspect";
import { ChartFrame, valueText } from "./kit/ChartFrame";
import { fmt, toSec, when } from "./kit/format";
import { inRows, LINE, stack, textWidth } from "./kit/labels";
import { Overview } from "./kit/Overview";
import { pointAge, pointSource, Value } from "./kit/Provenance";
import { barOf } from "./kit/overlays";
import { selection, useSelection } from "./kit/selection";
import { PAD, spanOf, TimeChart, yRoom } from "./kit/TimeChart";
import { FLAG, type Analysis, type Chart, type Desk, type Level, type Marker, type Series } from "./kit/types";
import { Disclaimer } from "./Today";
import { EditSheet, SkipSheet, TookItSheet } from "./Sheets";
import { windows } from "./Shell";
import { MORPH, planName } from "./motion";
import { useAnalysis } from "./usePosture";
import type { TodayModel } from "./useToday";

const HEIGHT = 300;
const PLOT = HEIGHT - PAD.top - PAD.bottom; // the plot area's height in px
const RIGHT = 250; // y labels, then the rail and its labels on the same price scale; long prices take more
const WORD: Record<Level["kind"], string> = { entry_zone: "entry", stop: "stop", target: "target", invalidation: "invalid" };

type Row = TodayModel["closest"][number];
type Label = { y: number; h: number; text: string; word: string; src: string; age: string; breached?: boolean; blank?: boolean; sub?: string };

/** The price series: the one with closes, else the first. */
const priceOf = (chart: Chart): Series | undefined => chart.series.find((s) => s.c) ?? chart.series[0];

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

function Plot({ a, chart, row }: { a: Analysis; chart: Chart; row: Row | null }) {
  const plan = a.plan!;
  const { range } = useSelection();
  const [box, width] = useWidth(); // the plot's, off the pills under it
  const s = priceOf(chart)!;
  const levels = a.levels ?? [];
  const live = row && row.price.value !== null && !row.price.stale && !row.price.blind ? row.price.value : null;
  const xs = (s.t ?? []).map(toSec);
  const closes = (s.c ?? s.v ?? []).map((v, i) => (typeof v === "number" && (s.flag?.[i] ?? FLAG.ok) === FLAG.ok ? v : null));
  const end = plan.expires ? toSec(plan.expires) : xs[xs.length - 1];
  const full = spanOf(chart, xs, undefined, end);
  const [lo, hi] = range ?? full;
  const xPct = (x: number) => ((x - lo) / (hi - lo || 1)) * 100;

  // The y domain holds the ranges, your levels and the last price.
  const domain = useMemo<[number, number]>(() => {
    const vals = [...(s.l ?? []), ...(s.h ?? []), ...closes, ...levels.flatMap((l) => [l.value, l.lo, l.hi]), live].filter(
      (v): v is number => typeof v === "number",
    );
    const [mn, mx] = [Math.min(...vals), Math.max(...vals)];
    const pad = (mx - mn || 1) * 0.07;
    return [mn - pad, mx + pad];
  }, [a, row?.price.value]);
  const yPx = (v: number) => ((domain[1] - v) / (domain[1] - domain[0])) * PLOT;
  const p = s.precision ?? 2;
  const f = (v: number) => fmt(v, s.unit, p);

  const zone = levels.find((l) => l.kind === "entry_zone" && l.lo != null && l.hi != null);
  const lines = levels.filter((l) => l.kind !== "entry_zone" && typeof l.value === "number");
  const stop = levels.find((l) => l.kind === "stop");
  const target = levels.find((l) => l.kind === "target" && typeof l.value === "number");

  const unstacked: Label[] = [
    ...lines.map((l) => ({ y: yPx(l.value!), h: LINE, text: f(l.value!), word: l.breached ? "stop breached" : WORD[l.kind], src: pointSource(a, l), age: pointAge(a, l), breached: l.breached })),
    ...(zone ? [{ y: (yPx(zone.lo!) + yPx(zone.hi!)) / 2, h: LINE, text: `${f(zone.lo!)}–${f(zone.hi!)}`, word: "entry", src: pointSource(a, zone), age: pointAge(a, zone) }] : []),
    ...(row
      ? [
          {
            y: live !== null ? yPx(live) : PLOT / 2,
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
  const labels = stack(unstacked, PLOT);
  // Right of the plot: the y labels, the rail, then its labels, each clear of the one before.
  const railAt = Math.max(72, yRoom(chart, domain) + 10);
  const right = Math.max(RIGHT, railAt + 20 + Math.max(...labels.map((l) => Math.max(textWidth(l.text, true) + textWidth(` ${l.breached ? "✕ " : ""}${l.word}`), textWidth(l.sub ?? "")))));

  const lastBar = xs[xs.length - 1];
  // Ahead starts after now and after the last bar, where any live tail ends.
  const ahead = Math.max(toSec(a.as_of), lastBar + barOf(chart));
  // Words above the plot, where no level or marker line runs: "plan written" ends at its line,
  // the others start at theirs.
  const xPx = (x: number) => (xPct(x) / 100) * width;
  const written = toSec(plan.written);
  const words = inRows(
    [
      { text: "plan written", x: written, left: xPx(written) - textWidth("plan written") },
      ...(plan.expires ? [{ text: "expires", x: end, left: xPx(end) }] : []),
      ...(ahead < hi ? [{ text: "Ahead · nothing drawn", x: Math.max(lo, ahead), left: xPx(Math.max(lo, ahead)) }] : []),
    ].filter((w) => w.x >= lo && w.x <= hi),
    [0, width + right],
  );
  const word = (w: (typeof words)[number]) => (
    <span className="meta" style={{ left: w.left - xPx(w.x), bottom: `calc(100% + ${LINE / 2 + w.row * LINE}px)` }}>
      {w.text}
    </span>
  );
  const where = live === null || !zone ? null : live < zone.lo! ? "below" : live > zone.hi! ? "above" : "inside";
  const railName = [
    where && a.rail?.distance ? `${a.rail.distance} ${where} your entry zone` : "distance not shown",
    stop && typeof stop.value === "number" && `stop ${f(stop.value)}${stop.breached ? ", breached" : ""}`,
    target && `target ${f(target.value!)}`,
  ]
    .filter(Boolean)
    .join(", ");

  const pick = (x: number) => {
    const i = xs.indexOf(x);
    if (i < 0) return;
    inspector.show({ title: `${s.label} · ${when(x, chart.x?.kind, a.tz)}`, ref: s.refs?.[i], rows: [["Value", valueText(s, i)], ...sourceRows(a, s, i)] });
  };

  return (
    <div className="plan-plot">
      <TimeChart analysis={a} chart={chart} height={HEIGHT} y={domain} to={end} right={right} onPick={pick}>
        <div className="plan-marks" aria-hidden="true">
          {words.filter((w) => w.text.startsWith("Ahead")).map((w) => (
            <div key={w.text} className="plan-ahead" style={{ left: `${xPct(w.x)}%` }} data-from={ahead}>
              {word(w)}
            </div>
          ))}
          {zone && <div className="plan-zone" style={{ top: yPx(zone.hi!), height: yPx(zone.lo!) - yPx(zone.hi!) }} />}
          {lines.map((l) => (
            <div key={l.kind} className={`plan-lv ${l.kind}${l.breached ? " breached" : ""}`} style={{ top: yPx(l.value!) }} />
          ))}
          {words.filter((w) => !w.text.startsWith("Ahead")).map((w) => (
            <div key={w.text} className="plan-rule" style={{ left: `${xPct(w.x)}%` }}>
              {word(w)}
            </div>
          ))}
        </div>
        <div className="plan-rail" role="img" aria-label={railName} style={{ left: `calc(100% + ${railAt}px)` }}>
          {target && stop && typeof stop.value === "number" && (
            <div className="track" style={{ top: Math.min(yPx(target.value!), yPx(stop.value)), height: Math.abs(yPx(stop.value) - yPx(target.value!)) }} />
          )}
          {lines.map((l) => (
            <div key={l.kind} className={`cap ${l.kind}${l.breached ? " breached" : ""}`} style={{ top: yPx(l.value!) }} />
          ))}
          {zone && <div className="plan-zone" style={{ top: yPx(zone.hi!), height: yPx(zone.lo!) - yPx(zone.hi!) }} />}
          {live !== null && <div className="dot" style={{ top: yPx(live) }} />}
        </div>
        <div className="plan-labels" style={{ left: `calc(100% + ${railAt + 20}px)`, width: right - railAt - 20 }}>
          {labels.map((l) => (
            <p key={l.word + l.text} className={l.breached ? "critical" : undefined} style={{ top: l.y }}>
              {l.blank ? (
                <span className="blank">{l.text}</span>
              ) : (
                <Value text={l.text} src={l.src} age={l.age} className="strong" />
              )}{" "}
              {l.breached && <span aria-hidden="true">✕ </span>}
              {l.word}
              {l.sub && <span className="meta sub">{l.sub}</span>}
            </p>
          ))}
        </div>
      </TimeChart>
      <Pills a={a} chart={chart} lo={lo} hi={hi} full={full} lastBar={lastBar} box={box} width={width} right={right} />
      <Overview xs={xs} ys={closes} full={full} right={right} label={`${plan.symbol} closes over the whole span. Drag to choose the range shown above.`} />
    </div>
  );
}

/** A marker's record in the inspector: what the view knows at once, then GET /record. */
const openMarker = (a: Analysis, m: Marker) =>
  inspector.show({ title: m.label, ref: m.ref, rows: [["When", when(m.t, "time", a.tz)], ["Kind", m.kind], ...sourceRows(a, m)] });

const pillWidth = (label: string) => label.length * 6.2 + 18; // 11 px text, 7 px padding a side

/** Markers as neutral pills under the plot, never on the price; a pill opens its record. Each
 *  sits at its time, or in the next of three rows, or nudged by at most its own width; the
 *  markers of a cluster that still don't fit are one count pill at their time, which zooms to
 *  them and lists them in the inspector. A lead line runs from each pill to its time, behind
 *  any pill in between: the leads come first, and a pill is opaque. */
function Pills({ a, chart, lo, hi, full, lastBar, box, width, right }: { a: Analysis; chart: Chart; lo: number; hi: number; full: [number, number]; lastBar: number; box: RefObject<HTMLDivElement | null>; width: number; right: number }) {
  const marks = (chart.markers ?? [])
    .map((m) => ({ m, x: toSec(m.t), at: ((toSec(m.t) - lo) / (hi - lo || 1)) * width, w: pillWidth(m.label) }))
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
  const placed: Placed[] = clusters.flatMap((c) => {
    const saved = [...ends];
    for (let k = c.length; k >= 0; k--) {
      ends.splice(0, 3, ...saved);
      const out: Placed[] = [];
      for (const m of c.slice(0, k)) {
        const p = fit(m.at, m.w);
        if (!p) break;
        out.push({ ms: [m.m], x: m.x, at: m.at, label: m.m.label, ...p });
      }
      if (out.length < k) continue;
      const rest = c.slice(k);
      if (!rest.length) return out;
      const label = `${rest.length} markers`;
      const at = (rest[0].at + rest[rest.length - 1].at) / 2;
      const p = fit(at, pillWidth(label), k === 0);
      if (p) return [...out, { ms: rest.map((m) => m.m), x: (rest[0].x + rest[rest.length - 1].x) / 2, at, label, ...p }];
    }
    return [];
  });
  const rows = Math.max(1, ...placed.map((p) => p.row + 1));
  // A count pill zooms to its markers (a little either side) and lists them in the inspector.
  const openMany = (ms: Marker[]) => {
    const ts = ms.map((m) => toSec(m.t));
    const pad = Math.max(3 * 86400, (Math.max(...ts) - Math.min(...ts)) / 2);
    const [from, to] = [Math.max(full[0], Math.min(...ts) - pad), Math.min(full[1], Math.max(...ts) + pad)];
    selection.set({ range: [from, to] });
    inspector.show({ title: `${ms.length} markers`, rows: ms.map((m) => [when(m.t, "time", a.tz), `${m.label} · ${pointSource(a, m)} · ${pointAge(a, m)}`]) });
  };
  return (
    <div ref={box} className="plan-pills" style={{ marginRight: right, height: 8 + 24 * rows }}>
      {placed.map(({ ms, at, row }) => (
        <span key={ms.map((m) => m.ref + m.t).join()} className="lead" style={{ left: at, height: 4 + row * 24 }} />
      ))}
      {placed.map(({ ms, x, at, left, row, label }) => (
        <Button
          key={ms.map((m) => m.ref + m.t).join()}
          className={`pill${x > lastBar ? " ahead" : ""}${ms.length > 1 ? " count" : ""}`}
          style={{ left, top: 4 + row * 24 }}
          data-at={at}
          aria-label={
            ms.length > 1
              ? `${label}, ${ms.map((m) => `${m.label}, ${when(m.t, chart.x?.kind, a.tz)}`).join("; ")}. Zooms to them and lists them in the inspector.`
              : `${label}, ${when(ms[0].t, chart.x?.kind, a.tz)}, ${pointSource(a, ms[0])}, ${pointAge(a, ms[0])} old. Opens its record in the inspector.`
          }
          onPress={() => (ms.length > 1 ? openMany(ms) : openMarker(a, ms[0]))}
        >
          {label}
        </Button>
      ))}
    </div>
  );
}

/** With no price to draw, the markers as a plain list, each opening its record. */
function MarkerList({ a, markers }: { a: Analysis; markers: Marker[] }) {
  return (
    <section>
      <h2 className="label">
        Markers <span className="aside">no price to draw them on</span>
      </h2>
      <ul>
        {markers.map((m) => (
          <li key={m.ref + m.t} className="row" data-item tabIndex={-1}>
            <Button className="kit-link" onPress={() => openMarker(a, m)} aria-label={`${m.label}, opens its record in the inspector`}>
              {m.label}
            </Button>
            <span className="meta">{`${when(m.t, "time", a.tz)} · ${pointSource(a, m)} · ${pointAge(a, m)} · ${m.ref}`}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/**
 * Plan detail (mockup B with A's inspector): the finding in one 17 pt line from the core,
 * the daily close with its ranges, your levels and the markers, nothing generated; then the
 * Rule check, the plan text and your thesis, as you wrote them.
 */
export default function PlanDetail({ id, row, asOf, onBack }: { id: string; row: Row | null; asOf: string; onBack: (keyboard: boolean) => void }) {
  const got = useAnalysis(`/analysis/plan/${encodeURIComponent(id)}`, asOf);
  const a = got && "data" in got ? got.data : null;
  useEffect(() => () => selection.clear(), [id]); // one plan's zoom never carries to the next
  return (
    <main className="today plan">
      {/* Focus lands here when a plan opens, so it is never lost in the move. */}
      <Button className="kit-link" autoFocus onPress={(e) => onBack(e.pointerType === "keyboard")}>
        ‹ Your plans
      </Button>
      {/* The header the row's ticker morphs into: one h1 that stays mounted while the plan
          is read, since removing it would cut the running transition short. */}
      <header>
        <ViewTransition name={planName(id)} share={MORPH} default="none">
          <h1 className="label">
            <span>Your plan · {(a?.plan ? [a.plan.symbol, a.plan.side, a.plan.stage] : [row?.symbol, row?.side]).filter(Boolean).join(" · ") || id}</span>
            <span className="aside">{id}</span>
          </h1>
        </ViewTransition>
      </header>
      {!got && <p className="meta">Reading your plan {id}…</p>}
      {got && "error" in got && <p className="kit-blank">Plan {id} not read: {got.error}</p>}
      {a?.plan && <Plan a={a} row={row} titled={false} />}
      {a?.desk?.trigger && <TimeMachine id={id} asOf={asOf} />}
      <Disclaimer />
    </main>
  );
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

/** The trigger's state in words: colour never carries it alone. */
export function triggerText(t: NonNullable<Desk["trigger"]>, f: (v: number) => string): string {
  if (t.status === "fired") return `Fired ${t.at_ny?.slice(11, 16) ?? ""} at ${t.price != null ? f(t.price) : "—"}`;
  return { waiting: "Waiting", expired: "Expired", "no-data": "No data" }[t.status];
}

/** Your trigger as code judged it at the bar's close, and once it fired, the ticket: plain text you copy, sent nowhere. */
function DeskBlock({ desk, f, src }: { desk: Desk; f: (v: number) => string; src: string }) {
  const t = desk.trigger;
  return (
    <section className="plan-desk">
      <h2 className="label">
        Trigger <span className="aside">{t ? `${t.setup} · code only · ${src}` : src}</span>
      </h2>
      <p className="row">
        {t && <span className={`text status ${t.status}`}>{triggerText(t, f)}</span>}
        <span className="meta">{[t?.why, desk.flat_by && `flat by ${desk.flat_by}`].filter(Boolean).join(" · ")}</span>
      </p>
      {desk.ticket && <pre className="plantext ticket">{desk.ticket}</pre>}
    </section>
  );
}

export function Plan({ a, row, titled = true }: { a: Analysis; row: Row | null; titled?: boolean }) {
  const plan = a.plan!;
  const chart = a.charts?.[0];
  const src = (k: string) => `${a.sources[k]?.label ?? k} ◔ ${a.sources[k]?.age ?? a.sources[k]?.state ?? ""}`;
  const p = chart && priceOf(chart);
  const f = (v: number) => fmt(v, p?.unit, p?.precision ?? 2);
  const checks = (chart?.markers ?? []).filter((m) => m.kind === "journal" && m.label.startsWith("rule check"));
  const inval = a.levels?.find((l) => l.kind === "invalidation" && typeof l.value !== "number" && l.text);
  const edited = plan.edited ? ` · edited ${plan.edited === 1 ? "once" : `${plan.edited} times`}` : "";
  return (
    <>
      <header>
        {titled && (
          <h1 className="label">
            <span>Your plan · {[plan.symbol, plan.side, plan.stage].filter(Boolean).join(" · ")}</span>
            <span className="aside">{plan.id}</span>
          </h1>
        )}
        <p className="meta">
          Written by you {when(plan.written, "time", a.tz)}
          {edited}
          {plan.expires && ` · expires ${when(plan.expires)}, then scored as “not taken”`} · {src("plan")}
        </p>
      </header>
      {chart ? (
        <ChartFrame analysis={a} chart={chart} aside="daily · your levels only" caption={<span>levels from {src("plan")}</span>}>
          <Plot a={a} chart={chart} row={row} />
          {inval && <p className="meta">{`Invalidation: ${inval.text} · not drawn, it isn't a price · ${src(inval.src)}`}</p>}
        </ChartFrame>
      ) : (
        <p className="kit-blank">No chart for this plan yet.</p>
      )}
      {chart?.state === "empty" && !!chart.markers?.length && <MarkerList a={a} markers={chart.markers} />}
      <section>
        <h2 className="label">
          Rule check <span className="aside">from your journal · code only</span>
        </h2>
        {checks.length ? (
          <ul>
            {checks.map((m) => (
              <li key={m.ref} className="row" data-item tabIndex={-1} data-ref={m.ref} data-title={m.label}>
                <span className="text">{m.label}</span>
                <span className="meta">{`${when(m.t, "time", a.tz)} · ${pointSource(a, m)} · ${pointAge(a, m)} · ${m.ref}`}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="kit-blank">No rule check on record for this plan yet.</p>
        )}
      </section>
      {a.desk && <DeskBlock desk={a.desk} f={f} src={src("plan")} />}
      <section>
        <h2 className="label">
          Plan text · not an order <span className="aside">{src("plan")}</span>
        </h2>
        <pre className="plantext">{planText(a, f)}</pre>
        <Actions id={plan.id} symbol={plan.symbol} side={plan.side as "LONG" | "SHORT"} text={a.desk?.ticket ?? planText(a, f)} />
      </section>
      {plan.thesis && (
        <section>
          <h2 className="label">
            Your thesis <span className="aside">{src("plan")}</span>
          </h2>
          <p className="thesis">{plan.thesis}</p>
        </section>
      )}
    </>
  );
}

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
        Time Machine <span className="aside">{tm?.run ? `run ${tm.run.ref} · ${a!.sources.run?.label ?? "your journal"} ◔ ${a!.sources.run?.age ?? ""}` : "never run"}</span>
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
            caption={<span>{`entry ${f(tm.entry!)} at ${clock(tm.at!, a!.tz)} · stop ${f(tm.stop!)} · target ${f(tm.target!)}`}</span>}
          >
            <Fan a={a!} chart={fan} stop={tm.stop!} target={tm.target!} />
          </ChartFrame>
          {!!tm.notes?.length && <p className="meta">{tm.notes.join(" ")}</p>}
          <p className="tm-shares">
            {`Target first ${pct(tm.p_target!)} · Stop first ${pct(tm.p_stop!)} · Neither by ${clock(tm.until!, a!.tz)} ${pct(tm.p_neither!)}`}
          </p>
          {h && (
            <p className="tm-shares">
              {h.triggered
                ? `Your rule on ${h.sessions} past sessions fired ${h.triggered} times: ${h.target} target, ${h.stop} stop, ${h.close} neither · average R ${h.avg_R == null ? "—" : fmt(h.avg_R, "", 3)}`
                : `Your rule on ${h.sessions} past sessions never fired.`}
              {h.note && <span className="meta">{` ${h.note}`}</span>}
            </p>
          )}
          {tm.sessions && (
            <p className="meta">
              {`${tm.sessions.n} full sessions of ${tape.join(", ") || "your tape"} bars, ${when(tm.sessions.from)} to ${when(tm.sessions.to)}`}
              {!!tm.sessions.left_out.length && ` · left out ${tm.sessions.left_out.map((d) => when(d)).join(", ")}`}
            </p>
          )}
        </>
      )}
    </section>
  );
}

const typingIn = (t: EventTarget | null) => t instanceof HTMLElement && !!t.closest("input, textarea, select, [contenteditable]");
const hhmm = (d: Date) => d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

/**
 * Copy Plan Text ⌘C · Edit… · Took it… · Skip…. Copying puts your text (the ticket, once a
 * trigger fired) on the clipboard and stamps the plan: it is not taking it, and 16:15 asks
 * "Did you enter it?". Took it and Skip journal what you did in your own broker; nothing here reaches a broker.
 */
function Actions({ id, symbol, side, text }: { id: string; symbol: string; side: "LONG" | "SHORT"; text: string }) {
  const [sheet, setSheet] = useState<"edit" | "took" | "skip" | null>(null);
  const [said, setSaid] = useState<{ text: string; failed?: boolean } | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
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
        <Button className="action" onPress={() => setSheet("edit")}>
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
      {sheet === "edit" && <EditSheet plan={id} onClose={() => setSheet(null)} />}
      {sheet === "took" && <TookItSheet plan={id} symbol={symbol} side={side} onClose={() => setSheet(null)} onDone={done} />}
      {sheet === "skip" && <SkipSheet plan={id} symbol={symbol} onClose={() => setSheet(null)} onDone={done} />}
    </>
  );
}
