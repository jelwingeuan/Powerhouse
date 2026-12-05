import { nice, ticks } from "d3-array";

export type Linear = ((v: number) => number) & { invert: (px: number) => number; ticks: (count?: number) => number[] };

/** Domain to range in a straight line; `niced` rounds the domain out to tick values. */
export function linear(domain: [number, number], [r0, r1]: [number, number], niced = false): Linear {
  const [d0, d1] = niced ? nice(domain[0], domain[1], 5) : domain;
  const k = d1 === d0 ? 0 : (r1 - r0) / (d1 - d0);
  const s = ((v: number) => r0 + (v - d0) * k) as Linear;
  s.invert = (px) => (k ? d0 + (px - r0) / k : d0);
  s.ticks = (count = 5) => ticks(d0, d1, count);
  return s;
}

export type Band = ((key: string) => number) & { width: number };

/** Equal bands for categories (heatmap rows, weeks); `pad` is the share of each band left empty. */
export function band(keys: string[], [r0, r1]: [number, number], pad = 0): Band {
  const step = keys.length ? (r1 - r0) / keys.length : 0;
  const index = new Map(keys.map((k, i) => [k, i]));
  const s = ((key: string) => r0 + (index.get(key) ?? NaN) * step + (step * pad) / 2) as Band;
  s.width = step * (1 - pad);
  return s;
}
