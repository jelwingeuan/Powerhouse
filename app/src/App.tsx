import { useEffect, useState } from "react";
import { listen } from "@tauri-apps/api/event";
import { Flyout } from "./Flyout";
import { Shell } from "./Shell";
import { useToday } from "./useToday";
import "./kit/kit.css";
import "./today.css";

/** The tray flyout is the same app at ?view=flyout, in its own window (flyout.rs). */
const FLYOUT = new URLSearchParams(location.search).get("view") === "flyout";

function App() {
  const { model, link } = useToday();
  // A tray-menu Full Stop that failed opens this window and says why, until Full Stop holds.
  const [notice, setNotice] = useState<string | null>(null);
  useEffect(() => {
    const off = listen<string>("core-error", (e) => setNotice(e.payload)).catch(() => undefined);
    return () => void off.then((f) => f?.());
  }, []);
  const stopped = model?.mode.label === "FULL_STOP";
  useEffect(() => {
    if (stopped) setNotice(null);
  }, [stopped]);
  if (FLYOUT) return <Flyout model={model} link={link} />;
  return (
    <>
      {notice && (
        <p className="notice" role="alert">
          {notice}
        </p>
      )}
      <Shell model={model} link={link} />
    </>
  );
}

export default App;
