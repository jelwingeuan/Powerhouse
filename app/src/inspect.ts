import { useSyncExternalStore } from "react";

/**
 * What the inspector shows: the selected marker, point or row. rows are what the screen
 * already knows (value, source, as of, licence); ref, when there is one, is read in full
 * through GET /record/<ref>. links are records to open in its place: when, what, and the opening.
 */
export type Inspected = { title: string; rows: [string, string][]; ref?: string | null; links?: { at: string; text: string; open: () => void }[] } | null;

let state: Inspected = null;
let from: HTMLElement | null = null; // what opened it: closing gives the focus back
const panel = () => document.querySelector(".inspector");
const listeners = new Set<() => void>();

export const inspector = {
  get: () => state,
  show(next: Inspected) {
    if (document.activeElement instanceof HTMLElement && !panel()?.contains(document.activeElement)) from = document.activeElement;
    state = next;
    listeners.forEach((f) => f());
  },
  close() {
    // First the focus: a row that names a record shows it on focus.
    if (panel()?.contains(document.activeElement)) from?.focus({ preventScroll: true });
    inspector.show(null);
  },
  subscribe(f: () => void) {
    listeners.add(f);
    return () => void listeners.delete(f);
  },
};

export const useInspected = () => useSyncExternalStore(inspector.subscribe, inspector.get);

/** A source's licence tags in words, a line each. */
export const licenceText = (l?: { personal_ok: boolean; no_train: boolean; purge_on_cancel: boolean } | null) =>
  l
    ? [l.personal_ok ? "For your own use" : "Not for personal use", l.no_train ? "Not for training AI" : "May train AI", l.purge_on_cancel ? "Deleted if you cancel the source" : "Kept if you cancel the source"].join("\n")
    : "—";
