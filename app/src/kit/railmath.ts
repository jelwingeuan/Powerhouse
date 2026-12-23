import { tickStep } from "d3-array";
import type { TodayModel } from "../useToday";
import { fmt, spoken } from "./format";
import { stack, textWidth } from "./labels";

/**
 * The rail as plain arithmetic: where a plan's stop, entry zone, target and price sit, what
 * they say, and where the words go. Rail.tsx only draws it.
 */

/** A row of /today's closest. `zone` is the plan's two entry prices; an older service leaves it out. */
export type RailRow = TodayModel["closest"][number] & { zone?: { lo: number; hi: number } | null };
export type Scale = "plan" | "approach";
export type Size = "s" | "m" | "l";
type Where = "none" | "in" | "out" | "stop" | "target";

/** The decimals it takes to print `x` whole, 2 to 8. */
export function places(x: number): number {
  let p = 2;
  while (p < 8 && Math.abs(x * 10 ** p - Math.round(x * 10 ** p)) > 1e-6) p++;
  return p;
}

/** The zone's edge on the stop's side. From an older service it comes off the rail's fractions,
 *  which are rounded to 4 places, so it is rounded to what they can tell apart. */
function farEdge({ side, stop, entry, target, zone, rail }: RailRow): number {
  if (zone) return side === "SHORT" ? zone.hi : zone.lo;
  if (!(rail.entry_lo > 0 && rail.entry_lo < rail.entry_hi)) return entry; // one price, or cut off at the stop
  const span = (target ?? 2 * entry - stop) - stop;
  const tens = 10 ** Math.floor(-Math.log10(Math.abs(span) * 1e-4));
  return Math.round((stop + rail.entry_lo * span) * tens) / tens;
}

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** What a row says, in numbers and in words: the same on every surface and in both looks. */
export function read(row: RailRow) {
  const { side, stop, entry, target, price } = row;
  const dir = side === "SHORT" ? -1 : 1;
  const far = farEdge(row);
  const v = price.value !== null && !price.stale && !price.blind ? price.value : null;
  const p = Math.max(...[stop, far, entry, target ?? entry, v !== null && Math.abs(v) < 1 ? v : entry].map(places));
  const num = (x: number) => fmt(x, "", p);

  const edge = v !== null && Math.abs(v - far) < Math.abs(v - entry) ? far : entry; // the zone's edge nearest the price
  const where: Where =
    v === null ? "none"
    : (v - stop) * dir < 0 ? "stop"
    : target !== null && (v - target) * dir > 0 ? "target"
    : (v - far) * dir >= 0 && (v - entry) * dir <= 0 ? "in"
    : "out";
  const from = where === "stop" ? stop : where === "target" ? target! : edge;
  const gap = v === null || where === "in" ? 0 : Math.abs(v - from);
  const zone = far === entry ? "entry" : "zone";
  return {
    dir, stop, far, entry, target, v, edge, where,
    /** "0.48%" of price, "In your zone" or "Not known". */
    distance: v === null ? "Not known" : where === "in" ? (zone === "zone" ? "In your zone" : "At your entry") : fmt((gap / Math.abs(v)) * 100, "pct", 2),
    /** "0.68 above your zone", "500.00 past your stop", or nothing to add. */
    detail: where === "none" || where === "in" ? "" : where === "out" ? `${num(gap)} ${v! > from ? "above" : "below"} your ${zone}` : `${num(gap)} past your ${where}`,
    side: dir < 0 ? "Short, stop above" : "Long",
    /** The price as the core printed it, or why there is none. */
    price: v !== null ? price.text : price.stale ? "Stale price" : cap(price.text.replace(/^—\s*/, "")),
    stopText: num(stop),
    entryText: far === entry ? num(entry) : `${num(Math.min(far, entry))} to ${num(Math.max(far, entry))}`,
    targetText: target === null ? null : num(target),
  };
}
type Read = ReturnType<typeof read>;

