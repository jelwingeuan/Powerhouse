import { useEffect, useState } from "react";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { Button } from "react-aria-components";
import { openMain, quit, safer } from "./core";
import { read, dialOf } from "./kit/railmath";
import { Rail } from "./kit/Rail";
import { Ring } from "./kit/Ring";
import { useLook } from "./look";
import { ServiceLine } from "./today/banners";
import { Item, Mark, NeedAction, PlanItem, PlanLink, Source } from "./today/parts";
import { needOf } from "./today/words";
import { linkOf, type Link, type TodayModel } from "./useToday";

/**
 * The menu-bar panel (Mac) and tray flyout (Windows): the core's flyout rows, then Open,
 * Full Stop and Quit. Status only, so no disclaimer. Full Stop is one action; leaving it
 * happens only in the re-arm sheet.
 */
export function Flyout({ model, link = linkOf(model) }: { model: TodayModel | null; link?: Link }) {
  const [why, setWhy] = useState<string | null>(null);
  const f = model?.flyout;
  const p0 = f?.p0 && needOf({ ...f.p0, ack: true }); // the panel's P0 is always an open alert
  const scale = useLook() === "gauge" ? "plan" : "approach";
  const dial = dialOf(f?.closest ?? []);
  useEffect(() => {
    // A menu closes on Escape, as well as on a click outside (flyout.rs).
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") void getCurrentWindow().hide();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  const fullStop = () => {
    setWhy(null);
    safer("FULL_STOP").catch((e) => setWhy(`Full Stop failed: ${e}`));
  };
  return (
    <main className={`flyout${link.state === "held" ? " held" : ""}`}>
      <ServiceLine model={model} link={link} main={false} />
      {f && (
        <>
          <header>
            <h1>{f.verdict}</h1>
            <p>
              <span>{link.state === "held" ? "Waiting" : f.mode}</span> <span>{f.ai}</span>
            </p>
          </header>
          {p0 && (
            <ul>
              <Item of={p0} className="alert">
                <Mark of={p0} />
                <b>{p0.symbol}</b>
                <Source of={p0} />
                <p>{p0.what}</p>
                <NeedAction of={p0} />
              </Item>
            </ul>
          )}
          <div>
            <ul>
              {f.closest.map((p) => {
                const r = read(p);
                return (
                  <PlanItem key={p.plan_id} plan={p} className="row plan">
                    <PlanLink plan={p} />
                    <b className={r.v === null ? "hatch" : undefined}>{r.price}</b>
                    <Rail row={p} size="s" scale={scale} dial={dial} />
                    <span>{[r.distance, r.detail].filter(Boolean).join(", ")}</span>
                    <span className="from meta" aria-hidden="true">
                      {p.price.source} <Ring fill={p.price.ring} blind={p.price.blind} /> {p.price.age}
                    </span>
                  </PlanItem>
                );
              })}
            </ul>
            <dl>
              <dt>Since you last looked</dt>
              <dd>{f.since}</dd>
              <dt>Next</dt>
              <dd>{f.next_event ? `${f.next_event.text}, ${f.next_event.at}` : "None"}</dd>
            </dl>
          </div>
        </>
      )}
      <nav aria-label="Powerhouse">
        <Button className="item" onPress={() => openMain()}>
          Open Powerhouse
        </Button>
        <Button className="item" onPress={fullStop}>
          Full Stop
        </Button>
        <Button className="item" onPress={() => quit()}>
          Quit
        </Button>
      </nav>
      {why && (
        <p className="why" role="alert">
          {why}
        </p>
      )}
    </main>
  );
}
