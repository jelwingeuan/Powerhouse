import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { coreGet } from "./core";
import { inspector } from "./inspect";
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
});

test("the sidebar lists the ten places in the spec's order, Today first", () => {
  render(<Shell model={model} />);
  const nav = screen.getByRole("navigation", { name: "Sidebar" });
  expect(PLACES.map((p) => p.name)).toEqual(["Today", "Your plans", "Ideas", "Holdings", "Events", "Journal", "Analysis", "Review", "Practice", "Health"]);
  expect(within(nav).getAllByRole("button").map((b) => b.getAttribute("aria-keyshortcuts"))).toEqual([...PLACES.map((_, i) => `Meta+${(i + 1) % 10}`), null]);
  expect(current()).toContain("Today");
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(model.verdict.text); // Today, unchanged
});

test("⌘1–9 and ⌘0 go to each place; the ones not built yet say so, with no data", () => {
  render(<Shell model={model} />);
  PLACES.forEach((p, i) => {
    press(String((i + 1) % 10), { metaKey: true });
    expect(current()).toContain(p.name);
    if (i > 1 && !["Analysis", "Journal", "Practice"].includes(p.name)) {
      expect(screen.getByText("Coming in a later step.")).toBeTruthy();
      expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(p.name);
      expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
    }
  });
  press("2", { metaKey: true });
  expect(screen.getByRole("heading", { level: 1 }).textContent).toContain(`Your plans · ${model.closest.length}`);
  press("1", { ctrlKey: true }); // Ctrl is Windows' key, not the Mac's
  expect(current()).toContain("Your plans");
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
  for (const k of ["⌘1–⌘9, ⌘0", "J K", "Hold ⌥", "Tab", "← →", "+ − 0", "Esc", "T", "?"]) expect(text).toContain(k);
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

test("the shell says no banned verb and shows no green", () => {
  const { container } = render(<Shell model={model} />);
  const said = [container.textContent, ...[...container.querySelectorAll("[aria-label]")].map((e) => e.getAttribute("aria-label"))].join("\n");
  expect(said).not.toMatch(BANNED);
  expect(container.innerHTML).not.toMatch(/green/i);
});
