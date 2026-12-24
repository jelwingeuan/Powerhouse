import { useState, type ReactNode } from "react";
import { Button } from "react-aria-components";
import { fmt, toSec, when } from "./format";
import { pointAge, pointSource } from "./Provenance";
import { FLAG, type Analysis, type Chart, type Series, type When } from "./types";
import "./kit.css";

const FLAG_WORD: Record<number, string> = { [FLAG.stale]: "stale", [FLAG.blind]: "blind", [FLAG.noData]: "no data", [FLAG.expired]: "expired" };
export const MIN_N = 30;

/** A coefficient or an R carries its sign either way (+0.81, −0.22, +1.8R); other units sign only below zero. */
export function signed(v: number, s: Series): string {
  const text = fmt(v, s.unit, s.precision);
  return (s.unit === "coef" || s.unit === "r") && v > 0 && text !== fmt(0, s.unit, s.precision) ? `+${text}` : text;
}

/** Point i as text: a flag's word instead of its value, and a group under n 30 as hidden. */
export function valueText(s: Series, i: number): string {
  const n = s.n?.[i];
  if (n !== undefined && n < MIN_N) return `hidden · n ${n}`;
  const word = FLAG_WORD[s.flag?.[i] ?? 0];
  if (word) return word;
  const f = (v: number | null | undefined) => fmt(v, s.unit, s.precision);
  const v = s.c ? `${f(s.o?.[i])} / ${f(s.h?.[i])} / ${f(s.l?.[i])} / ${f(s.c[i])}` : s.v?.[i];
  const text = typeof v === "number" ? (s.c ? f(v) : signed(v, s)) : (v ?? "—");
  return n === undefined ? text : `${text} · n ${n}`;
}

type Row = { at: string; what: string; value: string; source: string; age: string; lo?: string; hi?: string; edge?: string };

/** A 95% interval end, at the core's 2 places, under n 30 never shown. */
const end = (s: Series, e: (number | null)[] | undefined, i: number) => ((s.n?.[i] ?? 0) < MIN_N || e?.[i] == null ? "—" : signed(e[i]!, { ...s, precision: 2 }));

/** One row per point and per marker. Source and Age are always there and can't be hidden. */
export function tableRows(a: Analysis, chart: Chart): Row[] {
  const at = (s: Series, i: number) =>
    s.t ? [when(s.t[i], chart.x?.kind, a.tz), s.y?.[i]].filter(Boolean).join(" · ") : [s.a?.[i] && `${s.a[i]} · ${s.b?.[i]}`, s.y?.[i], s.x?.[i]].filter((p) => p != null && p !== "").join(" · ");
  const points = chart.series.flatMap((s) =>
    Array.from({ length: (s.v ?? s.c ?? []).length }, (_, i) => ({
      at: at(s, i),
      what: s.label,
      value: valueText(s, i),
      source: pointSource(a, s, i),
      age: pointAge(a, s, i),
      ...(s.edge && { lo: end(s, s.lo, i), hi: end(s, s.hi, i), edge: s.edge[i] ? "yes" : "no" }),
    })),
  );
  const markers = (chart.markers ?? []).map((m) => ({
    at: when(m.t, chart.x?.kind, a.tz),
    what: m.kind,
    value: m.label,
    source: pointSource(a, m),
    age: pointAge(a, m),
  }));
  return [...points, ...markers];
}

