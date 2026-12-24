import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import Analysis from "./Analysis";
import { Banner } from "./AnalysisParts";
import { coreGet } from "./core";
import { inspector } from "./inspect";
import { Inspector } from "./Inspector";
import { selection } from "./kit/selection";
import { toSec } from "./kit/format";
import type { Analysis as Model } from "./kit/types";
import { Shell } from "./Shell";
import type { TodayModel } from "./useToday";
import shellSource from "./Shell.tsx?raw";
import example from "../../docs/design/ui-v2/analysis-contract.example.json";
import today from "./contracts/today.regular.json";

vi.mock("./core", () => ({ ack: vi.fn(), coreGet: vi.fn(), serviceStale: () => Promise.resolve(false) }));

// uPlot draws on a canvas, which jsdom lacks: a stand-in with its API and linear scales.
const { made, FakeUPlot } = vi.hoisted(() => {
  const made: { setScale: { mock: { calls: unknown[][] } } }[] = [];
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
/** What a cell shows, without the screen reader's source and age. */
const seen = (el: Element) => {
  const c = el.cloneNode(true) as Element;
  c.querySelectorAll(".sr-only").forEach((x) => x.remove());
  return c.textContent;
};
const last = <T,>(xs: T[]) => xs[xs.length - 1];
const copy = <T,>(x: T): T => JSON.parse(JSON.stringify(x));
const market = example.market as unknown as Model;
/** Cold: a fresh install, every chart empty with the core's reason. */
const cold: Model = { ...copy(market), charts: market.charts!.map((c) => ({ ...copy(c), state: "empty", state_text: "no history yet", n: 0, series: [], markers: [] })) };
/** Stale: the breadth CSV stopped, its last points flagged stale. */
const stale: Model = copy(market);
stale.sources.breadth_csv.state = "stale";
stale.charts![0].series[0].flag = [0, 0, 3, 1];
// The core's goldens, once it writes them (PH_WRITE_GOLDENS), plus the contract's own example.
const goldens = import.meta.glob("./contracts/analysis.market.*.json", { eager: true, import: "default" }) as Record<string, Model>;
const views: [string, Model][] = [["example", market], ["cold", cold], ["stale", stale], ...Object.entries(goldens)];

beforeEach(() => {
  vi.mocked(coreGet).mockReset();
});
afterEach(() => {
  cleanup();
  selection.clear();
  inspector.show(null);
  made.length = 0;
});

async function show(a: Model, onPlan = vi.fn()) {
  vi.mocked(coreGet).mockResolvedValue(a);
  const view = render(
    <>
      <Analysis asOf="t" onPlan={onPlan} />
      <Inspector />
    </>,
  );
  await waitFor(() => expect(view.container.querySelector(".kit-frame, .analysis [role=tabpanel] .kit-blank")).toBeTruthy());
  const lanes = (a.charts ?? []).filter((c) => c.kind === "lanes" && c.state !== "empty").flatMap((c) => c.series.filter((s) => s.t?.length && s.mark !== "state"));
  if (lanes.length) await waitFor(() => expect(made.length).toBe(lanes.length));
  return view.container;
}

describe.each(views)("%s", (_, a) => {
  test("renders every chart in its frame, with Show as table and no dead control, and the disclaimer", async () => {
    const el = await show(a);
    expect(vi.mocked(coreGet)).toHaveBeenCalledWith("/analysis/market");
    const frames = el.querySelectorAll(".kit-frame");
    expect(frames).toHaveLength(a.charts!.length);
    frames.forEach((f, k) => {
      expect(f.querySelector(".label")!.textContent).toContain(a.charts![k].title);
      expect(f.textContent).not.toMatch(/AI off|Explain/);
      if (a.charts![k].state !== "empty") expect(within(f as HTMLElement).getByRole("button", { name: /^Show as table/ })).toBeTruthy();
      // An empty one says what comes and when; the core's words name each file and symbol.
      else {
        expect(f.textContent).not.toMatch(/CSV|end-of-day bars/);
        for (const fact of a.charts![k].state_text!.split(" · ")) if (!/CSV|end-of-day bars/.test(fact)) expect(f.textContent!.toLowerCase()).toContain(fact.toLowerCase());
      }
    });
    expect(el.textContent).toContain("Analysis and education, not financial advice.");
  });

  test("no banned word, no green, no arrow or triangle marks", async () => {
    const el = await show(a);
    const said = [el.textContent, ...[...el.querySelectorAll("[aria-label], [title]")].map((e) => `${e.getAttribute("aria-label")} ${e.getAttribute("title")}`)].join("\n");
    expect(said).not.toMatch(BANNED);
    expect(el.innerHTML).not.toMatch(/green/i);
    for (const svg of el.querySelectorAll("svg")) expect(svg.outerHTML).not.toMatch(/<(polygon|marker|text)|[▲▼◀▶△▽]/);
  });

  test("no lane prints one tick twice, or fewer than two", async () => {
    const el = await show(a);
    for (const lane of el.querySelectorAll(".mk-lane:not(:has(.mk-strip))")) {
      await waitFor(() => expect(lane.querySelector(".kit-ytick")).toBeTruthy());
      const said = [...lane.querySelectorAll(".kit-ytick")].map((t) => t.textContent);
      expect([lane.getAttribute("data-lane"), said.length > 1, new Set(said).size]).toEqual([lane.getAttribute("data-lane"), true, said.length]);
    }
  });

  test("every value has its source and age, on screen and in the table", async () => {
    const el = await show(a);
    for (const v of el.querySelectorAll(".pv")) {
      expect(v.getAttribute("data-src")).toBeTruthy();
      expect(v.getAttribute("data-age")).toMatch(/^\d+[smhd]$/);
    }
    for (const c of el.querySelectorAll("button.mk-cell")) expect(c.getAttribute("title")).toMatch(/ · .+ · \d+[smhd]$/);
    for (const f of el.querySelectorAll<HTMLElement>(".kit-frame")) {
      const show = within(f).queryByRole("button", { name: /^Show as table/ });
      if (!show) continue;
      fireEvent.click(show);
      const heads = [...f.querySelectorAll("th")].map((h) => h.textContent);
      expect(heads).toEqual(expect.arrayContaining(["Source", "Age"]));
      for (const r of f.querySelectorAll("tbody tr")) expect(r.children[4].textContent).toMatch(/^\d+[smhd]$|^\w/);
    }
  });
});

test("cold reads honestly: each chart says why it is empty, and nothing is drawn", async () => {
  const el = await show(cold);
  expect(el.querySelectorAll(".kit-blank")).toHaveLength(cold.charts!.length);
  expect(el.querySelectorAll(".mk-cell, .kit-time")).toHaveLength(0);
  expect(made).toHaveLength(0);
});

test("the page opens on one finding in words, then the figures, each with its source and age", async () => {
  const el = await show(goldens["./contracts/analysis.market.regular.json"]);
  expect(el.querySelector(".finding")!.textContent).toBe("Breadth rose in the last 5 sessions.");
  const said = [...el.querySelectorAll(".figures > div")].map((d) => [d.querySelector("dt")!.textContent, seen(d.querySelector("dd")!), d.querySelector("dd.meta")!.textContent]);
  expect(said).toEqual([
    ["Breadth index, 8-day", "0.55+0.05 in 5 sessions", "Monty breadth data 17h"],
    ["Uptrend ratio, all stocks", "37.9%", "Monty uptrend ratios 17h"],
    ["Distribution days, 25 sessions", "7SPY7QQQ", "FMP 17h"],
    ["Crypto regime, BTC", "10.1%above its 50-day mean, volatile", "computed by Powerhouse from your tape 15h"],
  ]);
  expect(el.querySelector(".figures .up")!.textContent).toMatch(/^\+0\.05/); // the change, never the level
});

test.each([
  ["stale", "hatch", "Wed 25 Nov"],
  ["blind", "fog", "Mon 30 Nov"],
])("a %s feed: the finding says so, and the figure and the lane print the word and the day, not the number", async (word, fill, day) => {
  const el = await show(goldens[`./contracts/analysis.market.${word}.json`]);
  expect(el.querySelector(".finding")!.textContent).toBe(`Breadth data is ${word}, last from ${day}.`);
  for (const at of [".figures > div:first-child dd", '.mk-lane[data-lane="breadth_8ma"] .mk-side']) {
    const box = el.querySelector(at)!;
    expect(box.querySelector(`.${fill}`)!.textContent!.toLowerCase()).toBe(word);
    expect(box.querySelector(".pv")).toBeNull();
  }
  expect(el.querySelector(".figures .note")!.textContent).toBe(`last from ${day}`);
});

test("the core not reachable reads as such, with no data", async () => {
  vi.mocked(coreGet).mockRejectedValue("core not reachable");
  render(<Analysis asOf="t" onPlan={vi.fn()} />);
  expect(await screen.findByText("Market view not read: core not reachable")).toBeTruthy();
  expect(document.querySelector(".kit-frame")).toBeNull();
});

test("the board is one lane per series on one shared axis; the crosshair and brush move every lane", async () => {
  const el = await show(market);
  const board = market.charts![0];
  const lanes = el.querySelectorAll(".mk-lane");
  expect(lanes).toHaveLength(board.series.length);
  // One axis: every lane's x scale starts where the longest lane's data does, not at the year
  // the core asked for, and ends at the chart's end, whatever its own data covers.
  const span = { min: Math.min(...board.series.flatMap((s) => s.t!.map(toSec))), max: toSec(board.x!.to) };
  expect(span.min).toBeGreaterThan(toSec(board.x!.from));
  await waitFor(() => made.forEach((u) => expect(last(u.setScale.mock.calls)).toEqual(["x", span])));
  // Only the bottom lane carries the dates.
  expect(lanes[0].querySelector(".kit-xtick")).toBeNull();
  expect(lanes[lanes.length - 1].querySelector(".kit-xtick")).toBeTruthy();
  const at = toSec("2026-11-26");
  act(() => selection.set({ cursor: at }));
  expect(el.querySelectorAll(".kit-xhair")).toHaveLength(lanes.length);
  // A brush in the first lane zooms them all.
  const hit = lanes[0].querySelector<HTMLElement>(".kit-hit")!;
  hit.getBoundingClientRect = () => ({ left: 0 }) as DOMRect;
  fireEvent.pointerDown(hit, { button: 0, clientX: 100 });
  fireEvent.pointerMove(hit, { clientX: 400 });
  fireEvent.pointerUp(hit);
  const range = selection.get().range!;
  expect(range).not.toBeNull();
  for (const u of made) expect(last(u.setScale.mock.calls)).toEqual(["x", { min: range[0], max: range[1] }]);
});

test("each lane says how far back it goes, a shorter one reads no data before it, and the dates span the axis", async () => {
  const el = await show(goldens["./contracts/analysis.market.regular.json"]);
  const lane = (id: string) => el.querySelector(`.mk-lane[data-lane="${id}"]`)!;
  expect(lane("breadth_8ma").querySelector(".mk-side")!.textContent).toContain("since Fri 21 Aug");
  expect(lane("dist_days_spy").querySelector(".mk-side")!.textContent).toContain("since Mon 2 Nov");
  expect(lane("breadth_8ma").querySelector(".mk-gap")).toBeNull();
  expect(lane("dist_days_spy").querySelector(".mk-gap")!.textContent).toBe("no earlier data");
  // The bottom lane starts in November; its dates are the axis's, one a month, each on its rule.
  expect([...lane("btc_vol").querySelectorAll(".kit-xtick")].map((t) => t.textContent)).toEqual(["Tue 1 Sept", "Thu 1 Oct", "Sun 1 Nov"]);
  expect(el.querySelectorAll(".mk-rules i")).toHaveLength(3);
});

test("a lane of words is a strip: one bar for each stretch, its words named beside it, the latest first", async () => {
  const el = await show(goldens["./contracts/analysis.market.regular.json"]);
  const lane = el.querySelector('.mk-lane[data-lane="crypto_regime"]')!;
  expect([...lane.querySelectorAll(".mk-word")].map((w) => w.textContent!.trim())).toEqual(["above its 50-day mean, volatile", "below its 50-day mean, volatile"]);
  const bars = [...lane.querySelectorAll<HTMLElement>(".mk-strip i")];
  expect(bars[0].title).toMatch(/^Sun 1 Nov: above its 50-day mean, volatile, .+ \d+[smhd]$/);
  expect(new Set(bars.map((b) => b.style.background)).size).toBe(2);
});

test("the heatmap's columns say the day, the month where it changes, and the whole date to a screen reader", async () => {
  const el = await show(goldens["./contracts/analysis.market.regular.json"]);
  const heads = [...el.querySelectorAll(".mk-scroll .mk-col")];
  expect(heads.slice(0, 4).map((h) => h.textContent)).toEqual(["Aug17", "24", "31", "Sept7"]);
  expect(heads[1].getAttribute("aria-label")).toBe("Mon 24 Aug");
});

test("the heatmap prints every value with n hidden rules; a no-data cell is dashed with its word", async () => {
  const el = await show(market);
  const frame = el.querySelectorAll(".kit-frame")[1];
  const cells = [...frame.querySelectorAll(".mk-cell")];
  expect(cells.map(seen)).toEqual(["29%", "31%", "41%", "39%", "18%", "no data"]);
  expect(frame.querySelector(".mk-cell.dashed .mk-dash")).toBeTruthy();
});

test("correlation prints signed values with n, and hides any pair under 30 shared sessions", async () => {
  const a = copy(market);
  const s = a.charts![2].series[0];
  s.v = [0.81, -0.22, 0.5];
  s.flag = [0, 0, 0]; // even with a value, n 12 is never shown
  const el = await show(a);
  const cells = [...el.querySelectorAll(".kit-frame")[2].querySelectorAll(".mk-cell")];
  expect(cells.map(seen)).toEqual(["+0.81n 58", "−0.22n 41", "n 12"]);
  expect(cells[2].classList.contains("dashed")).toBe(true);
  expect(cells[2].getAttribute("aria-label")).toContain("12 shared sessions, under 30, no value shown");
  expect(el.querySelectorAll(".kit-frame")[2].textContent).not.toContain("0.50"); // the n 12 pair's value
});

test("a missing pair is a dashed no-feed cell", async () => {
  const a = copy(market);
  const s = a.charts![2].series[0];
  for (const k of ["a", "b", "v", "n", "flag"] as const) (s[k] as unknown[]).pop();
  const el = await show(a);
  const frame = el.querySelectorAll(".kit-frame")[2];
  expect(within(frame as HTMLElement).getByRole("gridcell", { name: "BTC-USD and AMD: no feed" })).toBeTruthy();
});

test("light text on ramp steps 4 and 5, where ink fails contrast", async () => {
  const el = await show(market);
  const dark = el.querySelector<HTMLElement>('.mk-cell[data-step="5"]')!; // AMD and NVDA, +0.81
  expect(dark.textContent).toContain("+0.81");
  const css = (await import("./analysis.css?raw")).default;
  expect(css).toMatch(/\.mk-cell\[data-step="4"\], \.mk-cell\[data-step="5"\] \{ color: var\(--content\); \}/);
  expect(el.querySelector('.mk-cell[data-step="1"]')!.textContent).toContain("18%"); // low steps keep ink
});

test("selecting a cell or an event opens its record in the inspector", async () => {
  const el = await show(market);
  fireEvent.click(el.querySelector<HTMLElement>('.mk-cell[data-step="5"]')!);
  const insp = screen.getByLabelText("Inspector");
  expect(insp.textContent).toContain("AMD and NVDA");
  expect(insp.textContent).toContain("Finnhub and Coinbase closes");
  fireEvent.click(screen.getByRole("button", { name: "CRM earnings, after the close, opens its record in the inspector" }));
  expect(insp.textContent).toContain("CRM earnings, after the close");
  await waitFor(() => expect(vi.mocked(coreGet)).toHaveBeenCalledWith(`/record/${encodeURIComponent("tape:finnhub:2026-12-01:5f2c")}`));
});

test("an event's touches chips: held and watchlist names, and a plan chip opens the plan", async () => {
  const a = copy(market);
  a.charts![3].markers![0].touches = { holdings: ["AMD"], plans: ["NVDA-1"], watchlist: ["CRM"] };
  const onPlan = vi.fn();
  const el = await show(a, onPlan);
  const ev = el.querySelector(".mk-ev")!;
  expect(ev.textContent).toContain("touches");
  expect(ev.textContent).toContain("● AMD");
  fireEvent.click(within(ev as HTMLElement).getByRole("button", { name: "your plan NVDA-1, opens it in Your plans" }));
  expect(onPlan).toHaveBeenCalledWith("NVDA-1", false);
});

test("Me is read only when its tab opens, and arrows switch tabs", async () => {
  await show(market);
  expect(vi.mocked(coreGet)).not.toHaveBeenCalledWith("/analysis/me");
  fireEvent.click(screen.getByRole("tab", { name: "Me" }));
  expect(screen.getByRole("tab", { name: "Me" }).getAttribute("aria-selected")).toBe("true");
  await waitFor(() => expect(vi.mocked(coreGet)).toHaveBeenCalledWith("/analysis/me"));
  fireEvent.keyDown(screen.getByRole("tab", { name: "Me" }), { key: "ArrowRight" });
  expect(screen.getByRole("tab", { name: "Market" }).getAttribute("aria-selected")).toBe("true");
});

test("⌘7 opens Analysis, loaded lazily; Today is unchanged and never asks for the market", async () => {
  expect(shellSource).toMatch(/lazy\(\(\) => import\("\.\/Analysis"\)\)/);
  expect(shellSource).not.toMatch(/from "\.\/Analysis"/);
  vi.mocked(coreGet).mockImplementation((p: string) => (p === "/analysis/market" ? Promise.resolve(market) : new Promise(() => {})) as never);
  const model = today as unknown as TodayModel;
  render(<Shell model={model} />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(model.verdict.text);
  expect(vi.mocked(coreGet)).not.toHaveBeenCalledWith("/analysis/market");
  act(() => void fireEvent.keyDown(window, { key: "7", metaKey: true }));
  expect(await screen.findByRole("tab", { name: "Market" })).toBeTruthy();
  await waitFor(() => expect(vi.mocked(coreGet)).toHaveBeenCalledWith("/analysis/market"));
});

test("a plan chip goes to Your plans with that plan open", async () => {
  const a = copy(market);
  a.charts![3].markers![0].touches = { holdings: [], plans: ["NVDA-1"], watchlist: [] };
  vi.mocked(coreGet).mockImplementation((p: string) => (p === "/analysis/market" ? Promise.resolve(a) : new Promise(() => {})) as never);
  render(<Shell model={today as unknown as TodayModel} />);
  act(() => void fireEvent.keyDown(window, { key: "7", metaKey: true }));
  fireEvent.click(await screen.findByRole("button", { name: "your plan NVDA-1, opens it in Your plans" }));
  // A transition: the move lands once Plan detail has loaded, so its header can take the morph.
  await waitFor(() => expect(screen.getByRole("button", { current: "page" }).textContent).toContain("Your plans"));
  await waitFor(() => expect(vi.mocked(coreGet)).toHaveBeenCalledWith("/analysis/plan/NVDA-1"));
});

test("a plan chip opened by keyboard moves with no view transition", async () => {
  const a = copy(market);
  a.charts![3].markers![0].touches = { holdings: [], plans: ["NVDA-1"], watchlist: [] };
  vi.mocked(coreGet).mockImplementation((p: string) => (p === "/analysis/market" ? Promise.resolve(a) : new Promise(() => {})) as never);
  const vt = vi.fn((arg: { update: () => void }) => {
    arg.update();
    const done = Promise.resolve();
    return { ready: done, finished: done, updateCallbackDone: done, skipTransition() {}, types: new Set() };
  });
  (document as unknown as { startViewTransition: unknown }).startViewTransition = vt;
  try {
    render(<Shell model={today as unknown as TodayModel} />);
    act(() => void fireEvent.keyDown(window, { key: "7", metaKey: true }));
    const chip = await screen.findByRole("button", { name: "your plan NVDA-1, opens it in Your plans" });
    act(() => {
      fireEvent.keyDown(chip, { key: "Enter" });
      fireEvent.keyUp(chip, { key: "Enter" });
    });
    await waitFor(() => expect(screen.getByRole("button", { current: "page" }).textContent).toContain("Your plans"));
    expect(vt).not.toHaveBeenCalled();
  } finally {
    delete (document as unknown as { startViewTransition?: unknown }).startViewTransition;
  }
});

test("event dates are the day the core gives, with no made-up clock time", async () => {
  const el = await show(goldens["./contracts/analysis.market.regular.json"]);
  const crwd = [...el.querySelectorAll(".mk-ev")].find((r) => r.textContent!.includes("CRWD"))!;
  expect(crwd.querySelector(".mk-when")!.textContent).toBe("Wed 2 Dec");
  fireEvent.click(within(crwd as HTMLElement).getByRole("button", { name: /^CRWD earnings/ }));
  const insp = screen.getByLabelText("Inspector");
  expect(insp.textContent).toContain("WhenWed 2 DecKind");
});

test("each grid is one Tab stop; arrows, Home and End move inside it", async () => {
  const el = await show(market);
  const grids = el.querySelectorAll<HTMLElement>('[role="grid"]');
  expect(grids).toHaveLength(2);
  for (const g of grids) expect(g.querySelectorAll('[tabindex="0"]')).toHaveLength(1);
  const heat = grids[0];
  expect(heat.querySelectorAll('[role="columnheader"]').length).toBeGreaterThan(1);
  expect(heat.querySelectorAll('[role="rowheader"]').length).toBeGreaterThan(0);
  const start = heat.querySelector<HTMLElement>('[tabindex="0"]')!;
  expect(start.dataset.rc).toMatch(/^0\|/); // the top row, newest week
  start.focus();
  fireEvent.keyDown(start, { key: "Home" });
  expect((document.activeElement as HTMLElement).dataset.rc).toBe("0|0");
  fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
  expect((document.activeElement as HTMLElement).dataset.rc).toBe("1|0");
  fireEvent.keyDown(document.activeElement!, { key: "End" });
  const end = document.activeElement as HTMLElement;
  expect(end.getAttribute("tabindex")).toBe("0");
  expect(heat.querySelectorAll('[tabindex="0"]')).toHaveLength(1);
  const mat = grids[1];
  expect(mat.querySelector<HTMLElement>('[tabindex="0"]')!.dataset.rc).toBe("1|0");
});

test("heatmap row labels stay pinned, and Alt's source and age take the cell's own colour", async () => {
  const css = (await import("./analysis.css?raw")).default;
  expect(css).toMatch(/\.mk-scroll \.mk-row \{ position: sticky; left: 0;/);
  expect(css).toMatch(/:root\.prov \.mk-cell \.pv\[data-src\]::after \{[^}]*color: inherit;/);
});

test("a stopped feed named only in the core's headline still has its name in the finding", async () => {
  const a = copy(goldens["./contracts/analysis.market.stale.json"]);
  a.charts![0].series = a.charts![0].series.filter((s) => s.id !== "breadth_8ma");
  a.charts![0].headline = "Stale · uptrend data to Wed 25 Nov · 7 distribution days";
  const el = await show(a);
  expect(el.querySelector(".finding")!.textContent).toBe("Uptrend data is stale, last from Wed 25 Nov.");
});

test("a regime that turned on the newest day has its own bar", async () => {
  const a = copy(goldens["./contracts/analysis.market.regular.json"]);
  const s = a.charts![0].series.find((x) => x.id === "crypto_regime")!;
  const bars = (el: Element) => [...el.querySelectorAll('.mk-lane[data-lane="crypto_regime"] .mk-strip i')];
  const before = bars(await show(a)).length;
  cleanup();
  made.length = 0;
  s.v![s.v!.length - 1] = "a new regime" as never;
  const after = bars(await show(a));
  expect(after).toHaveLength(before + 1);
  expect(last(after).getAttribute("aria-label")).toContain("a new regime");
});

test("a stale cell is hatched and a blind one fogged, each in the legend; no data keeps its dashes", async () => {
  const a = copy(market);
  const s = a.charts![1].series[0];
  s.flag = s.v!.map((_, i) => (i === 0 ? 1 : i === 1 ? 2 : 0));
  const el = await show(a);
  const frame = el.querySelectorAll(".kit-frame")[1];
  const cells = [...frame.querySelectorAll(".mk-cell")];
  expect(cells.filter((c) => c.classList.contains("hatch")).map(seen)).toEqual(["stale"]);
  expect(cells.filter((c) => c.classList.contains("fog")).map(seen)).toEqual(["blind"]);
  expect(frame.textContent).toMatch(/stale: its newest data is late.*blind: its feed stopped/s);
});

test.each([
  ["Blind · Monty CSVs · last tick 2d · timing calls off", "Blind: Monty CSVs, last tick 2d, timing calls off."],
  ["moomoo stopped: sign in to OpenD again · timing calls off", "moomoo stopped: sign in to OpenD again. Timing calls off."],
  ["Finnhub stopped: check your internet connection · moomoo stopped: open OpenD and sign in · timing calls off", "Finnhub stopped: check your internet connection. moomoo stopped: open OpenD and sign in. Timing calls off."],
])("the banner %s reads as sentences", (text, said) => {
  const { container } = render(<Banner text={text} />);
  expect(container.textContent).toBe(said);
});
