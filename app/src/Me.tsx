import { useMemo, useRef, useState, useSyncExternalStore, type KeyboardEvent, type PointerEvent } from "react";
import { nice, ticks } from "d3-array";
import { Button } from "react-aria-components";
import { Banner, DOT, Figure, Panel, Ramp } from "./AnalysisParts";
import { inspector } from "./inspect";
import { MIN_N, signed } from "./kit/ChartFrame";
import { age, fmt, toneOf, toSec, when } from "./kit/format";
import { pointAge, pointSource, Value } from "./kit/Provenance";
import { useRoving } from "./kit/roving";
import { selection, type Selection } from "./kit/selection";
import { TimeChart } from "./kit/TimeChart";
import type { Analysis, Chart, Series } from "./kit/types";

/** One of your positions, from the me view's rows. Its source is the view's journal source. */
type Pos = {
  id: string;
  plan: string | null;
  symbol: string;
  setup: string | null;
  skill: string | null;
  regime: string | null;
  side: string;
  opened: string;
  closed: string | null;
  r: number | null;
  mae: number | null;
  mfe: number | null;
  override: string | null;
  state: string;
  /** The row's source key (or, from an older core, how it was recorded). */
  how: string;
  /** The source of its MAE and MFE, when the core gives one. */
  exSrc: string | null;
  asof: string;
};
type Closed = Pos & { r: number; closed: string };
const isClosed = (p: Pos): p is Closed => typeof p.r === "number" && p.closed !== null;

function positions(a: Analysis): Pos[] {
  const r = a.rows;
  if (!r?.id) return [];
  return r.id.map((id, i) => ({
    id,
    plan: r.plan_id[i] ?? null,
    symbol: r.symbol[i],
    setup: r.setup[i] ?? null,
    skill: r.skill?.[i] ?? null,
    regime: r.regime[i] ?? null,
    side: r.side[i],
    opened: r.opened[i],
    closed: r.closed[i] ?? null,
    r: r.r[i] ?? null,
    mae: r.mae_r[i] ?? null,
    mfe: r.mfe_r[i] ?? null,
    override: r.gate_override[i] ?? null,
    state: r.state[i],
    how: r.src[i],
    exSrc: r.mae_src?.[i] ?? null,
    asof: r.asof[i],
  }));
}

const R = (v: number | null) => (v === null ? "—" : signed(v, { unit: "r", precision: 1 } as Series));
/** At the core's 2 places, for a key figure or an interval end: −0.06 never rounds to a 0.1. */
const R2 = (v: number) => signed(v, { unit: "r", precision: 2 } as Series);
const newest = (ps: Pos[]) => ps.reduce((m, p) => (toSec(p.asof) > toSec(m) ? p.asof : m), ps[0]?.asof ?? "");
/** A journal ref the core can open in full (analysis.REF); other row ids show only what the screen knows. */
const REF = /^(J-\d{1,18}|(override|event|fill|eod|excursion):\d{1,18}|plan:[A-Za-z0-9][A-Za-z0-9._-]{0,39}@\d{1,9})$/;

/** Everything the screen knows about a position, for the inspector. */
function openPos(a: Analysis, src: string, p: Pos) {
  inspector.show({
    title: `${p.symbol} · ${p.id}`,
    ref: REF.test(p.id) ? p.id : undefined,
    rows: [
      ["Plan", p.plan ?? "—"],
      ["Setup", p.setup ?? "—"],
      ["Regime at entry", p.regime ?? "—"],
      ["Side", p.side],
      ["Opened", when(p.opened, "time", a.tz)],
      ["Closed", p.closed ? when(p.closed, "time", a.tz) : "open"],
      ["R", R(p.r)],
      ["Worst point (MAE)", R(p.mae)],
      ["Best point (MFE)", R(p.mfe)],
      ["Gate override", p.override ?? "none"],
      ["Source", a.sources[p.how]?.label ?? src],
      ...(a.sources[p.how] ? [] : ([["Recorded as", p.how]] as [string, string][])),
      ...(p.exSrc ? ([["MAE and MFE from", a.sources[p.exSrc]?.label ?? p.exSrc]] as [string, string][]) : []),
      ["As of", p.asof],
      ["Age", age(p.asof, a.as_of)],
    ],
  });
}

/** The selection without its cursor: what Me filters on, so a crosshair move redraws only the time charts. */
type Sel = Omit<Selection, "cursor">;
let snap: Sel = { range: null, ids: null, label: null, from: null };
function filterOf(): Sel {
  const s = selection.get();
  if (s.range !== snap.range || s.ids !== snap.ids || s.label !== snap.label || s.from !== snap.from) snap = { range: s.range, ids: s.ids, label: s.label, from: s.from };
  return snap;
}
const useFilter = () => useSyncExternalStore(selection.subscribe, filterOf);

/** Picks these positions in every other chart and the journal list. */
const pick = (from: string, label: string, ps: Pos[]) => selection.set({ ids: ps.map((p) => p.id), label, from });
const picked = (sel: Sel, from: string, label: string) => sel.from === from && sel.label === label;

const NONE = "No closed positions yet";
/** What an empty chart will show, without its rules: "win rate and mean R of closed positions". */
const oneLine = (s?: string | null) => s?.split(DOT)[0].split(";")[0];
const brief = (c: Chart): Chart => (c.state === "empty" ? { ...c, state_text: c.headline?.includes(DOT) ? null : oneLine(c.state_text) } : c);

/** A derived chart for ChartFrame (its table, sources and state), with the core's title, headline and state words when it sent them. */
function frame(a: Analysis, id: string, title: string, kind: string, n: number, series: Series[], empty: string, filtered: boolean, gate = 0): Chart {
  const core = a.charts?.find((c) => c.id === id);
  const under = n > 0 && n < gate;
  const measures = core?.state_text?.split(DOT)[0]; // what the chart is of; its limits are about every position
  return {
    id,
    title: core?.title ?? title,
    // The core's finding is about every position, and the page's own line says when there are none.
    headline: filtered || under || core?.headline?.startsWith(NONE) ? null : (core?.headline ?? null),
    kind,
    state: n === 0 ? "empty" : under ? "hidden" : filtered ? "ok" : core && core.state !== "empty" && core.state !== "hidden" ? core.state : "ok",
    state_text:
      n === 0
        ? filtered
          ? "None of the selected positions"
          : (oneLine(core?.state_text) ?? empty)
        : under
          ? `n ${n} · draws from ${gate}, so a handful never reads as a pattern`
          : filtered
            ? [`the selected positions only, n ${n}`, measures].filter(Boolean).join(DOT)
            : (core?.state_text ?? null),
    n,
    series,
    table: { caption: core?.title ?? title },
  };
}

