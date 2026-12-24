import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { coreGet } from "./core";
import { inspector } from "./inspect";
import { look } from "./look";
import { PLACES, Shell } from "./Shell";
import type { TodayModel } from "./useToday";
import regular from "./contracts/today.regular.json";

vi.mock("./core", () => ({ serviceStale: () => Promise.resolve(false), ack: vi.fn(), coreGet: vi.fn(() => new Promise(() => {})) }));

const model = regular as unknown as TodayModel;
const BANNED = /buy|sell|trade|send|execute|place/i;
const press = (key: string, more: Partial<KeyboardEventInit> = {}) => act(() => void fireEvent.keyDown(window, { key, ...more }));
const current = () => screen.getByRole("button", { current: "page" }).textContent;

beforeEach(() => {
  vi.mocked(coreGet).mockClear();
  delete document.documentElement.dataset.os;
});
afterEach(() => {
  cleanup();
  inspector.show(null);
  look.set("approach");
  localStorage.clear();
});

test("the sidebar lists the ten places in the spec's order, Today first", () => {
  render(<Shell model={model} />);
  const nav = screen.getByRole("navigation", { name: "Sidebar" });
  expect(PLACES.map((p) => p.name)).toEqual(["Today", "Your plans", "Ideas", "Holdings", "Events", "Journal", "Analysis", "Review", "Practice", "Health"]);
  expect(within(nav).getAllByRole("button").map((b) => b.getAttribute("aria-keyshortcuts"))).toEqual([...PLACES.map((_, i) => `Meta+${(i + 1) % 10}`), "Meta+,", null, null]); // then Settings, Look and Keys
  expect(current()).toContain("Today");
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(model.verdict.text); // Today, unchanged
});

test("⌘1–9 and ⌘0 go to each place; each says what it is, with the disclaimer", async () => {
  render(<Shell model={model} />);
  for (const [i, p] of PLACES.entries()) {
    press(String((i + 1) % 10), { metaKey: true });
    await waitFor(() => expect(current()).toContain(p.name));
    expect(document.body.textContent).not.toMatch(/later step/i);
    if (["Ideas", "Holdings", "Events", "Review"].includes(p.name)) {
      await waitFor(() => expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(p.name));
      expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
    }
  }
  press("2", { metaKey: true });
  expect(screen.getByRole("heading", { level: 1 }).textContent).toContain(`Your plans ${model.closest.length}`);
  press("1", { ctrlKey: true }); // Ctrl is Windows' key, not the Mac's
  expect(current()).toContain("Your plans");
});

test.each([
  ["3", "Powerhouse doesn't look for ideas yet.", "Open Today", "Today"],
  ["4", "Powerhouse doesn't read your holdings yet.", "Open Your plans", "Your plans"],
  ["8", "Powerhouse doesn't write a review yet.", "Open Analysis", "Analysis"],
])("⌘%s has no data yet: it says so, and a button goes to what does its job today", (key, says, button, to) => {
  render(<Shell model={model} />);
  press(key, { metaKey: true });
  expect(screen.getByText(says)).toBeTruthy();
  expect(document.querySelector("main")!.textContent).not.toMatch(BANNED);
  fireEvent.click(screen.getByRole("button", { name: button }));
  expect(current()).toContain(to);
});

test("on Windows it is Ctrl+1–9 and holding Ctrl shows the digits", () => {
  document.documentElement.dataset.os = "windows";
  render(<Shell model={model} />);
  press("Control", { ctrlKey: true });
  expect(screen.getByText("Ctrl+7", { exact: false })).toBeTruthy();
  press("7", { ctrlKey: true });
  expect(current()).toContain("Analysis");
  expect(screen.queryByText("Ctrl+7", { exact: false })).toBeNull();
});

test("holding ⌘ shows each place's digits until it is let go", () => {
  render(<Shell model={model} />);
  expect(screen.queryByText("⌘9")).toBeNull();
  press("Meta", { metaKey: true });
  expect(PLACES.map((_, i) => screen.getByText(`⌘${(i + 1) % 10}`))).toHaveLength(10);
  act(() => void fireEvent.keyUp(window, { key: "Meta" }));
  expect(screen.queryByText("⌘9")).toBeNull();
});

