import { ticks } from "d3-array";

/**
 * Where a chart's labels go, as plain arithmetic on widths in px: no label touches another
 * or leaves its frame. The widths are estimated from the text, so every engine (and the
 * tests, which have no layout) places the same labels.
 */

const GAP = 6; // px between two labels on one row
export const LINE = 16; // px, one line of 11 px text

/** A little over the width of 11 px text in the system font, in px; `bold` for a weight of 600. */
export function textWidth(text: string, bold = false): number {
  let em = 0;
  for (const c of text) em += /[ .,:;'·|!()]/.test(c) ? 0.3 : /[ijltfrI]/.test(c) ? 0.34 : /[a-z]/.test(c) ? 0.62 : /\d/.test(c) ? 0.64 : 0.8;
  return Math.ceil(em * 11 * (bold ? 1.04 : 1));
}

/** Moves a `w` px wide label the least it takes to sit inside lo–hi. */
const keepIn = (left: number, w: number, [lo, hi]: [number, number]) => Math.max(lo, Math.min(left, hi - w));

export type XLabel = { key: number; left: number; w: number; text: string };

/** Labels for up to about six of n points, centred on them inside the frame: fewer when they'd touch. */
export function xLabels(n: number, at: (i: number) => { x: number; text: string }, frame: [number, number]): XLabel[] {
  for (let count = 5; n > 0; count--) {
    const all = ticks(0, n - 1, count).filter(Number.isInteger).map((i) => {
      const { x, text } = at(i);
      const w = textWidth(text);
      return { key: i, left: keepIn(x - w / 2, w, frame), w, text };
    });
    const clear = all.every((l, i) => !i || l.left >= all[i - 1].left + all[i - 1].w + GAP);
    if (clear || count === 1) return clear ? all : all.slice(0, 1);
  }
  return [];
}

/** Y tick values for a plot `height` px tall, only ones the printed precision can tell apart
 *  (a count of 7.5 would print as 8). */
export function yTicks([lo, hi]: [number, number], height: number, precision = 0): number[] {
  const p = 10 ** precision;
  return ticks(lo, hi, Math.max(2, Math.min(4, Math.floor(height / 40)))).filter((v) => Math.abs(v * p - Math.round(v * p)) < 1e-6);
}

/** Labels that start at their `left`: kept in the frame, each on the first row (0 is nearest the plot) where it touches none before it. */
export function inRows<T extends { left: number; text: string }>(labels: T[], frame: [number, number]): (T & { w: number; row: number })[] {
  const out: (T & { w: number; row: number })[] = [];
  for (const l of labels) {
    const w = textWidth(l.text);
    const left = keepIn(l.left, w, frame);
    let row = 0;
    while (out.some((o) => o.row === row && left < o.left + o.w + GAP && o.left < left + w + GAP)) row++;
    out.push({ ...l, left, w, row });
  }
  return out;
}

/** Labels beside a price scale, centred on `y` and `h` tall: pushed down off the one above, then back up from the frame's foot. */
export function stack<T extends { y: number; h: number }>(labels: T[], bottom: number): T[] {
  const out = [...labels].sort((a, b) => a.y - b.y).map((l) => ({ ...l }));
  out.forEach((l, i) => (l.y = Math.max(l.y, i ? out[i - 1].y + (out[i - 1].h + l.h) / 2 : l.h / 2)));
  for (let i = out.length - 1; i >= 0; i--) out[i].y = Math.min(out[i].y, i < out.length - 1 ? out[i + 1].y - (out[i + 1].h + out[i].h) / 2 : bottom - out[i].h / 2);
  return out;
}
