import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import firstday from "./contracts/today.firstday.json";
import regular from "./contracts/today.regular.json";
import { planRead, planRemove, planSave } from "./core";
import { look, LOOKS } from "./look";
import { PlanSheet, planSheet } from "./PlanSheet";
import { Shell } from "./Shell";
import type { TodayModel } from "./useToday";

vi.mock("./core", () => ({
  serviceStale: () => Promise.resolve(false),
  coreGet: vi.fn(() => new Promise(() => {})),
  opendStatus: () => new Promise(() => {}),
  onOpendProgress: () => Promise.resolve(() => {}),
  planRead: vi.fn(),
  planSave: vi.fn(),
  planRemove: vi.fn(),
}));

const BANNED = /\b(buy|sell|trade|send|execute|place)/i;
const first = firstday as unknown as TodayModel;
const model = regular as unknown as TodayModel;
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const value = (label: string) => (screen.getByLabelText(label) as HTMLInputElement).value;
/** By name, as getByRole does, which walks the whole Shell and takes seconds. */
const press = (name: string) => fireEvent.click([...document.querySelectorAll("button")].find((b) => (b.getAttribute("aria-label") ?? b.textContent) === name)!);

beforeEach(() => {
  for (const f of [planRead, planSave, planRemove]) vi.mocked(f).mockReset();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  look.set("approach");
});

describe.each(LOOKS.map((l) => l.id))("%s", (id) => {
  beforeEach(() => look.set(id));

  test("from a watchlist row: the name is filled in and no level is; the rail draws what you type; Save hands it over", async () => {
    vi.mocked(planSave).mockResolvedValue("P-1");
    const { rerender } = render(<Shell model={first} />);
    press("Write a plan for NVDA");
    const dialog = screen.getByRole("dialog", { name: "Write a plan" });
    expect(value("Symbol")).toBe("NVDA");
    expect(dialog.textContent).toContain("NVIDIA182.90moomoo");
    for (const l of ["Entry", "To (optional)", "Stop", "Target (optional)", "Why (optional)", "Last day (optional)", "Setup (optional)"]) {
      expect(value(l)).toBe("");
      expect(screen.getByLabelText(l).getAttribute("placeholder")).toBeNull();
    }
    expect(dialog.querySelector(".price-rail")).toBeNull();
    expect(within(dialog).getByText("Analysis and education, not financial advice.")).toBeTruthy();

    type("Entry", "180");
    type("To (optional)", "181");
    type("Stop", "176");
    const rail = () => dialog.querySelector(".price-rail")!;
    expect(rail().classList.contains(id === "gauge" ? "plan" : "approach")).toBe(true);
    expect(rail().getAttribute("aria-label")).toBe("NVDA, long. Price 182.90, 1.04%, 1.90 above your zone. Stop 176.00, entry zone 180.00 to 181.00, no target set. moomoo, 15 seconds old");
    expect(screen.getByText("Long: your stop is below your entry.")).toBeTruthy();
    type("Target (optional)", "196");
    expect(screen.getByText("Risk per share").parentElement!.textContent).toBe("Risk per share5.00 2.76% of 181.00, your zone's far end");
    expect(screen.getByText("Reward to risk").parentElement!.textContent).toBe("Reward to risk3.00 to 1");
    type("Stop", "190");
    expect(screen.getByText("Short: your stop is above your entry.")).toBeTruthy();
    type("Stop", "176");
    type("Why (optional)", "Retest holds");
    type("Setup (optional)", " breakout ");
    const said = [dialog.textContent, ...[...dialog.querySelectorAll("[aria-label]")].map((e) => e.getAttribute("aria-label"))].join("\n");
    expect(said).not.toMatch(BANNED);

    press("Save plan");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(planSave).toHaveBeenCalledWith(null, { symbol: "NVDA", entry: [180, 181], stop: 176, target: 196, why: "Retest holds", expiry: null, setup: "breakout" });
    expect(screen.getByText("P-1 saved. It shows here within a minute.").getAttribute("role")).toBe("status");
    rerender(<Shell model={{ ...first, closest: [{ ...model.closest[0], plan_id: "P-1" }] }} />); // the core read it
    expect(screen.queryByText(/^P-1 saved/)).toBeNull();
  });

  test("from the empty Today and from Your plans, with plans and without", () => {
    const { rerender } = render(<Shell model={first} />);
    press("Write a plan");
    expect(value("Symbol")).toBe("");
    press("Cancel");
    press("Your plans");
    press("Write a plan");
    press("Cancel");
    rerender(<Shell model={model} />);
    press("Write a plan");
    expect(screen.getByRole("dialog")).toBeTruthy();
  });
});

