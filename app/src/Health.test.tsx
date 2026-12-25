import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { NOT_NOW } from "./ConnectMoomoo";
import { coreGet, opendAutostart, opendStatus } from "./core";
import { Health, verdictOf, type HealthView } from "./Health";
import type { Link, TodayModel } from "./useToday";
import cold from "./contracts/health.cold.json";
import loggedout from "./contracts/health.loggedout.json";
import regular from "./contracts/health.regular.json";
import starved from "./contracts/health.starved.json";
import today from "./contracts/today.regular.json";

vi.mock("./core", () => ({ coreGet: vi.fn(), openOpend: vi.fn(), opendStatus: vi.fn(), opendAutostart: vi.fn() }));
const model = today as unknown as TodayModel;
const BANNED = /buy|sell|trade|send|execute|place/i;
const view = (g: unknown) => g as HealthView;

const opend = (autostart: boolean, installed = true) => ({ installed, path: null, version: null, running: true, autostart });
const link = (state: Link["state"]): Link => ({ state, age: 4, retry() {} });

const show = async (g: unknown) => {
  vi.mocked(coreGet).mockResolvedValue(g);
  render(<Health model={model} />);
  await waitFor(() => expect(coreGet).toHaveBeenCalledWith("/analysis/health"));
  await screen.findByRole("region", { name: "Feeds" });
};
const rows = (name: string) => within(screen.getByRole("region", { name })).getAllByRole("listitem").map((l) => l.textContent);

beforeEach(() => {
  vi.mocked(coreGet).mockReset();
  vi.mocked(opendStatus).mockReset().mockResolvedValue(opend(false));
  vi.mocked(opendAutostart).mockReset().mockResolvedValue("");
});
afterEach(cleanup);

test("the first sentence is the worst thing, and says what to do", () => {
  const say = (g: unknown) => Object.values(verdictOf(view(g))).join(" ");
  expect(say(regular)).toBe("Everything is running. Nothing for you to do.");
  expect(say(cold)).toBe("Kraken is starting. Nothing for you to do: it takes a few minutes at most.");
  expect(say(loggedout)).toBe("moomoo stopped. Sign in to OpenD again. Timing calls are off until then.");
  expect(say(starved)).toBe("moomoo's daily bars are used up. It allows 2 names in 7 days. A new name waits until Sun 6 Dec; the ones you have go on as before.");
  const { watchdog } = view(regular).sources;
  const checked = (w: object) => ({ ...regular, sources: { ...regular.sources, watchdog: { ...watchdog, ...w } } });
  expect(say(checked({ age: null }))).toMatch(/^No feed has been checked yet/);
  expect(say(checked({ age: "9m", ring: 1 }))).toMatch(/^The feed check stopped. It last ran 9m ago/);
  // Full Stop stops the check on purpose: nothing broke, and no restart helps.
  expect(Object.values(verdictOf(view(checked({ age: "9m", ring: 1 })), true)).join(" ")).toBe("Powerhouse is stopped. That is Full Stop. No feed is checked until you re-arm it, so what is below is from before.");
  // OpenD closed is known before its feed counts as stopped, but only where there is a moomoo feed and the reading is fresh.
  const closed = (w: object = {}) => ({ ...regular, quota: { ...regular.quota, opend: "down", ...w } });
  expect(say(closed())).toBe("OpenD is closed. Open OpenD and sign in: moomoo's prices wait for it.");
  expect(say(closed({ state: "stale" }))).toBe("Everything is running. Nothing for you to do.");
  expect(say({ ...closed(), feeds: regular.feeds.filter((f) => f.feed !== "moomoo") })).toBe("Everything is running. Nothing for you to do.");
});

test("a name frees up on its New York day, and one with no time on record is left out", async () => {
  const g = structuredClone(regular) as unknown as HealthView;
  g.quota.history!.symbols = [{ ts: null }, { ts: "2026-12-14T01:30:00+00:00" }]; // Sun 13 Dec, 20:30 in New York
  await show(g);
  expect(screen.getByRole("region", { name: "moomoo" }).textContent).toContain("One frees up Sun 20 Dec.");
});

