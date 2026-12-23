import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { coreGet } from "./core";
import { Health, verdictOf, type HealthView } from "./Health";
import type { TodayModel } from "./useToday";
import cold from "./contracts/health.cold.json";
import loggedout from "./contracts/health.loggedout.json";
import regular from "./contracts/health.regular.json";
import starved from "./contracts/health.starved.json";
import today from "./contracts/today.regular.json";

vi.mock("./core", () => ({ coreGet: vi.fn(), openOpend: vi.fn() }));
const model = today as unknown as TodayModel;
const BANNED = /buy|sell|trade|send|execute|place/i;
const view = (g: unknown) => g as HealthView;

const show = async (g: unknown) => {
  vi.mocked(coreGet).mockResolvedValue(g);
  render(<Health model={model} />);
  await waitFor(() => expect(coreGet).toHaveBeenCalledWith("/analysis/health"));
  await screen.findByRole("region", { name: "Feeds" });
};
const rows = (name: string) => within(screen.getByRole("region", { name })).getAllByRole("listitem").map((l) => l.textContent);

beforeEach(() => void vi.mocked(coreGet).mockReset());
afterEach(cleanup);

test("the first sentence is the worst thing, and says what to do", () => {
  const say = (g: unknown) => Object.values(verdictOf(view(g))).join(" ");
  expect(say(regular)).toBe("Everything is running. Nothing for you to do.");
  expect(say(cold)).toBe("Kraken is starting. Nothing for you to do: it takes a few minutes at most.");
  expect(say(loggedout)).toBe("moomoo stopped. Sign in to OpenD again. Timing calls are off until then.");
  const { watchdog } = view(regular).sources;
  const checked = (w: object) => ({ ...regular, sources: { ...regular.sources, watchdog: { ...watchdog, ...w } } });
  expect(say(checked({ age: null }))).toMatch(/^No feed has been checked yet/);
  expect(say(checked({ age: "9m", ring: 1 }))).toMatch(/^The feed check stopped. It last ran 9m ago/);
});

test("each feed says its state, what it brings and its age; a feed with no key is optional, not an error", async () => {
  await show(cold);
  expect(rows("Feeds").find((r) => r!.startsWith("Coinbase"))).toMatch(/^CoinbaseCrypto pricesRunning/);
  expect(rows("Optional")).toHaveLength(cold.feeds.filter((f) => f.state === "off").length);
  for (const r of rows("Optional")) expect(r).toMatch(/Off$/);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(document.body.textContent).not.toMatch(BANNED);
  expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
});

test("moomoo's quotas are bars that say themselves in words, with the names that fit", async () => {
  await show(regular);
  expect(screen.getByRole("meter", { name: "Daily bars, over 7 days" }).getAttribute("aria-valuetext")).toBe("2 of 100 names used, 98 left");
  expect(rows("Ready for push quotes")).toHaveLength(regular.quota.allocation.length);
  expect(rows("Data quality")[0]).toMatch(/Every name had a push slot\.$/);
  cleanup();
  await show(starved);
  expect(screen.getAllByText("None left").length).toBeGreaterThan(0);
  expect(rows("Ready for push quotes").filter((r) => r!.endsWith("No slot"))).toHaveLength(starved.quota.missed.length);
});

test("OpenD signed out: one button opens it, and the feed that stopped says why", async () => {
  await show(loggedout);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("moomoo stopped.");
  expect(screen.getByRole("button", { name: "Open OpenD" })).toBeTruthy();
  expect(rows("Feeds").find((r) => r!.startsWith("moomoo"))).toContain("Sign in to OpenD again.");
});

test("not read: the reason; with no service, that line above says it and nothing is asked", async () => {
  vi.mocked(coreGet).mockRejectedValue("core not reachable");
  render(<Health model={model} />);
  expect(await screen.findByText("Health not read.")).toBeTruthy();
  expect(screen.getByText(/^Core not reachable\./)).toBeTruthy();
  cleanup();
  vi.mocked(coreGet).mockClear();
  render(<Health model={null} />);
  expect(coreGet).not.toHaveBeenCalled();
  expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
});
