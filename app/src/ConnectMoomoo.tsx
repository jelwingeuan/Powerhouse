import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Button, ProgressBar, Switch } from "react-aria-components";
import { coreGet, grantMoomoo, onOpendProgress, opendAutostart, opendInstall, opendOpen, opendStatus, openOpendDownloadPage } from "./core";
import { fmt } from "./kit/format";
import "./connect.css";

/** GET /analysis/health's quota block (core health_view.py), the part this card reads. */
type Quota = { opend: "up" | "down" | "logged_out" | null; subscription: { used: number; left: number } | null; line: string };
type Health = { quota: Quota; feeds?: { feed: string }[] };
type Status = { installed: boolean; path: string | null; version: string | null; running: boolean; autostart: boolean };
type Progress = { step: "download" | "verify" | "install"; pct: number | null };

export const POLL_MS = 5000;
export const NOT_NOW = "powerhouse.connect-moomoo.not-now";
/** Set once connected: Health carries the status from then on. */
export const DONE = "powerhouse.connect-moomoo.done";
/** Set when Allow worked in this run of the app: it restarts the core, which remounts the card. */
export const ALLOWED = "powerhouse.connect-moomoo.allowed";
/** opendInstall's reason when moomoo's site wouldn't hand the file over: the owner gets it from the page. */
const PAGE = /^download page:|moomoo's (?:site|download link) (?:refused|answered 403)/i;
const FROM_PAGE = "Install it from moomoo's download page, then press Check again.";
const DOING: Record<Progress["step"], string> = {
  download: "Downloading from moomoo",
  verify: "Checking moomoo's signature",
  install: "Installing",
};

/** Connected: OpenD answers and a subscription quota was read back. */
const live = (q: Quota | undefined) => q?.opend === "up" && q.subscription != null;
/** The Rust side's JSON string, or the core helper's parsed object. */
const parsed = <T,>(raw: unknown) => (typeof raw === "string" ? JSON.parse(raw) : raw) as T;
const installed = (s: Status) => (s.version ? `OpenD ${s.version} is installed.` : "OpenD is installed.");

type State = "todo" | "working" | "done" | "error";
const MARK: Record<State, [string, string]> = { todo: ["○", "to do"], working: ["◌", "working"], done: ["✓", "done"], error: ["!", "not done"] };

/** One step's run: working while it runs, done or a plain reason after. */
function useStep(initial: State = "todo") {
  const [state, setState] = useState<State>(initial);
  const [said, setSaid] = useState<string | null>(null);
  const run = (go: () => Promise<string | void>, ok: (r: string | void) => string | null, failed: (e: string) => [State, string]) => {
    setState("working");
    setSaid(null);
    go().then(
      (r) => {
        setState("done");
        setSaid(ok(r));
      },
      (e) => {
        const [s, why] = failed(String(e));
        setState(s);
        setSaid(why);
      },
    );
  };
  return { state, said, run, setState, setSaid };
}

function Step({ n, title, note, state, said, children }: { n: number; title: string; note?: string; state: State; said?: string | null; children?: ReactNode }) {
  const [glyph, word] = MARK[state];
  return (
    <li className={`step ${state}`}>
      <span className="mark" role="img" aria-label={`Step ${n}, ${word}`}>
        {glyph}
      </span>
      <div className="body">
        <p className="title">{title}</p>
        {note && <p className="meta">{note}</p>}
        {children}
        {said && (
          <p className={state === "error" ? "meta why" : "meta"} role={state === "error" ? "alert" : "status"}>
            {said}
          </p>
        )}
      </div>
    </li>
  );
}

/**
 * Connect moomoo, on Today until HK and US quotes are live once or you say Not now. OpenD comes
 * from moomoo's own site and is checked against moomoo's signature; you sign in inside
 * OpenD's own window; one admin prompt lets Powerhouse read its quotes. Quotes only.
 */
export function ConnectMoomoo() {
  const [gone, setGone] = useState(() => localStorage.getItem(NOT_NOW) === "1" || localStorage.getItem(DONE) === "1");
  if (gone) return null;
  return (
    <Card
      onNotNow={() => {
        localStorage.setItem(NOT_NOW, "1");
        setGone(true);
      }}
      onClose={() => setGone(true)}
    />
  );
}

