import { useEffect, useLayoutEffect, useState } from "react";
import { createPortal } from "react-dom";
import { ConnectMoomoo } from "./ConnectMoomoo";
import { useLook } from "./look";
import { firstOpen } from "./motion";
import { BlindBanner, StaleService, useStaleService } from "./today/banners";
import { Disclaimer, type OpenPlan } from "./today/parts";
import { TodayApproach } from "./today/TodayApproach";
import { TodayGauge } from "./today/TodayGauge";
import type { TodayModel } from "./useToday";

export { spoken } from "./kit/format";
export { Ring } from "./kit/Ring";
export { BlindBanner } from "./today/banners";
export { AlertRow, Disclaimer, DISCLAIMER, FLIP_MS, PlanRow, Verdict } from "./today/parts";

/** Today's sections reveal in a stagger the first time it opens each New York day. */
function useFirstOpen(ready: boolean) {
  const [on, set] = useState(false);
  useLayoutEffect(() => {
    if (ready && firstOpen()) set(true);
  }, [ready]);
  useEffect(() => {
    if (!on) return;
    const t = setTimeout(() => set(false), 400);
    return () => clearTimeout(t);
  }, [on]);
  return on;
}

/** Today in the look you chose: the logic, the banners and the announcements here, the
 *  arrangement in today/TodayGauge.tsx and today/TodayApproach.tsx, from today/parts.tsx. */
export function Today({ model, onPlan }: { model: TodayModel | null; onPlan?: OpenPlan }) {
  // The newest P0, without its age, so the alert speaks only when a new one arrives.
  const p0 = model?.needs_you.find((n) => n.glyph === "◉");
  const look = useLook();
  const reveal = useFirstOpen(model !== null);
  const { stale, ...service } = useStaleService(model !== null);
  const Layout = look === "gauge" ? TodayGauge : TodayApproach;
  // A change of look remounts the layout, so what must outlive it is here: the table, and the
  // Connect moomoo card, drawn into `host`, which the look's own slot takes in.
  const [table, setTable] = useState(false);
  const [host] = useState(() => Object.assign(document.createElement("div"), { className: "slot" }));
  const status = (
    <>
      {model && model.mode.label !== "RUN" && (
        <p className="mode">
          <span aria-hidden="true">{model.mode.label === "FULL_STOP" ? "■ " : "‖ "}</span>
          {model.mode.words}
        </p>
      )}
      {stale && <StaleService {...service} />}
      {!(stale && service.busy) && <BlindBanner model={model} />}
    </>
  );
  return (
    <main className={`today today-${look}${reveal ? " reveal" : ""}`}>
      {model ? (
        <>
          <p role="alert" className="sr-only">
            {p0 ? `P0 · ${p0.text}` : ""}
          </p>
          <Layout model={model} onPlan={onPlan} status={status} table={table} setTable={setTable} connect={<div className="slot" ref={(el) => void el?.append(host)} />} />
          {!stale && createPortal(<ConnectMoomoo />, host)}
        </>
      ) : (
        <>
          {status}
          <Disclaimer />
        </>
      )}
    </main>
  );
}
