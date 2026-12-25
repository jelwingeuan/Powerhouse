import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, expect, test, vi } from "vitest";
import { firstOpen } from "./motion";
import { Shell } from "./Shell";
import { FLIP_MS, Today, Verdict } from "./Today";
import type { TodayModel } from "./useToday";
import regular from "./contracts/today.regular.json";
import quietGolden from "./contracts/today.quiet.json";
import blind from "./contracts/today.blind.json";

vi.mock("./core", () => ({ serviceStale: () => Promise.resolve(false), ack: vi.fn(), rate: vi.fn(), coreGet: vi.fn(() => new Promise(() => {})) }));

const BANNED = /\b(buy|sell|trade|send|execute|place)/i;
const quiet = { ...quietGolden, next: [{ id: "calm", text: "Nothing needs you. This is a normal day." }] };
const copy = (m: unknown) => structuredClone(m) as TodayModel;
let reduce = false;
let animate: ReturnType<typeof vi.fn>;
let vt: ReturnType<typeof vi.fn>;

beforeAll(() => import("./PlanDetail") as Promise<unknown>, 60_000); // its chunk can take longer than a wait, on a busy machine
beforeEach(() => {
  reduce = false;
  window.matchMedia = vi.fn((q: string) => ({
    matches: reduce && q.includes("reduced-motion"),
    media: q,
    addEventListener() {},
    removeEventListener() {},
  })) as never;
  animate = vi.fn(() => ({ cancel() {}, finished: Promise.resolve() }));
  Element.prototype.animate = animate as never;
  // A browser with view transitions: run the update, report nothing animated.
  vt = vi.fn((arg: { update: () => void } | (() => void)) => {
    (typeof arg === "function" ? arg : arg.update)();
    const done = Promise.resolve();
    return { ready: done, finished: done, updateCallbackDone: done, skipTransition() {}, types: new Set() };
  });
  (document as unknown as { startViewTransition: unknown }).startViewTransition = vt;
  Element.prototype.getBoundingClientRect = () => ({ x: 0, y: 0, top: 0, left: 0, right: 100, bottom: 20, width: 100, height: 20, toJSON() {} });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  delete (document as unknown as { startViewTransition?: unknown }).startViewTransition;
  Object.defineProperty(document, "hidden", { value: false, configurable: true });
});

const current = () => screen.getByRole("button", { current: "page" }).textContent;

test("a click between places runs a view transition; ⌘1–7 skip it", async () => {
  render(<Shell model={copy(regular)} />);
  await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Your plans" }), { detail: 1 }));
  expect(current()).toContain("Your plans");
  expect(vt).toHaveBeenCalledTimes(1);
  await act(async () => void fireEvent.keyDown(window, { key: "3", metaKey: true }));
  await waitFor(() => expect(current()).toContain("Events")); // it loads the first time you go there
  await act(async () => void fireEvent.click(screen.getByRole("button", { name: /Journal/ }), { detail: 0 })); // Enter on the sidebar
  expect(current()).toContain("Journal");
  expect(vt).toHaveBeenCalledTimes(1);
});

test("without view transitions a click still moves at once", async () => {
  delete (document as unknown as { startViewTransition?: unknown }).startViewTransition;
  render(<Shell model={copy(regular)} />);
  await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Your plans" }), { detail: 1 }));
  expect(current()).toContain("Your plans");
});

test("Today reveals in a stagger once per New York day, never under Reduce Motion", () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-07T15:00:00Z"));
  const first = render(<Today model={copy(regular)} />);
  expect(first.container.querySelector("main.today.reveal")).toBeTruthy();
  first.unmount();
  const again = render(<Today model={copy(regular)} />);
  expect(again.container.querySelector(".reveal")).toBeNull(); // same day: never again
  again.unmount();
  expect(sessionStorage.getItem("ph.firstOpen")).toBe("2026-12-07");
  expect(localStorage.length).toBe(0);

  vi.setSystemTime(new Date("2026-12-08T04:30:00Z")); // still the 7th in New York
  expect(firstOpen()).toBe(false);
  vi.setSystemTime(new Date("2026-12-08T15:00:00Z"));
  reduce = true;
  const still = render(<Today model={copy(regular)} />);
  expect(still.container.querySelector(".reveal")).toBeNull();
});

