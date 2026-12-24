import { ticks } from "d3-array";
import type { CSSProperties } from "react";
import { ChartFrame } from "../kit/ChartFrame";
import { Overview } from "../kit/Overview";
import { Rail } from "../kit/Rail";
import { read } from "../kit/railmath";
import { PAD, TimeChart } from "../kit/TimeChart";
import type { Analysis } from "../kit/types";
import type { Need } from "../today/words";
import { Disclaimer } from "../today/parts";
import { Actions, daysOf, Figures, framed, Grid, Lanes, LevelNotes, MarkerList, notesOf, PlanName, planOf, priceNow, RuleChecks, Since, TriggerState, usePlanChart, useWindowHeight, wide, type PlanLayoutProps, type PriceNow } from "./parts";
import "./approach.css";

/** Plan detail in the approach look: the chart is the page, and your rail is its price axis
 *  (docs/design/ui-v3/mockup-b.html). */
export function PlanApproach({ id, a, row, gate, back, status, timeMachine }: PlanLayoutProps) {
  const now = a?.plan ? priceNow(a, row) : null;
  const side = now?.row ?? row;
  const r = now && read(now.row);
  return (
    <>
      <div className="bar">
        {back}
        {a?.plan && <Actions a={a} />}
      </div>
      <header>
        <div>
          <PlanName id={id}>
            <h1 className="section-title">
              <span>{side?.symbol ?? id}</span>
              {side && <span className="sub">{[side.side === "SHORT" ? "Short, stop above" : "Long", a?.plan?.stage].filter(Boolean).join(", ")}</span>}
              {side && <span className="sub">{id}</span>}
            </h1>
          </PlanName>
          {now && (
            <div className="now">
              <b className={r!.v === null ? "price none" : "price"}>{r!.price}</b>
              <Since now={now} />
            </div>
          )}
        </div>
        {a?.plan && <Figures a={a} gate={gate} />}
      </header>
      {status}
      {now ? <Body a={a!} now={now} row={row} gate={gate} timeMachine={timeMachine} /> : <Disclaimer />}
    </>
  );
}

type BodyProps = { a: Analysis; now: PriceNow; row: PlanLayoutProps["row"]; gate?: Need };

function Body({ a, timeMachine, ...rest }: BodyProps & Pick<PlanLayoutProps, "timeMachine">) {
  const { plan, chart, invalidation, written, edited, expires, text, f } = planOf(a);
  const bare = chart!.state === "empty"; // no bars: your levels and the rail still stand
  const instrument = <Instrument a={a} {...rest} />;
  const yours = (
    <p className="src meta">
      {a.sources.plan.label} <span className="age">{a.sources.plan.age}</span>
    </p>
  );
  return (
    <>
      <div className="plan-chart">
        <Disclaimer />
        {bare ? (
          <section className="kit-frame">
            <h2 className="label">{chart!.title}</h2>
            {instrument}
          </section>
        ) : (
          <ChartFrame analysis={a} chart={framed(a, chart!)} explain={false} caption={invalidation && <span>{`Not on the chart, as it isn’t a price: your invalidation, “${invalidation.text}”`}</span>}>
            {instrument}
          </ChartFrame>
        )}
      </div>
      <div className="below">
        <div>
          <section>
            <h2 className="section-title">Rule checks</h2>
            <RuleChecks a={a} />
          </section>
          {a.desk && (
            <section className="plan-desk">
              <h2 className="section-title">
                Trigger {a.desk.trigger && <span className="sub">{a.desk.trigger.setup} rule, judged by code</span>}
              </h2>
              <TriggerState desk={a.desk} f={f} />
            </section>
          )}
          {timeMachine}
          {bare && !!chart!.markers?.length && (
            <section>
              <h2 className="section-title">
                On your record <span className="sub">No price to draw them on yet.</span>
              </h2>
              <MarkerList a={a} markers={chart!.markers} />
            </section>
          )}
        </div>
        <div>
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
        </div>
      </div>
    </>
  );
}

