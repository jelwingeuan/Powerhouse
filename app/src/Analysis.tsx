import { Fragment, lazy, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { nice } from "d3-array";
import { Button } from "react-aria-components";
import { Banner, DOT, Figure, Panel, Ramp } from "./AnalysisParts";
import { inspector, licenceText } from "./inspect";
import { MIN_N, signed, valueText } from "./kit/ChartFrame";
import { fmt, MINUS, toneOf, toSec, when } from "./kit/format";
import { pointAge, pointSource, Value } from "./kit/Provenance";
import { useRoving } from "./kit/roving";
import { selection, useSelection } from "./kit/selection";
import { TimeChart, yRoom } from "./kit/TimeChart";
import { FLAG, type Analysis as Model, type Chart, type Marker, type Series } from "./kit/types";
import { Disclaimer } from "./today/parts";
import { useAnalysis } from "./usePosture";

const LANE = 72; // px per lane of the regime board
const DAY = 86400;
const WORD: Record<number, string> = { [FLAG.stale]: "stale", [FLAG.blind]: "blind", [FLAG.noData]: "no data", [FLAG.expired]: "expired" };

/** What the screen already knows about point i (or a marker): source, feed, as of, age, licence. */
function sourceRows(a: Model, o: { src: string; srcs?: string[] | null; asof?: unknown }, i = 0): [string, string][] {
  const s = a.sources[o.srcs?.[i] || o.src];
  const at = Array.isArray(o.asof) ? o.asof[i] : o.asof;
  return [
    ["Source", pointSource(a, o as never, i)],
    ["Feed", s?.feed ?? "—"],
    ["As of", at != null ? String(at) : (s?.as_of ?? "—")],
    ["Age", pointAge(a, o as never, i)],
    ["Licence", licenceText(s?.licence)],
  ];
}

const openMarker = (a: Model, m: Marker, kind?: string) =>
  inspector.show({ title: m.label, ref: m.ref, rows: [["When", when(m.t, kind, a.tz)], ["Kind", m.kind], ...sourceRows(a, m)] });

const lastOf = (s: Series) => (s.v ?? []).length - 1;
/** The word for a series whose latest point is stale, blind or missing, else undefined. */
const stopped = (s: Series) => WORD[s.flag?.[lastOf(s)] ?? FLAG.ok];

/** A series' latest value, or the word when its feed stopped: never a frozen number. */
function Latest({ a, s }: { a: Model; s: Series }) {
  const i = lastOf(s);
  const word = stopped(s);
  if (word) return <span className={word === "blind" ? "fog" : "hatch"}>{word[0].toUpperCase() + word.slice(1)}</span>;
  return <Value text={valueText(s, i)} src={pointSource(a, s, i)} age={pointAge(a, s, i)} />;
}

/** How far breadth moved in 5 sessions, signed; null with no such stretch. */
function moved(s: Series): string | null {
  const v = (s.v ?? []).filter((x): x is number => typeof x === "number");
  return v.length > 5 ? signed(v[v.length - 1] - v[v.length - 6], { ...s, unit: "coef" }) : null;
}

/** The page's sentence: where breadth went, or that its feed stopped; with neither, the core's first words,
 *  which for another stopped feed are "Stale · uptrend data to Wed 25 Nov". */
function findingOf(chart: Chart): string | null {
  const s = chart.series.find((x) => x.id === "breadth_8ma" && x.v?.length);
  const word = s && stopped(s);
  if (word === "stale" || word === "blind") return `Breadth data is ${word}, last from ${when(s!.t![lastOf(s!)], chart.x?.kind)}.`;
  const [first, what] = chart.headline?.split(DOT) ?? [];
  const other = /^(Stale|Blind)$/.test(first) && what?.match(/^(.)(.*) to (.+)$/);
  if (other) return `${other[1].toUpperCase()}${other[2]} is ${first.toLowerCase()}, last from ${other[3]}.`;
  const by = s && moved(s);
  if (by) return by.startsWith("+") ? "Breadth rose in the last 5 sessions." : by.startsWith(MINUS) ? "Breadth fell in the last 5 sessions." : "Breadth is unchanged over 5 sessions.";
  return first ? `${first}.` : null;
}

/** A fact about a feed with nothing yet, as what comes and when: the core's names each file and symbol. */
function waits(a: Model, fact: string): string {
  if (/^(Breadth|Uptrend).* no CSV/.test(fact)) return "Breadth and the uptrend ratio come once a day, after the close";
  if (/^Distribution days.* no \w+ end-of-day bars$/.test(fact)) return `Distribution days ${/OpenD/.test(a.sources.fmp_eod?.note ?? "") ? "come once moomoo OpenD is signed in" : "need daily prices of SPY and QQQ, which aren't in yet"}`;
  if (/no (uptrend )?CSV/.test(fact)) return "It comes once a day, after the close";
  return fact.replace(/^(Correlation|Next 2 weeks): /, "");
}

/** What a chart says it is short of, each once. An empty one says that alone: its headline repeats its title. */
function waiting(a: Model, c: Chart): Chart {
  const empty = c.state === "empty";
  const facts = [c.state_text, empty && c.kind !== "lanes" ? c.headline : null].flatMap((s) => s?.split(DOT) ?? []);
  return { ...c, headline: empty || c.kind === "lanes" ? null : c.headline, state_text: [...new Set(facts.map((f) => waits(a, f)))].join(DOT) || null };
}

/** The regime's key figures, each the latest point of its lane. */
function KeyFigures({ a, chart }: { a: Model; chart: Chart }) {
  const by = (id: string) => chart.series.find((s) => s.id.startsWith(id) && s.v?.length);
  const from = (s: Series) => ({ src: pointSource(a, s, lastOf(s)), age: pointAge(a, s, lastOf(s)) });
  /** The quiet words after a value, or the day it stopped at. */
  const note = (s: Series, words: ReactNode) => <span className="note">{stopped(s) ? `last from ${when(s.t![lastOf(s)], chart.x?.kind)}` : words}</span>;
  const [breadth, uptrend, btc, regime] = ["breadth_8ma", "uptrend_all", "btc_vs_mean", "crypto_regime"].map(by);
  const dist = chart.series.filter((s) => s.id.startsWith("dist_days_") && s.v?.length);
  const by5 = breadth && moved(breadth);
  return (
    <dl className="figures">
      {breadth && (
        <Figure label={breadth.label} {...from(breadth)}>
          <Latest a={a} s={breadth} />
          {by5 && note(breadth, <><Value className={toneOf(by5)} text={by5} {...from(breadth)} /> in 5 sessions</>)}
        </Figure>
      )}
      {uptrend && (
        <Figure label={uptrend.label} {...from(uptrend)}>
          <Latest a={a} s={uptrend} />
          {note(uptrend, null)}
        </Figure>
      )}
      {dist[0] && (
        <Figure label={dist[0].label.replace(/, \w+ \((.+)\)$/, ", $1")} {...from(dist[0])}>
          {dist.map((s) => (
            <Fragment key={s.id}>
              <Latest a={a} s={s} />
              {note(s, s.id.slice("dist_days_".length).toUpperCase())}
            </Fragment>
          ))}
        </Figure>
      )}
      {regime && (
        <Figure label="Crypto regime, BTC" {...from(regime)}>
          {btc && <Latest a={a} s={{ ...btc, v: btc.v!.map((v) => (typeof v === "number" ? Math.abs(v) : v)) }} />}
          {note(regime, regime.v![lastOf(regime)])}
        </Figure>
      )}
    </dl>
  );
}

/** A lane's y range, rounded out to its ticks: a count starts at 0, and no lane is so narrow that
 *  its last printed digit fills it. */
function yOf(s: Series): [number, number] {
  const v = (s.v ?? []).filter((x): x is number => typeof x === "number");
  const count = s.unit === "count";
  const [lo, hi] = [count ? 0 : Math.min(...v), Math.max(...v)];
  const short = Math.max(0, 10 / 10 ** (s.precision ?? 0) - (hi - lo));
  return nice(count ? 0 : lo - short / 2, hi + short / 2, 4);
}

const month = (x: number) => new Date(x * 1000).getUTCMonth();

/** The regime board: one lane per series, stacked on one shared day axis, which starts where the
 *  longest lane's data does; each lane says how far back it goes. The crosshair and the brush
 *  are the shared selection, so a drag in any lane zooms them all. */
function Board({ a, chart }: { a: Model; chart: Chart }) {
  const lanes = useMemo(
    () => chart.series.filter((s) => s.t?.length).map((s) => ({ s, y: yOf(s), chart: { ...chart, id: `${chart.id}.${s.id}`, title: s.label, headline: null, series: [s], markers: [] } })),
    [chart],
  );
  const to = chart.x ? toSec(chart.x.to) : undefined;
  const drawn = lanes.filter(({ s }) => s.mark !== "state"); // words (a regime) are a strip, not a line
  const days = [...new Set(drawn.flatMap(({ s }) => s.t!.map(toSec)))].sort((p, q) => p - q); // every lane's
  const from = days[0];
  const { range } = useSelection();
  const [lo, hi] = range ?? [from, Math.max(days[days.length - 1], to ?? -Infinity)];
  const right = Math.max(...drawn.map((l) => yRoom(l.chart, l.y)));
  const at = (x: number) => Math.max(0, Math.min(100, ((x - lo) / (hi - lo || 1)) * 100)); // % of the axis
  const months = days.filter((x, i) => i && month(x) !== month(days[i - 1]) && x >= lo && x <= hi);
  return (
    <div className="mk-board">
      <div className="mk-rules" style={{ right }} aria-hidden="true">
        {months.map((x) => (
          <i key={x} style={{ left: `${at(x)}%` }} />
        ))}
      </div>
      {lanes.map(({ s, y, chart: lane }) => {
        const start = Math.max(0, (s.v ?? []).findIndex((v) => v !== null));
        const gap = at(toSec(s.t![start]));
        return (
          <div key={s.id} className="mk-lane" data-lane={s.id}>
            <div className="mk-side">
              <h3>{s.label.replace(`, ${pointSource(a, s, start)}`, "")}</h3>
              {s.mark === "state" ? (
                wordsOf(s).map((w, k) => (
                  <p key={w} className="mk-word">
                    <i style={{ background: TONES[k % 4] }} /> {w}
                  </p>
                ))
              ) : (
                <p>
                  <Latest a={a} s={s} />
                </p>
              )}
              <p className="meta">since {when(s.t![start], chart.x?.kind, a.tz)}</p>
            </div>
            {s.mark === "state" ? (
              <Strip a={a} s={s} at={at} right={right} />
            ) : (
              <TimeChart
                analysis={a}
                chart={lane}
                height={LANE}
                y={y}
                from={from}
                to={to}
                right={right}
                xAxis={s === drawn[drawn.length - 1].s && (months.length > 1 ? months : days)}
                onPick={(x) => {
                  const i = (s.t ?? []).findIndex((t) => toSec(t) === x);
                  if (i >= 0) inspector.show({ title: `${s.label} · ${when(x, chart.x?.kind, a.tz)}`, ref: s.refs?.[i], rows: [["Value", valueText(s, i)], ...sourceRows(a, s, i)] });
                }}
              >
                {gap > 15 && (
                  <span className="mk-gap meta" style={{ width: `${gap}%` }}>
                    no earlier data
                  </span>
                )}
              </TimeChart>
            )}
          </div>
        );
      })}
      {!!chart.markers?.length && (
        <ul className="mk-marks">
          {chart.markers.map((m) => (
            <li key={`${m.ref}${m.t}`} data-item tabIndex={-1}>
              <span className="mk-when">{when(m.t, chart.x?.kind, a.tz)}</span>
              <Button className="kit-link" onPress={() => openMarker(a, m, chart.x?.kind)} aria-label={`${m.label}, opens its record in the inspector`}>
                {m.label}
              </Button>
              <span className="meta">
                {pointSource(a, m)} {pointAge(a, m)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** A lane's words, the latest first, and the greys that stand for them: the lane's name lists both. */
const wordsOf = (s: Series) => [...new Set(s.v!.map((_, i) => valueText(s, i)).reverse())];
const TONES = ["var(--ramp-4)", "var(--ramp-2)", "var(--ramp-3)", "var(--ramp-1)"];

/** A lane of words (a regime): one bar for each stretch that keeps its word, each day's half a day either side
 *  of its point, so a word that is new on the last day shows. */
function Strip({ a, s, at, right }: { a: Model; s: Series; at: (x: number) => number; right: number }) {
  const t = s.t!.map(toSec);
  const words = wordsOf(s);
  const starts = t.map((_, i) => i).filter((i) => !i || s.v![i] !== s.v![i - 1]);
  return (
    <div className="mk-strip" style={{ marginRight: right }}>
      {starts.map((i, k) => {
        const [left, end] = [at(t[i] - DAY / 2), at((t[starts[k + 1]] ?? t[t.length - 1] + DAY) - DAY / 2)];
        const text = valueText(s, i);
        const said = `${when(s.t![i], "day", a.tz)}: ${text}, ${pointSource(a, s, i)} ${pointAge(a, s, i)}`;
        return end > left && <i key={i} role="img" aria-label={said} title={said} style={{ left: `${left}%`, width: `${end - left}%`, background: TONES[words.indexOf(text) % 4] }} />;
      })}
    </div>
  );
}

/** Ramp step 1–5 by the value's size: shares in % by fixed bands, coefficients by |value|. */
const EDGES: Record<string, number[]> = { pct: [20, 35, 50, 65], coef: [0.2, 0.4, 0.6, 0.8] };
const edgesOf = (unit?: string) => EDGES[unit === "pct" ? "pct" : "coef"];
function step(v: number, unit?: string) {
  const x = unit === "pct" ? v : Math.abs(v);
  return edgesOf(unit).filter((e) => x >= e).length + 1;
}

/** One cell: a value on the ramp, a stale one hatched or a blind one fogged, or a dashed one with its reason
 *  (no feed, no data, or n under 30). */
type Cell = { i: number; text: string | null; word: string | null; n?: number; step: number | null };
function cellOf(s: Series, i: number): Cell {
  const n = s.n?.[i];
  if (n !== undefined && n < MIN_N) return { i, text: null, word: `n ${n}`, n, step: null };
  const flag = s.flag?.[i] ?? FLAG.ok;
  const v = s.v?.[i];
  if (flag !== FLAG.ok || typeof v !== "number") return { i, text: null, word: WORD[flag] ?? "no data", n, step: null };
  return { i, text: signed(v, s), word: null, n, step: step(v, s.unit) };
}

/** A grid cell's position (row|col) and whether it holds the grid's one Tab stop. */
type Rove = { rc: string; on: boolean; go: (rc: string) => void };

/** How a cell whose feed stopped is filled, as everywhere; anything else with no value has a dashed outline. */
const FILL: Record<string, string> = { stale: "hatch", blind: "fog" };

function CellBox({ a, s, cell, name, open, rove }: { a: Model; s: Series; cell: Cell | null; name: string; open: () => void; rove: Rove }) {
  const stop = { role: "gridcell", "data-rc": rove.rc, tabIndex: rove.on ? 0 : -1, onFocus: () => rove.go(rove.rc) };
  if (!cell)
    return (
      <span className="mk-cell dashed" {...stop} aria-label={`${name}: no feed`}>
        <Ramp />
        <span className="meta">no feed</span>
      </span>
    );
  const src = pointSource(a, s, cell.i);
  const age = pointAge(a, s, cell.i);
  const fill = FILL[cell.word ?? ""];
  const said = cell.text
    ? `${name}: ${cell.text}${cell.n !== undefined ? `, n ${cell.n}` : ""}`
    : cell.n !== undefined && cell.n < MIN_N
      ? `${name}: ${cell.n} shared sessions, under ${MIN_N}, no value shown`
      : `${name}: ${cell.word}`;
  return (
    <button
      type="button"
      {...stop}
      className={`mk-cell${cell.step ? "" : ` ${fill ?? "dashed"}`}`}
      data-step={cell.step ?? undefined}
      title={`${said} · ${src} · ${age}`}
      aria-label={`${said}, ${src}, ${age} old. Opens it in the inspector.`}
      onClick={open}
    >
      {!fill && <Ramp step={cell.step} />}
      {cell.text ? <Value text={cell.text} src={src} age={age} /> : <span className="word">{cell.word}</span>}
      {cell.text && cell.n !== undefined && <span className="n">n {cell.n}</span>}
    </button>
  );
}

function Legend({ s }: { s: Series }) {
  const e = edgesOf(s.unit);
  const f = (v: number) => fmt(v, s.unit, s.unit === "pct" ? 0 : 1);
  const words = [`under ${f(e[0])}`, ...e.slice(1).map((x, k) => `${f(e[k])}–${f(x)}`), `${f(e[3])} or more`];
  return (
    <p className="mk-legend meta">
      <span>{s.unit === "coef" ? "Size, either sign" : s.label}</span>
      {words.map((w, k) => (
        <span key={w}>
          <Ramp step={k + 1} /> {w}
        </span>
      ))}
      {s.flag?.includes(FLAG.stale) && (
        <span>
          <i className="hatch" /> stale: its newest data is late
        </span>
      )}
      {s.flag?.includes(FLAG.blind) && (
        <span>
          <i className="fog" /> blind: its feed stopped
        </span>
      )}
      <span>
        <Ramp /> no value: no feed, no data, or n under {MIN_N}
      </span>
    </p>
  );
}

const cellRows = (a: Model, s: Series, c: Cell): [string, string][] => [
  ["Value", c.text ?? (c.n !== undefined && c.n < MIN_N ? `not shown · n ${c.n}, needs ${MIN_N}` : c.word!)],
  ...(c.n !== undefined ? ([["n", String(c.n)]] as [string, string][]) : []),
  ...sourceRows(a, s, c.i),
];

/** Sector heatmap: rows are the y categories, columns the weeks, newest at the right. */
function Heatmap({ a, chart }: { a: Model; chart: Chart }) {
  const s = chart.series[0];
  const box = useRef<HTMLDivElement>(null);
  const cols = [...new Set((s.t ?? []).map(toSec))].sort((p, q) => p - q);
  const said = cols.map((x) => when(x, chart.x?.kind, a.tz).split(" ")); // Mon, 7, Sept
  const rows = chart.y?.values ?? [...new Set(s.y ?? [])];
  const at = new Map((s.t ?? []).map((t, i) => [`${s.y?.[i]}|${toSec(t)}`, i]));
  const rv = useRoving(`0|${cols.length - 1}`, chart); // the newest week of the top row
  useLayoutEffect(() => {
    if (box.current) box.current.scrollLeft = box.current.scrollWidth; // the newest weeks first
  }, [chart]);
  return (
    <>
      <div ref={box} className="mk-scroll">
        <div className="mk-grid" role="grid" aria-label={chart.title} onKeyDown={rv.key} style={{ gridTemplateColumns: `var(--names) repeat(${cols.length}, minmax(39px, 1fr))` }}>
          <div role="row" className="mk-tr">
            <span role="columnheader" className="mk-row" />
            {said.map(([wd, d, m], k) => (
              <span key={cols[k]} role="columnheader" className="mk-col meta" aria-label={`${wd} ${d} ${m}`}>
                <b>{m !== said[k - 1]?.[2] && m}</b>
                {d}
              </span>
            ))}
          </div>
          {rows.map((r, ri) => (
            <div key={r} role="row" className="mk-tr">
              <span role="rowheader" className="mk-row">
                {r}
              </span>
              {cols.map((x, ci) => {
                const i = at.get(`${r}|${x}`);
                const cell = i === undefined ? null : cellOf(s, i);
                const name = `${r}, ${when(x, chart.x?.kind, a.tz)}`;
                const rc = `${ri}|${ci}`;
                return <CellBox key={x} a={a} s={s} cell={cell} name={name} rove={{ rc, on: rc === rv.cur, go: rv.go }} open={() => cell && inspector.show({ title: `${s.label} · ${name}`, ref: s.refs?.[cell.i], rows: cellRows(a, s, cell) })} />;
              })}
            </div>
          ))}
        </div>
      </div>
      <Legend s={s} />
    </>
  );
}

/** Correlation matrix: the lower triangle, names on the diagonal; n is the shared sessions. */
function Matrix({ a, chart }: { a: Model; chart: Chart }) {
  const s = chart.series[0];
  const names = chart.y?.values ?? [];
  const at = new Map<string, number>();
  (s.a ?? []).forEach((p, i) => {
    at.set(`${p}|${s.b?.[i]}`, i);
    at.set(`${s.b?.[i]}|${p}`, i);
  });
  const rv = useRoving("1|0", chart); // the first lower-triangle pair
  return (
    <>
      <div className="mk-scroll">
        <div className="mk-grid" role="grid" aria-label={chart.title} onKeyDown={rv.key} style={{ gridTemplateColumns: `max-content repeat(${names.length}, minmax(56px, 1fr))` }}>
          {names.map((r, ri) => (
            <div key={r} role="row" className="mk-tr">
              <span role="rowheader" className="mk-row">
                {r}
              </span>
              {names.map((c, ci) => {
                if (ci > ri) return <span key={c} role="gridcell" />;
                if (ci === ri)
                  return (
                    <span key={c} role="columnheader" className="mk-diag meta">
                      {c}
                    </span>
                  );
                const i = at.get(`${r}|${c}`);
                const cell = i === undefined ? null : cellOf(s, i);
                const name = `${r} and ${c}`;
                const rc = `${ri}|${ci}`;
                return <CellBox key={c} a={a} s={s} cell={cell} name={name} rove={{ rc, on: rc === rv.cur, go: rv.go }} open={() => cell && inspector.show({ title: `${s.label} · ${name}`, ref: s.refs?.[cell.i], rows: cellRows(a, s, cell) })} />;
              })}
            </div>
          ))}
        </div>
      </div>
      <Legend s={s} />
    </>
  );
}

/** The next two weeks as a list; each event says which of your names it touches. A plan chip opens the plan.
 *  With none ahead, the finding over it says so. */
function Events({ a, chart, onPlan }: { a: Model; chart: Chart; onPlan: (id: string, keyboard: boolean) => void }) {
  const ms = [...(chart.markers ?? [])].sort((p, q) => toSec(p.t) - toSec(q.t));
  return (
    <ul className="mk-events">
      {ms.map((m) => {
        const t = m.touches ?? { holdings: [], plans: [], watchlist: [] };
        const none = !t.holdings.length && !t.plans.length && !t.watchlist.length;
        return (
          <li key={m.t + m.label} className="mk-ev" data-item tabIndex={-1} data-ref={m.ref ?? undefined} data-title={m.label}>
            <span className="mk-when">{when(m.t, chart.x?.kind, a.tz)}</span>
            <span className="mk-what">
              <Button className="kit-link" onPress={() => openMarker(a, m, chart.x?.kind)} aria-label={`${m.label}, opens its record in the inspector`}>
                {m.label}
              </Button>
              <span className="meta">
                <span>{m.kind}</span>{" "}
                <span>
                  {pointSource(a, m)} {pointAge(a, m)}
                </span>
              </span>
            </span>
            <span className="mk-touch">
              <span className="meta">{none ? "touches none of yours" : "touches"}</span>
              {t.holdings.map((h) => (
                <span key={`h${h}`} className="tkc held" title="held">
                  ● {h}
                  <span className="sr-only">, held</span>
                </span>
              ))}
              {t.plans.map((p) => (
                <Button key={`p${p}`} className="tkc" onPress={(e) => onPlan(p, e.pointerType === "keyboard")} aria-label={`your plan ${p}, opens it in Your plans`}>
                  plan {p}
                </Button>
              ))}
              {t.watchlist.map((w) => (
                <span key={`w${w}`} className="tkc" title="watchlist">
                  {w}
                  <span className="sr-only">, on your watchlist</span>
                </span>
              ))}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

function Market({ a, onPlan }: { a: Model; onPlan: (id: string, keyboard: boolean) => void }) {
  const charts = a.charts ?? [];
  if (!charts.length) return <p className="kit-blank">No market charts yet: the core has no history for them.</p>;
  const board = charts.find((c) => c.kind === "lanes");
  const finding = board && findingOf(board);
  return (
    <>
      <Banner text={a.banner} />
      {finding && <p className="finding">{finding}</p>}
      {board && board.state !== "empty" ? <KeyFigures a={a} chart={board} /> : <p>Each part fills in as its feed brings data. Health shows which feeds are running.</p>}
      <div className="mk-page">
        {charts.map((c) =>
          c.kind === "lanes" ? (
            <Panel key={c.id} a={a} chart={waiting(a, c)} aside={c.state === "empty" ? undefined : "On one time axis. Drag across a lane to zoom them all; double-click or Esc resets."}>
              <Board a={a} chart={c} />
            </Panel>
          ) : (
            <Panel key={c.id} a={a} chart={waiting(a, c)}>
              {c.kind === "heatmap" ? (
                <Heatmap a={a} chart={c} />
              ) : c.kind === "matrix" ? (
                <Matrix a={a} chart={c} />
              ) : c.kind === "timeline" ? (
                <Events a={a} chart={c} onPlan={onPlan} />
              ) : (
                <p className="kit-blank">This chart kind isn't drawn yet; Show as table lists every value.</p>
              )}
            </Panel>
          ),
        )}
      </div>
    </>
  );
}

const MeCharts = lazy(() => import("./Me"));

/** Me: GET /analysis/me, read only while the tab is open, held in memory only. */
function MeTab({ asOf }: { asOf: string }) {
  const got = useAnalysis("/analysis/me", asOf);
  if (!got) return <p className="meta">Reading your journal…</p>;
  if ("error" in got) return <p className="kit-blank">Me view not read: {got.error}</p>;
  return (
    <Suspense fallback={<p className="meta">Reading your journal…</p>}>
      <MeCharts a={got.data} />
    </Suspense>
  );
}

const TABS = ["Market", "Me"] as const;
type Tab = (typeof TABS)[number];

/**
 * Analysis (⌘7): Market, then Me. Each is GET /analysis/{market,me}, read only while its tab
 * is open, held in memory only and read again when Today's as_of changes; every value is the
 * core's or derived from the core's rows, with its source and age. `tab` is the one it opens on.
 */
export default function Analysis({ asOf, onPlan, tab: first = "Market" }: { asOf: string; onPlan: (id: string, keyboard: boolean) => void; tab?: Tab }) {
  const [tab, setTab] = useState<Tab>(first);
  const got = useAnalysis("/analysis/market", asOf);
  const a = got && "data" in got ? got.data : null;
  useEffect(() => () => selection.clear(), [tab]); // a zoom or a selection stays in its tab
  const key = (e: KeyboardEvent) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const next = TABS[(TABS.indexOf(tab) + 1) % TABS.length];
    setTab(next);
    document.getElementById(`an-tab-${next}`)?.focus();
  };
  return (
    <main className="analysis">
      <header>
        <h1 className="section-title">Analysis</h1>
        <div className="seg" role="tablist" aria-label="Analysis" onKeyDown={key}>
          {TABS.map((t) => (
            <button key={t} type="button" role="tab" id={`an-tab-${t}`} aria-selected={tab === t} aria-controls={`an-panel-${t}`} tabIndex={tab === t ? 0 : -1} onClick={() => setTab(t)}>
              {t}
            </button>
          ))}
        </div>
      </header>
      <div role="tabpanel" id={`an-panel-${tab}`} aria-labelledby={`an-tab-${tab}`}>
        {tab === "Me" ? (
          <MeTab asOf={asOf} />
        ) : !got ? (
          <p className="meta">Reading the market view…</p>
        ) : "error" in got ? (
          <p className="kit-blank">Market view not read: {got.error}</p>
        ) : (
          <Market a={a!} onPlan={onPlan} />
        )}
      </div>
      <Disclaimer />
    </main>
  );
}
