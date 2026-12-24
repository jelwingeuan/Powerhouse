import type { CSSProperties } from "react";
import { Rail, RailScale } from "../kit/Rail";
import { dialOf, read } from "../kit/railmath";
import { Blocked, Disclaimer, NoPlans, PlanItem, PlanLink, WritePlan } from "../today/parts";
import { blockedPlans } from "../today/words";
import type { PlansLayoutProps } from "./parts";
import "../today/approach.css";
import "./plans.css";

/** Your plans in the approach look: Today's lanes and their css at the page's full width, all on one
 *  dial, with room to say what blocks a plan. */
export function PlansApproach({ model, onOpen }: PlansLayoutProps) {
  const plans = model?.closest ?? [];
  const blocked = model ? blockedPlans(model) : new Map<string, never>();
  const dial = dialOf(plans);
  return (
    <div className="today-approach">
      <div className="board">
        <section className="closest">
          <div className="section-head">
            <h1 className="section-title">
              Your plans {model && <span className="n">{plans.length}</span>}
              {plans.length > 0 && <span className="sub">Nearest first, by percent of price.</span>}
            </h1>
            {plans.length > 0 && <WritePlan />}
          </div>
          {!model && <p className="kit-blank">Your plans show here once the background service answers.</p>}
          {plans.length > 0 && (
            <div className="lanes" style={{ "--entry": dial.stop / (dial.stop + dial.target), "--plans": plans.length } as CSSProperties}>
              <div className="scale" aria-hidden="true">
                <span>Distance</span>
                <RailScale dial={dial} />
              </div>
              <ul>
                {plans.map((p) => {
                  const r = read(p);
                  const gate = blocked.get(p.plan_id);
                  return (
                    <PlanItem key={p.plan_id} plan={p} className={`near${r.v === null ? " unpriced" : ""}`}>
                      <div className="who">
                        <PlanLink plan={p} onOpen={(keyboard) => onOpen(p.plan_id, keyboard)} />
                        <p>{r.side}</p>
                        {gate && (
                          <>
                            <p className="gate">
                              <Blocked /> {gate.gate}
                            </p>
                            <p>{gate.what}</p>
                          </>
                        )}
                      </div>
                      <div className="far">
                        <b>{r.distance}</b>
                        <p>{r.detail}</p>
                        <p className="src meta" aria-hidden="true">
                          {p.price.source} <span className="age">{p.price.age}</span>
                        </p>
                      </div>
                      <Rail row={p} scale="approach" dial={dial} blocked={!!gate} />
                    </PlanItem>
                  );
                })}
              </ul>
            </div>
          )}
          {model && !plans.length && <NoPlans model={model} />}
        </section>
        <Disclaimer />
      </div>
    </div>
  );
}