export function ChartTable({ analysis, chart }: { analysis: Analysis; chart: Chart }) {
  const rows = tableRows(analysis, chart);
  const ci = rows.some((r) => r.edge); // the setup scorecard's interval and edge columns
  return (
    <table className="kit-table">
      <caption className="sr-only">{chart.table?.caption ?? chart.title}</caption>
      <thead>
        <tr>
          <th scope="col">When</th>
          <th scope="col">Series</th>
          <th scope="col" className="num">Value</th>
          <th scope="col">Source</th>
          <th scope="col">Age</th>
          {ci && (
            <>
              <th scope="col" className="num">95% low</th>
              <th scope="col" className="num">95% high</th>
              <th scope="col">Edge</th>
            </>
          )}
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>
            <td>{r.at}</td>
            <td>{r.what}</td>
            <td className="num">{r.value}</td>
            <td>{r.source}</td>
            <td>{r.age}</td>
            {ci && (
              <>
                <td className="num">{r.lo ?? ""}</td>
                <td className="num">{r.hi ?? ""}</td>
                <td>{r.edge ?? ""}</td>
              </>
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const STATE_WORD: Record<string, string> = { partial: "partial", stale: "stale", blind: "blind" };

/** The chart's sources ("your journal ◔ 1h"), which the headline and state text rest on, each with the age of
 *  its newest value here: the one the values print, never the age of the last fetch. */
function Sources({ a, chart }: { a: Analysis; chart: Chart }) {
  const newest = new Map<string, When | null>();
  for (const o of [...chart.series, ...(chart.markers ?? []).map((m) => ({ ...m, srcs: null }))])
    for (let i = 0; i < Math.max(1, o.srcs?.length ?? 0, Array.isArray(o.asof) ? o.asof.length : 0); i++) {
      const key = o.srcs?.[i] || o.src;
      const at = (Array.isArray(o.asof) ? o.asof[i] : o.asof) ?? null;
      const was = newest.get(key) ?? null;
      if (was === null || (at !== null && toSec(at) > toSec(was))) newest.set(key, at);
    }
  return (
    <span className="kit-sources">
      {[...newest].map(([k, asof]) => (
        <span key={k}>
          {a.sources[k]?.label ?? k} <span aria-hidden="true">◔ </span>
          {pointAge(a, { src: k, asof })}
        </span>
      ))}
    </span>
  );
}

/**
 * Every chart's frame: its label, the finding (17 pt), its state in words, the chart or its
 * table, and Explain this chart (AI off while there is no AI). An empty or hidden chart shows
 * only its state text, e.g. "not enough data".
 */
export function ChartFrame({
  analysis,
  chart,
  aside,
  caption,
  explain = true,
  children,
}: {
  analysis: Analysis;
  chart: Chart;
  aside?: string;
  caption?: ReactNode;
  explain?: boolean;
  children: ReactNode;
}) {
  const [asTable, setAsTable] = useState(false);
  const blank = chart.state === "empty" || chart.state === "hidden";
  const word = STATE_WORD[chart.state];
  return (
    <figure
      className="kit-frame"
      data-state={chart.state}
      onKeyDown={(e) => {
        if (blank || e.key.toLowerCase() !== "t" || e.metaKey || e.ctrlKey || e.altKey) return;
        e.preventDefault(); // T: show as table, and back
        setAsTable(!asTable);
      }}
    >
      <h2 className="label">
        {chart.title}
        {aside && <span className="aside">{aside}</span>}
      </h2>
      {chart.headline && <p className="kit-headline">{chart.headline}</p>}
      {blank ? (
        <p className="kit-blank">{chart.state_text || "no data"}</p>
      ) : (
        <>
          {(word || chart.state_text) && <p className="meta">{[word, chart.state_text].filter(Boolean).join(" · ")}</p>}
          {asTable ? <ChartTable analysis={analysis} chart={chart} /> : children}
        </>
      )}
      <figcaption className="kit-cap meta">
        <Sources a={analysis} chart={chart} />
        {!blank && caption}
        <span className="kit-acts">
          {!blank && (
            <Button className="kit-link" aria-label={`${asTable ? "Show as chart" : "Show as table"}, ${chart.title}`} onPress={() => setAsTable(!asTable)}>
              {asTable ? "Show as chart" : "Show as table"}
            </Button>
          )}
          {explain && (
            <>
              <Button className="kit-link" isDisabled>
                Explain this chart
              </Button>
              <span>AI off</span>
            </>
          )}
        </span>
      </figcaption>
    </figure>
  );
}
