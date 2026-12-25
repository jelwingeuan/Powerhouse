import { useEffect, useState } from "react";
import { Button, Meter } from "react-aria-components";
import { DONE, NOT_NOW } from "./ConnectMoomoo";
import { coreGet, opendStatus } from "./core";
import { fmt, toSec, when } from "./kit/format";
import { Ring } from "./kit/Ring";
import { AtLogin, useOpend, type AtLoginState } from "./today/banners";
import { Disclaimer, Section } from "./today/parts";
import { linkOf, NOT_INSTALLED, useCoreReason, type Link, type TodayModel } from "./useToday";
import "./pages.css";

/** GET /analysis/health (core health_view.py), the part this page reads. */
type Source = { age: string | null; ring: number; state: string };
type Feed = { feed: string; state: "ok" | "idle" | "starting" | "blind" | "off"; note: string | null; age: string; ring: number };
type Bars = { used: number; left: number; symbols: { ts: string | null }[] };
export type HealthView = {
  tz: string;
  sources: { watchdog: Source; quota: Source; shown?: Source }; // shown: from 1.4.1 on
  feeds: Feed[];
  quota: { state: string; opend: string | null; history: Bars | null };
};

/** What each feed brings (prompts/powerhouse-api-keys.md), by the core's name for it. */
const BRINGS: Record<string, string> = {
  moomoo: "Hong Kong and US prices, daily bars and earnings dates",
  Coinbase: "Crypto prices",
  Kraken: "Crypto prices, a second source",
  Finnhub: "US prices when moomoo's are late, and earnings dates",
  "Nasdaq halts": "US halts and when they lift",
  "SEC EDGAR": "8-K filings and share offerings of your names",
  FRED: "US economic series, as first published",
  FMP: "Daily bars of your names, for each one's usual range",
  "Monty CSVs": "Market breadth and sector trend, for your posture",
};
const STATE = { ok: "Running", idle: "Idle", starting: "Starting", blind: "Stopped", off: "Off" };
const OPEND: Record<string, string> = { up: "OpenD is running.", down: "OpenD is closed.", logged_out: "OpenD is signed out." };

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const list = (names: string[]) => names.join(", ").replace(/, ([^,]*)$/, " and $1");
/** The day in `tz` the oldest name leaves moomoo's seven days, so that a new one fits. */
function freesOn(of: Bars, tz: string) {
  const asked = of.symbols.flatMap((s) => (s.ts ? [toSec(s.ts)] : []));
  if (!asked.length) return null;
  const at = (Math.min(...asked) + 7 * 86400) * 1000;
  return when(new Intl.DateTimeFormat("en-CA", { timeZone: tz }).format(at));
}

/** The page's first sentence, and what to do about it: the worst thing first. In Full Stop the core
 *  checks no feed, on purpose, so how long ago it last did says nothing. */
export function verdictOf(h: HealthView, stopped = false): { text: string; todo: string } {
  if (stopped) return { text: "Powerhouse is stopped.", todo: "That is Full Stop. No feed is checked until you re-arm it, so what is below is from before." };
  const by = (state: Feed["state"]) => h.feeds.filter((f) => f.state === state);
  const { watchdog } = h.sources;
  if (!watchdog.age) return { text: "No feed has been checked yet.", todo: "Nothing for you to do: the first check comes within a minute." };
  if (watchdog.ring >= 1) return { text: "The feed check stopped.", todo: `It last ran ${watchdog.age} ago, so what is below may be old. It starts again by itself; if it doesn't, restart this computer.` };
  if (by("blind").length) {
    const fixes = [...new Set(by("blind").map((f) => cap(f.note ?? "check your internet connection")))];
    return { text: `${list(by("blind").map((f) => f.feed))} stopped.`, todo: `${fixes.join(". ")}. Timing calls are off until then.` };
  }
  // Known at once, where the feed itself counts as stopped only after a few minutes.
  if (h.quota.state !== "stale" && /^(down|logged_out)$/.test(h.quota.opend ?? "") && h.feeds.some((f) => f.feed === "moomoo" && f.state !== "off"))
    return { text: OPEND[h.quota.opend!], todo: "Open OpenD and sign in: moomoo's prices wait for it." };
  if (by("starting").length) return { text: `${list(by("starting").map((f) => f.feed))} ${by("starting").length > 1 ? "are" : "is"} starting.`, todo: "Nothing for you to do: it takes a few minutes at most." };
  const { history } = h.quota;
  if (h.quota.opend === "up" && history && history.left <= 0) return { text: "moomoo's daily bars are used up.", todo: `It allows ${fmt(history.used)} names in 7 days. A new name waits until ${freesOn(history, h.tz) ?? "one frees up"}; the ones you have go on as before.` };
  return { text: "Everything is running.", todo: "Nothing for you to do." };
}

/**
 * Health: whether Powerhouse can see. One sentence, then each feed, and moomoo: OpenD, whether it
 * opens at login, and the daily bars it still gives. While the service is away the last ones stay, marked.
 */
