import { range } from "d3-array";
import type { CSSProperties } from "react";
import { ChartFrame } from "../kit/ChartFrame";
import { fmt, spoken, toneOf } from "../kit/format";
import { stack } from "../kit/labels";
import { Overview } from "../kit/Overview";
import { Rail } from "../kit/Rail";
import { read } from "../kit/railmath";
import { Ring } from "../kit/Ring";
import { TimeChart } from "../kit/TimeChart";
import type { Analysis } from "../kit/types";
import { windows } from "../Shell";
import { Disclaimer } from "../today/parts";
import { Actions, daysOf, Figures, framed, Grid, Judged, Lanes, LevelNotes, noLine, notesOf, OnRecord, PlanName, planOf, priceNow, usePlanChart, useWindowHeight, wide, Words, type PlanLayoutProps, type PriceNow } from "./parts";
import "./gauge.css";

/** Plan detail in the gauge look: your rail across the page with the price on it, then the chart as
 *  wide as the rail (docs/design/ui-v3/mockup-a.html). */
export function PlanGauge({ id, a, row, gate, back, status, timeMachine }: PlanLayoutProps) {
  const now = a?.plan ? priceNow(a, row) : null;
  const side = now?.row ?? row;
  const long = side?.side !== "SHORT";
  return (
    <>
      <div className="bar">
        {back}
        {now && <Actions a={a!} />}
      </div>
      <header>
        <div>
          <PlanName id={id}>
            <h1>{side?.symbol ?? id}</h1>
          </PlanName>
          {side && <p>{`${long ? "Long" : "Short"}, ${side.target === null ? "stop" : "target"} ${long === (side.target === null) ? "below" : "above"}, plan ${id}`}</p>}
        </div>
        {now && <Figures a={a!} gate={gate} now={now} />}
      </header>
      {status}
      {now && <Body a={a!} now={now} row={row} gate={gate} timeMachine={timeMachine} />}
      <Disclaimer />
    </>
  );
}

function Body({ a, now, row, gate, timeMachine }: Pick<PlanLayoutProps, "row" | "gate" | "timeMachine"> & { a: Analysis; now: PriceNow }) {
  const { plan, chart, invalidation } = planOf(a);
  const bare = chart!.state === "empty"; // no bars, so no level is printed beside them: the smaller rail prints its own
  return (
    <>
      {bare ? <Rail row={now.row} scale="plan" blocked={!!gate} record={now.record} /> : <BigRail now={now} blocked={!!gate} />}
      {bare ? (
        <section>
          <h2 className="section-title">{chart!.title}</h2>
          <p className="nothing">
            <b>Nothing to draw yet.</b> Your levels stand. {noLine(chart!, plan.symbol)}
          </p>
        </section>
      ) : (
        <ChartFrame analysis={a} chart={framed(a, chart!)} explain={false} caption={invalidation && <span>{`Not on the chart, as it isn’t a price: your invalidation, “${invalidation.text}”`}</span>}>
          <PriceChart a={a} now={now} row={row} />
        </ChartFrame>
      )}
      <div className="below">
        <div>
          <Judged a={a} />
          {bare && <OnRecord a={a} />}
        </div>
        <Words a={a} />
      </div>
      {timeMachine}
    </>
  );
}

/** The px text takes at --body, which is a pixel more on Windows. */
const body = (text: string, bold = false) => wide(text, windows() ? 14 : 13, bold);

/** The rail across the page, the price on it with its age in words and its change, and what each step
 *  past your entry is worth: 1R is your risk, from your stop to your entry. */
