import { lazy, useLayoutEffect, useRef, useState } from "react";
import { move } from "./motion";
import { Disclaimer, PlanRow } from "./Today";
import type { TodayModel } from "./useToday";

// Plan detail carries the time chart; it and uPlot load only when a plan opens. The Shell's
// Suspense holds the list until it is ready, so the row's ticker morphs into its header.
const PlanDetail = lazy(() => import("./PlanDetail"));

/**
 * Your plans: the plans /today lists, by distance, never confidence. A ticker opens Plan
 * detail. The groups (Near, Watching, Triggered...) and the watchlist come in a later step.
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
  const plans = model?.closest ?? [];
  if (open)
    return (
      <PlanDetail
        key={open}
        id={open}
        row={plans.find((p) => p.plan_id === open) ?? null}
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
  return (
    <main className="today" ref={list}>
      <section>
        <h1 className="label">
          Your plans · {plans.length}
          <span className="aside">by distance · stop ├ entry ▒ ┤ target</span>
        </h1>
        {plans.length ? (
          <ul className="plans">
            {plans.map((p) => (
              <PlanRow key={p.plan_id} plan={p} onOpen={(keyboard) => move(() => setOpen(p.plan_id), keyboard, "plan")} />
            ))}
          </ul>
        ) : (
          <p className="kit-blank">{model ? "No plans yet. Plans you write show here." : "No plans shown while the core can't be reached."}</p>
        )}
      </section>
      <Disclaimer />
    </main>
  );
}
