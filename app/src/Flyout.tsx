import { useEffect, useState } from "react";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { Button } from "react-aria-components";
import { openMain, quit, safer } from "./core";
import { AlertRow, PlanRow, ServiceLine } from "./Today";
import { linkOf, type Link, type TodayModel } from "./useToday";

/**
 * The menu-bar panel (Mac) and tray flyout (Windows): the core's flyout rows, then Open,
 * Full Stop and Quit. Status only, so no disclaimer. Full Stop is one action; leaving it
 * happens only in the re-arm sheet.
 */
export function Flyout({ model, link = linkOf(model) }: { model: TodayModel | null; link?: Link }) {
  const [why, setWhy] = useState<string | null>(null);
  const f = model?.flyout;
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
            <p className="meta">{f.mode}</p>
          </header>
          {/* The panel's P0 is always an open alert. */}
          {f.p0 && (
            <ul>
              <AlertRow n={{ ...f.p0, ack: true }} />
            </ul>
          )}
          <div>
            <p className="row">Since you last looked · {f.since}</p>
            <ul>
              {f.closest.map((p) => (
                <PlanRow key={p.plan_id} plan={p} />
              ))}
            </ul>
            <p className="row">Next · {f.next_event ? `${f.next_event.text} · ${f.next_event.at}` : "none"}</p>
          </div>
        </>
      )}
      <nav aria-label="Powerhouse">
        {f && <p className="row meta">{f.ai}</p>}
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
        <p className="meta why" role="alert">
          {why}
        </p>
      )}
    </main>
  );
}
