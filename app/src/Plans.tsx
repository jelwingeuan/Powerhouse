import { lazy, Suspense, useState } from "react";
import { Disclaimer, PlanRow } from "./Today";
import type { TodayModel } from "./useToday";

// Plan detail carries the time chart; it and uPlot load only when a plan opens.
const PlanDetail = lazy(() => import("./PlanDetail"));

/**
 * Your plans: the plans /today lists, by distance, never confidence. A ticker opens Plan
 * detail. The groups (Near, Watching, Triggered...) and the watchlist come in a later step.
 */
export function Plans({ model, initial = null }: { model: TodayModel | null; initial?: string | null }) {
  const [open, setOpen] = useState<string | null>(initial); // initial: a plan chip in Analysis
  const plans = model?.closest ?? [];
  if (open)
    return (
      <Suspense fallback={<p className="meta pad">Reading your plan {open}…</p>}>
        <PlanDetail key={open} id={open} row={plans.find((p) => p.plan_id === open) ?? null} asOf={model?.as_of ?? ""} onBack={() => setOpen(null)} />
      </Suspense>
    );
  return (
    <main className="today">
      <section>
        <h1 className="label">
          Your plans · {plans.length}
          <span className="aside">by distance · stop ├ entry ▒ ┤ target</span>
        </h1>
        {plans.length ? (
          <ul>
            {plans.map((p) => (
              <PlanRow key={p.plan_id} plan={p} onOpen={() => setOpen(p.plan_id)} />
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