/** Ramp step 1–5 by a value's size, either sign: R in 0.5 steps, shares by fixed bands. */
const step = (v: number, edges: number[]) => edges.filter((e) => Math.abs(v) >= e).length + 1;
const R_EDGES = [0.25, 0.5, 1, 1.5];

// ---------------------------------------------------------------- key figures and the equity curve

const median = (v: number[]) => {
  const s = [...v].sort((p, q) => p - q);
  const k = s.length >> 1;
  return s.length % 2 ? s[k] : (s[k - 1] + s[k]) / 2;
};

/** The record in four figures, over the positions the charts show. A share or a middle needs n 30; a sum and a low don't. */
function KeyFigures({ a, src, ps }: { a: Analysis; src: string; ps: Pos[] }) {
  const closed = ps.filter(isClosed).sort((p, q) => toSec(p.closed) - toSec(q.closed));
  if (!closed.length) return null;
  const n = closed.length;
  const rs = closed.map((p) => p.r);
  let [sum, peak, low] = [0, 0, 0];
  for (const r of rs) {
    sum += r;
    peak = Math.max(peak, sum);
    low = Math.min(low, sum - peak);
  }
  const from = { src, age: age(newest(closed), a.as_of) };
  const figures: [string, string | null][] = [
    ["Total R", R2(sum)],
    ["Win rate", n < MIN_N ? null : fmt(winRate({ name: "", ps: closed }), "pct", 0)],
    ["Median R", n < MIN_N ? null : R2(median(rs))],
    ["Deepest drawdown", R2(low)],
  ];
  return (
    <dl className="figures lead">
      {figures.map(([label, text]) => (
        <Figure key={label} label={label} n={n} {...from}>
          {text ? <Value className={toneOf(text)} text={text} {...from} /> : <span className="none">{`Needs ${MIN_N}`}</span>}
        </Figure>
      ))}
    </dl>
  );
}

/** Cumulative R, with how far under its peak it stood shaded below 0, both in R on one axis. */
function Equity({ a, src, ps, filtered }: { a: Analysis; src: string; ps: Pos[]; filtered: boolean }) {
  const J = srcKey(a);
  const { chart, at } = useMemo(() => {
    const byT = new Map<number, Closed[]>();
    for (const p of ps.filter(isClosed)) byT.set(toSec(p.closed), [...(byT.get(toSec(p.closed)) ?? []), p]);
    const t = [...byT.keys()].sort((x, y) => x - y);
    let cum = 0;
    let peak = 0;
    const v: number[] = [];
    const dd: number[] = [];
    const asof: string[] = [];
    for (const x of t) {
      const here = byT.get(x)!;
      cum = Math.round((cum + here.reduce((s, p) => s + p.r, 0)) * 100) / 100;
      peak = Math.max(peak, cum);
      v.push(cum);
      dd.push(Math.round((cum - peak) * 100) / 100);
      asof.push(newest(here));
    }
    const base = { unit: "r", precision: 1, src: J, t, asof };
    const lines: Series[] = [{ id: "cum", label: "Cumulative R", ...base, v }, { id: "dd", label: "Drawdown from peak", mark: "area", ...base, v: dd }];
    return { chart: { ...frame(a, "me.equity", "Equity in R", "lanes", t.length, lines, "No closed positions in your journal yet.", filtered), x: { kind: "day" as const, from: t[0], to: t[t.length - 1] } }, at: byT };
  }, [a, ps, filtered, J]);
  const open = (x: number) => {
    const here = at.get(x);
    if (here?.length === 1) openPos(a, src, here[0]);
    else if (here) inspector.show({ title: `Closed ${when(x, "day", a.tz)}`, rows: here.map((p) => [`${p.symbol} · ${p.id}`, R(p.r)]) });
  };
  return (
    <Panel a={a} chart={{ ...chart, headline: null }} aside={chart.n ? "Drag across it to select a stretch." : undefined}>
      <TimeChart analysis={a} chart={chart} height={264} onPick={open} />
      <p className="mk-legend meta">
        <span>
          <i className="me-key" /> Cumulative R
        </span>
        <span>
          <i className="me-key shade" /> Drawdown from the peak
        </span>
      </p>
    </Panel>
  );
}

// ---------------------------------------------------------------- R histogram

const BIN = 0.5;

function Histogram({ a, src, ps, filtered, sel }: { a: Analysis; src: string; ps: Pos[]; filtered: boolean; sel: Sel }) {
  const id = "me.r_hist";
  const closed = ps.filter(isClosed);
  const lo = closed.length ? Math.floor(Math.min(...closed.map((p) => p.r)) / BIN) * BIN : 0;
  const count = closed.length ? Math.floor((Math.max(...closed.map((p) => p.r)) - lo) / BIN + 1e-9) + 1 : 0;
  const bins = Array.from({ length: count }, (_, k) => ({ lo: lo + k * BIN, ps: [] as Closed[] }));
  for (const p of closed) bins[Math.min(count - 1, Math.floor((p.r - lo) / BIN + 1e-9))].ps.push(p);
  const label = (b: { lo: number }) => `${R(b.lo)} to ${R(b.lo + BIN)}`;
  const series: Series = {
    id: "bins",
    label: "Closed positions",
    src: srcKey(a),
    y: bins.map(label),
    v: bins.map((b) => b.ps.length),
    asof: bins.map((b) => newest(b.ps) || a.as_of),
  };
  const chart = frame(a, id, "R-multiples", "histogram", closed.length, [series], "No closed positions in your journal yet.", filtered, MIN_N);
  const most = Math.max(1, ...bins.map((b) => b.ps.length));
  const every = Math.ceil(count / 8); // so no two edges touch
  const edge = (v: number) => Math.round(v / BIN) % every === 0 && <span className="meta me-edge">{R(v)}</span>;
  return (
    <Panel a={a} chart={chart}>
      <div className="me-hist" role="group" aria-label="R-multiples, one button per bin">
        {bins.map((b) => {
          const words = `R ${label(b)}`;
          const on = picked(sel, id, words);
          const ag = b.ps.length ? age(newest(b.ps), a.as_of) : "";
          return (
            <button
              key={b.lo}
              type="button"
              className="me-bin"
              aria-pressed={on}
              disabled={!b.ps.length}
              title={`${words}: ${b.ps.length} closed · ${src} · ${ag}`}
              aria-label={`${words}: ${b.ps.length} closed positions. Selects them in every chart.`}
              onClick={() => pick(id, words, b.ps)}
            >
              {b.ps.length > 0 && <Value className="me-count" text={String(b.ps.length)} src={src} age={ag} />}
              <span className={`me-bar ${b.lo < 0 ? "down" : "up"}`} style={{ height: `calc((100% - 20px) * ${b.ps.length / most})` }} />
              {edge(b.lo)}
            </button>
          );
        })}
        <span className="me-last">{edge(lo + count * BIN)}</span>
      </div>
    </Panel>
  );
}