function Card({ onNotNow, onClose }: { onNotNow: () => void; onClose: () => void }) {
  const head = useId();
  const win = document.documentElement.dataset.os === "windows";
  const [health, setHealth] = useState<{ quota: Quota } | { error: string } | null>(null);
  const [shown, setShown] = useState(false); // only once a read says it isn't connected yet
  const [progress, setProgress] = useState<Progress | null>(null);
  const get = useStep();
  const open = useStep();
  const allow = useStep();
  const [page, setPage] = useState(false); // moomoo's site refused: get it from the download page
  const [auto, setAuto] = useState<{ on: boolean; said: string | null } | null>(null);
  const settled = useRef(false); // autostart was turned on here, or the owner chose; never again
  const quota = health && "quota" in health ? health.quota : undefined;
  const connected = live(quota);

  // Health every 5 s until connected; the first read waits a tick, as the analysis views do.
  useEffect(() => {
    if (connected) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const tick = () =>
      coreGet<Health>("/analysis/health")
        .then(
          (h) => {
            if (!alive) return;
            setHealth({ quota: h.quota });
            // The core runs the moomoo feed only once it's allowed. Allow restarts the core, which
            // remounts this card: without this the step would ask again.
            if (h.feeds?.some((f) => f.feed === "moomoo")) allow.setState((s) => (s === "todo" ? "done" : s));
            if (!live(h.quota)) setShown(true);
          },
          (e) => {
            if (!alive) return;
            setHealth({ error: String(e) });
            setShown(true);
          },
        )
        .finally(() => {
          if (alive) timer = setTimeout(tick, POLL_MS);
        });
    timer = setTimeout(tick, 0);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [connected]);

  useEffect(() => {
    if (connected) localStorage.setItem(DONE, "1");
  }, [connected]);

  /** What's already here: OpenD installed, OpenD running. True when installed. */
  const seen = (s: Status) => {
    if (s.installed) {
      setPage(false);
      get.setState("done");
      get.setSaid(installed(s));
    }
    if (s.running) open.setState("done");
    return s.installed;
  };
  useEffect(() => {
    if (!shown) return;
    opendStatus().then(
      (raw: unknown) => void seen(parsed<Status>(raw)),
      () => {}, // the steps stay to do; each says why if its own run fails
    );
  }, [shown]);

  // Connected: the switch shows OpenD's login item. Right after this card's own Allow, OpenD
  // opens at login unless it already does; never again once the owner has chosen.
  useEffect(() => {
    if (!shown || !connected) return;
    opendStatus().then(
      (raw: unknown) => {
        const s = parsed<Status>(raw);
        if (sessionStorage.getItem(ALLOWED) !== "1" || s.autostart || settled.current) return setAuto((a) => a ?? { on: s.autostart, said: null });
        settled.current = true;
        opendAutostart(true).then(
          () => setAuto({ on: true, said: "OpenD now opens when you log in." }),
          (e) => setAuto({ on: false, said: `OpenD doesn't open at login: ${e}` }),
        );
      },
      () => {},
    );
  }, [shown, connected, allow.state]);

  if (!shown) return null;

  const install = () => {
    // The payload, or Tauri's event around it.
    const off = onOpendProgress((e: unknown) => setProgress((e as { payload?: Progress }).payload ?? (e as Progress)));
    const stop = () => {
      setProgress(null);
      Promise.resolve(off).then((f: unknown) => typeof f === "function" && f());
    };
    setPage(false);
    get.run(
      () => opendInstall().finally(stop),
      (v) => `OpenD ${v} is installed.`,
      (e) => {
        if (!PAGE.test(e)) return ["error", `OpenD not installed: ${e}`];
        setPage(true);
        return ["error", `OpenD not installed: ${e.replace(/^download page:\s*/i, "").replace(/\.$/, "")}. ${FROM_PAGE}`];
      },
    );
  };
  const check = () =>
    opendStatus().then(
      (raw: unknown) => seen(parsed<Status>(raw)) || get.setSaid(`OpenD isn't installed yet. ${FROM_PAGE}`),
      (e) => get.setSaid(`OpenD not checked: ${e}`),
    );
  const toggle = (on: boolean) => {
    settled.current = true;
    return opendAutostart(on).then(
      () => setAuto({ on, said: on ? "OpenD now opens when you log in." : "OpenD no longer opens at login." }),
      (e) => setAuto({ on: !on, said: `Not changed: ${e}` }),
    );
  };
  const os = win ? "Windows" : "Mac";
  const doing = progress ? `${DOING[progress.step]}${progress.pct != null ? ` ${fmt(progress.pct, "pct", 0)}` : ""}` : "Starting";

  return (
    <section className="connect" aria-labelledby={head}>
      <h2 className="label" id={head}>
        Connect moomoo<span className="aside">HK and US quotes</span>
      </h2>
      <ol className="steps">
        <Step n={1} title="Get OpenD" note="From moomoo's own site, checked against moomoo's signature before it's installed." state={get.state} said={get.said}>
          {get.state === "working" && (
            <ProgressBar
              className="progress"
              aria-label="Getting OpenD"
              value={progress?.pct ?? undefined}
              isIndeterminate={progress?.pct == null}
              valueLabel={doing}
            >
              <span className="meta">{doing}…</span>
              <span className="track" aria-hidden="true">
                <span className="fill" style={{ width: progress?.pct != null ? `${progress.pct}%` : undefined }} />
              </span>
            </ProgressBar>
          )}
          {get.state !== "done" && (
            <Button className="action primary" isPending={get.state === "working"} onPress={install}>
              Get OpenD
            </Button>
          )}
          {page && get.state === "error" && (
            <>
              <Button className="action" onPress={() => void openOpendDownloadPage()}>
                Open moomoo's download page
              </Button>
              <Button className="action" onPress={check}>
                Check again
              </Button>
            </>
          )}
        </Step>
        <Step
          n={2}
          title="Open OpenD and sign in"
          note="You sign in inside OpenD's own window. Powerhouse never sees your password."
          state={open.state}
          said={open.said}
        >
          <Button
            className={`action${open.state === "done" ? "" : " primary"}`}
            isDisabled={get.state !== "done"}
            isPending={open.state === "working"}
            onPress={() => open.run(opendOpen, () => "OpenD is open. Sign in there, then come back.", (e) => ["error", `OpenD not opened: ${e}`])}
          >
            Open OpenD
          </Button>
        </Step>
        <Step n={3} title="Allow Powerhouse to read moomoo quotes" note={`Asks for your ${os} admin password once.`} state={allow.state} said={allow.said}>
          {allow.state !== "done" && (
            <Button
              className="action primary"
              isDisabled={open.state !== "done"}
              isPending={allow.state === "working"}
              onPress={() =>
                allow.run(
                  () =>
                    grantMoomoo().then((line) => {
                      sessionStorage.setItem(ALLOWED, "1");
                      return line;
                    }),
                  (line) => line || null,
                  (e) => (e === "cancelled" ? ["todo", "The admin prompt was closed, so nothing changed. Allow again when you're ready."] : ["error", `Not allowed: ${e}`]),
                )
              }
            >
              Allow…
            </Button>
          )}
        </Step>
        <Step
          n={4}
          title={connected ? "Connected: HK and US quotes live" : "Quotes live"}
          state={connected ? "done" : "todo"}
          note={quota ? quota.line : health && "error" in health ? (health.error === "not found"
            ? "Your background service is older than this app. Allow… updates it with the same admin prompt."
            : `Health not read: ${health.error}`) : undefined}
        >
          {connected && auto && (
            <>
              {auto.said && (
                <p className="meta" role="status">
                  {auto.said}
                </p>
              )}
              <Switch className="switch" isSelected={auto.on} onChange={toggle}>
                <span className="knob" aria-hidden="true" />
                Open OpenD at login
              </Switch>
            </>
          )}
        </Step>
      </ol>
      <Button className="action" onPress={connected ? onClose : onNotNow}>
        {connected ? "Close" : "Not now"}
      </Button>
    </section>
  );
}
