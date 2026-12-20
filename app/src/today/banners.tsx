import { useEffect, useState } from "react";
import { Button } from "react-aria-components";
import { installService, serviceStale } from "../core";
import { NOT_INSTALLED, useCoreReason, type TodayModel } from "../useToday";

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
 *  while it restarts, so this stands in for the blind line until the update ends. */
export function StaleService({ busy, error, onUpdate }: { busy: boolean; error: string | null; onUpdate: () => void }) {
  const win = document.documentElement.dataset.os === "windows";
  return (
    <div className="banner hatch">
      <p role="status">
        {busy
          ? "◌ Updating the background service · Today comes back when it restarts"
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

/** The core's one line, the same as the tray's; its ages are coarse, so it isn't re-announced every second. */
export function BlindBanner({ model, install = true }: { model: TodayModel | null; install?: boolean }) {
  const reason = useCoreReason();
  if (model && !model.banner) return null;
  if (!model && reason === NOT_INSTALLED) {
    // The flyout can't run the install (main window only): it points there instead.
    return install ? <NotInstalled /> : <p className="banner hatch" role="status">◌ Not installed · open Powerhouse to set it up</p>;
  }
  return (
    <p className="banner hatch" role="status">
      ◌ {model ? model.banner : "Blind · core not reachable"}
    </p>
  );
}