test("no reveal before the core has answered", () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-09T15:00:00Z"));
  const { container, rerender } = render(<Today model={null} />);
  expect(container.querySelector(".reveal")).toBeNull();
  rerender(<Today model={copy(regular)} />);
  expect(container.querySelector(".reveal")).toBeTruthy();
});

const verdict = (text: string, ceiling: number): TodayModel["verdict"] => ({
  text,
  rule: "by your posture rule",
  record: "held 67% at this level, n 30",
  change: `Net exposure up to ${ceiling}%`,
  inputs: "5 of 5 inputs",
  age: "1h",
});

test("the posture flip plays only when the verdict changes, word by word inside 300 ms", () => {
  const { container, rerender } = render(<Verdict verdict={verdict("Cash priority.", 30)} />);
  rerender(<Verdict verdict={verdict("Cash priority.", 20)} />); // a ceiling change alone snaps
  expect(animate).not.toHaveBeenCalled();
  expect(container.textContent).toContain("up to 20%");

  rerender(<Verdict verdict={verdict("New entries allowed.", 60)} />);
  // Data snaps: every number is already the new one while the words move.
  expect(screen.getByRole("heading").textContent).toBe("New entries allowed.");
  expect(container.textContent).toContain("Net exposure up to 60%");
  expect(container.textContent).not.toContain("20%");
  for (const [, opts] of animate.mock.calls) expect((opts.delay ?? 0) + opts.duration).toBeLessThanOrEqual(FLIP_MS);
  for (const el of animate.mock.contexts as Element[]) expect(el.textContent).not.toMatch(/\d/);
  const words = (animate.mock.contexts as Element[]).filter((el) => el.parentElement?.tagName === "H1");
  expect(words).toHaveLength(3); // each new word
  expect(screen.getByRole("img", { name: "up" }).textContent).toContain("▲"); // the ceiling went up
  const slide = animate.mock.calls.find(([k]) => k[0].transform)!;
  expect(slide[0][0].transform).toBe("translateY(6px)"); // from below
  expect(container.textContent).toContain("was: Cash priority");
  const said = [container.textContent, ...[...container.querySelectorAll("[aria-label]")].map((e) => e.getAttribute("aria-label"))].join("\n");
  expect(said).not.toMatch(BANNED);

  animate.mockClear();
  rerender(<Verdict verdict={{ ...verdict("New entries allowed.", 60), age: "2h" }} />);
  expect(animate).not.toHaveBeenCalled();
});

test("under Reduce Motion the flip is one plain 300 ms fade", () => {
  reduce = true;
  const { rerender } = render(<Verdict verdict={verdict("New entries allowed.", 60)} />);
  rerender(<Verdict verdict={verdict("Cash priority.", 30)} />);
  expect(animate).toHaveBeenCalled();
  for (const [keys, opts] of animate.mock.calls) {
    expect(keys.every((k: Keyframe) => Object.keys(k).every((p) => p === "opacity"))).toBe(true);
    expect(opts.duration).toBe(FLIP_MS);
    expect(opts.delay ?? 0).toBe(0);
  }
  expect(screen.getByRole("img", { name: "down" })).toBeTruthy();
});

const calm = (c: HTMLElement) => c.querySelector("canvas.calm");

test("the quiet-day drawing sits beside the feeds-checked line, only on a quiet day", () => {
  const q = copy(quiet);
  const { container, rerender } = render(<Today model={q} />);
  const canvas = calm(container)!;
  expect(canvas.getAttribute("aria-hidden")).toBe("true");
  expect(canvas.parentElement).toBe(screen.getByRole("region", { name: "What next" })); // beside it, in its row, no text over it
  expect(within(canvas.parentElement!).getByText("All feeds checked 2s ago")).toBeTruthy();

  rerender(<Today model={{ ...q, needs_you: copy(regular).needs_you }} />); // something needs you
  expect(calm(container)).toBeNull();
  rerender(<Today model={{ ...q, feeds: [...q.feeds, { feed: "Finnhub", state: "blind", age: "5m", ring: 1 }] }} />);
  expect(calm(container)).toBeNull();
  rerender(<Today model={{ ...copy(blind), quiet_line: q.quiet_line }} />);
  expect(calm(container)).toBeNull();
  rerender(<Today model={q} />);
  expect(calm(container)).toBeTruthy();
});

