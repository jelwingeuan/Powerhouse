import { ChartFrame } from "../kit/ChartFrame";
import { stack } from "../kit/labels";
import { Overview } from "../kit/Overview";
import { TimeChart, yRoom } from "../kit/TimeChart";
import type { Analysis, Chart } from "../kit/types";
import { Disclaimer } from "../today/parts";
import { Actions, Facts, labelWidth, LevelLabels, MarkerList, Marks, Pills, PlanName, planOf, RuleChecks, ScaleRail, sourceOf, TriggerState, usePlanChart, type PlanLayoutProps, type Row } from "./parts";
import "./approach.css";

/** Plan detail in the approach look: for now the one arrangement both looks start from. */
export function PlanApproach({ id, a, row, back, status, timeMachine }: PlanLayoutProps) {
  return (
    <>
      {back}
      <header>
        <PlanName id={id}>
          <h1 className="label">
            <span>Your plan · {(a?.plan ? [a.plan.symbol, a.plan.side, a.plan.stage] : [row?.symbol, row?.side]).filter(Boolean).join(" · ") || id}</span>
            <span className="aside">{id}</span>
          </h1>
        </PlanName>
      </header>
      {status}
      {a?.plan && <Body a={a} row={row} />}
      {timeMachine}
      <Disclaimer />
    </>
  );
}

function Body({ a, row }: { a: Analysis; row: Row | null }) {
  const p = planOf(a);
  const { chart, invalidation } = p;
  return (
    <>
      <header>
        <p className="meta">
          <Facts of={[`Written by you ${p.written}`, p.edited, p.expires && `expires ${p.expires}, then scored as “not taken”`, p.source]} />
        </p>
      </header>
      {chart ? (
        <ChartFrame analysis={a} chart={chart} aside="daily · your levels only" caption={<span>levels from {p.source}</span>}>
          <PriceChart a={a} chart={chart} row={row} />
          {invalidation && (
            <p className="meta">
              <Facts of={[`Invalidation: ${invalidation.text}`, "not drawn, it isn't a price", sourceOf(a, invalidation.src)]} />
            </p>
          )}
        </ChartFrame>
      ) : (
        <p className="kit-blank">No chart for this plan yet.</p>
      )}
      {chart?.state === "empty" && !!chart.markers?.length && (
        <section>
          <h2 className="label">
            Markers <span className="aside">no price to draw them on</span>
          </h2>
          <MarkerList a={a} markers={chart.markers} />
        </section>
      )}
      <section>
        <h2 className="label">
          Rule check <span className="aside">from your journal · code only</span>
        </h2>
        <RuleChecks a={a} />
      </section>
      {a.desk && (
        <section className="plan-desk">
          <h2 className="label">
            Trigger <span className="aside">{[a.desk.trigger && `${a.desk.trigger.setup} · code only`, p.source].filter(Boolean).join(" · ")}</span>
          </h2>
          <TriggerState desk={a.desk} f={p.f} />
        </section>
      )}
      <section>
        <h2 className="label">
          Plan text · not an order <span className="aside">{p.source}</span>
        </h2>
        <pre className="plantext">{p.text}</pre>
        <Actions a={a} />
      </section>
      {p.plan.thesis && (
        <section>
          <h2 className="label">
            Your thesis <span className="aside">{p.source}</span>
          </h2>
          <p className="thesis">{p.plan.thesis}</p>
        </section>
      )}
    </>
  );
}

const HEIGHT = 300;
const RIGHT = 250; // y labels, then the rail and its labels on the same price scale; long prices take more

function PriceChart({ a, chart, row }: { a: Analysis; chart: Chart; row: Row | null }) {
  const c = usePlanChart(a, chart, row, HEIGHT);
  const labels = stack(c.labels, c.plot);
  // Right of the plot: the y labels, the rail, then its labels, each clear of the one before.
  const railAt = Math.max(72, yRoom(chart, c.domain) + 10);
  const labelsAt = railAt + 20;
  const right = Math.max(RIGHT, labelsAt + Math.max(...labels.map(labelWidth)));
  return (
    <div className="plan-plot">
      <TimeChart analysis={a} chart={chart} height={HEIGHT} y={c.domain} to={c.end} right={right} onPick={c.pick}>
        <Marks c={c} right={right} />
        <ScaleRail c={c} left={railAt} />
        <LevelLabels labels={labels} left={labelsAt} width={right - labelsAt} />
      </TimeChart>
      <Pills c={c} right={right} />
      <Overview xs={c.xs} ys={c.closes} full={c.full} right={right} label={`${c.plan.symbol} closes over the whole span. Drag to choose the range shown above.`} />
    </div>
  );
}
