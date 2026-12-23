import { useEffect, useState } from "react";
import { Button, Meter } from "react-aria-components";
import { coreGet } from "./core";
import { fmt, toSec, when } from "./kit/format";
import { Ring } from "./kit/Ring";
import { useOpend } from "./today/banners";
import { Disclaimer, Section } from "./today/parts";
import type { TodayModel } from "./useToday";
import "./pages.css";

/** GET /analysis/health (core health_view.py), the part this page reads. */
type Source = { age: string | null; ring: number; state: string };
type Feed = { feed: string; state: "ok" | "idle" | "starting" | "blind" | "off"; note: string | null; age: string; ring: number };
type Count = { used: number; left: number };
type Miss = { symbol: string; why: string };
export type HealthView = {
  sources: { watchdog: Source; quota: Source; quality: Source };
  feeds: Feed[];
  quota: { state: string; opend: string | null; subscription: Count | null; history: (Count & { symbols: { ts: string }[] }) | null; allocation: Miss[]; missed: Miss[] };
  quality: { days: { day: string; label: string; sources: { source: string; gaps: unknown[]; disagreements: unknown[]; late: unknown[]; quota_misses: Miss[] }[] }[] };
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
const count = (n: number, one: string, many = `${one}s`) => `${fmt(n)} ${n === 1 ? one : many}`;
const list = (names: string[]) => names.join(", ").replace(/, ([^,]*)$/, " and $1");

/** The page's first sentence, and what to do about it: the worst thing first. */
export function verdictOf(h: HealthView): { text: string; todo: string } {
  const by = (state: Feed["state"]) => h.feeds.filter((f) => f.state === state);
  const { watchdog } = h.sources;
  if (!watchdog.age) return { text: "No feed has been checked yet.", todo: "Nothing for you to do: the first check comes within a minute." };
  if (watchdog.ring >= 1) return { text: "The feed check stopped.", todo: `It last ran ${watchdog.age} ago, so what is below may be old. It starts again by itself; if it doesn't, restart this computer.` };
  if (by("blind").length) {
    const fixes = [...new Set(by("blind").map((f) => cap(f.note ?? "check your internet connection")))];
    return { text: `${list(by("blind").map((f) => f.feed))} stopped.`, todo: `${fixes.join(". ")}. Timing calls are off until then.` };
  }
  if (by("starting").length) return { text: `${list(by("starting").map((f) => f.feed))} ${by("starting").length > 1 ? "are" : "is"} starting.`, todo: "Nothing for you to do: it takes a few minutes at most." };
  return { text: "Everything is running.", todo: "Nothing for you to do." };
}

/** Health: whether Powerhouse can see. One sentence, then each feed, moomoo's quotas, the names that fit in them and what each day missed. */
export function Health({ model }: { model: TodayModel | null }) {
  const [got, setGot] = useState<HealthView | { error: string } | null>(null);
  const up = model !== null; // with no service, its own line above says so
  useEffect(() => {
    if (!up) return;
    let alive = true;
    const get = () =>
      coreGet<HealthView>("/analysis/health").then(
        (h) => alive && setGot(h),
        (e) => alive && setGot({ error: String(e) }),
      );
    void get();
    const timer = setInterval(get, 5000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [up]);
  if (up && got && "feeds" in got) return <View h={got} />;
  const why = got && "error" in got ? got.error : null;
  return (
    <main className="page">
      <header className="top">
        {up && <h1 className="big">{why ? "Health not read." : "Reading Health…"}</h1>}
        {up && why && <p className="lead">{cap(why)}. It is asked again every few seconds.</p>}
      </header>
      <div className="board">
        <Disclaimer />
      </div>
    </main>
  );
}

function View({ h }: { h: HealthView }) {
  const { text, todo } = verdictOf(h);
  const opend = useOpend();
  const { watchdog, quota: read, quality } = h.sources;
  const { quota } = h;
  const on = h.feeds.filter((f) => f.state !== "off");
  const off = h.feeds.filter((f) => f.state === "off");
  const names = quota.allocation.length + quota.missed.length;
  return (
    <main className="page">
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
        <Section title="Data quality" sub="Last 7 days" action={quality.age && <From source="Data quality report" of={quality} />}>
          {h.quality.days.length ? (
            <ul className="rows">
              {h.quality.days.map((d) => (
                <li key={d.day} className="name" data-item tabIndex={-1}>
                  <b>{d.label}</b>
                  <p>{d.sources.map(qualityOf).join(" ")}</p>
                </li>
              ))}
            </ul>
          ) : (
            <p>No report yet: it starts once OpenD has been read.</p>
          )}
        </Section>
        <Disclaimer />
      </div>
      <div className="side">
        <Section title="moomoo quotas" action={read.age && <From source="OpenD" of={read} />}>
          <p>
            {quota.state === "stale" && <span className="hatch">Stale.</span>} {quota.opend ? (OPEND[quota.opend] ?? `OpenD: ${quota.opend}.`) : "No quota read from OpenD yet. Today has the steps to connect it."}
          </p>
          {quota.history && <Quota label="Daily bars, over 7 days" of={quota.history} unit="names" frees={quota.history.symbols.map((s) => toSec(s.ts)).sort((a, b) => a - b)[0]} />}
          {quota.subscription && <Quota label="Push quotes" of={quota.subscription} unit="slots" />}
        </Section>
        {names > 0 && (
          <Section title="Ready for push quotes" sub={`${fmt(quota.allocation.length)} of ${count(names, "name")}`}>
            <ul className="rows">
              {[...quota.missed.map((m) => ({ ...m, ready: false })), ...quota.allocation.map((m) => ({ ...m, ready: true }))].map((m) => (
                <li key={m.symbol} className="name" data-item tabIndex={-1}>
                  <b>{m.symbol}</b>
                  <p>{cap(m.why)}</p>
                  <span className="state">{m.ready ? "Ready" : "No slot"}</span>
                </li>
              ))}
            </ul>
          </Section>
        )}
      </div>
    </main>
  );
}

const From = ({ source, of }: { source: string; of: Source }) => (
  <span className="from meta">
    {source} <Ring fill={of.ring} /> {of.age}
  </span>
);

/** One source's day in words. The core lists only the names without a push slot for now, so a day without any says no more than that. */
function qualityOf(s: HealthView["quality"]["days"][number]["sources"][number]): string {
  const said = [
    s.quota_misses.length && `${count(s.quota_misses.length, "name")} without a push slot: ${list(s.quota_misses.map((m) => m.symbol))}`,
    s.gaps.length && count(s.gaps.length, "gap"),
    s.disagreements.length && count(s.disagreements.length, "disagreement"),
    s.late.length && `${fmt(s.late.length)} late`,
  ].filter(Boolean);
  return said.length ? `${cap(said.join(", "))}.` : "Every name had a push slot.";
}

/** How much of a moomoo quota is used, as a bar and in words. */
function Quota({ label, of, unit, frees }: { label: string; of: Count; unit: string; frees?: number }) {
  const all = of.used + of.left;
  const used = `${fmt(of.used)} of ${fmt(all)} ${unit} used`;
  return (
    <Meter className="quota" aria-label={label} value={of.used} maxValue={all || 1} valueLabel={`${used}, ${fmt(of.left)} left`}>
      <span className="what">{label}</span>
      <b>{of.left ? fmt(of.left) : "None"} left</b>
      <span className="bar">
        {of.used > 0 && <i style={{ width: `${(100 * of.used) / all}%` }} />}
      </span>
      <span className="used">
        {used}
        {frees && `. One frees up ${when(frees + 7 * 86400)}.`}
      </span>
    </Meter>
  );
}
