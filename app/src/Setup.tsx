import { useEffect, useState } from "react";
import { Button, ProgressBar } from "react-aria-components";
import { ALLOWED } from "./ConnectMoomoo";
import { opendAutostart, opendStatus, openOpendDownloadPage } from "./core";
import { useOpend } from "./today/banners";
import type { TodayModel } from "./useToday";

/**
 * What is still being set up, once moomoo is allowed: how far it is and the one next thing, in
 * the core's words. Gone when only your first plan is left, which Today itself asks for, and
 * while the banner already says what to do about OpenD.
 */
export function Setup({ model }: { model: TodayModel }) {
  const steps = model.setup!.steps.filter((s) => s.id !== "plan");
  const signedIn = steps.some((s) => s.id === "opend" && s.state === "done");
  const { busy, error, open } = useOpend();
  const [login, setLogin] = useState<{ said: string; on: boolean } | null>(null);
  // Right after Allow on the Connect moomoo card, OpenD opens at login unless it already does; once.
  useEffect(() => {
    if (!signedIn || sessionStorage.getItem(ALLOWED) !== "1") return;
    sessionStorage.removeItem(ALLOWED);
    opendStatus().then((s) => void (s.autostart || atLogin(true)), () => {});
  }, [signedIn]);
  const atLogin = (on: boolean) =>
    opendAutostart(on).then(
      () => setLogin({ on, said: on ? "OpenD now opens when you log in." : "OpenD no longer opens at login." }),
      (e) => setLogin({ on: false, said: `Not changed: ${e}` }),
    );

  const next = steps.find((s) => s.action) ?? steps.find((s) => s.state !== "done");
  if (!next || /OpenD/.test(model.banner ?? "")) return null;
  const done = steps.filter((s) => s.state === "done").length;
  return (
    <section className="setup" aria-label="Setting up">
      <h2 className="section-title">
        Setting up{" "}
        <span className="n">
          {done} of {steps.length}
        </span>
      </h2>
      <ProgressBar className="parts" aria-label="Setting up" value={done} maxValue={steps.length} valueLabel={`${done} of ${steps.length} done`}>
        {steps.map((s) => (
          <i key={s.id} className={s.state} />
        ))}
      </ProgressBar>
      <p className="next">
        {next.text} <span>{next.action ?? "Nothing for you to do."}</span>
      </p>
      {/OpenD/.test(next.action ?? "") && (
        <Button className="action primary" isPending={busy} onPress={open}>
          Open OpenD
        </Button>
      )}
      {error && (
        <p className="meta why" role="alert">
          {error}{" "}
          <Button className="kit-link" onPress={() => void openOpendDownloadPage()}>
            Open moomoo's download page
          </Button>
        </p>
      )}
      {login && (
        <p className="meta login" role="status">
          {login.said}{" "}
          {login.on && (
            <Button className="kit-link" onPress={() => atLogin(false)}>
              Undo
            </Button>
          )}
        </p>
      )}
    </section>
  );
}
