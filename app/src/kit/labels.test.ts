import { describe, expect, test } from "vitest";
import { fmt } from "./format";
import { stack, textWidth, xLabels, yTicks } from "./labels";

/** Left to right on one row: none touches the next, none leaves lo–hi. */
const clear = (ls: { left: number; w: number }[], [lo, hi]: [number, number]) =>
  ls.forEach((l, i) => {
    expect(l.left).toBeGreaterThanOrEqual(i ? ls[i - 1].left + ls[i - 1].w : lo);
    expect(l.left + l.w).toBeLessThanOrEqual(hi);
  });

// Widths in px as Chrome lays them out on a Mac, 11 px with tabular figures.
test.each([
  ["66,000.00", false, 55.6],
  ["Wed 23 Sept", false, 67.9],
  ["Mon 24 Aug", false, 63.1],
  ["plan written", false, 61.9],
  ["Ahead · nothing drawn", false, 117.8],
  ["60,500.00–61,200.00", true, 123.2],
] as const)("the estimate for %s is never under its real width, nor far over", (text, bold, real) => {
  expect(textWidth(text, bold)).toBeGreaterThanOrEqual(real);
  expect(textWidth(text, bold)).toBeLessThan(real * 1.15);
});

describe("x labels", () => {
  const day = (n: number, width: number) => (i: number) => ({ x: n > 1 ? (i / (n - 1)) * width : width / 2, text: "Wed 23 Sept" });

  test("the first date starts at the plot's left edge, not half outside it", () => {
    const ls = xLabels(120, day(120, 680), [0, 736]);
    expect(ls[0].left).toBe(0);
    expect(ls.length).toBeGreaterThanOrEqual(5);
    clear(ls, [0, 736]);
  });

  test.each([1100, 700, 342, 280, 160, 80])("in a plot %i px wide none touches another or leaves the frame", (width) => {
    for (const n of [1, 2, 3, 7, 20, 120]) {
      const ls = xLabels(n, day(n, width), [0, width]);
      expect(ls.length).toBeGreaterThan(0);
      clear(ls, [0, width]);
    }
  });

  test("one single day is one label; no data is none", () => {
    expect(xLabels(1, () => ({ x: 0, text: "Tue 4 Aug" }), [0, 300])).toEqual([{ key: 0, left: 0, w: textWidth("Tue 4 Aug"), text: "Tue 4 Aug" }]);
    expect(xLabels(0, () => ({ x: 0, text: "" }), [0, 300])).toEqual([]);
  });
});

describe("y ticks", () => {
  test("a count's ticks are whole and distinct: 7 and 8, never 8, 8, 7", () => {
    expect(yTicks([6.9, 8.1], 96)).toEqual([7, 8]);
    expect(yTicks([0, 25], 96).every(Number.isInteger)).toBe(true);
  });

  test("at any precision no two ticks print the same", () => {
    for (const [p, lo, hi] of [[0, 0, 3], [0, 137.2, 138.4], [1, 0.1, 0.4], [2, 0.49, 0.53], [2, 1_234_567.8, 1_234_567.95]] as const)
      for (const h of [72, 96, 180, 300]) {
        const said = yTicks([lo, hi], h, p).map((v) => fmt(v, "", p));
        expect(said.length).toBeGreaterThan(0);
        expect(new Set(said).size).toBe(said.length);
      }
  });
});

describe("labels beside the price scale", () => {
  test("five levels at almost one price stack without touching, inside the plot, in price order", () => {
    for (const y of [2, 130, 266]) {
      const ls = stack([y, y + 1, y, y + 2, y + 3].map((v, i) => ({ y: v, h: i === 2 ? 32 : 16 })), 268);
      ls.forEach((l, i) => expect(l.y - l.h / 2).toBeGreaterThanOrEqual(i ? ls[i - 1].y + ls[i - 1].h / 2 : 0));
      expect(ls[4].y + ls[4].h / 2).toBeLessThanOrEqual(268);
    }
  });

  test("levels with room stay at their price", () => {
    expect(stack([{ y: 200, h: 16 }, { y: 20, h: 16 }], 268).map((l) => l.y)).toEqual([20, 200]);
  });
});
