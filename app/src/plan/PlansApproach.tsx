import { Disclaimer, NoPlans, PlanRow, WritePlan } from "../today/parts";
import type { PlansLayoutProps } from "./parts";
import "./approach.css";

/** Your plans in the approach look: for now the one arrangement both looks start from. */
export function PlansApproach({ model, onOpen }: PlansLayoutProps) {
  const plans = model?.closest ?? [];
  return (
    <>
      <section>
        <h1 className="label">
          Your plans · {plans.length}
          <span className="aside">by distance · stop ├ entry ▒ ┤ target</span>
        </h1>
        {plans.length > 0 && <WritePlan />}
        {plans.length ? (
          <ul className="plans">
            {plans.map((p) => (
              <PlanRow key={p.plan_id} plan={p} onOpen={(keyboard) => onOpen(p.plan_id, keyboard)} />
            ))}
          </ul>
        ) : model ? (
          <NoPlans model={model} />
        ) : (
          <p className="kit-blank">Your plans show here once the background service answers.</p>
        )}
      </section>
      <Disclaimer />
    </>
  );
}
