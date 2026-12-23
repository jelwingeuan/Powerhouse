import { useSyncExternalStore } from "react";

/** The two looks: the same data, words, order and keys in two layouts. kit.css and shell.css read html[data-look]. */
export type Look = "approach" | "gauge";
export const LOOKS: { id: Look; name: string }[] = [
  { id: "approach", name: "Approach" },
  { id: "gauge", name: "Gauge" },
];

const KEY = "powerhouse.look";
const read = (): Look => (localStorage.getItem(KEY) === "gauge" ? "gauge" : "approach");
const listeners = new Set<() => void>();

let now: Look;
function apply(next: Look) {
  now = document.documentElement.dataset.look = next;
  listeners.forEach((f) => f());
}
apply(read()); // before the first paint
// The tray flyout is another window on the same storage: it follows.
window.addEventListener("storage", (e) => e.key === KEY && apply(read()));

export const look = {
  get: () => now,
  set(next: Look) {
    localStorage.setItem(KEY, next);
    apply(next);
  },
  subscribe(f: () => void) {
    listeners.add(f);
    return () => void listeners.delete(f);
  },
};

export const useLook = () => useSyncExternalStore(look.subscribe, look.get);
