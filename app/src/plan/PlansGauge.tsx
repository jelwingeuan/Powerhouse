import { Rail } from "../kit/Rail";
import { read } from "../kit/railmath";
import { Blocked, Disclaimer, NoPlans, PlanItem, PlanLink, WritePlan } from "../today/parts";
import { blockedPlans } from "../today/words";
import type { PlansLayoutProps } from "./parts";
import "../today/gauge.css";
import "./gauge.css";

/** Your plans in the gauge look: Today's rows and their css, with room to say what blocks a plan. */
export function PlansGauge({ model, onOpen }: PlansLayoutProps) {
  const plans = model?.closest ?? [];
  const blocked = model ? blockedPlans(model) : new Map<string, never>();
  return (
    <div className="today today-gauge">
      <div className="section-head">
        <h1 className="section-title">
          Your plans {model && <span className="n">{plans.length}</span>}
          {plans.length > 0 && <span className="sub">Nearest first, by percent of price.</span>}
        </h1>
        {plans.length > 0 && <WritePlan />}
      </div>
      {!model && <p className="kit-blank">Your plans show here once the background service answers.</p>}
      {plans.length > 0 && (
        <ul className="rows">
          {plans.map((p) => {
            const r = read(p);
            const gate = blocked.get(p.plan_id);
            return (
              <PlanItem key={p.plan_id} plan={p} className="near">
                <div className="who">
                  <PlanLink plan={p} onOpen={(keyboard) => onOpen(p.plan_id, keyboard)} />
                  {gate && <Blocked />}
                  <p>{r.side}</p>
                  {gate && (
                    <p>
                      {gate.gate}: {gate.what}
                    </p>
                  )}
                </div>
                <Rail row={p} scale="plan" blocked={!!gate} />
                <div className={r.v === null ? "dist none" : "dist"}>
                  <b>{r.distance}</b>
                  <p>{r.detail}</p>
                </div>
              </PlanItem>
            );
          })}
        </ul>
      )}
      {model && !plans.length && <NoPlans model={model} />}
      <Disclaimer />
    </div>
  );
}
