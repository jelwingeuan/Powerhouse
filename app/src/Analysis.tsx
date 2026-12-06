import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Button } from "react-aria-components";
import { inspector, licenceText } from "./inspect";
import { ChartFrame, MIN_N, signed, valueText } from "./kit/ChartFrame";
import { fmt, toSec, when } from "./kit/format";
import { pointAge, pointSource, Value } from "./kit/Provenance";
import { selection } from "./kit/selection";
import { TimeChart } from "./kit/TimeChart";
import { FLAG, type Analysis as Model, type Chart, type Marker, type Series } from "./kit/types";
import { Disclaimer } from "./Today";
import { useAnalysis } from "./usePosture";
import "./analysis.css";

const LANE = 96; // px per lane of the regime board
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

/** The regime board: one lane per series, stacked on one shared day axis. The crosshair and
 *  the brush are the shared selection, so a drag in any lane zooms them all. */
function Board({ a, chart }: { a: Model; chart: Chart }) {
  const lanes = useMemo(
    () => chart.series.filter((s) => s.t?.length).map((s) => ({ s, chart: { ...chart, id: `${chart.id}.${s.id}`, title: s.label, headline: null, series: [s], markers: [] } })),
    [chart],
  );
  const from = chart.x ? toSec(chart.x.from) : undefined;
  const to = chart.x ? toSec(chart.x.to) : undefined;
  const drawn = lanes.filter(({ s }) => s.mark !== "state"); // words (a regime) read as text, not a line
  return (
    <div className="mk-board">
      <p className="meta">Drag across any lane to zoom them all · double-click resets · Esc clears</p>
      {lanes.map(({ s, chart: lane }) => {
        const last = (s.v ?? []).length - 1;
        return (
          <div key={s.id} className="mk-lane" data-lane={s.id}>
            <h3 className="mk-lane-label">
              {s.label}{" "}
              {last >= 0 && <Value text={valueText(s, last)} src={pointSource(a, s, last)} age={pointAge(a, s, last)} className="strong" />}
            </h3>
            {s.mark !== "state" && (
              <TimeChart
                analysis={a}
                chart={lane}
                height={LANE}
                from={from}
                to={to}
                xAxis={s === drawn[drawn.length - 1]?.s}
                onPick={(x) => {
                  const i = (s.t ?? []).findIndex((t) => toSec(t) === x);
                  if (i >= 0) inspector.show({ title: `${s.label} · ${when(x, chart.x?.kind, a.tz)}`, ref: s.refs?.[i], rows: [["Value", valueText(s, i)], ...sourceRows(a, s, i)] });
                }}
              />
            )}
          </div>
        );
      })}
      {!!chart.markers?.length && (
        <ul className="mk-marks">
          {chart.markers.map((m) => (
            <li key={m.ref + m.t} className="row" data-item tabIndex={-1}>
              <Button className="kit-link" onPress={() => openMarker(a, m, chart.x?.kind)} aria-label={`${m.label}, opens its record in the inspector`}>
                {m.label}
              </Button>
              <span className="meta">{`${when(m.t, chart.x?.kind, a.tz)} · ${pointSource(a, m)} · ${pointAge(a, m)}`}</span>
            </li>
          ))}
        </ul>
      )}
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

/** One cell: a value on the ramp, or a dashed cell with its reason (no feed, a flag, or n under 30). */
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
  const said = cell.text
    ? `${name}: ${cell.text}${cell.n !== undefined ? `, n ${cell.n}` : ""}`
    : cell.n !== undefined && cell.n < MIN_N
      ? `${name}: ${cell.n} shared sessions, under ${MIN_N}, no value shown`
      : `${name}: ${cell.word}`;
  return (
    <button
      type="button"
      {...stop}
      className={`mk-cell${cell.step ? "" : " dashed"}`}
      data-step={cell.step ?? undefined}
      title={`${said} · ${src} · ${age}`}
      aria-label={`${said}, ${src}, ${age} old. Opens it in the inspector.`}
      onClick={open}
    >
      <Ramp step={cell.step} />
      {cell.text ? <Value text={cell.text} src={src} age={age} /> : <span className="word">{cell.word}</span>}
      {cell.text && cell.n !== undefined && <span className="n">n {cell.n}</span>}
    </button>
  );
}

/** The cell's fill on the grey ramp, or a dashed outline when it has no value. */
const Ramp = ({ step }: { step?: number | null }) => (
  <svg className="mk-ramp" aria-hidden="true" preserveAspectRatio="none">
    {step ? <rect width="100%" height="100%" rx="3" style={{ fill: `var(--ramp-${step})` }} /> : <rect width="100%" height="100%" rx="3" className="mk-dash" />}
  </svg>
);

function Legend({ s }: { s: Series }) {
  const e = edgesOf(s.unit);
  const f = (v: number) => fmt(v, s.unit, s.unit === "pct" ? 0 : 1);
  const words = [`under ${f(e[0])}`, ...e.slice(1).map((x, k) => `${f(e[k])}–${f(x)}`), `${f(e[3])} or more`];
  return (
    <p className="mk-legend meta">
      <span>{s.unit === "coef" ? "size, either sign" : s.label}</span>
      {words.map((w, k) => (
        <span key={w}>
          <Ramp step={k + 1} /> {w}
        </span>
      ))}
      <span>
        <Ramp /> no value: no feed, a flag, or n under {MIN_N}
      </span>
    </p>
  );
}

const cellRows = (a: Model, s: Series, c: Cell): [string, string][] => [
  ["Value", c.text ?? (c.n !== undefined && c.n < MIN_N ? `not shown · n ${c.n}, needs ${MIN_N}` : c.word!)],
  ...(c.n !== undefined ? ([["n", String(c.n)]] as [string, string][]) : []),
  ...sourceRows(a, s, c.i),
];

/**
 * One Tab stop per grid (roving tabindex): arrows move between cells, Home and End go to the
 * row's ends, Enter or Space opens the cell. Cells carry data-rc="row|col".
 */
function useRoving(first: string, chart: Chart) {
  const [active, setActive] = useState<string | null>(null);
  useEffect(() => setActive(null), [chart]);
  const cur = active ?? first;
  const key = (e: KeyboardEvent<HTMLElement>) => {
    const from = (e.target as HTMLElement).closest<HTMLElement>("[data-rc]");
    if (!from || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(e.key)) return;
    const [r, c] = from.dataset.rc!.split("|").map(Number);
    const all = [...e.currentTarget.querySelectorAll<HTMLElement>("[data-rc]")];
    const rowOf = (k: number) => all.filter((x) => x.dataset.rc!.startsWith(`${k}|`));
    const col = (x: HTMLElement) => Number(x.dataset.rc!.split("|")[1]);
    const row = rowOf(r);
    let to: HTMLElement | undefined;
    if (e.key === "Home") to = row[0];
    else if (e.key === "End") to = row[row.length - 1];
    else if (e.key === "ArrowLeft" || e.key === "ArrowRight") to = row[row.indexOf(from) + (e.key === "ArrowLeft" ? -1 : 1)];
    else {
      const rows = [...new Set(all.map((x) => Number(x.dataset.rc!.split("|")[0])))].sort((p, q) => p - q);
      const k = rows[rows.indexOf(r) + (e.key === "ArrowUp" ? -1 : 1)];
      const next = k === undefined ? [] : rowOf(k);
      to = [...next].reverse().find((x) => col(x) <= c) ?? next[0];
    }
    e.preventDefault();
    if (to) {
      to.focus();
      setActive(to.dataset.rc!);
    }
  };
  return { cur, go: setActive, key };
}

/** Sector heatmap: rows are the y categories, columns the weeks, newest at the right. */
function Heatmap({ a, chart }: { a: Model; chart: Chart }) {
  const s = chart.series[0];
  const box = useRef<HTMLDivElement>(null);
  const cols = [...new Set((s.t ?? []).map(toSec))].sort((p, q) => p - q);
  const rows = chart.y?.values ?? [...new Set(s.y ?? [])];
  const at = new Map((s.t ?? []).map((t, i) => [`${s.y?.[i]}|${toSec(t)}`, i]));
  const rv = useRoving(`0|${cols.length - 1}`, chart); // the newest week of the top row
  useLayoutEffect(() => {
    if (box.current) box.current.scrollLeft = box.current.scrollWidth; // the newest weeks first
  }, [chart]);
  return (
    <>
      <div ref={box} className="mk-scroll">
        <div className="mk-grid" role="grid" aria-label={chart.title} onKeyDown={rv.key} style={{ gridTemplateColumns: `9em repeat(${cols.length}, 64px)` }}>
          <div role="row" className="mk-tr">
            <span role="columnheader" className="mk-row" />
            {cols.map((x) => (
              <span key={x} role="columnheader" className="mk-col meta">
                {when(x, chart.x?.kind, a.tz)}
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
        <div className="mk-grid" role="grid" aria-label={chart.title} onKeyDown={rv.key} style={{ gridTemplateColumns: `6em repeat(${names.length}, 64px)` }}>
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

/** The next two weeks as a list; each event says which of your names it touches. A plan chip opens the plan. */
function Events({ a, chart, onPlan }: { a: Model; chart: Chart; onPlan: (id: string) => void }) {
  const ms = [...(chart.markers ?? [])].sort((p, q) => toSec(p.t) - toSec(q.t));
  if (!ms.length) return <p className="kit-blank">Nothing scheduled in this window.</p>;
  return (
    <ul className="mk-events">
      {ms.map((m) => {
        const t = m.touches ?? { holdings: [], plans: [], watchlist: [] };
        const none = !t.holdings.length && !t.plans.length && !t.watchlist.length;
        return (
          <li key={m.ref + m.t} className="row mk-ev" data-item tabIndex={-1} data-ref={m.ref} data-title={m.label}>
            <span className="mk-when meta">{when(m.t, chart.x?.kind, a.tz)}</span>
            <span className="mk-what">
              <Button className="kit-link" onPress={() => openMarker(a, m, chart.x?.kind)} aria-label={`${m.label}, opens its record in the inspector`}>
                {m.label}
              </Button>
              <span className="meta"> · {m.kind}</span>
            </span>
            <span className="mk-touch">
              <span className="meta">touches</span>
              {none && <span className="meta">none of yours</span>}
              {t.holdings.map((h) => (
                <span key={`h${h}`} className="tkc held" title="held">
                  ● {h}
                  <span className="sr-only">, held</span>
                </span>
              ))}
              {t.plans.map((p) => (
                <Button key={`p${p}`} className="tkc" onPress={() => onPlan(p)} aria-label={`your plan ${p}, opens it in Your plans`}>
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
            <span className="meta">{`${pointSource(a, m)} · ${pointAge(a, m)}`}</span>
          </li>
        );
      })}
    </ul>
  );
}

function Market({ a, onPlan }: { a: Model; onPlan: (id: string) => void }) {
  const charts = a.charts ?? [];
  if (!charts.length) return <p className="kit-blank">No market charts yet: the core has no history for them.</p>;
  return (
    <>
      {a.banner && (
        <p className="banner hatch" role="status">
          ◌ {a.banner}
        </p>
      )}
      {charts.map((c) => (
        <ChartFrame key={c.id} analysis={a} chart={c} aside={c.kind === "lanes" ? "one time axis" : undefined}>
          {c.kind === "lanes" ? (
            <Board a={a} chart={c} />
          ) : c.kind === "heatmap" ? (
            <Heatmap a={a} chart={c} />
          ) : c.kind === "matrix" ? (
            <Matrix a={a} chart={c} />
          ) : c.kind === "timeline" ? (
            <Events a={a} chart={c} onPlan={onPlan} />
          ) : (
            <p className="kit-blank">This chart kind isn't drawn yet; Show as table lists every value.</p>
          )}
        </ChartFrame>
      ))}
    </>
  );
}

const TABS = ["Market", "Me"] as const;

/**
 * Analysis (⌘7): Market, then Me. Market is GET /analysis/market, held in memory only and read
 * again when Today's as_of changes; every value is the core's, with its source and age.
 */
export default function Analysis({ asOf, onPlan }: { asOf: string; onPlan: (id: string) => void }) {
  const [tab, setTab] = useState<(typeof TABS)[number]>("Market");
  const got = useAnalysis("/analysis/market", asOf);
  const a = got && "data" in got ? got.data : null;
  useEffect(() => () => selection.clear(), []); // the board's zoom stays here
  const key = (e: KeyboardEvent) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const next = TABS[(TABS.indexOf(tab) + 1) % TABS.length];
    setTab(next);
    document.getElementById(`an-tab-${next}`)?.focus();
  };
  return (
    <main className="analysis">
      <h1 className="label">Analysis</h1>
      <div className="mk-tabs" role="tablist" aria-label="Analysis" onKeyDown={key}>
        {TABS.map((t) => (
          <button key={t} type="button" role="tab" id={`an-tab-${t}`} aria-selected={tab === t} aria-controls={`an-panel-${t}`} tabIndex={tab === t ? 0 : -1} onClick={() => setTab(t)}>
            {t}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`an-panel-${tab}`} aria-labelledby={`an-tab-${tab}`}>
        {tab === "Me" ? (
          <p className="kit-blank">Coming in step 5 · needs your entries and exits.</p>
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