test("no quiet-day drawing under Reduce Motion or while the window is hidden", () => {
  reduce = true;
  const still = render(<Today model={copy(quiet)} />);
  expect(calm(still.container)).toBeNull();
  still.unmount();

  reduce = false;
  const { container } = render(<Today model={copy(quiet)} />);
  expect(calm(container)).toBeTruthy();
  act(() => {
    Object.defineProperty(document, "hidden", { value: true, configurable: true });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  expect(calm(container)).toBeNull();
  act(() => {
    Object.defineProperty(document, "hidden", { value: false, configurable: true });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  expect(calm(container)).toBeTruthy();
});

test("Since you last looked keeps the unread marker until you're caught up", () => {
  const m = copy(regular);
  const { container, rerender } = render(<Today model={{ ...m, since: { ...m.since, caught_up: false } }} />);
  const marks = container.querySelectorAll(".unread");
  expect(marks).toHaveLength(m.since.items.length);
  expect(container.querySelector(".unread.read")).toBeNull();
  expect(screen.getByText("unread")).toBeTruthy(); // in words too, not colour alone
  rerender(<Today model={m} />);
  expect(container.querySelectorAll(".unread.read")).toHaveLength(m.since.items.length);
  expect(screen.getByText("You're caught up.")).toBeTruthy();
});

test("a ticker on Today opens Plan detail in Your plans", async () => {
  const m = copy(regular);
  render(<Shell model={m} />);
  const p = m.closest[0];
  await act(async () => void fireEvent.click(screen.getByRole("button", { name: `${p.symbol}, open your plan ${p.plan_id}` })));
  await screen.findByRole("button", { name: "‹ Your plans" });
  expect(current()).toContain("Your plans");
  expect(screen.getByRole("heading", { level: 1 }).textContent).toContain(p.symbol);
});

test("after ⌘5, Analysis loading in never starts a view transition", async () => {
  render(<Shell model={copy(regular)} />);
  await act(async () => void fireEvent.keyDown(window, { key: "5", metaKey: true }));
  await screen.findByRole("heading", { name: "Analysis" }); // the lazy chunk has resolved and revealed
  expect(vt).not.toHaveBeenCalled();
});

test("focus is never lost opening and closing a plan by keyboard", async () => {
  const m = copy(regular);
  render(<Shell model={m} />);
  await act(async () => void fireEvent.keyDown(window, { key: "2", metaKey: true }));
  await act(() => new Promise((r) => requestAnimationFrame(r))); // ⌘2 focuses the content a frame later
  const p = m.closest[0];
  const ticker = screen.getByRole("button", { name: `${p.symbol}, open your plan ${p.plan_id}` });
  act(() => {
    fireEvent.keyDown(ticker, { key: "Enter" });
    fireEvent.keyUp(ticker, { key: "Enter" });
  });
  const back = await screen.findByRole("button", { name: "‹ Your plans" });
  await waitFor(() => expect(document.activeElement).toBe(back));
  act(() => {
    fireEvent.keyDown(back, { key: "Enter" });
    fireEvent.keyUp(back, { key: "Enter" });
  });
  await waitFor(() => expect(document.activeElement?.getAttribute("aria-label")).toBe(`${p.symbol}, open your plan ${p.plan_id}`));
  expect(vt).not.toHaveBeenCalled();
});

test("a flip says \"was\" once when the core already does", () => {
  const { container, rerender } = render(<Verdict verdict={verdict("Cash priority.", 30)} />);
  rerender(<Verdict verdict={{ ...verdict("New entries allowed.", 60), change: "Net exposure up to 60% · was cash priority Thu" }} />);
  expect(container.textContent!.match(/was/g)).toHaveLength(1);
});
