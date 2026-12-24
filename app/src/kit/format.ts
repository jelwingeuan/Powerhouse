/**
 * The one number formatter (prompts/powerhouse-ui-spec.md, Numbers). Unit and precision come
 * from the core; figures are tabular by CSS. A true minus (U+2212); ▲/▼ only on changes,
 * which are always signed. en only until a second string table ships.
 */
export const MINUS = "−";

const SUFFIX: Record<string, string> = { pct: "%", r: "R" };
const formats = new Map<number, Intl.NumberFormat>();
const digits = (p: number) => {
  if (!formats.has(p)) formats.set(p, new Intl.NumberFormat("en-US", { minimumFractionDigits: p, maximumFractionDigits: p }));
  return formats.get(p)!;
};

export const dir = (delta: number) => (delta > 0 ? "▲" : delta < 0 ? "▼" : "");

export function fmt(v: number | null | undefined, unit = "", precision = 0, change = false): string {
  if (v == null || !Number.isFinite(v)) return "—";
  const d = digits(precision).format(Math.abs(v));
  const zero = /^[0.,]+$/.test(d); // −0.004 at 2 decimals is 0.00, unsigned
  const sign = zero ? "" : v < 0 ? MINUS : change ? "+" : "";
  const body = unit === "usd" ? `$${d}` : `${d}${SUFFIX[unit] ?? ""}`;
  return `${sign}${body}${change && !zero ? ` ${dir(v)}` : ""}`;
}

/** The colour of a result or a change, from its printed sign, so a printed zero has none. */
export const toneOf = (text: string) => (text.startsWith("+") ? "up" : text.startsWith(MINUS) ? "down" : "");

/** "2026-11-25" (that day, 00:00 UTC), an ISO time, or epoch seconds, as epoch seconds. */
export function toSec(t: string | number): number {
  return typeof t === "number" ? t : Date.parse(t.length === 10 ? `${t}T00:00:00Z` : t) / 1000;
}

const DAY = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });

/** A day as "Wed 25 Nov"; a time as "1 Dec, 09:42", 24-hour, in the core's zone. */
export function when(t: string | number, kind = "day", tz = "UTC"): string {
  const d = new Date(toSec(t) * 1000);
  if (kind !== "time") return DAY.format(d);
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: tz }).format(d);
}

const UNITS: Record<string, string> = { s: "second", m: "minute", h: "hour", d: "day" };

/** "41s" -> "41 seconds", so a screen reader says the age in words. */
export function spoken(text: string): string {
  return text.replace(/(\d+)([smhd])\b/g, (_, n, u) => `${n} ${UNITS[u]}${n === "1" ? "" : "s"}`);
}

/** Age from `from` to `to`: 4s, 2m, 1h, 3d. */
export function age(from: string | number, to: string | number): string {
  const s = Math.max(0, Math.round(toSec(to) - toSec(from)));
  return s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}m` : s < 86400 ? `${Math.floor(s / 3600)}h` : `${Math.floor(s / 86400)}d`;
}

const SECONDS: Record<string, number> = { s: 1, m: 60, h: 3600, d: 86400, day: 86400, days: 86400 };
const seconds = (text: string | null | undefined) => {
  const m = text?.match(/(\d+)\s*(?:trading\s+)?(s|m|h|d|days?)\b/);
  return m ? Number(m[1]) * SECONDS[m[2]] : null;
};

/** How far a source's age has run toward its stale limit ("2m" of "1 trading day"), 0 to 1. */
export function ringFill(ageText: string | null | undefined, limit: string | null | undefined): number {
  const a = seconds(ageText);
  const l = seconds(limit);
  return a === null || !l ? 1 : Math.min(1, a / l);
}
