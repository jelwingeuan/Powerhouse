import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Button } from "react-aria-components";
import { selection } from "./kit/selection";
import { useLook } from "./look";
import { TimeMachine, type PlanLayoutProps } from "./plan/parts";
import { PlanApproach } from "./plan/PlanApproach";
import { PlanGauge } from "./plan/PlanGauge";
import { useAnalysis } from "./usePosture";

/** A plan in the look you chose: the arrangement is in plan/PlanGauge.tsx and plan/PlanApproach.tsx, from plan/parts.tsx. */
export function Plan({ id, ...rest }: Omit<PlanLayoutProps, "id"> & { id?: string }) {
  const look = useLook();
  const Layout = look === "gauge" ? PlanGauge : PlanApproach;
  return (
    <main className={`today plan plan-${look}`}>
      <Layout id={id ?? rest.a?.plan?.id ?? ""} {...rest} />
    </main>
  );
}

/**
 * Plan detail (mockup B with A's inspector): the finding in one 17 pt line from the core,
 * the daily close with its ranges, your levels and the markers, nothing generated; then the
 * Rule check, the plan text and your thesis, as you wrote them.
 */
export default function PlanDetail({ id, row, asOf, onBack }: Pick<PlanLayoutProps, "row"> & { id: string; asOf: string; onBack: (keyboard: boolean) => void }) {
  // Your edited levels reach /today first; the plan text to copy must not lag behind them.
  const got = useAnalysis(`/analysis/plan/${encodeURIComponent(id)}`, asOf, row ? JSON.stringify([row.zone, row.stop, row.target]) : "");
  const a = got && "data" in got ? got.data : null;
  useEffect(() => () => selection.clear(), [id]); // one plan's zoom never carries to the next
  // A change of look remounts the layout. The focus lands on the link back when a plan opens, so it
  // is never lost in the move, but not again then; and a Time Machine that is running outlives it,
  // drawn into `host`, which the look's own slot takes in.
  const link = useRef<HTMLButtonElement>(null);
  useLayoutEffect(() => link.current?.focus(), []);
  const [host] = useState(() => Object.assign(document.createElement("div"), { className: "slot" }));
  const trigger = !!a?.desk?.trigger;
  return (
    <>
      <Plan
        id={id}
        a={a}
        row={row}
        back={
          <Button ref={link} className="kit-link" onPress={(e) => onBack(e.pointerType === "keyboard")}>
            ‹ Your plans
          </Button>
        }
        status={
          <>
            {!got && <p className="meta">Reading your plan {id}…</p>}
            {got && "error" in got && <p className="kit-blank">Plan {id} not read: {got.error}</p>}
          </>
        }
        timeMachine={trigger && <div className="slot" ref={(el) => void el?.append(host)} />}
      />
      {trigger && createPortal(<TimeMachine id={id} asOf={asOf} />, host)}
    </>
  );
}
