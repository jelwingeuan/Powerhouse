import { listen } from "@tauri-apps/api/event";
import { addTransitionType, startTransition, useEffect, useState } from "react";

/**
 * Motion (UI v2, step 6). Data never animates: values snap. Only UI moves, and nothing
 * blocks input. The spring itself lives in today.css (--ease-spring, --dur-spring).
 */

const REDUCE = "(prefers-reduced-motion: reduce)";
/** Reduce Motion on the Mac; WebView2 maps Windows' "Animation effects off" to the same query. */
export const reduced = () => typeof matchMedia === "function" && matchMedia(REDUCE).matches;

export function useReducedMotion(): boolean {
  const [on, set] = useState(reduced);
  useEffect(() => {
    if (typeof matchMedia !== "function") return;
    const q = matchMedia(REDUCE);
    const change = () => set(q.matches);
    q.addEventListener("change", change);
    return () => q.removeEventListener("change", change);
  }, []);
  return on;
}

/**
 * False while the window is hidden or minimised. Closing to the tray hides the window, and
 * WebView2 may not flip document.hidden then, so lib.rs also says "shown" true or false.
 */
export function useVisible(): boolean {
  const [page, setPage] = useState(() => !document.hidden);
  const [shown, setShown] = useState(true);
  useEffect(() => {
    const change = () => setPage(!document.hidden);
    document.addEventListener("visibilitychange", change);
    const off = listen<boolean>("shown", (e) => setShown(e.payload)).catch(() => undefined); // no Tauri: the page alone
    return () => {
      document.removeEventListener("visibilitychange", change);
      void off.then((un) => un?.());
    };
  }, []);
  return page && shown;
}

/**
 * A move between places ("place") or into and out of a plan ("plan"), as a React
 * transition so <ViewTransition> can run it. Only a typed transition animates: a keyboard
 * move is typed "keyboard", which nothing maps, so keyboard navigation is instant, and an
 * untyped commit (a Suspense reveal, a data update) never animates.
 */
export function move(update: () => void, keyboard: boolean, kind: "place" | "plan" = "place") {
  startTransition(() => {
    addTransitionType(keyboard ? "keyboard" : kind);
    update();
  });
}

/** The view-transition classes for a place change and for a plan's shared header. The
 * header morphs only when a plan opens or closes, never between two lists of tickers. */
export const PLACE = { place: "place", plan: "place", default: "none" };
export const MORPH = { plan: "morph", default: "none" };
/** A plan's shared-element name: a CSS ident, one per plan id. */
export const planName = (id: string) => `plan-${id.replace(/[^A-Za-z0-9_-]/g, "_")}`;

/** The spring as a WAAPI easing, from the token in today.css. */
export const spring = () =>
  getComputedStyle(document.documentElement).getPropertyValue("--ease-spring").trim() || "ease-out";

/** The New York calendar day, YYYY-MM-DD. */
export const nyDay = (now = new Date()) =>
  new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" }).format(now);

const SEEN = "ph.firstOpen"; // the NY day Today last revealed; memory and sessionStorage only
let seen: string | null = null;

/**
 * True once per NY day: the first time Today opens with data. The day is remembered in
 * memory and sessionStorage (never localStorage). Under Reduce Motion it is always false.
 */
export function firstOpen(now = new Date()): boolean {
  const day = nyDay(now);
  let stored: string | null = null;
  try {
    stored = sessionStorage.getItem(SEEN);
  } catch {
    // no storage: memory alone
  }
  if (seen === day || stored === day) return false;
  seen = day;
  try {
    sessionStorage.setItem(SEEN, day);
  } catch {
    // memory alone
  }
  return !reduced();
}
