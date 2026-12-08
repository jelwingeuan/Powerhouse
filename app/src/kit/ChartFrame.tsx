import { useState, type ReactNode } from "react";
import { Button } from "react-aria-components";
import { fmt, when } from "./format";
import { pointAge, pointSource } from "./Provenance";
import { FLAG, type Analysis, type Chart, type Series } from "./types";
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

type Row = { at: string; what: string; value: string; source: string; age: string };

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
        </tr>
      </thead>
      <tbody>
        {tableRows(analysis, chart).map((r, i) => (
          <tr key={i}>
            <td>{r.at}</td>
            <td>{r.what}</td>
            <td className="num">{r.value}</td>
            <td>{r.source}</td>
            <td>{r.age}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const STATE_WORD: Record<string, string> = { partial: "partial", stale: "stale", blind: "blind" };

/** The chart's sources and their ages ("your journal ◔ 1h"), which the headline and state text rest on. */
function Sources({ a, chart }: { a: Analysis; chart: Chart }) {
  const keys = new Set([...chart.series.flatMap((s) => s.srcs ?? [s.src]), ...(chart.markers ?? []).map((m) => m.src)]);
  return (
    <span className="kit-sources">
      {[...keys].map((k) => (
        <span key={k}>
          {a.sources[k]?.label ?? k} <span aria-hidden="true">◔ </span>
          {a.sources[k]?.age ?? a.sources[k]?.state}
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
            <Button className="kit-link" onPress={() => setAsTable(!asTable)}>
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
