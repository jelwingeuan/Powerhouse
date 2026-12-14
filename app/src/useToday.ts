import { useEffect, useState, useSyncExternalStore } from "react";
import { invoke } from "@tauri-apps/api/core";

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
    target: number | null;
    price: Price;
    rail: { pos: number | null; entry_lo: number; entry_hi: number };
  }[];
  events: { text: string; at: string }[];
  feeds: { feed: string; state: "ok" | "idle" | "blind"; age: string; ring: number }[];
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
 * The model from the core's WebSocket, or null while the core can't be reached.
 * The token and port come from the Rust side (core_link), re-read on every connect
 * because phd writes a new token at each core start.
 */
export function useToday(): TodayModel | null {
  const [model, setModel] = useState<TodayModel | null>(null);

  useEffect(() => {
    let ws: WebSocket | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let done = false;
    const retry = () => {
      if (!done) timer = setTimeout(connect, RETRY_MS);
    };
    async function connect() {
      try {
        const [token, port] = await invoke<[string, number]>("core_link");
        setReason(null);
        if (done) return;
        ws = new WebSocket(`ws://127.0.0.1:${port}/ws`, [token]);
        ws.onmessage = (e) => setModel(JSON.parse(e.data));
        // A dead core must not leave its last numbers looking live.
        ws.onclose = () => {
          setModel(null);
          retry();
        };
      } catch (e) {
        setReason(String(e));
        retry();
      }
    }
    connect();
    return () => {
      done = true;
      clearTimeout(timer);
      ws?.close();
    };
  }, []);

  const tray = model?.tray;
  useEffect(() => {
    // No model: the Rust side shows the blind ring with "core not reachable".
    invoke("tray_update", tray ?? {}).catch(() => {});
  }, [tray?.state, tray?.title, tray?.tooltip]);

  return model;
}
