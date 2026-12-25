import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { invoke } from "@tauri-apps/api/core";
import { age } from "./kit/format";

/** The core's render model (core/src/powerhouse/render.py). Every string is final. */
export type Price = {
  value: number | null;
  text: string;
  source: string;
  age: string;
  ring: number;
  stale: boolean;
  blind: boolean;
};

export type TodayModel = {
  as_of: string;
  mode: { label: string; words: string };
  verdict: {
    text: string;
    rule: string | null;
    record: string;
    change: string | null;
    inputs: string | null;
    age: string | null;
  };
  /** What to do now, best first; the app shows the first it can. An older service leaves it out. */
  next?: NextItem[];
  /** ack: an open P0/P1 alert, which Acknowledge clears; false for a failed gate. */
  /** eod:<day>: from 16:15 ET (13:15 on half days) until answered in the app, the end-of-day
   *  sheet (core entries.py), with its words. */
  needs_you: {
    id: string;
    glyph: string;
    text: string;
    source: string;
    age: string;
    row: string;
    ack: boolean;
    /** A gate row only: every gate the plan's rule check failed, the text's first. */
    failed?: string[];
    sheet?: EodSheetModel;
    /** P1 and P2 alerts only: your rating so far, null when unrated. Absent: not rateable. */
    rating?: Rating | null;
  }[];
  since: { items: { id: string; text: string; rating?: Rating | null }[]; caught_up: boolean };
  closest: {
    plan_id: string;
    symbol: string;
    side: "LONG" | "SHORT";
    stop: number;
    entry: number;
  zone?: { lo: number; hi: number };
    target: number | null;
    price: Price;
    rail: { pos: number | null; entry_lo: number; entry_hi: number };
  }[];
  /** Names on your watchlist that no plan covers, in its order. An older service leaves it and `setup` out. */
  watch?: { symbol: string; name: string; price: Price; change: { value: number; text: string; of: string } | null }[];
  /** What is set up, in order, and the one thing to do for each part that isn't. */
  setup?: { done: boolean; steps: { id: string; state: "done" | "working" | "todo"; text: string; action: string | null }[] };
  events: { text: string; at: string }[];
  feeds: { feed: string; state: "ok" | "idle" | "starting" | "blind"; age: string; ring: number }[];
  blind: string[];
  banner: string | null;
  quiet_line: string | null;
  tray: { state: string; title: string | null; tooltip: string };
  /** The menu-bar panel's and tray flyout's rows. */
  flyout: {
    verdict: string;
    p0: TodayModel["needs_you"][number] | null;
    since: number;
    closest: TodayModel["closest"];
    next_event: TodayModel["events"][number] | null;
    mode: string;
    ai: string;
  };
  disclaimer: string;
};

/** id: a needs_you row's, "plan:<id>", "feed", "connect", "setup", "write" or "calm". */
export type NextItem = { id: string; text: string };

export type Rating = "useful" | "noise";

export type EodSheetModel = {
  day: string;
  due: string;
  /** Copied plans with no "Did you enter it?" yet; copied_at is New York HH:MM. */
  plans: { plan_id: string; symbol: string; copied: string; copied_at: string }[];
  entered: { value: string; label: string }[];
  questions: { id: "what" | "why" | "feel"; text: string }[];
  moods: { value: string; label: string }[];
  /** Questions already answered in the app. */
  answered: string[];
};

const RETRY_MS = 2000;
/** At a start, how long the core may take before it counts as stopped; and how long the last Today stays up once it's gone. */
export const START_S = 20;
export const HOLD_S = 60;
/** The core says something every second: this quiet, it hangs, or the computer slept. */
const SILENT_MS = 15_000;

export type Link = {
  /** "held": the core went quiet and Today is the last one it said. "out": it has been gone too long to show that. */
  state: "starting" | "live" | "held" | "out";
  /** Seconds since the core last spoke; null when it hasn't yet. */
  age: number | null;
  /** Waits for the core once more, from the start. */
  retry: () => void;
};
/** For a surface given only a model. */
export const linkOf = (model: TodayModel | null): Link => ({ state: model ? "live" : "out", age: null, retry() {} });

/** The last Today while the core is away: every age runs on by `s` seconds, and a price past its
 *  limit (core render.py's STALE_S) is stale, as the core would say. A close doesn't age. */
