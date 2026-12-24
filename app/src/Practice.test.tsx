import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { coreGet, practice } from "./core";
import Practice, { LINE } from "./Practice";
import replay from "./contracts/practice.replay.json";
import sessions from "./contracts/practice.sessions.json";

vi.mock("./core", () => ({ coreGet: vi.fn(), practice: vi.fn() }));
// uPlot draws on a canvas, which jsdom lacks: a stand-in with its API and linear scales.
const { FakeUPlot } = vi.hoisted(() => {
  class FakeUPlot {
    static paths = { stepped: () => undefined };
    over = document.createElement("div");
    scales = { x: { min: 0, max: 1 }, y: { min: 0, max: 1 } };
    destroy = vi.fn();
    setSize = vi.fn();
    redraw = vi.fn();
    setScale = vi.fn((_: string, r: { min: number; max: number }) => (this.scales.x = r));
    constructor(_: unknown, __: unknown, target: HTMLElement) {
      target.appendChild(this.over);
    }
    valToPos(v: number, key: "x" | "y") {
      const { min, max } = this.scales[key];
      return ((v - min) / (max - min || 1)) * 500;
    }
    posToVal(px: number) {
      return this.scales.x.min + (px / 500) * (this.scales.x.max - this.scales.x.min);
    }
  }
  return { FakeUPlot };
});
vi.mock("uplot", () => ({ default: FakeUPlot }));

const BANNED = /buy|sell|trade|send|execute|place/i;
const keysOf = (v: unknown): string[] => (Array.isArray(v) ? v.flatMap(keysOf) : v && typeof v === "object" ? Object.entries(v).flatMap(([k, x]) => [k, ...keysOf(x)]) : []);
const get = vi.mocked(coreGet);
const post = vi.mocked(practice);
const paths = () => get.mock.calls.map((c) => c[0]);

beforeEach(() => {
  get.mockReset();
  post.mockReset();
  get.mockImplementation((path: string) => Promise.resolve(path === "/practice" ? sessions : path.startsWith("/replay/TSLA/") ? replay : { symbol: "TSLA", days: ["2026-11-27", "2026-11-30"] }) as never);
});
afterEach(cleanup);

/** Resumes the newest session (1m, TSLA 30 Nov, an open SHORT) and waits for its replay. */
async function resume(n = 0) {
  render(<Practice />);
  const buttons = await screen.findAllByRole("button", { name: /^Resume / });
  fireEvent.click(buttons[n]);
  await screen.findByText(/Replay clock 10:00/);
}

test("the goldens and the page say no banned verb, in keys or in words", async () => {
  for (const g of [replay, sessions]) {
    expect(keysOf(g).join(" ")).not.toMatch(BANNED);
    expect(JSON.stringify(g)).not.toMatch(BANNED);
  }
  await resume();
  const said = [document.body.textContent, ...[...document.querySelectorAll("[aria-label]")].map((e) => e.getAttribute("aria-label"))].join("\n");
  expect(said).not.toMatch(BANNED);
  expect(document.body.innerHTML).not.toMatch(/green/i);
});

test("the page says plainly it is a replay, practice only, sent nowhere, with the disclaimer", async () => {
  render(<Practice />);
  expect(screen.getByText(LINE)).toBeTruthy();
  expect(LINE).toBe("A replay of a past session from your own recorded bars. Nothing is sent anywhere.");
  expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
  const list = await screen.findAllByRole("button", { name: /^Resume / });
  expect(list).toHaveLength(2);
  expect(list[1].getAttribute("aria-label")).toBe("Resume TSLA · Mon 30 Nov · 5m · orb · 1 closed · last fill 10:40");
});

test("a resumed session replays from its last fill; Next bar and Next 5 bars only move forward, by button or key", async () => {
  await resume();
  expect(paths()).toContain("/replay/TSLA/2026-11-30?interval=1m&until=11:01");
  // the replay golden's clock is 10:00 on 5m bars
  fireEvent.click(screen.getByRole("button", { name: /Next bar/ }));
  await waitFor(() => expect(paths()).toContain("/replay/TSLA/2026-11-30?interval=1m&until=10:05"));
  await waitFor(() => expect(screen.getByRole("button", { name: /Next bar/ }).hasAttribute("disabled")).toBe(false));
  act(() => void fireEvent.keyDown(window, { key: "ArrowRight", shiftKey: true }));
  await waitFor(() => expect(paths()).toContain("/replay/TSLA/2026-11-30?interval=1m&until=10:25"));
  expect(screen.getByRole("button", { name: /Next bar/ }).getAttribute("aria-keyshortcuts")).toBe("ArrowRight");
  expect(screen.getByRole("button", { name: /Next 5 bars/ }).getAttribute("aria-keyshortcuts")).toBe("Shift+ArrowRight");
  expect(screen.getByRole("button", { name: /Next bar/ }).textContent).toContain("→");
});

test("the chart shows as a table with Source and Age per bar, and nothing past the clock", async () => {
  await resume();
  fireEvent.click(screen.getByRole("button", { name: /^Show as table/ }));
  const table = screen.getByRole("table", { name: "TSLA bars closed by 10:00" });
  const head = within(table).getAllByRole("columnheader").map((h) => h.textContent);
  expect(head).toEqual(["When", "Series", "Value", "Source", "Age"]);
  const rows = within(table).getAllByRole("row").slice(1);
  expect(rows).toHaveLength(replay.bars.length);
  expect(rows[0].textContent).toContain("your recorded bars, finnhub");
  expect(rows[rows.length - 1].textContent).toContain("102.90");
  expect(screen.getByText(/opening range 100.00 to 101.40, first 15 minutes/)).toBeTruthy();
});

