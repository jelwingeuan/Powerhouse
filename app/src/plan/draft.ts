import type { PlanFields } from "../core";
import { fmt } from "../kit/format";
import { places, type RailRow } from "../kit/railmath";
import { nyDay } from "../motion";
import { number } from "../Sheets";
import type { Price } from "../useToday";

/**
 * A plan while you type it, as plain arithmetic: which of your levels are prices, the side your
 * stop gives it, and what one share risks. It never fills in or proposes a level.
 */

/** The sheet's fields, as typed. */
export type Typed = Record<"symbol" | "lo" | "hi" | "stop" | "target" | "why" | "expiry" | "setup", string>;
export const EMPTY: Typed = { symbol: "", lo: "", hi: "", stop: "", target: "", why: "", expiry: "", setup: "" };
export type Errors = Partial<Record<keyof Typed, string>>;

const TICKER = /^[A-Z0-9][A-Z0-9.-]{0,14}$/; // as the core reads a watchlist

export function draftOf(t: Typed, today = nyDay()) {
  const errors: Errors = {};
  const price = (k: "lo" | "hi" | "stop" | "target") => {
    if (!t[k].trim()) return null;
    const v = number(t[k]);
    if (v > 0) return v;
    errors[k] = "That isn't a price. Type a number above 0.";
    return null;
  };
  const entry = [price("lo"), price("hi")].filter((v) => v !== null).sort((a, b) => a - b);
  const [stop, target] = [price("stop"), price("target")];
  const [lo, hi] = [entry[0], entry[entry.length - 1]];
  const symbol = t.symbol.trim().toUpperCase();
  if (symbol && !TICKER.test(symbol)) errors.symbol = "A ticker has only letters, digits, dots and dashes.";
  if (t.expiry && t.expiry < today) errors.expiry = "That day has passed.";
  const setup = t.setup.trim();
  if ([...setup].length > 40) errors.setup = "That's too long. Use at most 40 characters."; // a label in Me; plans.rs has the same limit

  const levels = lo !== undefined && stop !== null && !errors.lo && !errors.hi;
  const side = !levels ? null : stop < lo ? "LONG" : stop > hi ? "SHORT" : null;
  if (levels && !side) errors.stop = `Your stop is ${lo === hi ? "at your entry" : "inside your entry zone"}. A long's stop is below it, a short's above.`;
  const beyond = side && target !== null && (side === "LONG" ? target > hi : target < lo);
  if (side && target !== null && !beyond) errors.target = side === "LONG" ? "This is a long, so its target is above your entry." : "This is a short, so its target is below your entry.";

  /** What was left empty that a plan needs. */
  const missing: Errors = {
    ...(!symbol && { symbol: "Type the ticker." }),
    ...(!t.lo.trim() && !t.hi.trim() && { lo: "Type your entry." }),
    ...(!t.stop.trim() && { stop: "Type your stop." }),
  };
  if (!side) return { errors, missing, symbol, plan: null };

  // The end of the zone farthest from the stop: the larger risk, as the rule check counts it.
  const edge = side === "LONG" ? hi : lo;
  const risk = Math.abs(edge - stop!);
  const p = Math.max(...[...entry, stop!, risk].map(places));
  return {
    errors, missing, symbol,
    /** What the rail draws and the facts beside it. A target that can't be right isn't drawn. */
    plan: {
      side,
      row: (now: Price): RailRow => ({ plan_id: "", symbol, side, stop: stop!, entry: edge, target: beyond ? target : null, zone: { lo, hi }, price: now, rail: { pos: null, entry_lo: 0, entry_hi: 0 } }),
      words: side === "LONG" ? "Long: your stop is below your entry." : "Short: your stop is above your entry.",
      risk: fmt(risk, "", p),
      share: fmt((risk / edge) * 100, "pct", 2),
      reward: beyond ? `${fmt(Math.abs(target! - edge) / risk, "", 2)} to 1` : null,
      from: lo === hi ? null : fmt(edge, "", p),
      fields: { symbol, entry: lo === hi ? [lo] : [lo, hi], stop: stop!, target, why: t.why.trim() || null, expiry: t.expiry || null, setup: setup || null } satisfies PlanFields,
    },
  };
}