/** The rail in words, for a screen reader: nothing on it is said only by the drawing. */
export function say(row: RailRow, { blocked, record }: { blocked?: boolean; record?: boolean } = {}): string {
  const r = read(row);
  const { age, source } = row.price;
  const price =
    r.v === null ? `${r.price}, distance not known` : `${record ? "Last price on your record, not live" : "Price"} ${r.price}, ${[r.distance.toLowerCase(), r.detail].filter(Boolean).join(", ")}`;
  return [
    `${blocked ? "Blocked. " : ""}${row.symbol}, ${r.side.toLowerCase()}`,
    price,
    `Stop ${r.stopText}, ${r.far === r.entry ? "entry" : "entry zone"} ${r.entryText}, ${r.targetText ? `target ${r.targetText}` : "no target set"}`,
    `${source}${age && `, ${/^\d+[smhd]$/.test(age) ? `${spoken(age)} old` : age}`}`,
  ].join(". ");
}

/** The approach look's shared dial: how many percent of price it shows on each side of the zone. */
export type Dial = { stop: number; target: number };

/** Percent of price from the nearest edge of the zone, the stop's side negative. */
const pct = (r: Read, x: number) => (((x - r.edge) * r.dir) / (Math.abs(r.v ?? r.edge) || 1)) * 100;

/** One dial for all the rows. An end more than three times the middle one's doesn't stretch it: it
 *  breaks off, and so does a plan past its stop, whose percentages are of a collapsed price. Neither
 *  side is under a quarter of the other, so the zone keeps its room. */
export function dialOf(rows: RailRow[]): Dial {
  const every = rows.map(read);
  const held = every.filter((r) => r.where !== "stop");
  const all = held.some((r) => r.v !== null) ? held : every;
  const reach = (xs: number[]) => {
    const s = xs.filter((x) => x > 0 && Number.isFinite(x)).sort((a, b) => a - b);
    const most = 3 * s[Math.floor((s.length - 1) / 2)];
    return s.length ? Math.ceil((Math.max(...s.filter((x) => x <= most)) + 0.1) * 2) / 2 : 0;
  };
  const ends = (rs: Read[]) => reach(rs.map((r) => pct(r, r.target ?? r.v ?? r.edge)));
  const stop = reach(all.map((r) => -pct(r, r.stop))) || 1;
  const target = ends(all.filter((r) => r.v !== null)) || ends(all) || stop;
  return { stop: Math.max(stop, target / 4), target: Math.max(target, stop / 4) };
}

/** The dial's marks from left to right, `at` 0 to 1; the whole steps carry a label ("2%"). */
export function marksOf({ stop, target }: Dial): { at: number; tall: boolean; text?: string }[] {
  const step = tickStep(0, stop + target, 4);
  const p = Math.max(0, -Math.floor(Math.log10(step) + 1e-9));
  const parts = Math.round(step / 10 ** Math.floor(Math.log10(step) + 1e-9)) === 5 ? 5 : 4;
  const out = [];
  for (let k = -Math.floor((stop / step) * parts); k <= (target / step) * parts; k++)
    if (k) out.push({ at: ((k * step) / parts + stop) / (stop + target), tall: k % parts === 0 || (parts === 4 && k % 2 === 0), text: k % parts ? undefined : fmt(Math.abs((k * step) / parts), "pct", p) });
  return out;
}

/** Where everything sits along the rail, in px from its start. */
export type Geometry = {
  stop: number;
  target: number | null;
  /** Where the slot ends when there is no target. */
  end: number;
  far: number;
  entry: number;
  edge: number;
  price: number | null;
  /** The ends drawn broken off, because they lie beyond the dial. */
  cut: { stop?: number; target?: number };
};

const clamp = (x: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, x));