export function hold(m: TodayModel, s: number): TodayModel {
  const on = (a: string) => (/^\d+s$/.test(a) ? age(0, parseInt(a) + s) : a);
  const priced = <T extends { price: Price }>(row: T): T => {
    const p = row.price;
    if (p.value === null || !/^\d+[smhd]$/.test(p.age)) return row;
    const ring = p.ring + s / (/^(Coinbase|Kraken)$/.test(p.source) ? 30 : 60);
    return { ...row, price: ring > 1 ? { ...p, value: null, text: `stale ${on(p.age)}`, age: on(p.age), ring: 1, stale: true } : { ...p, age: on(p.age), ring } };
  };
  const plan = (row: TodayModel["closest"][number]) => {
    const now = priced(row);
    return now.price.stale ? { ...now, rail: { ...now.rail, pos: null } } : now;
  };
  const aged = <T extends { age: string }>(row: T): T => ({ ...row, age: on(row.age) });
  return {
    ...m,
    verdict: { ...m.verdict, age: m.verdict.age && on(m.verdict.age) },
    next: m.next?.map((n) => (n.id === "calm" ? { ...n, text: "Nothing needed you at the last update." } : n)),
    needs_you: m.needs_you.map(aged),
    closest: m.closest.map(plan),
    watch: m.watch?.map(priced).map((w) => (w.price.stale ? { ...w, change: null } : w)),
    feeds: m.feeds.map((f) => ({ ...aged(f), ring: Math.min(1, /^[1-9]\d*s$/.test(f.age) ? (f.ring * (parseInt(f.age) + s)) / parseInt(f.age) : f.ring) })),
    quiet_line: m.quiet_line && "Nothing needed you at the last update",
    flyout: { ...m.flyout, p0: m.flyout.p0 && aged(m.flyout.p0), closest: m.flyout.closest.map(plan) },
  };
}

/** core_link's reason when Powerhouse's data folder doesn't exist: the service was never set up (lib.rs). */
export const NOT_INSTALLED = "not installed";

/** The last core_link failure, or null once it answered: shared by every banner in this window. */
let reason: string | null = null;
const heard = new Set<() => void>();
function setReason(r: string | null) {
  if (r === reason) return;
  reason = r;
  heard.forEach((f) => f());
}
export function useCoreReason(): string | null {
  return useSyncExternalStore(
    (f) => (heard.add(f), () => void heard.delete(f)),
    () => reason,
  );
}

/**
 * The model from the core's WebSocket and the state of that link. When the core goes away the
 * last model stays for HOLD_S, ageing and marked (hold), then it's null; so it is before the
 * core first answers. The token and port come from the Rust side (core_link), re-read on every
 * connect because phd writes a new token at each core start.
 */
export function useToday(): { model: TodayModel | null; link: Link } {
  const [last, setLast] = useState<TodayModel | null>(null);
  // While the core is quiet: since when, and the time now. Null while it speaks.
  const [away, setAway] = useState<{ since: number; now: number } | null>(() => ({ since: Date.now(), now: Date.now() }));
  const heard = useRef<number | null>(null);
  const again = useRef(() => {});

  useEffect(() => {
    let ws: WebSocket | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let turn = 0; // only the newest connect goes on
    const gone = (now = Date.now()) => setAway((a) => a ?? { since: now, now });
    async function connect() {
      const mine = ++turn;
      clearTimeout(timer);
      const retry = () => {
        if (mine === turn) timer = setTimeout(connect, RETRY_MS);
      };
      try {
        const [token, port] = await invoke<[string, number]>("core_link");
        setReason(null);
        if (mine !== turn) return;
        ws = new WebSocket(`ws://127.0.0.1:${port}/ws`, [token]);
        ws.onmessage = (e) => {
          if (mine !== turn) return;
          heard.current = Date.now();
          setLast(JSON.parse(e.data));
          setAway(null);
        };
        ws.onclose = () => {
          if (mine === turn) gone();
          retry();
        };
      } catch (e) {
        setReason(String(e));
        retry();
      }
    }
    again.current = () => {
      ws?.close();
      connect();
    };
    connect();
    const tick = setInterval(() => {
      const now = Date.now();
      setAway((a) => (a ? { ...a, now } : now - heard.current! > SILENT_MS ? { since: now, now } : null));
    }, 1000);
    return () => {
      turn = -1;
      clearTimeout(timer);
      clearInterval(tick);
      ws?.close();
    };
  }, []);

  const waited = away ? (away.now - away.since) / 1000 : 0;
  const state = !away ? "live" : last ? (waited < HOLD_S ? "held" : "out") : waited < START_S ? "starting" : "out";
  const quiet = away && heard.current !== null ? Math.round((away.now - heard.current) / 1000) : null;
  const model = useMemo(() => (!last || state === "out" ? null : state === "held" ? hold(last, quiet!) : last), [last, state, quiet]);
  const retry = useRef(() => {
    setLast(null);
    setAway({ since: Date.now(), now: Date.now() });
    again.current();
  }).current;

  const reason = useCoreReason();
  const tray: { state?: string; title?: string | null; tooltip?: string } =
    state === "live" ? last!.tray
    : state === "held" ? { ...last!.tray, tooltip: `Reconnecting… · before that: ${last!.tray.tooltip}` }
    : state === "starting" && reason !== NOT_INSTALLED ? { state: "blind", title: null, tooltip: "Starting…" }
    : {}; // the Rust side says the service isn't answering, or isn't installed
  useEffect(() => {
    invoke("tray_update", tray).catch(() => {});
  }, [tray.state, tray.title, tray.tooltip]);

  return { model, link: { state, age: quiet, retry } };
}
