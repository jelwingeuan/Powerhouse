import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { ConnectMoomoo, connectGone } from "./ConnectMoomoo";
import { useLook } from "./look";
import { firstOpen } from "./motion";
import { Setup } from "./Setup";
import { EodSheet } from "./Sheets";
import { ServiceLine, StaleService, useStaleService } from "./today/banners";
import { Acks, Disclaimer, Eod, NextUp, type AckState, type OpenPlan } from "./today/parts";
import { TodayApproach } from "./today/TodayApproach";
import { TodayGauge } from "./today/TodayGauge";
import { nextOf } from "./today/words";
import { linkOf, type Link, type TodayModel } from "./useToday";

export { spoken } from "./kit/format";
export { Ring } from "./kit/Ring";
export { ServiceLine } from "./today/banners";
export { Disclaimer, DISCLAIMER, FLIP_MS, PlanRow, Verdict } from "./today/parts";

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

/** Where focus goes when what had it is gone: what next's button or its line, else what stands in for it. */
const TARGETS = [":is(.next-up, .next-card) button:not([disabled])", ".next-up", ".banner button", ".mode", "[data-item]"];

/** What next's button goes once it's done (acknowledged, answered, Not now): focus passes to the new line. If its
 *  item is only displaced, focus follows it to its row, never to a button for something you haven't read. */
function useKeptFocus(next: TodayModel["next"]) {
  const main = useRef<HTMLElement>(null);
  const had = useRef<{ el: HTMLElement; id?: string; line: boolean } | null>(null);
  useLayoutEffect(() => {
    if (!had.current || document.activeElement !== document.body) return;
    const { el, id, line } = had.current;
    const find = (t: string) => main.current?.querySelector<HTMLElement>(t);
    const waits = next?.some((n) => n.id === id);
    const home = waits && find(`[data-id="${id}"] .action:not([aria-pressed]), [data-plan="${id!.replace("plan:", "")}"] button`);
    const to = el.isConnected ? el : home || (line && !waits ? TARGETS : TARGETS.slice(1)).map(find).find(Boolean);
    to?.focus({ preventScroll: true });
  });
  return {
    ref: main,
    onFocus: ({ target: el }: { target: HTMLElement }) => {
      const at = el.closest<HTMLElement>(".next-up, .slot, .banner, .need, .no-plans");
      had.current = at && { el, id: at.dataset.id, line: el !== at && !!el.closest(".next-up, .next-card, .banner") };
    },
    onBlur: () => void (had.current = null), // React says nothing of a blur its own removal caused
  };
}

/** The end-of-day sheet and each acknowledge: kept above the row and what next, so they stay when a button moves
 *  between the two, and end with the model, as the rows do. */
function Doing({ model, children }: { model: TodayModel; children: ReactNode }) {
  const acks = useState<Record<string, AckState>>({});
  const [eod, setEod] = useState<{ id: string; open: boolean; said: string | null } | null>(null);
  const sheet = eod?.open && model.needs_you.find((n) => n.id === eod.id);
  return (
    <Acks value={acks}>
      <Eod value={{ said: (id) => (eod?.id === id ? eod.said : null), open: (id) => setEod({ id, open: true, said: null }) }}>
        {children}
        {sheet && <EodSheet row={sheet} onClose={() => setEod(null)} onDone={(said) => setEod({ id: sheet.id, open: false, said })} />}
      </Eod>
    </Acks>
  );
}

/** Today in the look you chose: the logic, the banners and the announcements here, the
 *  arrangement in today/TodayGauge.tsx and today/TodayApproach.tsx, from today/parts.tsx. */
export function Today({ model, link = linkOf(model), onPlan }: { model: TodayModel | null; link?: Link; onPlan?: OpenPlan }) {
  // The newest P0, without its age, so the alert speaks only when a new one arrives.
  const p0 = model?.needs_you.find((n) => n.glyph === "◉");
  const look = useLook();
  const reveal = useFirstOpen(model !== null);
  const { stale, ...service } = useStaleService(link.state === "live");
  const out = link.state === "out";
  const Layout = look === "gauge" ? TodayGauge : TodayApproach;
  // A change of look remounts the layout, so what must outlive it is here: the table, and the
  // Connect moomoo card, or what is still being set up once moomoo is allowed, drawn into
  // `host`, which the look's own slot takes in.
  const [table, setTable] = useState(false);
  const [host] = useState(() => Object.assign(document.createElement("div"), { className: "slot" }));
  // The same function each time, and only into a new place, so a render doesn't move the card and drop its focus.
  const [slot] = useState(() => <div className="slot" ref={(el) => void (el !== host.parentNode && el?.append(host))} />);
  const [watch] = useState(() => (heard: () => void) => {
    const seen = new MutationObserver(heard);
    seen.observe(host, { childList: true });
    return () => seen.disconnect();
  });
  const card = useSyncExternalStore(watch, () => host.hasChildNodes());
  // Until Connect moomoo knows whether it's wanted, its turn is kept: nothing else flashes by.
  const next = model ? nextOf(model, (id) => card || (id === "connect" && !stale && !connectGone())) : undefined;
  const carded = next?.id === "connect" || next?.id === "setup";
  const kept = useKeptFocus(model?.next);
  const status = (
    <>
      {model && model.mode.label !== "RUN" && (
        <p className="mode" tabIndex={-1}>
          <span aria-hidden="true">{model.mode.label === "FULL_STOP" ? "■ " : "‖ "}</span>
          {model.mode.words}
        </p>
      )}
      {stale && <StaleService {...service} out={out} />}
      {model && next && !carded && <NextUp key={next.id} item={next} model={model} onPlan={onPlan} />}
      {carded && card && (
        <section className="next-card" aria-label="What next">
          {slot}
        </section>
      )}
      {!(stale && (service.busy || out)) && <ServiceLine model={model} link={link} />}
    </>
  );
  const allowed = model?.setup?.steps.some((s) => s.id === "allowed" && s.state === "done");
  return (
    <main className={`today today-${look}${reveal ? " reveal" : ""}`} {...kept}>
      {model ? (
        <Doing model={model}>
          <p role="alert" className="sr-only">
            {p0 ? `P0 · ${p0.text}` : ""}
          </p>
          <Layout model={model} onPlan={onPlan} status={status} table={table} setTable={setTable} next={next?.id} connect={carded ? null : slot} />
          {!stale && createPortal(allowed ? <Setup model={model} /> : <ConnectMoomoo />, host)}
        </Doing>
      ) : (
        <>
          {status}
          <Disclaimer />
        </>
      )}
    </main>
  );
}
