import type { CSSProperties } from "react";
import { Rail, RailScale } from "../kit/Rail";
import { dialOf, read } from "../kit/railmath";
import { PostureBand } from "../PostureBand";
import { Blocked, Disclaimer, EventList, Item, Mark, NeedAction, NoPlans, PlanItem, PlanLink, PlansTable, Quiet, Rate, Section, Source, TableButton, Unread, Verdict, Watchlist, type LayoutProps } from "./parts";
import { blockedPlans, needOf, sinceOf, type Need, type Seen } from "./words";
import "./approach.css";

/** What happened and your rating of it, which the hidden Useful and Noise would only show on hover. */
const What = ({ of }: { of: Need | Seen }) => (
  <span>
    {of.what}
    {of.rating && `, marked ${of.rating}`}
  </span>
);

/** The approach look: one dial for every plan, centred on your entry, with what needs you beside it
 *  (docs/design/ui-v3/mockup-b.html). The panel comes before the dial in the page, so J, K and a
 *  screen reader meet it first. */
export function TodayApproach({ model, onPlan, status, connect, next, table, setTable }: LayoutProps) {
  const blocked = blockedPlans(model);
  const dial = dialOf(model.closest);
  const caughtUp = model.since.caught_up;
  return (
    <>
      <div className="top">
        {status}
        <div className={`posture${model.verdict.record ? " recorded" : ""}`}>
          <Verdict verdict={model.verdict} />
          <PostureBand today={model} />
        </div>
      </div>
      <div className="side-panel">
        <Quiet model={model} />
        {model.needs_you.length > 0 && (
          <Section title="Needs you" count={model.needs_you.length} className="needs">
            <ul>
              {model.needs_you.map(needOf).map((n) => (
                <Item key={n.id} of={n} className="need">
                  <Mark of={n} />
                  <div className="who">
                    <b>{n.symbol}</b>
                    {n.gate && <span>{n.gate}</span>}
                    <Rate of={n} />
                  </div>
                  {n.id !== next && <NeedAction of={n} onPlan={onPlan} />}
                  <div className="what">
                    <What of={n} />
                    <Source of={n} />
                  </div>
                </Item>
              ))}
            </ul>
          </Section>
        )}
        {model.events.length > 0 && (
          <Section title="Today">
            <EventList events={model.events} />
          </Section>
        )}
        {model.since.items.length > 0 && (
          <Section title="Since you last looked" count={model.since.items.length} sub={caughtUp ? undefined : "unread"}>
            <ul>
              {model.since.items.map(sinceOf).map((s) => (
                <Item key={s.id} of={s} className="seen">
                  <Unread read={caughtUp} />
                  <b>{s.symbol}</b>
                  <What of={s} />
                  <Source of={s} />
                  <Rate of={s} />
                </Item>
              ))}
            </ul>
            {caughtUp && <p className="caught">You're caught up.</p>}
          </Section>
        )}
        {connect}
      </div>
      <div className="board">
        {model.closest.length > 0 ? (
          <Section title="Closest to trigger" sub="Nearest first, by percent of price." action={<TableButton model={model} on={table} set={setTable} />} className="closest">
            {table ? (
              <PlansTable plans={model.closest} />
            ) : (
              <div className="lanes" style={{ "--entry": dial.stop / (dial.stop + dial.target), "--plans": model.closest.length } as CSSProperties}>
                <div className="scale" aria-hidden="true">
                  <span>Distance</span>
                  <RailScale dial={dial} />
                </div>
                <ul>
                  {model.closest.map((p) => {
                    const r = read(p);
                    return (
                      <PlanItem key={p.plan_id} plan={p} className={`near${r.v === null ? " unpriced" : ""}`}>
                        <div className="who">
                          <PlanLink plan={p} onOpen={onPlan && ((keyboard) => onPlan(p.plan_id, keyboard))} />
                          <p>{r.side}</p>
                          {blocked.has(p.plan_id) && <Blocked />}
                        </div>
                        <div className="far">
                          <b>{r.distance}</b>
                          <p>{r.detail}</p>
                          <p className="src meta" aria-hidden="true">
                            {p.price.source} <span className="age">{p.price.age}</span>
                          </p>
                        </div>
                        <Rail row={p} scale="approach" dial={dial} blocked={blocked.has(p.plan_id)} />
                      </PlanItem>
                    );
                  })}
                </ul>
              </div>
            )}
          </Section>
        ) : (
          <NoPlans model={model} next={next} />
        )}
        <Watchlist names={model.watch} />
        <Disclaimer />
      </div>
    </>
  );
}
