import { cleanup, fireEvent, render, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { textWidth } from "./labels";
import { selection } from "./selection";
import { TimeChart } from "./TimeChart";
import type { Analysis } from "./types";

// uPlot draws on a canvas, which jsdom lacks: a stand-in with its API and a linear x.
const { made, FakeUPlot } = vi.hoisted(() => {
  const made: InstanceType<typeof FakeUPlot>[] = [];
  class FakeUPlot {
    static paths = { stepped: () => () => null };
    over = document.createElement("div");
    scales = { x: { min: 0, max: 1 }, y: { min: 0, max: 1 } };
    destroy = vi.fn();
    setSize = vi.fn();
    redraw = vi.fn();
    setScale = vi.fn((_: string, r: { min: number; max: number }) => (this.scales.x = r));
    constructor(
      public opts: unknown,
      public data: number[][],
      target: HTMLElement,
    ) {
      target.appendChild(this.over);
      this.scales.x = { min: data[0][0], max: data[0][data[0].length - 1] };
      made.push(this);
    }
    valToPos(v: number, key: string) {
      const { min, max } = key === "x" ? this.scales.x : this.scales.y;
      return ((v - min) / (max - min || 1)) * 500;
    }
    posToVal(px: number) {
      const { min, max } = this.scales.x;
      return min + (px / 500) * (max - min);
    }
  }
  return { made, FakeUPlot };
});
vi.mock("uplot", () => ({ default: FakeUPlot }));

afterEach(() => {
  cleanup();
  selection.clear();
  made.length = 0;
});

const days = ["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30", "2026-12-01"];
const a: Analysis = {
  schema: "powerhouse.analysis/1",
  view: "market",
  as_of: "2026-12-01T14:42:00+00:00",
  flags: ["ok", "stale", "blind", "no data", "expired"],
  sources: {
    breadth_csv: { label: "Monty breadth data", feed: "csv", as_of: "2026-11-30", age: "1h", limit: "2 trading days", state: "ok", since: null, licence: { personal_ok: true, no_train: true, purge_on_cancel: false }, expires: null, note: null },
  },
  charts: [
    {
      id: "market.breadth",
      title: "Breadth",
      kind: "lanes",
      x: { kind: "day", from: days[0], to: days[6] },
      state: "ok",
      n: 7,
      series: [{ id: "b", label: "Breadth index, 8-day", mark: "line", unit: "ratio", precision: 2, src: "breadth_csv", t: days, v: [0.5, 0.52, 0.55, null, 0.58, 0.6, 0.62], flag: [0, 0, 0, 3, 0, 0, 0] }],
    },
  ],
};
const chart = a.charts![0];

async function two() {
  const view = render(
    <>
      <TimeChart analysis={a} chart={chart} />
      <TimeChart analysis={a} chart={chart} />
    </>,
  );
  await waitFor(() => expect(made).toHaveLength(2));
  return view;
}
const hairs = (c: HTMLElement) => [...c.querySelectorAll(".kit-xhair")].map((h) => h.getAttribute("data-x"));

test("uPlot loads with the chart, draws marks only, and is destroyed on unmount", async () => {
  const { unmount, container } = await two();
  const opts = (made[0] as unknown as { opts: { axes: { show: boolean }[]; legend: { show: boolean } } }).opts;
  expect(opts.axes.every((x) => !x.show)).toBe(true); // axes and labels are DOM
  expect(opts.legend.show).toBe(false);
  expect(made[0].data[1]).toEqual([0.5, 0.52, 0.55, null, 0.58, 0.6, 0.62]);
  expect(container.querySelectorAll(".kit-xtick").length).toBeGreaterThan(1);
  unmount();
  for (const u of made) expect(u.destroy).toHaveBeenCalledTimes(1);
});

test("the cursor moves in step on both charts, with value, source and age", async () => {
  const { container } = await two();
  const [first] = container.querySelectorAll<HTMLElement>(".kit-time");
  fireEvent.keyDown(first, { key: "ArrowLeft" });
  fireEvent.keyDown(first, { key: "ArrowLeft" });
  const x = String(Date.UTC(2026, 10, 30) / 1000);
  expect(hairs(container)).toEqual([x, x]);
  expect(container.querySelector(".kit-tip")!.textContent).toContain("0.60 · Monty breadth data · 1h");
  fireEvent.keyDown(window, { key: "Escape" });
  expect(hairs(container)).toEqual([]);
});

test("a drag zooms both charts, double-click and 0 reset, + zooms around the cursor", async () => {
  const { container } = await two();
  const hit = container.querySelector<HTMLElement>(".kit-hit")!;
  fireEvent.pointerDown(hit, { button: 0, clientX: 100, pointerId: 1 });
  fireEvent.pointerMove(hit, { clientX: 300, pointerId: 1 });
  expect(container.querySelector(".kit-brush")).toBeTruthy();
  fireEvent.pointerUp(hit, { clientX: 300, pointerId: 1 });
  const range = selection.get().range!;
  expect(range).toBeTruthy();
  for (const u of made) expect(u.setScale).toHaveBeenLastCalledWith("x", { min: range[0], max: range[1] });
  fireEvent.doubleClick(hit);
  expect(selection.get().range).toBeNull();
  const [first] = container.querySelectorAll<HTMLElement>(".kit-time");
  fireEvent.keyDown(first, { key: "+" });
  expect(selection.get().range).not.toBeNull();
  fireEvent.keyDown(first, { key: "0" });
  expect(selection.get().range).toBeNull();
});

test("a group under n 30 is a gap and reads hidden; others carry their n", async () => {
  const grouped = { ...chart, series: [{ ...chart.series[0], v: [0.5, 0.52, 0.55, 0.56, 0.58, 0.6, 0.62], flag: null, n: [40, 40, 9, 40, 40, 40, 40] }] };
  const { container } = render(<TimeChart analysis={a} chart={grouped} />);
  await waitFor(() => expect(made).toHaveLength(1));
  expect(made[0].data[1]).toEqual([0.5, 0.52, null, 0.56, 0.58, 0.6, 0.62]);
  const box = container.querySelector<HTMLElement>(".kit-time")!;
  fireEvent.keyDown(box, { key: "Home" });
  fireEvent.keyDown(box, { key: "ArrowRight", shiftKey: true }); // five on: Mon 30 Nov
  fireEvent.keyDown(box, { key: "ArrowLeft" }); // one back: Fri 27 Nov
  expect(container.querySelector(".kit-tip")!.textContent).toContain("0.58 · n 40");
  fireEvent.keyDown(box, { key: "Home" });
  fireEvent.keyDown(box, { key: "ArrowRight" });
  fireEvent.keyDown(box, { key: "ArrowRight" });
  expect(container.querySelector(".kit-tip")!.textContent).toContain("hidden · n 9");
  expect(container.querySelector("[aria-live]")!.textContent).toContain("hidden · n 9");
});

test("focus starts on the newest point and reads it; End, and leaving clears", async () => {
  const { container } = render(<TimeChart analysis={a} chart={chart} />);
  await waitFor(() => expect(made).toHaveLength(1));
  const box = container.querySelector<HTMLElement>(".kit-time")!;
  const live = box.querySelector("[aria-live]")!;
  fireEvent.focus(box);
  expect(hairs(container)).toEqual([String(Date.UTC(2026, 11, 1) / 1000)]);
  expect(live.textContent).toBe("Tue 1 Dec. Breadth index, 8-day 0.62, Monty breadth data, 1 hour old");
  fireEvent.keyDown(box, { key: "Home" });
  fireEvent.keyDown(box, { key: "End" });
  expect(hairs(container)).toEqual([String(Date.UTC(2026, 11, 1) / 1000)]);
  fireEvent.blur(box);
  expect(hairs(container)).toEqual([]);
  expect(live.textContent).toBe("");
});

test("a blind live tail is fogged; the points before it stay", async () => {
  const blind = { ...chart, series: [{ ...chart.series[0], flag: [0, 0, 0, 3, 0, 0, 2] }] };
  const { container } = render(<TimeChart analysis={a} chart={blind} />);
  await waitFor(() => expect(made).toHaveLength(1));
  expect(container.querySelector(".kit-tail.fog")!.textContent).toBe("blind");
  expect(container.querySelector<HTMLElement>(".kit-tail")!.style.left).toMatch(/12px\)$/); // at least 12 px wide
  expect(made[0].data[1]).toEqual([0.5, 0.52, 0.55, null, 0.58, 0.6, null]);
});

