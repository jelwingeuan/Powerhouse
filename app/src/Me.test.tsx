import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import Analysis from "./Analysis";
import { coreGet } from "./core";
import { inspector } from "./inspect";
import { Inspector } from "./Inspector";
import { selection } from "./kit/selection";
import type { Analysis as Model, Chart, Rows } from "./kit/types";
import example from "../../docs/design/ui-v2/analysis-contract.example.json";
import css from "./analysis.css?raw";

vi.mock("./core", () => ({ ack: vi.fn(), coreGet: vi.fn() }));

// uPlot draws on a canvas, which jsdom lacks: a stand-in with its API and linear scales.
const { made, FakeUPlot } = vi.hoisted(() => {
  const made: unknown[] = [];
  class FakeUPlot {
    static paths = { stepped: () => null };
    over = document.createElement("div");
    scales = { x: { min: 0, max: 1 }, y: { min: 0, max: 1 } };
    destroy = vi.fn();
    setSize = vi.fn();
    redraw = vi.fn();
    setScale = vi.fn((_: string, r: { min: number; max: number }) => (this.scales.x = r));
    constructor(_opts: unknown, _data: unknown, target: HTMLElement) {
      target.appendChild(this.over);
      made.push(this);
    }
    valToPos(v: number, key: "x" | "y") {
      const { min, max } = this.scales[key];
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

const BANNED = /buy|sell|trade|send|execute|place/i;
const copy = <T,>(x: T): T => JSON.parse(JSON.stringify(x));
const SETUPS = [...Array(80).fill("breakout"), ...Array(50).fill("pullback"), ...Array(18).fill("base"), ...Array(12).fill("range")];

/** Synthetic only: 160 closed positions on 80 weekdays from 1 Jun 2026 (two a day, both in EDT), and 4 open. */
function synthetic(): Model {
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const r: Rows = { id: [], plan_id: [], symbol: [], setup: [], regime: [], side: [], opened: [], closed: [], r: [], mae_r: [], mfe_r: [], gate_override: [], state: [], src: [], asof: [] };
  const days: Date[] = [];
  for (let d = new Date("2026-06-01T00:00:00Z"); days.length < 82; d = new Date(d.getTime() + 86400000)) if (d.getUTCDay() % 6) days.push(d);
  for (let k = 0; k < 164; k++) {
    const day = days[Math.floor(k / 2)];
    const monday = day.getUTCDay() === 1;
    const opened = new Date(day.getTime() + (k % 2 === 0 || monday ? 13.75 : 17.5) * 3600000); // 09:45 or 13:30 ET
    const open = k >= 160;
    const R = Math.round((rnd() * 4 - 1.2) * 10) / 10;
    r.id.push(`J-${1000 + k}`);
    r.plan_id.push(`P-${k % 9}`);
    r.symbol.push(["NVDA", "AMD", "AAPL", "MSFT"][k % 4]);
    r.setup.push(open ? "breakout" : SETUPS[k]);
    r.regime.push(k % 3 ? "new entries allowed · 60" : "cash priority · 20");
    r.side.push("LONG");
    r.opened.push(opened.toISOString());
    const closed = new Date(opened.getTime() + 2 * 86400000).toISOString();
    r.closed.push(open ? null : closed);
    r.r.push(open ? null : R);
    r.mae_r.push(open ? null : -Math.round(rnd() * 12) / 10);
    r.mfe_r.push(open ? null : Math.max(0, R) + Math.round(rnd() * 10) / 10);
    r.gate_override.push(k % 20 === 0 ? "earnings" : null);
    r.state.push(open ? "open" : "closed");
    r.src.push(k % 2 ? "your fill, typed" : "your fill, CSV");
    r.asof.push(open ? opened.toISOString() : closed);
  }
  const me = copy(example.me) as unknown as Model;
  const ratings: Chart = {
    id: "me.ratings",
    title: "Alerts you rated",
    headline: "Price watcher alerts were rated useful 78% of the time (n 40).",
    kind: "ratings",
    state: "ok",
    n: 52,
    y: { kind: "category", values: ["price watcher", "filings watcher"] },
    series: [
      { id: "useful", label: "Useful", src: "journal", y: ["price watcher", "filings watcher"], v: [31, 8], asof: ["2026-12-01T13:00:00+00:00", "2026-11-30T20:00:00+00:00"] },
      { id: "noise", label: "Noise", src: "journal", y: ["price watcher", "filings watcher"], v: [9, 4], asof: ["2026-12-01T13:00:00+00:00", "2026-11-30T20:00:00+00:00"] },
    ],
  };
  const groups = { id: "me.setups", title: "By setup", headline: "Breakout has the highest expectancy here.", kind: "bars", state: "ok", n: 160, series: [] } as Chart;
  return { ...me, tz: "America/New_York", rows: r, charts: [...me.charts!, ratings, groups] };
}

const regular = synthetic();
/** Cold: a fresh install, no positions, no calls, no ratings. */
const cold: Model = { ...copy(regular), rows: { ...Object.fromEntries(Object.keys(regular.rows!).map((k) => [k, []])) } as unknown as Rows, charts: [] };
const goldens = import.meta.glob("./contracts/analysis.me.*.json", { eager: true, import: "default" }) as Record<string, Model>;
const views: [string, Model][] = [["example", example.me as unknown as Model], ["synthetic", regular], ["cold", cold], ...Object.entries(goldens)];

beforeEach(() => {
  vi.mocked(coreGet).mockReset();
});
afterEach(() => {
  cleanup();
  selection.clear();
  inspector.show(null);
  made.length = 0;
});

async function show(a: Model) {
  vi.mocked(coreGet).mockImplementation(((p: string) => (p === "/analysis/me" ? Promise.resolve(a) : new Promise(() => {}))) as never);
  const view = render(
    <>
      <Analysis asOf="t" onPlan={vi.fn()} />
      <Inspector />
    </>,
  );
  fireEvent.click(screen.getByRole("tab", { name: "Me" }));
  await waitFor(() => expect(view.container.querySelector(".me")).toBeTruthy(), { timeout: 3000 });
  if ((a.rows?.closed ?? []).some((c) => c)) await waitFor(() => expect(made.length).toBe(2));
  return view.container;
}

const frames = (el: Element) => [...el.querySelectorAll<HTMLElement>("figure.kit-frame")];
const frameOf = (el: Element, title: string) => frames(el).find((f) => f.querySelector(".label")!.textContent!.startsWith(title))!;
const listed = (el: Element) => el.querySelectorAll(".me-pos").length;
const points = (el: Element) => frameOf(el, "Excursions").querySelectorAll("circle[data-id]").length;
const groupN = (el: Element) => [...frameOf(el, "By ").querySelectorAll(".me-val")].reduce((s, v) => s + Number(v.textContent!.match(/\bn (\d+)/)![1]), 0);
const binN = (el: Element) => [...frameOf(el, "R-multiples").querySelectorAll(".me-bin")].reduce((s, b) => s + Number(b.getAttribute("aria-label")!.match(/: (\d+) closed/)![1]), 0);
const live = () => document.querySelector(".me [aria-live]")!.textContent;
const closedIds = (a: Model, keep: (i: number) => boolean) => a.rows!.id.filter((_, i) => a.rows!.closed[i] && keep(i));

describe.each(views)("%s", (_, a) => {
  test("every chart in its frame, with Show as table and AI off, and the disclaimer", async () => {
    const el = await show(a);
    expect(vi.mocked(coreGet)).toHaveBeenCalledWith("/analysis/me");
    const fs = frames(el);
    expect(fs).toHaveLength(8); // equity, R-multiples, groups, excursions, entry time, overrides, calibration, ratings
    for (const f of fs) {
      expect(f.textContent).toContain("AI off");
      const blank = f.dataset.state === "empty" || f.dataset.state === "hidden";
      expect(!!within(f).queryByRole("button", { name: "Show as table" })).toBe(!blank);
      if (blank) expect(f.querySelector(".kit-blank")!.textContent).toBeTruthy();
    }
    expect(el.querySelector(".me-journal")).toBeTruthy();
    expect(el.textContent).toContain("Analysis and education, not financial advice.");
  });

  test("no banned word, no red or green, no arrow or triangle marks", async () => {
    const el = await show(a);
    const said = [el.textContent, ...[...el.querySelectorAll("[aria-label], [title]")].map((e) => `${e.getAttribute("aria-label")} ${e.getAttribute("title")}`)].join("\n");
    expect(said).not.toMatch(BANNED);
    expect(el.innerHTML).not.toMatch(/green|critical|\bred\b/i);
    for (const svg of el.querySelectorAll("svg")) expect(svg.outerHTML).not.toMatch(/<(polygon|marker|text)|[▲▼◀▶△▽]/);
  });

  test("every value has its source and age, on screen, in titles and in the table", async () => {
    const el = await show(a);
    for (const v of el.querySelectorAll(".pv")) {
      expect(v.getAttribute("data-src")).toBeTruthy();
      expect(v.getAttribute("data-age")).toMatch(/^\d+[smhd]$/);
    }
    for (const b of el.querySelectorAll(".me-bin:not([disabled]), .me-gbar, button.mk-cell")) expect(b.getAttribute("title")).toMatch(/ · .+ · \d+[smhd]$/);
    for (const r of el.querySelectorAll(".me-pos")) expect(r.textContent).toMatch(/your journal · (.+ · )?\d+[smhd] · /);
    for (const f of frames(el)) {
      const t = within(f).queryByRole("button", { name: "Show as table" });
      if (!t) continue;
      fireEvent.click(t);
      expect([...f.querySelectorAll("th")].map((h) => h.textContent)).toEqual(expect.arrayContaining(["Source", "Age"]));
      for (const r of f.querySelectorAll("tbody tr")) {
        expect(r.children[3].textContent).toBeTruthy();
        expect(r.children[4].textContent).toMatch(/^\d+[smhd]$/);
      }
    }
  });
});

test("cold reads honestly: each chart says why it is empty, nothing is drawn", async () => {
  const el = await show(cold);
  for (const f of frames(el)) expect(f.dataset.state).toBe("empty");
  expect(frameOf(el, "Equity in R").textContent).toContain("No closed positions in your journal yet.");
  expect(frameOf(el, "Calibration").textContent).toContain("No posture calls scored yet.");
  expect(frameOf(el, "Alerts you rated").textContent).toContain("No alerts rated yet");
  expect(el.querySelectorAll(".kit-time, circle, .me-bin, .mk-cell")).toHaveLength(0);
  expect(made).toHaveLength(0);
  expect(el.querySelector(".me-journal")!.textContent).toContain("No positions yet");
});

test("the core not reachable reads as such, with no data", async () => {
  vi.mocked(coreGet).mockImplementation(((p: string) => (p === "/analysis/me" ? Promise.reject("core not reachable") : new Promise(() => {}))) as never);
  render(<Analysis asOf="t" onPlan={vi.fn()} />);
  fireEvent.click(screen.getByRole("tab", { name: "Me" }));
  expect(await screen.findByText("Me view not read: core not reachable")).toBeTruthy();
  expect(document.querySelector(".kit-frame")).toBeNull();
});

test("brushing the equity curve filters the histogram, groups, excursions and the journal list; Esc clears", async () => {
  const el = await show(regular);
  const all = closedIds(regular, () => true).length;
  expect([listed(el), points(el), binN(el), groupN(el)]).toEqual([164, all, all, all]);
  const hit = el.querySelector<HTMLElement>(".me-lane .kit-hit")!;
  hit.getBoundingClientRect = () => ({ left: 0 }) as DOMRect;
  fireEvent.pointerDown(hit, { button: 0, clientX: 0 });
  fireEvent.pointerMove(hit, { clientX: 250 });
  fireEvent.pointerUp(hit);
  const [lo, hi] = selection.get().range!;
  const inRange = closedIds(regular, (i) => {
    const t = Date.parse(regular.rows!.closed[i]!) / 1000;
    return t >= lo && t <= hi;
  }).length;
  expect(inRange).toBeGreaterThan(30);
  expect(inRange).toBeLessThan(all);
  expect([listed(el), points(el), binN(el), groupN(el)]).toEqual([inRange, inRange, inRange, inRange]);
  expect(live()).toBe(`Showing ${inRange} of 164 positions: closed ${live()!.match(/closed (.+) to/)![1]} to ${live()!.match(/ to (.+)\. Esc/)![1]}. Esc clears.`);
  expect(screen.getByRole("button", { name: /^Clear the selection: closed / })).toBeTruthy();
  // The headline speaks for every position, so a filtered chart drops it and says so.
  expect(frameOf(el, "By ").querySelector(".kit-headline")).toBeNull();
  expect(frameOf(el, "By ").textContent).toContain(`the selected positions only, n ${inRange}`);
  act(() => void fireEvent.keyDown(window, { key: "Escape" }));
  expect([listed(el), points(el), binN(el), groupN(el)]).toEqual([164, all, all, all]);
  expect(live()).toBe("");
  expect(screen.queryByRole("button", { name: /^Clear the selection/ })).toBeNull();
  expect(frameOf(el, "By ").querySelector(".kit-headline")!.textContent).toBe("Breakout has the highest expectancy here.");
});

test("a histogram bin filters the other charts and the list, and stays whole itself; the chip clears", async () => {
  const el = await show(regular);
  const all = binN(el);
  const bin = [...frameOf(el, "R-multiples").querySelectorAll<HTMLElement>(".me-bin:not([disabled])")][2];
  const n = Number(bin.getAttribute("aria-label")!.match(/: (\d+) closed/)![1]);
  fireEvent.click(bin);
  expect(bin.getAttribute("aria-pressed")).toBe("true");
  expect([listed(el), points(el), groupN(el), binN(el)]).toEqual([n, n, n, all]);
  expect(live()).toMatch(new RegExp(`^Showing ${n} of 164 positions: R .+ to .+\\. Esc clears\\.$`));
  fireEvent.click(screen.getByRole("button", { name: /^Clear the selection: R / }));
  expect(listed(el)).toBe(164);
});

test("a group bar, a heatmap cell, a box and a lasso in Excursions each filter the rest", async () => {
  const el = await show(regular);
  const breakout = closedIds(regular, (i) => regular.rows!.setup[i] === "breakout").length;
  fireEvent.click(within(frameOf(el, "By ")).getByRole("button", { name: /^breakout: expectancy/ }));
  expect([listed(el), points(el), binN(el)]).toEqual([breakout, breakout, breakout]);
  act(() => selection.clear());

  const cell = [...el.querySelectorAll<HTMLElement>("button.mk-cell")].find((c) => c.title.startsWith("Mon 09:00"))!;
  const mondays = Number(cell.title.match(/\bn (\d+)/)![1]);
  expect(mondays).toBeGreaterThanOrEqual(30);
  fireEvent.click(cell);
  expect([listed(el), points(el), binN(el), groupN(el)]).toEqual([mondays, mondays, mondays, mondays]);
  act(() => selection.clear());

  const svg = frameOf(el, "Excursions").querySelector("svg")!;
  svg.getBoundingClientRect = () => ({ left: 0, top: 0, width: 560, height: 240 }) as DOMRect;
  fireEvent.pointerDown(svg, { button: 0, clientX: 0, clientY: 0 });
  fireEvent.pointerMove(svg, { clientX: 280, clientY: 240 });
  fireEvent.pointerUp(svg);
  const boxed = svg.querySelectorAll("circle[data-id]:not(.dim)").length;
  expect(boxed).toBeGreaterThan(0);
  expect(boxed).toBeLessThan(160);
  expect([listed(el), binN(el), groupN(el)]).toEqual([boxed, boxed, boxed]);
  expect(live()).toContain(`${boxed} points in Excursions`);
  act(() => selection.clear());

  fireEvent.pointerDown(svg, { button: 0, clientX: 1, clientY: 1, shiftKey: true });
  for (const [x, y] of [[559, 1], [559, 239], [1, 239]]) fireEvent.pointerMove(svg, { clientX: x, clientY: y });
  fireEvent.pointerUp(svg);
  expect(listed(el)).toBe(160); // every closed position, none of the open ones
});

test.each(Object.entries(goldens))("%s: each grouping's n is the core chart's n, positions with no key left out", async (_, a) => {
  const el = await show(a);
  const ids = { Setup: "me.setups", Regime: "me.regimes", Skill: "me.skills" } as const;
  for (const [word, id] of Object.entries(ids)) {
    const core = a.charts?.find((c) => c.id === id);
    const b = within(frameOf(el, "By ")).queryByRole("button", { name: word });
    if (!b || !core) continue;
    fireEvent.click(b);
    const shown = frameOf(el, "By ").querySelectorAll(".me-val").length ? groupN(el) : 0;
    expect([word, shown]).toEqual([word, core.n]);
    expect(frameOf(el, "By ").textContent).not.toContain("not labelled");
  }
});

test("Excursions by keyboard: arrows move in MAE order, Space picks and unpicks, Enter opens", async () => {
  const el = await show(regular);
  const svg = frameOf(el, "Excursions").querySelector("svg")!;
  expect(svg.getAttribute("tabindex")).toBe("0");
  fireEvent.keyDown(svg, { key: "ArrowRight" });
  const first = svg.querySelector("circle.focus")!.getAttribute("data-id")!;
  const worst = Math.min(...closedIds(regular, () => true).map((i) => regular.rows!.mae_r[regular.rows!.id.indexOf(i)]!));
  expect(regular.rows!.mae_r[regular.rows!.id.indexOf(first)]).toBe(worst);
  fireEvent.keyDown(svg, { key: " " });
  expect(selection.get().ids).toEqual([first]);
  expect(listed(el)).toBe(1);
  expect(live()).toContain("1 point in Excursions");
  fireEvent.keyDown(svg, { key: "ArrowRight" });
  const second = svg.querySelector("circle.focus")!.getAttribute("data-id")!;
  expect(second).not.toBe(first);
  fireEvent.keyDown(svg, { key: " " });
  expect(listed(el)).toBe(2);
  fireEvent.keyDown(svg, { key: "ArrowLeft" });
  fireEvent.keyDown(svg, { key: " " });
  expect(selection.get().ids).toEqual([second]);
  fireEvent.keyDown(svg, { key: "Enter" });
  expect(screen.getByLabelText("Inspector").textContent).toContain(first);
});

test("the entry-time grid is one Tab stop, moved with arrows, its pick marked aria-selected", async () => {
  const el = await show(regular);
  const cells = [...frameOf(el, "When you enter").querySelectorAll<HTMLElement>("button.mk-cell")];
  expect(cells.filter((c) => c.tabIndex === 0)).toHaveLength(1);
  expect(cells.every((c) => !c.hasAttribute("aria-pressed"))).toBe(true);
  const start = cells.find((c) => c.tabIndex === 0)!;
  start.focus();
  fireEvent.keyDown(start, { key: "ArrowDown" }); // Monday has one cell; Tuesday is below it
  const next = document.activeElement as HTMLElement;
  expect(next).not.toBe(start);
  expect(next.tabIndex).toBe(0);
  expect(start.tabIndex).toBe(-1);
  fireEvent.click(next);
  expect(next.getAttribute("aria-selected")).toBe("true");
});

test("n gating: no group, cell, bucket or rating under n 30 shows a value, only its n", async () => {
  const el = await show(regular);
  const range = within(frameOf(el, "By ")).getByRole("button", { name: /^range:/ });
  expect(range.getAttribute("aria-label")).toContain("range: 12 closed positions, under 30, no value shown");
  expect(range.classList.contains("dashed")).toBe(true);
  for (const v of el.querySelectorAll(".me-val")) {
    const n = Number(v.textContent!.match(/\bn (\d+)/)![1]);
    if (n < 30) expect(v.textContent).toBe(`n ${n}`);
    else expect(v.querySelector(".pv")).toBeTruthy();
  }
  for (const c of el.querySelectorAll<HTMLElement>("button.mk-cell")) {
    const n = Number(c.title.match(/\bn (\d+)|: (\d+) closed/)!.slice(1).find(Boolean));
    if (n < 30) expect(c.textContent).toBe(`n ${n}`);
  }
  const cal = frameOf(el, "Stated vs actual"); // the contract example's title
  expect(cal.textContent).toContain("n 9 (hidden, under 30)");
  expect(cal.querySelectorAll("circle")).toHaveLength(3);
  expect(cal.textContent).not.toMatch(/80%[^)]*held/);
  const rated = frameOf(el, "Alerts you rated");
  expect(rated.textContent).toContain("78%");
  expect([...rated.querySelectorAll(".me-val")].map((v) => v.textContent)).toEqual([expect.stringContaining("n 40"), "n 12"]);
  // A histogram of fewer than 30 closed positions is hidden with its n.
  const few = copy(regular);
  few.rows = Object.fromEntries(Object.entries(regular.rows!).map(([k, v]) => [k, (v as unknown[]).slice(0, 12)])) as unknown as Rows;
  cleanup();
  made.length = 0;
  const el2 = await show(few);
  expect(frameOf(el2, "R-multiples").textContent).toContain("n 12 · draws from 30");
  expect(frameOf(el2, "R-multiples").querySelector(".me-bin")).toBeNull();
});

test("signed R prints U+2212 and +, on the grey ramp, with no colour of its own", async () => {
  const el = await show(regular);
  const rs = [...el.querySelectorAll(".me-pos .me-r")].map((r) => r.firstChild!.textContent);
  expect(rs.some((t) => /^−\d\.\dR$/.test(t!))).toBe(true);
  expect(rs.some((t) => /^\+\d\.\dR$/.test(t!))).toBe(true);
  expect(rs.join(" ")).not.toMatch(/-\d/);
  const me = css.slice(css.indexOf("Analysis › Me"));
  expect(me).not.toMatch(/critical|caution|tint|green|red\b/);
});

test("a journal row opens the position in the inspector with its source and age", async () => {
  const el = await show(regular);
  fireEvent.click(within(el.querySelector(".me-journal") as HTMLElement).getAllByRole("button")[0]);
  const insp = screen.getByLabelText("Inspector");
  expect(insp.textContent).toContain("Sourceyour journal");
  expect(insp.textContent).toMatch(/Age\d+[smhd]/);
});
