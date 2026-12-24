import { lazy, useLayoutEffect, useRef, useState } from "react";
import { useLook } from "./look";
import { move } from "./motion";
import { PlansApproach } from "./plan/PlansApproach";
import { PlansGauge } from "./plan/PlansGauge";
import { blockedPlans } from "./today/words";
import type { TodayModel } from "./useToday";

// Plan detail carries the time chart; it and uPlot load only when a plan opens. The Shell's
// Suspense holds the list until it is ready, so the row's ticker morphs into its header.
const PlanDetail = lazy(() => import("./PlanDetail"));

/**
 * Your plans: the plans /today lists, by distance, never confidence. A ticker opens Plan
 * detail. The groups (Near, Watching, Triggered...) and the watchlist come in a later step.
 * The arrangement is the look's: plan/PlansGauge.tsx and plan/PlansApproach.tsx.
 */
export function Plans({ model, initial = null }: { model: TodayModel | null; initial?: string | null }) {
  const [open, setOpen] = useState<string | null>(initial); // initial: a plan chip in Analysis
  const [back, setBack] = useState<string | null>(null); // the plan just closed: its ticker takes the focus
  const list = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    if (!open && back) [...(list.current?.querySelectorAll<HTMLElement>(".ticker.open") ?? [])]
        .find((b) => b.getAttribute("aria-label")?.endsWith(`your plan ${back}`))
        ?.focus();
  }, [open, back]);
  const look = useLook();
  if (open)
    return (
      <PlanDetail
        key={open}
        id={open}
        row={model?.closest.find((p) => p.plan_id === open) ?? null}
        gate={model ? blockedPlans(model).get(open) : undefined}
        asOf={model?.as_of ?? ""}
        onBack={(keyboard) =>
          move(
            () => {
              setBack(open);
              setOpen(null);
            },
            keyboard,
            "plan",
          )
        }
      />
    );
  const Layout = look === "gauge" ? PlansGauge : PlansApproach;
  return (
    <main className={`today plans-${look}`} ref={list}>
      <Layout model={model} onOpen={(id, keyboard) => move(() => setOpen(id), keyboard, "plan")} />
    </main>
  );
}
