import { useEffect, useState } from "react";
import { Button, Switch } from "react-aria-components";
import { installService, opendAutostart, opendOpen, serviceStale } from "../core";
import { age } from "../kit/format";
import { NOT_INSTALLED, useCoreReason, type Link, type TodayModel } from "../useToday";
import "../connect.css";

/** The manual way, for when the button's way fails. */
const MAC_INSTALL = "sudo /Applications/Powerhouse.app/Contents/MacOS/ph install";
const WIN_INSTALL = '"C:\\Program Files\\Powerhouse\\ph.exe" install';

/** No data folder: the service was never set up, which is not an outage. The button asks for admin rights. */
function NotInstalled() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const win = document.documentElement.dataset.os === "windows";
  const run = () => {
    setBusy(true);
    setError(null);
    installService()
      .catch((e) => setError(String(e)))
      .finally(() => setBusy(false));
  };
  return (
    <div className="banner hatch">
      <p role="status">{"◌ Not installed · Powerhouse's background service isn't set up on this computer."}</p>
      <Button className="action" isDisabled={busy} onPress={run}>
        {busy ? "Installing… (first time takes a few minutes)" : "Install service…"}
      </Button>
      {error && (
        <p role="alert">
          Not installed: {error}. Or run <code className="cmd">{win ? WIN_INSTALL : MAC_INSTALL}</code>{" "}
          {win ? "in a terminal opened as administrator." : "in Terminal."}
        </p>
      )}
    </div>
  );
}

/** The service is another version than the app: one admin prompt updates it. The core goes away
 *  while it restarts, so this stands in for the lines about that until the update ends; and
 *  `out`, when it stopped answering, since the update is then what fixes it. */
export function StaleService({ busy, error, out, onUpdate }: { busy: boolean; error: string | null; out: boolean; onUpdate: () => void }) {
  const win = document.documentElement.dataset.os === "windows";
  return (
    <div className="banner hatch">
      <p role={out && !busy ? "alert" : "status"}>
        {busy
          ? "◌ Updating the background service · Today comes back when it restarts"
          : out
            ? `◌ ${STOPPED} It's another version than this app.`
            : "◌ Background service out of date · it's another version than this app, so new features may not work"}
      </p>
      <Button className="action" isDisabled={busy} onPress={onUpdate}>
        {busy ? "Updating… (up to a few minutes)" : "Update service…"}
      </Button>
      {error && (
        <p role="alert">
          Not updated: {error}. Or run <code className="cmd">{win ? WIN_INSTALL : MAC_INSTALL}</code>{" "}
          {win ? "in a terminal opened as administrator." : "in Terminal."}
        </p>
      )}
    </div>
  );
}

/** Whether the service needs updating, read again whenever the core comes or goes, and the update. */
export function useStaleService(reachable: boolean) {
  const [stale, setStale] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const check = () => serviceStale().then((s) => setStale(s === true), () => {});
  useEffect(() => void check(), [reachable]);
  const onUpdate = () => {
    setBusy(true);
    setError(null);
    installService()
      .catch((e) => setError(String(e)))
      .then(check)
      .finally(() => setBusy(false));
  };
  return { stale, busy, error, onUpdate };
}

const STOPPED = "Powerhouse's background service isn't answering, so nothing is being watched.";

/**
 * What stands between you and a live Today, in one line, or nothing. While the core is quiet:
 * "Starting…", then "Reconnecting…" over the last numbers, and only after that, as an alert,
 * what stopped with the button that fixes it. While it speaks: its own line about a stopped
 * feed, the same as the tray's (coarse ages, so it isn't re-announced every second).
 * `main`: this is the main window; the flyout can't install or open anything, so it points there.
 */
export function ServiceLine({ model, link, main = true }: { model: TodayModel | null; link: Link; main?: boolean }) {
  const reason = useCoreReason();
  if (!model && reason === NOT_INSTALLED) return main ? <NotInstalled /> : <p className="banner hatch" role="status">◌ Not installed · open Powerhouse to set it up</p>;
  if (link.state === "starting")
    return (
      <div className="starting">
        <p className="big" role="status">
          Starting…
        </p>
        <p className="meta">Waiting for Powerhouse's background service.</p>
      </div>
    );
  if (link.state === "out")
    return (
      <div className="banner hatch outage">
        <p role="alert">{STOPPED}</p>
        {link.age !== null && <p className="meta">Last update {age(0, link.age)} ago</p>}
        <Button className="action primary" onPress={link.retry}>
          Try again
        </Button>
      </div>
    );
  return (
    <>
      {link.state === "held" && (
        <p className="reconnecting" role="status">
          <span className="sr-only">Reconnecting. The numbers on screen are the last ones, not live.</span>
          <span aria-hidden="true">◌ Reconnecting… last updated {age(0, link.age ?? 0)} ago</span>
        </p>
      )}
      {model?.banner && (main && /OpenD/.test(model.banner) ? <OpendStopped line={model.banner} /> : <p className="banner hatch" role="status">◌ {model.banner}</p>)}
    </>
  );
}

/** The core's line about moomoo's feed, with the button that opens OpenD, where the owner signs in. */
function OpendStopped({ line }: { line: string }) {
  const { busy, error, open } = useOpend();
  return (
    <div className="banner hatch">
      <p role="status">◌ {line}</p>
      <Button className="action" isPending={busy} onPress={open}>
        Open OpenD
      </Button>
      {error && <p role="alert">{error}</p>}
    </div>
  );
}

/** Opens OpenD's own window, or says why it didn't. */
export function useOpend() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const open = () => {
    setBusy(true);
    setError(null);
    opendOpen()
      .catch((e) => setError(`OpenD not opened: ${e}`))
      .finally(() => setBusy(false));
  };
  return { busy, error, open };
}

/** Whether OpenD opens when you log in, and what came of changing it. */
export type AtLoginState = { on: boolean; said: string | null };

/** The switch for it: on Today's Connect moomoo card once connected, and on Health. */
export function AtLogin({ now, set }: { now: AtLoginState; set: (now: AtLoginState) => void }) {
  const change = (on: boolean) =>
    opendAutostart(on).then(
      () => set({ on, said: on ? "OpenD now opens when you log in." : "OpenD no longer opens at login." }),
      (e) => set({ on: !on, said: `Not changed: ${e}` }),
    );
  return (
    <>
      {now.said && (
        <p className="meta" role="status">
          {now.said}
        </p>
      )}
      <Switch className="switch" isSelected={now.on} onChange={change}>
        <span className="knob" aria-hidden="true" />
        Open OpenD at login
      </Switch>
    </>
  );
}
