import { useSyncExternalStore } from "react";

/**
 * The one selection: a cursor and a brushed range, both in x units (epoch seconds). Every
 * chart reads and writes it, so their crosshairs and zoom move together; later the journal
 * list filters on the range. Esc clears it.
 */
export type Selection = { cursor: number | null; range: [number, number] | null };

const EMPTY: Selection = { cursor: null, range: null };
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
    if (state.cursor !== null || state.range !== null) put(EMPTY);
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