export function Health({ model, link = linkOf(model), onToday }: { model: TodayModel | null; link?: Link; onToday?: (keyboard: boolean) => void }) {
  const [got, setGot] = useState<HealthView | null>(null);
  const [why, setWhy] = useState<string | null>(null); // the last read failed
  const installed = useCoreReason() !== NOT_INSTALLED;
  const up = model !== null; // with no service, its own line above says so
  useEffect(() => {
    if (!up) return;
    let alive = true;
    const get = () =>
      coreGet<HealthView>("/analysis/health").then(
        (h) => alive && (setGot(h), setWhy(null)),
        (e) => alive && setWhy(String(e)),
      );
    void get();
    const timer = setInterval(get, 5000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [up]);
  const last = "What is below is the last it said.";
  if (up && got)
    return <View h={got} stopped={model.mode.label === "FULL_STOP"} onToday={onToday} away={link.state === "held" ? { text: "Not live right now.", todo: `Powerhouse is reconnecting. ${last}` } : why ? { text: "Health not read.", todo: `${cap(why)}. It is asked again every few seconds. ${last}` } : null} />;
  return (
    <main className="page">
      <header className="top">
        {up ? <h1 className="big">{why ? "Health not read." : "Reading Health…"}</h1> : <h1 className="section-title">Health</h1>}
        {up && why && <p className="lead">{cap(why)}. It is asked again every few seconds.</p>}
        {!up && link.state === "out" && installed && (
          <>
            <p className="lead">Until it answers there are no prices, alerts or rule checks. Your plans and your journal are safe on this computer.</p>
            <p className="lead">If Try again doesn't help, restart this computer: the service starts with it.</p>
          </>
        )}
      </header>
      <div className="board">
        <Disclaimer />
      </div>
    </main>
  );
}

function View({ h, stopped, onToday, away }: { h: HealthView; stopped: boolean; onToday?: (keyboard: boolean) => void; away: { text: string; todo: string } | null }) {
  const { text, todo } = away ?? verdictOf(h, stopped);
  const opend = useOpend();
  const { watchdog, quota: read, shown } = h.sources;
  const { quota } = h;
  const on = h.feeds.filter((f) => f.state !== "off");
  const off = h.feeds.filter((f) => f.state === "off");
  return (
    <main className={`page${away ? " last" : ""}`}>
      <header className="top">
        <h1 className="big">{text}</h1>
        <p className="lead">{todo}</p>
        {/OpenD/.test(todo) && (
          <Button className="action primary" isPending={opend.busy} onPress={opend.open}>
            Open OpenD
          </Button>
        )}
        {opend.error && (
          <p className="why" role="alert">
            {opend.error}
          </p>
        )}
        {watchdog.age && <From source="Watchdog" of={watchdog} />}
        {shown && (
          <p className="meta">
            {shown.state === "stale" && <span className="hatch">Stale.</span>} What Today shows is saved once a minute. {shown.age ? `Last saved ${shown.age} ago.` : "Nothing saved yet."}
          </p>
        )}
      </header>
      <div className="board">
        <Section title="Feeds" count={on.length}>
          <ul className="rows">
            {on.map((f) => (
              <li key={f.feed} className={`feed ${f.state}`} data-item tabIndex={-1}>
                <b>{f.feed}</b>
                <p>
                  {f.state === "blind" && f.note && <span className="note">{cap(f.note)}. </span>}
                  {BRINGS[f.feed]}
                  {f.state === "idle" && ". Nothing to read for now."}
                </p>
                <span className="state">{STATE[f.state]}</span>
                <span className="from meta">
                  <Ring fill={f.ring} blind={f.state === "blind"} /> {f.age}
                </span>
              </li>
            ))}
          </ul>
        </Section>
        {off.length > 0 && (
          <Section title="Optional" count={off.length} sub="Not set up. Powerhouse runs without them.">
            <ul className="rows">
              {off.map((f) => (
                <li key={f.feed} className="feed off" data-item tabIndex={-1}>
                  <b>{f.feed}</b>
                  <p>{BRINGS[f.feed]}</p>
                  <span className="state">{STATE.off}</span>
                </li>
              ))}
            </ul>
          </Section>
        )}
        <Disclaimer />
      </div>
      <div className="side">
        <Section title="moomoo" action={read.age && <From source="OpenD" of={read} />}>
          <p>
            {quota.state === "stale" && <span className="hatch">Stale.</span>} {quota.opend ? (OPEND[quota.opend] ?? `OpenD: ${quota.opend}.`) : "OpenD hasn't been read yet."}
          </p>
          {!quota.opend && onToday && (
            <Button
              className="action"
              onPress={(e) => {
                for (const key of [NOT_NOW, DONE]) localStorage.removeItem(key); // put away, or once connected
                onToday(e.pointerType === "keyboard");
              }}
            >
              Connect moomoo on Today
            </Button>
          )}
          <Login />
          {quota.history && <Quota of={quota.history} tz={h.tz} />}
        </Section>
      </div>
    </main>
  );
}

const From = ({ source, of }: { source: string; of: Source }) => (
  <span className="from meta">
    {source} <Ring fill={of.ring} /> {of.age}
  </span>
);

/** The switch that opens OpenD at login, once OpenD is on this computer. */
function Login() {
  const [now, set] = useState<AtLoginState | null>(null);
  useEffect(() => {
    opendStatus().then(
      (s) => s.installed && set({ on: s.autostart, said: null }),
      () => {}, // no switch: whether it does isn't known
    );
  }, []);
  return now && (
    <div className="login">
      <AtLogin now={now} set={set} />
      <p className="meta">moomoo's prices need OpenD open and signed in, so after a restart they wait for it.</p>
    </div>
  );
}

/** How many of moomoo's names for daily bars are used, as a bar and in words. */
function Quota({ of, tz }: { of: Bars; tz: string }) {
  const all = of.used + of.left;
  const used = `${fmt(of.used)} of ${fmt(all)} names used in 7 days`;
  const frees = freesOn(of, tz);
  return (
    <Meter className="quota" aria-label="Daily bars" value={of.used} maxValue={all || 1} valueLabel={`${used}, ${fmt(of.left)} left`}>
      <span className="what">Daily bars</span>
      <b>{of.left ? fmt(of.left) : "None"} left</b>
      <span className="bar">
        {of.used > 0 && <i style={{ width: `${(100 * of.used) / all}%` }} />}
      </span>
      <span className="used">
        {used}.{frees && ` One frees up ${frees}.`}
      </span>
    </Meter>
  );
}