const RAIL = 8; // px from the plot's right edge to the rail's middle, which is 18 px into its box
const NOTES = 38; // px from the plot's right edge to the notes: the rail, its ticks and the leads

/** The chart, and the rail standing at its right edge as its price axis, with the price riding on it. */
function Instrument({ a, now, row, gate }: BodyProps) {
  const chart = a.charts![0];
  const height = Math.min(900, Math.max(360, useWindowHeight() - 330)); // so the whole of it ends above the fold
  const c = usePlanChart(a, chart, row, chart.state === "empty" ? 392 : height);
  const notes = notesOf(c, now);
  const left = Math.max(56, 16 + Math.max(...c.ticks.map((t) => wide(t.text))));
  const right = NOTES + Math.max(176, ...notes.map((n) => Math.max(wide(n.text, n.key === "last" ? 20 : 15, true), wide(n.word))));
  const price = notes.find((n) => n.key === "last");
  const [top, end] = ["target", "stop"].map((k) => notes.find((n) => n.key === k)?.at ?? 0).sort((p, q) => p - q);
  const from = c.x(c.lastBar);
  const { where } = read(now.row);
  const over = (
    <>
      <Grid c={c} />
      {price && from <= 100 && <div className={`plan-reach ${now.record ? "record" : where === "stop" ? "breached" : where}`} style={{ top: price.at!, left: `${Math.max(0, from)}%` }} />}
      <svg className="plan-ticks" aria-hidden="true">
        {ticks(...c.domain, 20).map(c.y).filter((y) => y > top + 4 && y < end - 4).map((y) => <path key={y} d={`M0 ${y}h${c.ticks.some((t) => t.y === y) ? 6 : 3}`} />)}
      </svg>
      <div className="plan-axis" style={{ left: `calc(100% + ${RAIL - 18}px)` }}>
        <Rail row={now.row} scale="approach" orientation="vertical" y={c.y} height={c.plot} blocked={!!gate} record={now.record} />
      </div>
      <LevelNotes notes={notes} left={NOTES} />
    </>
  );
  if (!c.xs.length) {
    const edges = [...c.lines.map((l) => l.value!), c.zone!.lo!, c.zone!.hi!].map(c.y).sort((p, q) => p - q);
    const [, gap] = edges.slice(1).map((y, i) => [y - edges[i], (y + edges[i]) / 2]).reduce((p, q) => (q[0] > p[0] ? q : p)); // the widest, for the words
    return (
      <div ref={c.box} className="plan-still" style={{ height: c.plot, margin: `${PAD.top}px ${right}px 0 ${left}px`, "--left": `${left}px` } as CSSProperties}>
        {over}
        <div className="nothing" style={{ top: gap }}>
          <p className="kit-blank">Nothing to draw yet</p>
          <p>Your levels stand. {chart.state_text === "no price source" ? `The line needs a price source that has ${c.plan.symbol}: Health lists yours.` : "The line starts with the first day on your tape."}</p>
        </div>
      </div>
    );
  }
  return (
    <div className="plan-plot" style={{ marginLeft: left, "--left": `${left}px` } as CSSProperties}>
      <TimeChart analysis={a} chart={chart} height={height} y={c.domain} to={c.end} xAxis={false} right={right} onPick={c.pick}>
        {over}
        {daysOf(c).map((d) => (
          <span key={d.text} className="plan-day" style={{ left: d.left }}>
            <i style={{ left: d.x - d.left }} />
            {d.text}
          </span>
        ))}
      </TimeChart>
      <Lanes c={c} right={right} />
      {c.closes.length > 1 && <Overview xs={c.xs} ys={c.closes} full={c.full} right={right} label={`${c.plan.symbol} closes over the whole span. Drag to choose the range shown above.`} />}
    </div>
  );
}