test("errors stand beside their field: once you pause, and all of them when you save", async () => {
  vi.useFakeTimers();
  render(<PlanSheet model={first} />);
  act(() => planSheet.open({}));
  press("Save plan");
  for (const t of ["Type the ticker.", "Type your entry.", "Type your stop."]) expect(screen.getByText(t)).toBeTruthy();
  type("Symbol", "aapl");
  type("Entry", "180");
  type("To (optional)", "184");
  type("Stop", "182");
  expect(screen.queryByText(/^Your stop is inside/)).toBeNull(); // still typing
  act(() => vi.advanceTimersByTime(800));
  expect(screen.getByText("Your stop is inside your entry zone. A long's stop is below it, a short's above.")).toBeTruthy();
  expect(screen.getByLabelText("Stop").getAttribute("aria-invalid")).toBe("true");
  type("Stop", "17x");
  press("Save plan");
  expect(screen.getByText("That isn't a price. Type a number above 0.")).toBeTruthy();
  type("Stop", "170");
  type("Target (optional)", "183");
  press("Save plan");
  expect(screen.getByText("This is a long, so its target is above your entry.")).toBeTruthy();
  expect(planSave).not.toHaveBeenCalled();
});

test("a refusal keeps the sheet and what you typed, and says what to do", async () => {
  vi.mocked(planSave).mockRejectedValue("this user may not change plans.yaml");
  render(<PlanSheet model={first} />);
  act(() => planSheet.open({ symbol: "AAPL" }));
  type("Entry", "270");
  type("Stop", "260");
  press("Save plan");
  expect((await screen.findByText(/^Not saved:/)).textContent).toBe("Not saved: this user may not change plans.yaml");
  expect(value("Entry")).toBe("270");
});

test("a dropped connection takes nothing you typed away", () => {
  const { rerender } = render(<Shell model={first} />);
  press("Write a plan for AAPL");
  type("Entry", "270");
  rerender(<Shell model={null} />);
  act(() => look.set("gauge"));
  expect(value("Entry")).toBe("270");
});

describe("Edit", () => {
  const open = async () => {
    vi.mocked(planRead).mockResolvedValue({ symbol: "NVDA", entry: ["140.50", "141.20"], stop: "137.80", why: "base", setup: "first pullback" });
    render(<PlanSheet model={model} />);
    act(() => planSheet.open({ id: "P-12" }));
    expect(screen.getByRole("dialog", { name: "Edit your plan" }).textContent).toContain("Reading P-12…");
    await screen.findByLabelText("Symbol");
  };

  test("opens the same sheet with the file's own words, and saves over that plan", async () => {
    await open();
    expect(["Symbol", "Entry", "To (optional)", "Stop", "Target (optional)", "Why (optional)", "Setup (optional)"].map(value)).toEqual(["NVDA", "140.50", "141.20", "137.80", "", "base", "first pullback"]);
    vi.mocked(planSave).mockResolvedValue("P-12");
    type("Stop", "138.2");
    type("Last day (optional)", "2099-01-05");
    press("Save changes");
    await waitFor(() => expect(planSave).toHaveBeenCalledWith("P-12", { symbol: "NVDA", entry: [140.5, 141.2], stop: 138.2, target: null, why: "base", expiry: "2099-01-05", setup: "first pullback" }));
    expect(await screen.findByText("P-12 changed. Your rules check it again within a minute.")).toBeTruthy();
  });

  test("the setup alone can change, not past 40 characters, and an emptied one is none", async () => {
    await open();
    vi.mocked(planSave).mockResolvedValue("P-12");
    type("Setup (optional)", "a".repeat(41));
    press("Save changes");
    expect(screen.getByText("That's too long. Use at most 40 characters.")).toBeTruthy();
    expect(planSave).not.toHaveBeenCalled();
    type("Setup (optional)", "");
    press("Save changes");
    await waitFor(() => expect(planSave).toHaveBeenCalledWith("P-12", { symbol: "NVDA", entry: [140.5, 141.2], stop: 137.8, target: null, why: "base", expiry: null, setup: null }));
  });

  test("Remove asks once, and only then takes it out", async () => {
    await open();
    press("Remove…");
    expect(screen.getByText("Remove P-12 from your plans? Your journal keeps its history.")).toBeTruthy();
    press("Keep it");
    expect(planRemove).not.toHaveBeenCalled();
    press("Remove…");
    vi.mocked(planRemove).mockRejectedValueOnce("P-12 isn't in plans.yaml any more");
    press("Remove plan");
    expect((await screen.findByText(/^Not removed:/)).textContent).toBe("Not removed: P-12 isn't in plans.yaml any more");
    vi.mocked(planRemove).mockResolvedValueOnce("P-12");
    press("Remove plan");
    expect(await screen.findByText("P-12 removed. It leaves this screen within a minute.")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  test("a plan that can't be read says why", async () => {
    vi.mocked(planRead).mockRejectedValue("P-9 isn't in plans.yaml any more");
    render(<PlanSheet model={model} />);
    act(() => planSheet.open({ id: "P-9" }));
    expect(await screen.findByText("Not opened: P-9 isn't in plans.yaml any more.")).toBeTruthy();
  });
});