// ---------------------------------------------------------------- groups: win rate and expectancy

type Group = { name: string; ps: Closed[] };

/** Closed positions by key; one with no key (no setup, regime or skill) is left out, as the core's chart leaves it out. */
function groupsOf(ps: Pos[], key: (p: Closed) => string | null): Group[] {
  const m = new Map<string, Closed[]>();
  for (const p of ps.filter(isClosed)) {
    const k = key(p);
    if (k === null) continue;
    m.set(k, [...(m.get(k) ?? []), p]);
  }
  return [...m].map(([name, ps]) => ({ name, ps })).sort((x, y) => y.ps.length - x.ps.length || x.name.localeCompare(y.name));
}

const winRate = (g: Group) => (100 * g.ps.filter((p) => p.r > 0).length) / g.ps.length;
const expectancy = (g: Group) => g.ps.reduce((s, p) => s + p.r, 0) / g.ps.length;

/** A group's 95% bootstrap interval on mean R and its edge, as the core worked them out. */
type Ci = { lo: number; hi: number; edge: boolean };

/**
 * The setup scorecard's interval and edge per group name, from the core's me.setups chart. Only
 * for every position: a selection changes the group, so the core's interval no longer fits it.
 */
function scorecard(a: Analysis, id: string, filtered: boolean): Map<string, Ci> {
  const s = filtered ? undefined : a.charts?.find((c) => c.id === id)?.series.find((x) => x.edge);
  const m = new Map<string, Ci>();
  s?.y?.forEach((name, i) => {
    const lo = s.lo?.[i];
    const hi = s.hi?.[i];
    if ((s.n?.[i] ?? 0) >= MIN_N && lo != null && hi != null) m.set(name, { lo, hi, edge: !!s.edge?.[i] });
  });
  return m;
}

function groupSeries(a: Analysis, gs: Group[], ci = new Map<string, Ci>()): Series[] {
  const base = { src: srcKey(a), y: gs.map((g) => g.name), n: gs.map((g) => g.ps.length), asof: gs.map((g) => newest(g.ps)) };
  const exp: Series = { id: "exp", label: "Expectancy", unit: "r", precision: 2, ...base, v: gs.map(expectancy) };
  if (ci.size) Object.assign(exp, { lo: gs.map((g) => ci.get(g.name)?.lo ?? null), hi: gs.map((g) => ci.get(g.name)?.hi ?? null), edge: gs.map((g) => !!ci.get(g.name)?.edge) });
  return [{ id: "win", label: "Win rate", unit: "pct", precision: 0, ...base, v: gs.map(winRate) }, exp];
}

/** What a group came to: mean R, the share won and n, each in its column. */
const Came = ({ mean, won, n, src, age }: { mean: string; won: number; n: number; src: string; age: string }) => (
  <span className="me-val">
    <Value text={mean} src={src} age={age} className={`strong ${toneOf(mean)}`} />{" "}
    <span>
      <span className="meta">won </span>
      <Value text={fmt(won, "pct", 0)} src={src} age={age} />
    </span>{" "}
    <span className="meta">n {n}</span>
  </span>
);

/** A group too small for a value, and that being why. */
const Few = ({ n }: { n: number }) => <span className="me-val meta">{`n ${n}, needs ${MIN_N}`}</span>;

/**
 * One bar per group: expectancy from 0R, in the signed pair, with win rate and n printed,
 * and, where the core gives one, its 95% interval as a whisker and "edge shown" in words.
 * Under n 30, n only.
 */
