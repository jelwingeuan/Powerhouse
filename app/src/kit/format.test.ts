import { expect, test } from "vitest";
import { age, fmt, MINUS, ringFill, spoken, toSec, when } from "./format";
import { band, linear } from "./scale";

test("a negative value takes the true minus, never a hyphen", () => {
  expect(MINUS).toBe("−");
  expect(fmt(-4.1, "pct", 1)).toBe("−4.1%");
  expect(fmt(-1234.5, "price", 2)).toBe("−1,234.50");
  expect(fmt(-1.2, "usd", 2)).toBe("−$1.20");
  expect(fmt(-0.004, "price", 2)).toBe("0.00"); // rounds to zero: unsigned
  expect(fmt(-4.1, "pct", 1)).not.toContain("-");
});

test("▲/▼ only on changes, and a change is always signed", () => {
  expect(fmt(4.1, "pct", 1)).toBe("4.1%");
  expect(fmt(-4.1, "pct", 1)).toBe("−4.1%");
  expect(fmt(0.4, "r", 1, true)).toBe("+0.4R ▲");
  expect(fmt(-4.1, "pct", 1, true)).toBe("−4.1% ▼");
  expect(fmt(0, "pct", 1, true)).toBe("0.0%");
});

test("precision and unit come from the core; no value is a dash", () => {
  expect(fmt(141.875, "price", 2)).toBe("141.88");
  expect(fmt(0.6, "ratio", 2)).toBe("0.60");
  expect(fmt(60, "pct", 0)).toBe("60%");
  expect(fmt(5, "count", 0)).toBe("5");
  expect(fmt(null, "pct", 0)).toBe("—");
  expect(fmt(Number.NaN)).toBe("—");
});

test("times, ages and rings", () => {
  expect(toSec("2026-11-25")).toBe(Date.UTC(2026, 10, 25) / 1000);
  expect(toSec(1764600000)).toBe(1764600000);
  expect(when("2026-11-25")).toBe("Wed 25 Nov");
  expect(when("2026-12-01T14:42:00+00:00", "time", "America/New_York")).toBe("1 Dec, 09:42");
  expect(age("2026-12-01T14:41:56+00:00", "2026-12-01T14:42:00+00:00")).toBe("4s");
  expect(age("2026-12-01T13:30:00+00:00", "2026-12-01T14:42:00+00:00")).toBe("1h");
  expect(age("2026-11-27", "2026-12-01T14:42:00+00:00")).toBe("4d");
  expect(spoken("stale 4d")).toBe("stale 4 days");
  expect(ringFill("1h", "1 trading day")).toBeCloseTo(1 / 24);
  expect(ringFill("97h", "1 trading day")).toBe(1);
  expect(ringFill(null, "1 trading day")).toBe(1); // unknown reads as old, never as fresh
});

test("linear and band scales", () => {
  const y = linear([0, 100], [67, 20]);
  expect(y(0)).toBe(67);
  expect(y(100)).toBe(20);
  expect(y.invert(20)).toBe(100);
  expect(linear([0.13, 0.91], [0, 1], true).ticks(5)).toEqual([0, 0.2, 0.4, 0.6, 0.8, 1]);
  const b = band(["Technology", "Energy"], [0, 100], 0.2);
  expect(b("Energy")).toBe(55);
  expect(b.width).toBe(40);
});