/** Along a rail `width` px long: the stop at its left end and the target at its right ("plan"), or on the shared dial ("approach"). */
export function across(r: Read, width: number, scale: Scale, dial: Dial, small = false): Geometry {
  const end = r.target ?? 2 * r.entry - r.stop;
  const raw = (v: number) => (scale === "plan" ? (v - r.stop) / (end - r.stop || 1) : (pct(r, v) + dial.stop) / (dial.stop + dial.target)) * width;
  const room = small ? 10 : Math.min(40, width / 10); // what a broken end takes
  const off = { stop: raw(r.stop) < -1e-6, target: r.target !== null && raw(r.target) > width + 1e-6 };
  const lo = off.stop ? room : 0;
  const hi = off.target ? width - room : width;
  const at = (v: number) => clamp(raw(v), lo, hi);
  // On the dial a price past an end stands at its true place. Beyond the dial it is at the rail's
  // end, with a break between it and the post (or, when the post is beyond too, after both).
  const dialled = scale === "approach" && r.v !== null;
  const lost = { stop: dialled && r.where === "stop" && raw(r.v!) < 0, target: dialled && r.where === "target" && raw(r.v!) > width };
  const gap = room * 0.6;
  const stop = off.stop ? (lost.stop ? gap : 2) : Math.max(at(r.stop), lost.stop ? room : 0);
  const target = r.target === null ? null : off.target ? width - (lost.target ? gap : 2) : Math.min(at(r.target), lost.target ? width - room : width);
  const beyond = (x: number) => (x < lo ? room * 0.4 : x > hi ? (off.target ? width - room * 0.4 : width) : x);
  return {
    stop, target,
    end: target ?? width,
    far: at(r.far), entry: at(r.entry), edge: at(r.edge),
    price: r.v === null ? null : lost.stop ? 2 : lost.target ? width - 2 : !dialled && r.where === "stop" ? stop : !dialled && r.where === "target" ? target : beyond(raw(r.v)),
    cut: { ...((off.stop || lost.stop) && { stop: off.stop ? lo : gap }), ...((off.target || lost.target) && { target: off.target ? hi : width - gap }) },
  };
}

/** Up a chart's own price axis, where the price keeps its true level past the stop or the target. */
export function upright(r: Read, height: number, y: (v: number) => number): Geometry {
  const at = (v: number) => clamp(y(v), 0, height);
  const target = r.target === null ? null : at(r.target);
  return { stop: at(r.stop), target, end: target ?? (r.dir > 0 ? 0 : height), far: at(r.far), entry: at(r.entry), edge: at(r.edge), price: r.v === null ? null : at(r.v), cut: {} };
}

export type Label = { key: "stop" | "entry" | "target"; left: number; w: number; row: number; text: string; word: string; end?: boolean };
const GAP = 12; // px between two labels

/** The labels, moved the least it takes to clear each other inside 0–width, in their order along
 *  the rail; null when they can't share the row. */
function inOneRow(ls: Label[], width: number, row = 0): Label[] | null {
  if (ls.reduce((sum, l) => sum + l.w, (ls.length - 1) * GAP) > width) return null;
  let last = 0;
  const boxes = ls.map((l) => ({ ...l, row, h: l.w + GAP, y: (last = Math.max(last, l.left + (l.w + GAP) / 2)) }));
  return stack(boxes, width + GAP).map(({ y, h, ...l }) => ({ ...l, left: y - h / 2 }));
}

/** The px text takes at `size` px. kit/labels estimates 11 px text. */
const wide = (text: string, size: number, bold = false) => Math.ceil((textWidth(text, bold) * size) / 11);

/** Stop, entry and target under the rail: in one row; else shorter, without their words ("plan")
 *  or a trailing .00 ("approach"); else the entry on a row of its own; else none (the accessible
 *  name still has them). */