function GroupBars({ a, src, id, what, gs, sel, ci = new Map() }: { a: Analysis; src: string; id: string; what: string; gs: Group[]; sel: Sel; ci?: Map<string, Ci> }) {
  const ends = gs.filter((g) => g.ps.length >= MIN_N).flatMap((g) => [expectancy(g), ci.get(g.name)?.lo ?? 0, ci.get(g.name)?.hi ?? 0]);
  const [lo, hi] = [Math.min(0, ...ends), Math.max(0.1, ...ends)];
  const X = (v: number) => ((v - lo) / (hi - lo)) * 100; // % across the bar, whose ends hold every group and 0R
  return (
    <ul className="me-groups">
      {gs.map((g) => {
        const n = g.ps.length;
        const words = what ? `${what} ${g.name}` : g.name;
        const ag = age(newest(g.ps), a.as_of);
        const ok = n >= MIN_N;
        const e = expectancy(g);
        const c = ok ? ci.get(g.name) : undefined;
        const band = c ? `, 95% interval ${R2(c.lo)} to ${R2(c.hi)}${c.edge ? ", edge shown" : ""}` : "";
        const said = ok ? `${g.name}: expectancy ${R2(e)}${band}, won ${fmt(winRate(g), "pct", 0)}, n ${n}` : `${g.name}: ${n} closed positions, under ${MIN_N}, no value shown`;
        return (
          <li key={g.name} className="me-group">
            <span className="me-name">{g.name}</span>
            <button
              type="button"
              className={`me-gbar${ok ? "" : " dashed"}`}
              aria-pressed={picked(sel, id, words)}
              title={`${said} · ${src} · ${ag}`}
              aria-label={`${said}, ${src}, ${ag} old. Selects them in every chart.`}
              onClick={() => pick(id, words, g.ps)}
            >
              {ok && <span className={`me-fill ${e < 0 ? "down" : "up"}`} style={{ left: `${X(Math.min(0, e))}%`, width: `${Math.abs(X(e) - X(0))}%` }} />}
              <span className="me-zero" aria-hidden="true" style={{ left: `${X(0)}%` }} />
              {c && <span className="me-ci" aria-hidden="true" style={{ left: `${X(c.lo)}%`, width: `${X(c.hi) - X(c.lo)}%` }} />}
            </button>
            {ok ? <Came mean={R2(e)} won={winRate(g)} n={n} src={src} age={ag} /> : <Few n={n} />}
            {c && (
              <span className="me-band meta">
                95% interval <Value text={`${R2(c.lo)} to ${R2(c.hi)}`} src={src} age={ag} />
                {c.edge && <b>, edge shown</b>}
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** The switch: each grouping and the core chart that carries its title and finding. */
const BY = {
  setup: { id: "me.setups", title: "By setup", key: (p: Closed) => p.setup },
  regime: { id: "me.regimes", title: "By regime", key: (p: Closed) => p.regime },
  skill: { id: "me.skills", title: "By skill", key: (p: Closed) => p.skill },
} as const;
const BY_IDS: string[] = Object.values(BY).map((b) => b.id);

function ByGroup({ a, src, ps, filtered, sel }: { a: Analysis; src: string; ps: Pos[]; filtered: boolean; sel: Sel }) {
  const [by, setBy] = useState<keyof typeof BY>("setup");
  const { id, title, key } = BY[by];
  const gs = groupsOf(ps, key);
  const ci = scorecard(a, id, filtered);
  const chart = frame(a, id, title, "bars", gs.reduce((s, g) => s + g.ps.length, 0), groupSeries(a, gs, ci), "No closed positions in your journal yet.", filtered);
  const kinds = (Object.keys(BY) as (keyof typeof BY)[]).filter((k) => k !== "skill" || a.charts?.some((c) => c.id === BY.skill.id) || ps.some((p) => p.skill));
  const to = (k: keyof typeof BY) => {
    if (sel.from && BY_IDS.includes(sel.from)) selection.set({ ids: null, label: null, from: null });
    setBy(k);
  };
  return (
    <Panel a={a} chart={chart}>
      <div className="seg" role="group" aria-label="Group by">
        {kinds.map((k) => (
          <button key={k} type="button" aria-pressed={by === k} onClick={() => to(k)}>
            {k[0].toUpperCase() + k.slice(1)}
          </button>
        ))}
      </div>
      <GroupBars a={a} src={src} id={id} what={by} gs={gs} sel={sel} ci={ci} />
    </Panel>
  );
}

function Overrides({ a, src, ps, filtered, sel }: { a: Analysis; src: string; ps: Pos[]; filtered: boolean; sel: Sel }) {
  const id = "me.overrides";
  const gs = groupsOf(ps, (p) => (p.override ? "with a gate override" : "without"));
  const chart = frame(a, id, "Gate overrides against outcome", "bars", gs.reduce((s, g) => s + g.ps.length, 0), groupSeries(a, gs), "No closed positions in your journal yet.", filtered);
  return (
    <Panel a={a} chart={chart}>
      <GroupBars a={a} src={src} id={id} what="" gs={gs} sel={sel} />
    </Panel>
  );
}

// ---------------------------------------------------------------- MAE / MFE scatter

const SW = 560;
const SH = 240;
const SP = { l: 24, r: 12, t: 10, b: 10 };
type Drag = { lasso: boolean; pts: [number, number][] };

/** Is (x, y) inside the polygon? (ray casting) */
function inside([x, y]: [number, number], poly: [number, number][]) {
  let yes = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) yes = !yes;
  }
  return yes;
}

function Scatter({ a, src, ps, filtered, sel }: { a: Analysis; src: string; ps: Pos[]; filtered: boolean; sel: Sel }) {
  const id = "me.mae_mfe";
  const svg = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const pts = ps.filter(isClosed).filter((p) => typeof p.mae === "number" && typeof p.mfe === "number") as (Closed & { mae: number; mfe: number })[];
  const J = srcKey(a);
  const X = pts.find((p) => p.exSrc && a.sources[p.exSrc])?.exSrc ?? J; // MAE and MFE come from your tape
  const y = pts.map((p) => `${p.id} · ${p.symbol}`);
  const asof = pts.map((p) => p.asof);
  const chart = frame(
    a,
    id,
    "Excursions",
    "scatter",
    pts.length,
    [
      { id: "mae", label: "Worst point (MAE)", unit: "r", precision: 1, src: X, y, asof, v: pts.map((p) => p.mae) },
      { id: "mfe", label: "Best point (MFE)", unit: "r", precision: 1, src: X, y, asof, v: pts.map((p) => p.mfe) },
      { id: "r", label: "Closed at", unit: "r", precision: 1, src: J, y, asof, v: pts.map((p) => p.r) },
    ],
    "No closed positions with excursions yet.",
    filtered,
  );
  const [x0] = nice(Math.min(-0.5, ...pts.map((p) => p.mae)), 0, 4);
  const [, y1] = nice(0, Math.max(0.5, ...pts.map((p) => p.mfe)), 4);
  const px = (v: number) => SP.l + ((v - x0) / (0 - x0)) * (SW - SP.l - SP.r);
  const py = (v: number) => SH - SP.b - (v / y1) * (SH - SP.t - SP.b);
  const at = (e: PointerEvent<SVGSVGElement>): [number, number] => {
    const b = svg.current!.getBoundingClientRect();
    return [((e.clientX - b.left) * SW) / (b.width || SW), ((e.clientY - b.top) * SH) / (b.height || SH)];
  };
  const up = () => {
    if (!drag) return;
    const [[ax, ay]] = drag.pts;
    const [bx, by] = drag.pts[drag.pts.length - 1];
    const box = (p: [number, number]) => p[0] >= Math.min(ax, bx) && p[0] <= Math.max(ax, bx) && p[1] >= Math.min(ay, by) && p[1] <= Math.max(ay, by);
    const moved = drag.pts.some(([x, yy]) => Math.hypot(x - ax, yy - ay) > 4);
    if (moved) {
      const hit = pts.filter((p) => (drag.lasso ? inside([px(p.mae), py(p.mfe)], drag.pts) : box([px(p.mae), py(p.mfe)])));
      if (hit.length) pick(id, `${hit.length} ${hit.length === 1 ? "point" : "points"} in Excursions`, hit);
    } else {
      const near = pts.map((p) => [Math.hypot(px(p.mae) - ax, py(p.mfe) - ay), p] as const).sort((p, q) => p[0] - q[0])[0];
      if (near && near[0] < 10) openPos(a, src, near[1]);
    }
    setDrag(null);
  };
  const ids = sel.from === id ? new Set(sel.ids) : null;
  // Keyboard: points in MAE order; arrows move, Enter opens, Space adds or removes one from the pick.
  const [fid, setFid] = useState<string | null>(null);
  const order = [...pts].sort((p, q) => p.mae - q.mae || p.mfe - q.mfe || p.id.localeCompare(q.id));
  const k = order.findIndex((p) => p.id === fid);
  const focused = k >= 0 ? order[k] : null;
  const key = (e: KeyboardEvent<SVGSVGElement>) => {
    if (!order.length) return;
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") setFid(order[k < 0 ? 0 : Math.max(0, Math.min(order.length - 1, k + (e.key === "ArrowLeft" ? -1 : 1)))].id);
    else if (e.key === "Enter" && focused) openPos(a, src, focused);
    else if (e.key === " " && focused) {
      const now = new Set(ids ?? []);
      if (!now.delete(focused.id)) now.add(focused.id);
      const hit = order.filter((p) => now.has(p.id));
      if (hit.length) pick(id, `${hit.length} ${hit.length === 1 ? "point" : "points"} in Excursions`, hit);
      else selection.set({ ids: null, label: null, from: null });
    } else return;
    e.preventDefault();
  };
  const [xt, yt] = [ticks(x0, 0, 4), ticks(0, y1, 3)];
  return (
    <Panel a={a} chart={chart}>
      <div className="me-scatter">
        <svg
          ref={svg}
          viewBox={`0 0 ${SW} ${SH}`}
          role="application"
          tabIndex={pts.length ? 0 : undefined}
          aria-label={`Excursions of ${pts.length} closed positions, in order of worst point: arrows move, Space adds or removes a point, Enter opens it; Show as table lists each one`}
          onKeyDown={key}
          onBlur={() => setFid(null)}
          style={{ aspectRatio: `${SW} / ${SH}` }}
          onPointerDown={(e) => {
            if (e.button !== 0) return;
            e.currentTarget.setPointerCapture?.(e.pointerId);
            setDrag({ lasso: e.shiftKey, pts: [at(e)] });
          }}
          onPointerMove={(e) => drag && setDrag({ ...drag, pts: drag.lasso ? [...drag.pts, at(e)] : [drag.pts[0], at(e)] })}
          onPointerUp={up}
        >
          <line className="kit-rule" x1={SP.l} x2={SW - SP.r} y1={py(0)} y2={py(0)} />
          <line className="kit-rule" x1={px(0)} x2={px(0)} y1={SP.t} y2={SH - SP.b} />
          {pts.map((p) => (
            <circle key={p.id} data-id={p.id} className={`me-pt${p.r > 0 ? "" : " hollow"}${ids && !ids.has(p.id) ? " dim" : ""}${p === focused ? " focus" : ""}`} cx={px(p.mae)} cy={py(p.mfe)} r={4} />
          ))}
          {drag && drag.pts.length > 1 &&
            (drag.lasso ? (
              <path className="me-brush" d={`M${drag.pts.map((p) => p.join(",")).join("L")}Z`} />
            ) : (
              <rect
                className="me-brush"
                x={Math.min(drag.pts[0][0], drag.pts[1][0])}
                y={Math.min(drag.pts[0][1], drag.pts[1][1])}
                width={Math.abs(drag.pts[1][0] - drag.pts[0][0])}
                height={Math.abs(drag.pts[1][1] - drag.pts[0][1])}
              />
            ))}
        </svg>
        <span className="sr-only" aria-live="polite">
          {focused ? `${focused.symbol} ${focused.id}: worst ${R(focused.mae)}, best ${R(focused.mfe)}, closed at ${R(focused.r)}${ids?.has(focused.id) ? ", selected" : ""}, ${k + 1} of ${order.length}` : ""}
        </span>
        {xt.map((v) => (
          <span key={`x${v}`} className="meta me-xt" style={{ left: `${(px(v) / SW) * 100}%` }}>
            {fmt(v, "r", 1)}
          </span>
        ))}
        {yt.map((v) => (
          <span key={`y${v}`} className="meta me-yt" style={{ top: `${(py(v) / SH) * 100}%` }}>
            {fmt(v, "r", 1)}
          </span>
        ))}
      </div>
      <p className="mk-legend meta">
        <span>
          <svg width="12" height="12" aria-hidden="true">
            <circle className="me-pt" cx="6" cy="6" r="4" />
          </svg>{" "}
          Closed above 0R
        </span>
        <span>
          <svg width="12" height="12" aria-hidden="true">
            <circle className="me-pt hollow" cx="6" cy="6" r="4" />
          </svg>{" "}
          Closed at or below 0R
        </span>
        <span>Across: worst point</span>
        <span>Up: best point</span>
      </p>
      <p className="meta">Drag a box or Shift-draw a loop to select points, or use arrows and Space. Click or Enter opens one.</p>
    </Panel>
  );
}

// ---------------------------------------------------------------- entry-time heatmap

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** Weekday and hour of the first entry in the view's zone, as the core buckets it. */
function slotOf(iso: string, tz: string): [string, number] {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", { timeZone: tz, weekday: "short", hour: "2-digit", hourCycle: "h23" }).formatToParts(new Date(toSec(iso) * 1000)).map((p) => [p.type, p.value]),
  );
  return [parts.weekday, Number(parts.hour)];
}
const hh = (h: number) => `${String(h).padStart(2, "0")}:00`;

function EntryTime({ a, src, ps, filtered, sel }: { a: Analysis; src: string; ps: Pos[]; filtered: boolean; sel: Sel }) {
  const id = "me.entry_time";
  const tz = a.tz ?? "America/New_York";
  const closed = ps.filter(isClosed);
  const cells = new Map<string, Closed[]>();
  const slots = closed.map((p) => slotOf(p.opened, tz));
  closed.forEach((p, i) => {
    const k = `${slots[i][0]} ${hh(slots[i][1])}`;
    cells.set(k, [...(cells.get(k) ?? []), p]);
  });
  const hours = slots.map(([, h]) => h);
  const cols = hours.length ? Array.from({ length: Math.max(...hours) - Math.min(...hours) + 1 }, (_, k) => hh(Math.min(...hours) + k)) : [];
  const rows = DAYS.filter((d, i) => i < 5 || slots.some(([w]) => w === d));
  const keys = [...cells.keys()];
  const series: Series = {
    id: "avg",
    label: "Mean R",
    unit: "r",
    precision: 2,
    src: srcKey(a),
    y: keys,
    v: keys.map((k) => expectancy({ name: k, ps: cells.get(k)! })),
    n: keys.map((k) => cells.get(k)!.length),
    asof: keys.map((k) => newest(cells.get(k)!)),
  };
  const chart = frame(a, id, "When you enter", "heatmap", closed.length, [series], "No closed positions in your journal yet.", filtered);
  const first = rows.flatMap((r, ri) => cols.map((c, ci) => (cells.has(`${r} ${c}`) ? `${ri}|${ci}` : null))).find(Boolean) ?? "";
  const rv = useRoving(first, a);
  return (
    <Panel a={a} chart={chart} aside={closed.length ? `${tz.replace(/^.*\//, "").replace(/_/g, " ")} time` : undefined}>
      <div className="mk-scroll">
        <div className="mk-grid" role="grid" aria-label="When you enter" onKeyDown={rv.key} style={{ gridTemplateColumns: `max-content repeat(${cols.length}, minmax(44px, 1fr))` }}>
          <div role="row" className="mk-tr">
            <span role="columnheader" className="mk-row" />
            {cols.map((c) => (
              <span key={c} role="columnheader" className="mk-col meta">
                {c}
              </span>
            ))}
          </div>
          {rows.map((r, ri) => (
            <div key={r} role="row" className="mk-tr">
              <span role="rowheader" className="mk-row">
                {r}
              </span>
              {cols.map((c, ci) => {
                const k = `${r} ${c}`;
                const rc = `${ri}|${ci}`;
                const cp = cells.get(k) ?? [];
                const n = cp.length;
                if (!n)
                  return (
                    <span key={c} role="gridcell" className="mk-cell" aria-label={`${k}: none`}>
                      <span className="word">none</span>
                    </span>
                  );
                const ok = n >= MIN_N;
                const e = expectancy({ name: k, ps: cp });
                const ag = age(newest(cp), a.as_of);
                const said = ok ? `${k}: mean ${R2(e)}, n ${n}` : `${k}: ${n} closed positions, under ${MIN_N}, no value shown`;
                const words = `entered ${k}`;
                return (
                  <button
                    key={c}
                    type="button"
                    role="gridcell"
                    data-rc={rc}
                    tabIndex={rc === rv.cur ? 0 : -1}
                    onFocus={() => rv.go(rc)}
                    className={`mk-cell${ok ? "" : " dashed"}`}
                    data-step={ok ? step(e, R_EDGES) : undefined}
                    aria-selected={picked(sel, id, words)}
                    title={`${said} · ${src} · ${ag}`}
                    aria-label={`${said}, ${src}, ${ag} old. Selects them in every chart.`}
                    onClick={() => pick(id, words, cp)}
                  >
                    <Ramp step={ok ? step(e, R_EDGES) : null} />
                    {ok ? <Value text={R2(e)} src={src} age={ag} /> : <span className="word">n {n}</span>}
                    {ok && <span className="n">n {n}</span>}
                  </button>
                );
              })}
            </div>
          ))}
        </div>
      </div>
    </Panel>
  );
}

// ---------------------------------------------------------------- core-only charts: calibration and ratings

/** A bucket's stated range: 60 with w 10 is 60–69%. */
const bucket = (s: Series, x: number) => ((s.w ?? 1) > 1 ? `${x}–${fmt(x + s.w! - 1, "pct", 0)}` : fmt(x, "pct", 0));
const shownOf = (s: Series) => (s.x ?? []).map((_, i) => i).filter((i) => (s.n?.[i] ?? 0) >= MIN_N && typeof s.v?.[i] === "number");

/**
 * Stated against held: posture calls as circles, and (once one is scored) Time Machine
 * forecasts of target before stop as squares, named in a text legend so the mark, not a colour,
 * tells them apart. A bucket under n 30 is hidden with its n. Not filtered by a selection.
 */
function Calibration({ a, chart }: { a: Analysis; chart: Chart }) {
  const posture = chart.series.find((s) => s.id !== "timemachine" && s.id !== "brier");
  const tm = chart.series.find((s) => s.id === "timemachine");
  const all = [posture, tm].filter((s): s is Series => !!s);
  const src = (s: Series, i: number) => pointSource(a, s, i);
  const ag = (s: Series, i: number) => pointAge(a, s, i);
  const P = (v: number) => 8 + (v / 100) * 184;
  const said = all.map((s) => `${s.label}${tm ? (s === tm ? ", squares" : ", circles") : ""}: ${shownOf(s).length} of ${s.x?.length ?? 0} buckets shown`).join("; ");
  return (
    <div className="me-cal">
      <svg viewBox="0 0 200 200" role="img" aria-label={`${chart.title}: ${said}; each needs n ${MIN_N}`}>
        <line className="kit-rule" x1={P(0)} y1={200 - P(0)} x2={P(100)} y2={200 - P(100)} />
        {posture && shownOf(posture).map((i) => <circle key={`p${i}`} className="me-pt" cx={P(posture.x![i])} cy={200 - P(posture.v![i] as number)} r={4.5} />)}
        {tm && shownOf(tm).map((i) => <rect key={`t${i}`} className="me-pt hollow" x={P(tm.x![i]) - 4} y={200 - P(tm.v![i] as number) - 4} width={8} height={8} />)}
      </svg>
      <div>
        {tm && (
          <p className="mk-legend meta">
            <span>
              <svg width="12" height="12" aria-hidden="true">
                <circle className="me-pt" cx="6" cy="6" r="4" />
              </svg>{" "}
              {posture?.label ?? "posture calls"}
            </span>
            <span>
              <svg width="12" height="12" aria-hidden="true">
                <rect className="me-pt hollow" x="2" y="2" width="8" height="8" />
              </svg>{" "}
              {tm.label}
            </span>
          </p>
        )}
        {all.map((s) => (
          <ul key={s.id} className="me-held" aria-label={tm ? s.label : undefined}>
            {(s.x ?? []).map((x, i) => {
              const n = s.n?.[i] ?? 0;
              return (
                <li key={x}>
                  <span>
                    <span className="meta">{tm ? (s === tm ? "Time Machine stated " : "posture stated ") : "stated "}</span>
                    <Value text={bucket(s, x)} src={src(s, i)} age={ag(s, i)} />
                  </span>{" "}
                  {shownOf(s).includes(i) ? (
                    <span>
                      <span className="meta">held </span>
                      <Value text={fmt(s.v![i] as number, "pct", s.precision ?? 0)} src={src(s, i)} age={ag(s, i)} className="strong" />
                    </span>
                  ) : (
                    <span className="meta">hidden, under {MIN_N}</span>
                  )}{" "}
                  <span className="meta">n {n}</span>
                </li>
              );
            })}
          </ul>
        ))}
        <p className="meta">Across is stated, up is held. Above the line, more held than stated.</p>
      </div>
    </div>
  );
}

/** Useful against Noise per watcher, from your ratings on P1 and P2 alerts. Under n 30, n only. */
function Ratings({ a, chart }: { a: Analysis; chart: Chart }) {
  const useful = chart.series.find((s) => s.id === "useful");
  const noise = chart.series.find((s) => s.id === "noise");
  if (!useful || !noise) return <p className="kit-blank">This chart kind isn't drawn yet; Show as table lists every value.</p>;
  const names = chart.y?.values ?? useful.y ?? [];
  return (
    <ul className="me-groups">
      {names.map((w) => {
        const i = (useful.y ?? names).indexOf(w);
        const j = (noise.y ?? names).indexOf(w);
        const u = Number(useful.v?.[i] ?? 0);
        const z = Number(noise.v?.[j] ?? 0);
        const n = useful.n?.[i] ?? u + z;
        const src = a.sources[useful.srcs?.[i] || useful.src]?.label ?? useful.src;
        const at = Array.isArray(useful.asof) ? useful.asof[i] : null;
        const ag = at != null ? age(at, a.as_of) : (a.sources[useful.src]?.age ?? "");
        const share = n ? (100 * u) / n : 0;
        const ok = n >= MIN_N;
        return (
          <li key={w} className="me-group">
            <span className="me-name">{w}</span>
            <span
              className={`me-gbar share${ok ? "" : " dashed"}`}
              title={ok ? `${w}: ${fmt(share, "pct", 0)} useful, n ${n} · ${src} · ${ag}` : `${w}: ${n} ratings, under ${MIN_N}, no value shown · ${src} · ${ag}`}
            >
              {ok && <span className="me-fill" style={{ width: `${share}%` }} />}
            </span>
            {ok ? (
              <span className="me-val">
                <span>
                  <Value text={fmt(share, "pct", 0)} src={src} age={ag} className="strong" /> <span className="meta">useful</span>
                </span>{" "}
                <span>
                  <Value text={String(u)} src={src} age={ag} /> <span className="meta">useful, </span>
                  <Value text={String(z)} src={src} age={ag} /> <span className="meta">noise</span>
                </span>{" "}
                <span className="meta">n {n}</span>
              </span>
            ) : (
              <Few n={n} />
            )}
          </li>
        );
      })}
    </ul>
  );
}

// ---------------------------------------------------------------- journal list

function JournalList({ a, src, ps, total }: { a: Analysis; src: string; ps: Pos[]; total: number }) {
  const rows = [...ps].sort((p, q) => toSec(q.opened) - toSec(p.opened));
  return (
    <section className="me-journal">
      <h2 className="section-title">
        Journal {total > 0 && <span className="n">{rows.length}</span>}
        {total > 0 && <span className="sub">{rows.length === total ? "Newest first." : `Of ${total} positions, newest first.`}</span>}
      </h2>
      {!rows.length ? (
        <p className="kit-blank">{total ? "None of the selected positions." : "No positions yet."}</p>
      ) : (
        <ul>
          {rows.map((p) => {
            const ag = age(p.asof, a.as_of);
            return (
              <li key={p.id} className="me-pos" data-id={p.id}>
                <Button className="ticker open" onPress={() => openPos(a, src, p)} aria-label={`${p.symbol} ${p.id}, opens it in the inspector`}>
                  {p.symbol}
                </Button>
                {p.r !== null ? <Value text={R2(p.r)} src={src} age={ag} className={`strong me-r ${toneOf(R2(p.r))}`} /> : <span className="me-r">{p.state}</span>}
                <span>{p.setup ?? "not labelled"}</span>
                <span className="quiet-word">{p.regime}</span>
                <span className="quiet-word">{p.override && `override: ${p.override}`}</span>
                <span className="quiet-word">{when(p.opened, "day", a.tz)}</span>
                <span className="meta">
                  <span>
                    {[a.sources[p.how]?.label ?? src, a.sources[p.how] ? null : p.how].filter(Boolean).join(", ")} {ag}
                  </span>{" "}
                  <span>{p.id}</span>
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- the tab

const srcKey = (a: Analysis) => (a.sources.journal ? "journal" : (Object.keys(a.sources)[0] ?? "journal"));

/** Which positions a chart sees: the brushed range (closed inside it) and the picked positions, except its own pick. */
function useFiltered(all: Pos[], sel: Sel) {
  const ids = useMemo(() => (sel.ids ? new Set(sel.ids) : null), [sel.ids]);
  return useMemo(() => {
    const keep = (chart: string, range = true) =>
      all.filter((p) => {
        if (range && sel.range) {
          if (!p.closed) return false;
          const t = toSec(p.closed);
          if (t < sel.range[0] || t > sel.range[1]) return false;
        }
        return !ids || sel.from === chart || ids.has(p.id);
      });
    return keep;
  }, [all, sel.range, ids, sel.from]);
}

/**
 * Practice on replays of past sessions: one group, win rate and expectancy as the core worked
 * them out, n only under 30. Kept out of every chart above, the scorecard and calibration.
 */
function PracticeBars({ a, chart }: { a: Analysis; chart: Chart }) {
  const [win, exp] = ["win_rate", "expectancy"].map((id) => chart.series.find((s) => s.id === id));
  if (!win || !exp) return null;
  return (
    <ul className="me-groups">
      {(exp.y ?? []).map((name, i) => {
        const n = exp.n?.[i] ?? 0;
        const [e, w] = [exp.v?.[i], win.v?.[i]];
        const ok = n >= MIN_N && typeof e === "number" && typeof w === "number";
        const src = pointSource(a, exp, i);
        const ag = pointAge(a, exp, i);
        return (
          <li key={name} className="me-group">
            <span className="me-name">{name}</span>
            {ok ? <Came mean={signed(e, exp)} won={w} n={n} src={src} age={ag} /> : <Few n={n} />}
          </li>
        );
      })}
    </ul>
  );
}

/**
 * Analysis › Me: your journal as charts, from GET /analysis/me. A brushed stretch of the
 * equity curve, a histogram bin, a group bar, a heatmap cell or points boxed or lassoed in
 * Excursions filter every other chart and the journal list; Esc or the chip clears it.
 * Calibration and the alert ratings are not positions, so a selection never filters them.
 * Your R curve is yours: it stays in the app.
 */
export default function Me({ a }: { a: Analysis }) {
  const sel = useFilter();
  const all = useMemo(() => positions(a), [a]);
  const keep = useFiltered(all, sel);
  const src = a.sources[srcKey(a)]?.label ?? "your journal";
  const forEquity = useMemo(() => keep("me.equity", false), [keep]);
  const shown = keep("");
  const on = sel.range !== null || sel.ids !== null;
  const words = [sel.range && `closed ${when(sel.range[0], "day", a.tz)} to ${when(sel.range[1], "day", a.tz)}`, sel.label].filter(Boolean).join(" and ");
  const cal = a.charts?.find((c) => c.id === "me.calibration" || c.kind === "reliability");
  const ratings = a.charts?.find((c) => c.id === "me.ratings");
  const practice = a.charts?.find((c) => c.id === "me.practice");
  const clear = () => selection.set({ range: null, ids: null, label: null, from: null });
  const closed = all.filter(isClosed).length;
  const loose = closed ? "Not filtered by a selection." : undefined;
  return (
    <div className="me">
      <Banner text={a.banner} />
      {closed ? (
        <KeyFigures a={a} src={src} ps={shown} />
      ) : (
        <>
          <p className="finding">{all.length ? "No result in R yet." : "No closed positions yet."}</p>
          <p>{all.length ? `${all.length} closed. R needs a stop beyond the entry, and ${all.length === 1 ? "it had none" : "none of them had one"}.` : "Open a plan and press Took it when you fill."}</p>
        </>
      )}
      <p className="sr-only" aria-live="polite">
        {on ? `Showing ${shown.length} of ${all.length} positions: ${words}. Esc clears.` : ""}
      </p>
      <div className="me-now">
        {on ? (
          <Button className="me-chip" onPress={clear} aria-label={`Clear the selection: ${words}, ${shown.length} of ${all.length} positions`}>
            {`${words}, ${shown.length} of ${all.length}`} <span aria-hidden="true">✕</span>
          </Button>
        ) : (
          closed > 0 && <p>{`${all.length} closed position${all.length === 1 ? "" : "s"} in your journal${closed < all.length ? `, ${closed} with a result in R` : ""}. Select in any chart below and the others follow; Esc clears.`}</p>
        )}
      </div>
      <div className="mk-page">
        <Equity a={a} src={src} ps={forEquity} filtered={sel.ids !== null && sel.from !== "me.equity"} />
        <div className="me-column">
          <Histogram a={a} src={src} ps={keep("me.r_hist")} filtered={on && sel.from !== "me.r_hist"} sel={sel} />
          <Scatter a={a} src={src} ps={keep("me.mae_mfe")} filtered={on && sel.from !== "me.mae_mfe"} sel={sel} />
          {cal ? (
            <Panel a={a} chart={brief(cal)} aside={loose}>
              <Calibration a={a} chart={cal} />
            </Panel>
          ) : (
            <Panel a={a} chart={{ id: "me.calibration", title: "Calibration", kind: "reliability", state: "empty", state_text: "No posture calls scored yet.", n: 0, series: [] }}>
              {null}
            </Panel>
          )}
          {practice && (
            <Panel a={a} chart={brief(practice)} aside={loose}>
              <PracticeBars a={a} chart={practice} />
            </Panel>
          )}
        </div>
        <div className="me-column">
          <ByGroup a={a} src={src} ps={keep(sel.from && BY_IDS.includes(sel.from) ? sel.from : "me.setups")} filtered={on && !(sel.from && BY_IDS.includes(sel.from))} sel={sel} />
          <EntryTime a={a} src={src} ps={keep("me.entry_time")} filtered={on && sel.from !== "me.entry_time"} sel={sel} />
          <Overrides a={a} src={src} ps={keep("me.overrides")} filtered={on && sel.from !== "me.overrides"} sel={sel} />
          {ratings ? (
            <Panel a={a} chart={brief(ratings)} aside={loose}>
              <Ratings a={a} chart={ratings} />
            </Panel>
          ) : (
            <Panel a={a} chart={{ id: "me.ratings", title: "Alerts you rated", kind: "ratings", state: "empty", state_text: "No alerts rated yet: rate P1 and P2 alerts Useful or Noise on Today.", n: 0, series: [] }}>
              {null}
            </Panel>
          )}
        </div>
        <JournalList a={a} src={src} ps={shown} total={all.length} />
      </div>
    </div>
  );
}