function BigRail({ now, blocked }: { now: PriceNow; blocked: boolean }) {
  const { row, record, change } = now;
  const { source, age, ring } = row.price;
  const r = read(row);
  const old = (/^\d+[smhd]$/.test(age) ? `${spoken(age)} ago` : age) + (record ? ", not live" : "");
  const since = change && `since ${record ? change.day : change.day.split(" ")[0]}’s close`;
  const R = r.target === null ? 0 : (r.target - r.entry) / (r.entry - r.stop);
  const at = (k: number) => ((1 + k) / (1 + R)) * 100; // % of the rail, which is 1R to your entry and R more
  return (
    <div className="big-rail" style={R ? ({ "--reward": `", ${fmt(R, "r", Math.round(R * 10) % 10 ? 1 : 0)}"` } as CSSProperties) : undefined}>
      {range(R > 10 ? 1 : 0.5, R, R > 10 ? 1 : 0.5).map((k) => (
        <i key={k} className={k % 1 ? "half" : undefined} style={{ left: `${at(k)}%` }} aria-hidden="true" />
      ))}
      {/* Named where it is 100 px clear of the ends, so of the words there. */}
      {R > 1 && <span className="one" style={{ left: `${at(1)}%`, maxWidth: `calc((${Math.min(at(1), 100 - at(1))}% - 100px) * 999)` }} aria-hidden="true">1R</span>}
      <Rail
        row={row}
        scale="plan"
        size="l"
        blocked={blocked}
        record={record}
        aside={
          r.v === null
            ? undefined
            : {
                width: Math.max(body(`${source} ${old}`) + 20, change ? body(`${change.text} ${since}`, true) : 0),
                node: (
                  <span className="since">
                    <span>
                      {source} <Ring fill={ring} /> {old}
                    </span>
                    {change && (
                      <span>
                        <b className={`move ${toneOf(change.text)}`}>{change.text}</b> {since}
                      </span>
                    )}
                  </span>
                ),
              }
        }
      />
    </div>
  );
}

const NOTES = 16; // px from the plot's right edge to the figures beside it
const LANE = 64; // px at the page's right edge for a lane's name

/** The chart, with your levels and the price named at its right edge and the round prices between them. */
function PriceChart({ a, now, row }: { a: Analysis; now: PriceNow; row: PlanLayoutProps["row"] }) {
  const chart = a.charts![0];
  const height = Math.min(900, Math.max(340, useWindowHeight() - 412)); // so the lanes under it end above the fold
  const c = usePlanChart(a, chart, row, height);
  // The rail and the figures above have the distance, so the price is itself here.
  const says = notesOf(c, now).flatMap((n) => (n.at === null ? [] : [{ ...n, y: n.at, ...(n.key === "last" && { text: now.row.price.text, word: now.record ? "Last close" : "Last price" }) }]));
  // On one line each, or on two in a narrow window, where the plot needs the width (a resize renders this: `c` follows the plot's).
  const two = innerWidth < 1200;
  const notes = stack(says.map((n) => ({ ...n, h: two ? 44 : 22 })), c.plot);
  const right = NOTES + Math.max(...notes.map((n) => (two ? Math.max(body(n.text, true), body(n.word)) : body(n.text, true) + 8 + body(n.word))));
  const price = notes.find((n) => n.key === "last");
  const from = c.x(c.lastBar);
  return (
    <div className={`plan-plot${two ? " two" : ""}`} style={{ "--right": `${right}px` } as CSSProperties}>
      <TimeChart analysis={a} chart={chart} height={height} y={c.domain} to={c.end} xAxis={false} right={right} onPick={c.pick}>
        <Grid c={{ ...c, ticks: c.ticks.filter((t) => notes.every((n) => Math.abs(n.y - t.y) >= n.h / 2 + 10)) }} />
        {price && from <= 100 && <div className={`plan-reach${now.record ? " record" : price.critical ? " breached" : ""}`} style={{ top: price.at!, left: `${Math.max(0, from)}%` }}>{from >= 0 && <i />}</div>}
        <LevelNotes notes={notes} left={NOTES} />
        {daysOf(c).map((d) => (
          <span key={d.t} className="plan-day" style={{ left: d.left }}>
            <i style={{ left: d.x - d.left }} />
            {d.text}
          </span>
        ))}
      </TimeChart>
      <div style={{ marginRight: LANE }}>
        <Lanes c={c} right={right - LANE} />
      </div>
      {c.closes.length > 1 && <Overview xs={c.xs} ys={c.closes} full={c.full} right={right} label={`${c.plan.symbol} closes over the whole span. Drag to choose the range shown above.`} />}
    </div>
  );
}