test("the open position shows its R at the latest close, in words, beside the closed ones", async () => {
  await resume();
  // SHORT 3 from 109.00, 1R 1.10; the 10:00 close is 102.90: (109 − 102.9) / 1.1 = +5.55R
  const open = screen.getByRole("region", { name: "Open position" });
  expect([...open.querySelectorAll(".fig")].map((f) => f.textContent!.trim())).toEqual(["R at the 10:00 close +5.55R", "Side SHORT 3", "Entry 109.00 at 11:01", "Stop 110.10"]);
  expect(screen.getByRole("button", { name: "Practice exit at 10:00" })).toBeTruthy();
});

test("a practice entry goes at the latest bar's close with no typed price; a refusal says why", async () => {
  await resume(1);
  expect(screen.getByText("No open practice position.")).toBeTruthy();
  expect(within(screen.getByRole("region", { name: /^Closed in this session/ })).getByText("+2.86R")).toBeTruthy();
  post.mockResolvedValueOnce({ fill: 9, session: 1, at: "2026-11-30T15:00:00+00:00", time: "10:00", price: 102.9, positions: sessions.sessions[1].positions } as never);
  fireEvent.change(screen.getByLabelText("Quantity"), { target: { value: "8" } });
  fireEvent.change(screen.getByLabelText("Stop"), { target: { value: "101.5" } });
  fireEvent.click(screen.getByRole("button", { name: "Practice entry at 10:00" }));
  await screen.findByText("Practice entry journalled: LONG 8 at 102.90, the 10:00 close.");
  expect(post).toHaveBeenCalledWith("/practice/1/fill", { kind: "entry", side: "LONG", qty: 8, at: "10:00", stop: 101.5 });
  expect(Object.keys(post.mock.calls[0][1])).not.toContain("price");

  post.mockRejectedValueOnce("A long's stop goes under the entry, 102.9 at that bar's close.");
  fireEvent.change(screen.getByLabelText("Stop"), { target: { value: "104" } });
  fireEvent.click(screen.getByRole("button", { name: "Practice entry at 10:00" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Not journalled: A long's stop goes under the entry, 102.9 at that bar's close.");
});

test("each refusal is under the button that asked, and only there", async () => {
  await resume();
  post.mockRejectedValue("The replay is at 11:01 already.");
  const [exit, entry] = ["Practice exit", "Practice entry"].map((name) => screen.getByRole("region", { name }));
  fireEvent.change(within(exit).getByLabelText("Quantity"), { target: { value: "3" } });
  fireEvent.click(within(exit).getByRole("button", { name: "Practice exit at 10:00" }));
  expect((await within(exit).findByRole("alert")).textContent).toBe("Not journalled: The replay is at 11:01 already.");
  expect(within(entry).queryByRole("alert")).toBeNull();
});

test("the replay's labels are times, its title has the day, and zooming in keeps them", async () => {
  await resume();
  const labels = () => [...document.querySelectorAll(".kit-xtick")].map((l) => l.textContent!);
  await waitFor(() => expect(labels().length).toBeGreaterThan(1));
  for (const l of labels()) expect(l).toMatch(/^\d\d:\d\d$/);
  const chart = document.querySelector<HTMLElement>(".kit-time")!;
  for (let i = 0; i < 4; i++) {
    fireEvent.keyDown(chart, { key: "+" });
    expect(labels().length).toBeGreaterThan(0);
  }
});

test("a new session: symbol, then a past day the core lists, then start; before the first bar no fill can go", async () => {
  post.mockResolvedValueOnce({ ...sessions.sessions[1], id: 3, fills: [], positions: [], clock: null, time: null, seen: null } as never);
  get.mockImplementation((path: string) =>
    Promise.resolve(path === "/practice" ? sessions : path.startsWith("/replay/TSLA/") ? { ...replay, until: replay.open, time: "09:30", bars: [], opening_range: null } : { symbol: "TSLA", days: ["2026-11-27", "2026-11-30"] }) as never,
  );
  render(<Practice />);
  fireEvent.change(screen.getByLabelText("Symbol"), { target: { value: "tsla" } });
  fireEvent.click(screen.getByRole("button", { name: "Show past days" }));
  const start = await screen.findByRole("button", { name: "Start practice on TSLA, Mon 30 Nov" });
  expect(paths()).toContain("/replay/TSLA");
  fireEvent.click(start);
  await screen.findByText(/Replay clock 09:30 · 0 bars closed/);
  expect(paths()).toContain("/replay/TSLA/2026-11-30?interval=5m"); // a day not watched yet opens at the open
  expect(post).toHaveBeenCalledWith("/practice", { symbol: "TSLA", day: "2026-11-30", interval: "5m" });
  expect(screen.getByText("No bar has closed yet at 09:30. Next bar shows the first.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Practice entry/ })).toBeNull();
});

test("Resume, and a new session on a watched day, open where the core says the day was watched, never earlier", async () => {
  await resume(1); // 5m, last fill 10:40; the day was watched to 11:01 in the 1m session
  expect(paths()).toContain("/replay/TSLA/2026-11-30?interval=5m&until=11:01");
  fireEvent.click(screen.getByRole("button", { name: "Close replay" }));
  post.mockResolvedValueOnce({ ...sessions.sessions[1], id: 3, fills: [], positions: [], clock: null, time: null, seen: "12:00" } as never);
  fireEvent.change(screen.getByLabelText("Symbol"), { target: { value: "tsla" } });
  fireEvent.click(screen.getByRole("button", { name: "Show past days" }));
  fireEvent.click(await screen.findByRole("button", { name: "Start practice on TSLA, Mon 30 Nov" }));
  await waitFor(() => expect(paths()).toContain("/replay/TSLA/2026-11-30?interval=5m&until=12:00"));
});