test("OpenD never read: a button brings the steps back on Today, even after Not now", async () => {
  vi.mocked(coreGet).mockResolvedValue(cold);
  localStorage.setItem(NOT_NOW, "1");
  const onToday = vi.fn();
  render(<Health model={model} onToday={onToday} />);
  fireEvent.click(await screen.findByRole("button", { name: "Connect moomoo on Today" }));
  expect(onToday).toHaveBeenCalledTimes(1);
  expect(localStorage.getItem(NOT_NOW)).toBeNull();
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

test("moomoo: how many names still get daily bars, as a bar that says itself in words, and nothing about live quotes it doesn't take", async () => {
  await show(regular);
  expect(screen.getByRole("meter", { name: "Daily bars" }).getAttribute("aria-valuetext")).toBe("2 of 100 names used in 7 days, 98 left");
  expect(screen.getByRole("region", { name: "moomoo" }).textContent).toContain("One frees up Sun 6 Dec.");
  expect(document.body.textContent).not.toMatch(/push|slot/i);
  cleanup();
  await show(starved);
  expect(screen.getByText("None left")).toBeTruthy();
});

test("it says when what Today shows was last saved, marks an old save, and says nothing when the service doesn't", async () => {
  const line = () => screen.queryByText(/^What Today shows is saved/)?.textContent!.trim();
  await show(regular);
  expect(line()).toBe("What Today shows is saved once a minute. Last saved 12s ago.");
  expect(document.querySelector(".top .hatch")).toBeNull();
  cleanup();
  await show(starved);
  expect(line()).toBe("Stale. What Today shows is saved once a minute. Last saved 9m ago.");
  expect(document.querySelector(".top .hatch")!.textContent).toBe("Stale.");
  cleanup();
  await show(cold);
  expect(line()).toBe("What Today shows is saved once a minute. Nothing saved yet.");
  expect(document.body.textContent).not.toMatch(BANNED);
  cleanup();
  const { shown: _, ...older } = regular;
  const { shown: __, ...sources } = regular.sources;
  await show({ ...older, sources });
  expect(line()).toBeUndefined();
});

test("OpenD at login is a switch here, once OpenD is installed, and says what came of it", async () => {
  await show(regular);
  const at = (await screen.findByRole("switch", { name: "Open OpenD at login" })) as HTMLInputElement;
  expect(at.checked).toBe(false);
  fireEvent.click(at);
  expect(await screen.findByText("OpenD now opens when you log in.")).toBeTruthy();
  expect(opendAutostart).toHaveBeenCalledWith(true);
  expect(at.checked).toBe(true);
  vi.mocked(opendAutostart).mockRejectedValue("not allowed");
  fireEvent.click(at);
  expect(await screen.findByText("Not changed: not allowed")).toBeTruthy();
  expect(at.checked).toBe(true);
  cleanup();
  vi.mocked(opendStatus).mockResolvedValue(opend(false, false));
  await show(regular);
  await waitFor(() => expect(opendStatus).toHaveBeenCalledTimes(2));
  expect(screen.queryByRole("switch")).toBeNull();
});

test("while the service is away the last states stay, marked, and the first sentence says so", async () => {
  vi.mocked(coreGet).mockResolvedValue(regular);
  const { rerender } = render(<Health model={model} link={link("live")} />);
  await screen.findByText("Everything is running.");
  rerender(<Health model={model} link={link("held")} />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Not live right now.");
  expect(document.querySelector("main")!.classList).toContain("last");
  expect(rows("Feeds")).toHaveLength(regular.feeds.length);
  rerender(<Health model={null} link={link("out")} />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Health");
  expect(document.body.textContent).toMatch(/no prices, alerts or rule checks.*If Try again doesn't help, restart this computer/);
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