/** The chart with one value everywhere, on the first n days. */
const priced = (n: number, v: number, over = {}) => ({ ...chart, series: [{ ...chart.series[0], unit: "", t: days.slice(0, n), v: days.slice(0, n).map((_, i) => v + i), flag: null, ...over }] });
const room = (k: number) => (made[k] as unknown as { opts: { padding: [number, () => number] } }).opts.padding[1]();

test("the first date starts inside the plot, and no date is centred by CSS", async () => {
  const { container } = render(<TimeChart analysis={a} chart={chart} />);
  await waitFor(() => expect(made).toHaveLength(1));
  expect(container.querySelector<HTMLElement>(".kit-xtick")!.style.left).toBe("0px");
  const css = (await import("./kit.css?raw")).default;
  expect(css.match(/\.kit-xtick \{[^}]*\}/)![0]).not.toContain("transform");
});

test("the right margin grows to hold a long price, and stays as it is for a short one", async () => {
  render(<TimeChart analysis={a} chart={priced(7, 1_234_567.89)} />);
  render(<TimeChart analysis={a} chart={priced(7, 61)} />);
  await waitFor(() => expect(made).toHaveLength(2));
  expect(room(0)).toBeGreaterThanOrEqual(6 + textWidth("1,234,567.89"));
  expect(room(1)).toBe(56);
});

test("one single day has its place, date and value", async () => {
  const { container } = render(<TimeChart analysis={a} chart={priced(1, 1_234_567.89)} />);
  await waitFor(() => expect(made).toHaveLength(1));
  const at = Date.UTC(2026, 10, 23) / 1000;
  await waitFor(() => expect(made[0].setScale).toHaveBeenCalled());
  const { min, max } = made[0].scales.x;
  expect(min).toBeLessThan(at);
  expect(max).toBeGreaterThan(at);
  const dates = [...container.querySelectorAll<HTMLElement>(".kit-xtick")];
  expect(dates.map((d) => d.textContent)).toEqual(["Mon 23 Nov"]);
  expect(parseFloat(dates[0].style.left)).toBeGreaterThanOrEqual(0);
});

test("a count's labels are whole and none repeats", async () => {
  const { container } = render(<TimeChart analysis={a} chart={priced(7, 7, { unit: "count", precision: 0, v: [7, 8, 7, 7, 8, 7, 7] })} height={96} />);
  await waitFor(() => expect(made).toHaveLength(1));
  made[0].scales.y = { min: 6.9, max: 8.1 };
  fireEvent.focus(container.querySelector(".kit-time")!); // draw again
  expect([...container.querySelectorAll(".kit-ytick")].map((t) => t.textContent)).toEqual(["7", "8"]);
});