export function labelsOf(r: Read, g: Geometry, width: number, scale: Scale, size: Size, body: number): Label[] {
  const build = (full: boolean): Label[] => {
    const make = (key: Label["key"], text: string, word: string, left: (w: number) => number): Label => {
      const t = size === "l" && scale === "plan" ? "" : full || scale === "plan" ? text : text.replace(/\.00\b/g, "");
      const k = full || !t || scale === "approach" ? word : "";
      const [tw, kw] = [wide(t, body, true), wide(k, body)];
      const w = scale === "plan" ? tw + kw + (t && k ? 4 : 0) : Math.max(tw, kw);
      return { key, text: t, word: k, w, row: 0, left: left(w) };
    };
    const none = r.targetText === null;
    const end = !none && g.target! > width * 0.9;
    // Under the zone, whichever side of the list's one entry line it is on.
    const right = Math.max(g.far, g.entry) > g.edge;
    if (scale === "plan")
      return [
        make("stop", r.stopText, "Stop", () => 0),
        make("entry", r.entryText, "Entry", (w) => (g.far + g.entry - w) / 2),
        make("target", r.targetText ?? "", none ? "No target set" : "Target", (w) => width - w),
      ];
    return [
      make("stop", r.stopText, "Stop", () => g.stop - 2),
      { ...make("entry", r.entryText, r.far === r.entry ? "Your entry" : "Your entry zone", (w) => (right ? g.edge + 8 : g.edge - 8 - w)), end: !right },
      { ...make("target", r.targetText ?? "", none ? "No target set" : "Target", (w) => (none ? width * 0.72 - w / 2 : g.target! - (end ? w : w / 2))), end },
    ];
  };
  const two = ([stop, entry, target]: Label[]) => {
    const [a, b] = [inOneRow([stop, target], width), inOneRow([entry], width, 1)];
    return a && b && [...a, ...b];
  };
  // On the dial the entry's words stay beside the list's one line, off it, and the other two make way.
  const beside = ([stop, entry, target]: Label[]) => {
    const s = Math.min(Math.max(0, stop.left), entry.left - GAP - stop.w);
    const t = Math.max(Math.min(target.left, width - target.w), entry.left + entry.w + GAP);
    return s >= 0 && t + target.w <= width ? [{ ...stop, left: s }, entry, { ...target, left: t }] : null;
  };
  const [full, short] = [build(true), build(false)];
  const first = scale === "plan" ? inOneRow(full, width) : (beside(full) ?? beside(short));
  return first ?? inOneRow(short, width) ?? two(full) ?? two(short) ?? [];
}

/** The price and, while they fit, its distance past an end and its source and age, beside the
 *  marker. `big`: in 28 px. `over`: neither side has room, so the stem stops under it. */
export type Flag = { left: number; w: number; big: boolean; flip: boolean; over: boolean; note: boolean; meta: boolean };

export function flagOf(r: Read, g: Geometry, width: number, o: { scale: Scale; size: Size; body: number; source: string; age: string; aside?: number }): Flag {
  const big = r.v !== null && (o.size === "l" || o.scale === "approach") && wide(r.price, 28, true) <= width;
  const font = big ? 28 : r.v === null && o.scale === "plan" && o.size !== "l" ? o.body : 15;
  const gap = big ? 12 : 8;
  const meta = o.aside ?? wide(o.source, o.body - 2) + wide(o.age, o.body - 2) + 20; // the ring and its gaps
  const value = wide(r.price, font, true);
  const past = r.where === "stop" || r.where === "target";
  const note = past ? wide(r.detail, o.body) + gap : 0;
  const pad = o.size === "l" ? 14 : 11;
  const x = g.price ?? (o.scale === "plan" ? -pad : g.edge);
  // Away from the line at the zone's edge when the rail has one, else to the right; the other side if only that has room.
  const leftFirst = o.scale === "approach" && g.price !== null && g.price < g.edge;
  const says = [[value + note + gap + meta, past, true], [value + note, past, false], [value, false, false]] as const;
  const sides = [leftFirst, !leftFirst];
  // On the dial it sheds words, which the row then says in its own column, before it crosses the line.
  for (const [[w, n, m], flip] of o.scale === "approach" ? sides.flatMap((f) => says.map((v) => [v, f] as const)) : says.flatMap((v) => sides.map((f) => [v, f] as const))) {
    const left = flip ? x - pad - w : x + pad;
    if (left >= 0 && left + w <= width) return { left, w, big, flip, over: false, note: n, meta: m };
  }
  return { left: clamp(x - value / 2, 0, Math.max(0, width - value)), w: value, big, flip: false, over: true, note: false, meta: false };
}
