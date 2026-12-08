import { useSyncExternalStore } from "react";

/**
 * The one selection: a cursor and a brushed range, both in x units (epoch seconds), and the
 * positions picked in a chart that has no time axis (a bin, a group, a cell, points), with
 * its words and the chart it came from. Every chart reads and writes it, so their crosshairs
 * and zoom move together and Analysis › Me filters on it. Esc clears it.
 */
export type Selection = {
  cursor: number | null;
  range: [number, number] | null;
  ids: string[] | null;
  label: string | null;
  from: string | null;
};

const EMPTY: Selection = { cursor: null, range: null, ids: null, label: null, from: null };
let state = EMPTY;
const listeners = new Set<() => void>();
const put = (next: Selection) => {
  state = next;
  listeners.forEach((f) => f());
};

export const selection = {
  get: () => state,
  set: (next: Partial<Selection>) => put({ ...state, ...next }),
  clear() {
    if (state.cursor !== null || state.range !== null || state.ids !== null) put(EMPTY);
  },
  subscribe(f: () => void) {
    listeners.add(f);
    return () => void listeners.delete(f);
  },
};

export function useSelection(): Selection {
  return useSyncExternalStore(selection.subscribe, selection.get);
}

if (typeof window !== "undefined") {
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") selection.clear();
  });
}