test("? opens the sheet with every key, in words with no banned verb", async () => {
  render(<Shell model={model} />);
  press("?");
  const sheet = await screen.findByRole("dialog", undefined, { timeout: 5000 }); // a lazy chunk, slow under a full run
  const text = sheet.textContent!;
  for (const k of ["⌘1–⌘9, ⌘0", "⌘,", "J K", "Hold ⌥", "Tab", "← →", "+ − 0", "Esc", "T", "Look", "?"]) expect(text).toContain(k);
  for (const p of PLACES) expect(text).toContain(p.name);
  expect(text).not.toMatch(BANNED);
  fireEvent.click(within(sheet).getByRole("button", { name: "Close" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

test("J and K move through rows; an alert row has no record to read, so none is asked for", () => {
  const { container } = render(<Shell model={model} />);
  const rows = [...container.querySelectorAll<HTMLElement>(".content [data-item]")];
  press("j");
  const first = document.activeElement as HTMLElement;
  expect(first).toBe(rows[0]);
  expect(first.textContent).toContain(model.needs_you[0].text);
  press("j");
  expect(document.activeElement).toBe(rows[1]);
  press("k");
  expect(document.activeElement).toBe(first);
  expect(vi.mocked(coreGet)).not.toHaveBeenCalled(); // /record serves no alert or gate ids
  expect(screen.getByLabelText("Inspector").querySelector("h2")).toBeNull();
});

test("a picked filter leaves J, K and Esc to the page", async () => {
  const entries = [["plan:P-14@1", "plan", "TSLA · P-14 · plan written"], ["fill:18", "fill", "AAPL · P-9 · exit 40"], ["fill:17", "fill", "AAPL · P-9 · entry 40"]].map(([ref, kind, text]) => ({ ref, kind, text, source: "you", age: "1h" }));
  vi.mocked(coreGet).mockImplementation((path) => (path === "/journal" ? Promise.resolve({ entries } as never) : new Promise(() => {})));
  render(<Shell model={model} />);
  press("6", { metaKey: true });
  const fills = await screen.findByRole("radio", { name: "Fill" });
  act(() => fills.focus());
  fireEvent.click(fills);
  fireEvent.keyDown(fills, { key: "j" });
  expect((document.activeElement as HTMLElement).dataset.ref).toBe("fill:18");
  expect(inspector.get()?.ref).toBe("fill:18");
  act(() => fills.focus());
  fireEvent.keyDown(fills, { key: "Escape" });
  expect(inspector.get()).toBeNull();
  vi.mocked(coreGet).mockImplementation(() => new Promise(() => {}));
});

test("Analysis says when the service is away, as every place does; Review opens it on Me", async () => {
  render(<Shell model={model} link={{ state: "held", age: 4, retry() {} }} />);
  press("8", { metaKey: true });
  fireEvent.click(await screen.findByRole("button", { name: "Open Analysis" }));
  expect((await screen.findByRole("tab", { name: "Me" })).getAttribute("aria-selected")).toBe("true");
  expect(screen.getByText("Reconnecting. The numbers on screen are the last ones, not live.")).toBeTruthy();
  press("7", { metaKey: true });
});

test("a selection marks the shell inspecting (the inspector's overlay when narrow); Close or Esc clears it", () => {
  const { container } = render(<Shell model={model} />);
  const shell = container.querySelector(".shell")!;
  expect(shell.classList.contains("inspecting")).toBe(false);
  act(() => inspector.show({ title: "8-K item 2.02", rows: [["Source", "SEC EDGAR"]] }));
  expect(shell.classList.contains("inspecting")).toBe(true);
  fireEvent.click(within(screen.getByLabelText("Inspector")).getByRole("button", { name: "Close" }));
  expect(shell.classList.contains("inspecting")).toBe(false);
  act(() => inspector.show({ title: "8-K item 2.02", rows: [] }));
  press("Escape");
  expect(shell.classList.contains("inspecting")).toBe(false);
});

test("closing the inspector from inside gives the focus back to the row that opened it, and it stays closed", () => {
  const { container } = render(<Shell model={model} />);
  const row = container.querySelector<HTMLElement>(".content [data-item]")!;
  row.dataset.ref = "J-5";
  act(() => row.focus());
  const close = within(screen.getByLabelText("Inspector")).getByRole("button", { name: "Close", hidden: true });
  close.focus();
  fireEvent.click(close);
  expect(document.activeElement).toBe(row);
  expect(inspector.get()).toBeNull();
});

const pick = async (name: string) => {
  fireEvent.click(screen.getByRole("button", { name: /^Look, / }));
  fireEvent.click(await screen.findByRole("menuitemradio", { name }, { timeout: 5000 })); // a lazy chunk
  await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
};

test("the look switches from the sidebar, at once, losing no state, and is remembered", async () => {
  const { container } = render(<Shell model={model} />);
  expect(document.documentElement.dataset.look).toBe("approach");
  expect(container.querySelector(".running")!.textContent).toBe(`Running${model.feeds.length} of ${model.feeds.length} feeds`);
  press("3", { metaKey: true });
  const page = container.querySelector(".content main");

  await pick("Gauge");
  expect(document.documentElement.dataset.look).toBe("gauge");
  expect(localStorage.getItem("powerhouse.look")).toBe("gauge");
  expect(current()).toContain("Ideas");
  expect(container.querySelector(".content main")).toBe(page); // the same page, not a new one
  const today = screen.getByRole("button", { name: `Today, ${model.needs_you.length} need you` });
  expect(today.getAttribute("aria-keyshortcuts")).toBe("Meta+1");
  expect(container.querySelector(".running")).toBeNull();
  expect(within(screen.getByRole("navigation")).getByText("Analysis and education, not financial advice.")).toBeTruthy();

  await pick("Approach");
  expect(localStorage.getItem("powerhouse.look")).toBe("approach");
});

test("another window's switch is followed, and an unknown look is the default", () => {
  render(<Shell model={model} />);
  const told = (v: string) =>
    act(() => {
      localStorage.setItem("powerhouse.look", v);
      window.dispatchEvent(new StorageEvent("storage", { key: "powerhouse.look" }));
    });
  told("gauge");
  expect(screen.getByRole("button", { name: "Look, Gauge" })).toBeTruthy();
  told("other");
  expect(screen.getByRole("button", { name: "Look, Approach" })).toBeTruthy();
});

test("a paused mode is one word in the sidebar, with the reason in its tooltip", () => {
  const { container } = render(<Shell model={{ ...model, mode: { label: "PAUSE_ENTRIES", words: "Paused: new entries" } }} />);
  const run = container.querySelector<HTMLElement>(".running")!;
  expect(run.querySelector("strong")!.textContent).toBe("Paused");
  expect(run.title).toContain("Paused: new entries\nCoinbase");
});

test("the shell says no banned verb and shows no green", () => {
  const { container } = render(<Shell model={model} />);
  const said = [container.textContent, ...[...container.querySelectorAll("[aria-label]")].map((e) => e.getAttribute("aria-label"))].join("\n");
  expect(said).not.toMatch(BANNED);
  expect(container.innerHTML).not.toMatch(/green/i);
});
