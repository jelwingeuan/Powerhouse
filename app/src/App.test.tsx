import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { afterEach, expect, test, vi } from "vitest";
import App from "./App";
import regular from "./contracts/today.regular.json";
import { Flyout } from "./Flyout";
import { useToday } from "./useToday";

vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn(async () => () => {}) }));
vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn(() => Promise.reject("no core token: not found")) }));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.mocked(invoke).mockReset().mockImplementation(() => Promise.reject("no core token: not found"));
  delete document.documentElement.dataset.os;
});

const STOPPED = "Powerhouse's background service isn't answering, so nothing is being watched.";
/** The tray as the app last set it. */
const tray = () => vi.mocked(invoke).mock.calls.filter(([cmd]) => cmd === "tray_update").pop()![1] as { state?: string; tooltip?: string };
const pass = (s: number) => act(async () => vi.advanceTimersByTimeAsync(s * 1000));

test("a start is calm for 20 s; then one alert says what stopped, and Try again waits once more", async () => {
  vi.useFakeTimers();
  const { container } = render(<App />);
  expect(screen.getByRole("status").textContent).toBe("Starting…");
  expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
  expect(tray()).toMatchObject({ state: "blind", tooltip: "Starting…" });
  await pass(19);
  expect(screen.queryByRole("alert")).toBeNull();
  await pass(2);
  expect(screen.getByRole("alert").textContent).toBe(STOPPED);
  expect(screen.queryByText("Starting…")).toBeNull();
  expect(tray()).toEqual({}); // the Rust side says why
  expect([...container.querySelectorAll("main button")].map((b) => b.textContent)).toEqual(["Try again"]);
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(screen.getByRole("status").textContent).toBe("Starting…");
  await pass(21);
  expect(screen.getByRole("alert").textContent).toBe(STOPPED);
});

const Panel = () => <Flyout {...useToday()} />;
test.each([["the window", App, '[data-plan="P-12"]'], ["the flyout", Panel, ".row.plan"]] as const)("a core that goes away leaves the last numbers for a minute, marked and ageing, then says so: %s", async (_, Surface, row) => {
  vi.useFakeTimers();
  class Socket {
    onmessage?: (e: { data: string }) => void;
    onclose?: () => void;
    constructor() {
      ws = this;
    }
    close() {}
  }
  let ws!: Socket;
  vi.stubGlobal("WebSocket", Socket);
  let up = true;
  vi.mocked(invoke).mockImplementation(((cmd: string) => (cmd === "core_link" && up ? Promise.resolve(["tok", 1]) : Promise.reject("core not reachable"))) as typeof invoke);
  const { container } = render(<Surface />);
  await pass(0);
  const say = () => act(async () => ws.onmessage!({ data: JSON.stringify(regular) }));
  await say();
  const held = () => !!container.querySelector(".held");
  const nvda = () => container.querySelector(row)!.textContent!;
  expect([held(), nvda().includes("141.88")]).toEqual([false, true]);
  expect(tray().tooltip).toBe(regular.tray.tooltip);

  up = false;
  await act(async () => ws.onclose!());
  await pass(12);
  expect([held(), nvda().includes("141.88"), nvda().includes("16s")]).toEqual([true, true, true]); // it was 4 s old
  const line = container.querySelector(".reconnecting")!;
  expect(line.textContent).toContain("Reconnecting… last updated 12s ago");
  expect(line.querySelector("[aria-hidden]")!.textContent).toContain("12s"); // the count isn't read out every second
  expect(tray()).toMatchObject({ state: regular.tray.state, tooltip: expect.stringContaining("Reconnecting…") });

  await pass(46); // 58 s: past a US price's limit, so the number itself goes
  expect(nvda()).not.toContain("141.88");
  expect(nvda()).toMatch(/stale/i);
  await pass(3);
  expect(container.textContent).not.toContain("NVDA");
  expect(screen.getAllByRole("alert").map((a) => a.textContent)).toContain(STOPPED);
  expect(container.textContent).toContain("Last update 1m ago");
  expect(tray()).toEqual({});

  up = true; // it comes back by itself
  await pass(3);
  await say();
  expect([held(), nvda().includes("141.88"), container.textContent!.includes(STOPPED)]).toEqual([false, true, false]);
  await pass(17); // connected, but silent: a core that hangs isn't live either
  expect(held()).toBe(true);
  await say();
  expect(held()).toBe(false);
});

test("a tray-menu Full Stop that failed is said in the main window", async () => {
  render(<App />);
  const [event, handler] = vi.mocked(listen).mock.lastCall!;
  expect(event).toBe("core-error");
  await act(async () => handler({ event, id: 1, payload: "Full Stop failed: core not reachable" }));
  expect(screen.getByRole("alert").textContent).toBe("Full Stop failed: core not reachable");
});

test("?view=flyout is the flyout", async () => {
  history.replaceState(null, "", "/?view=flyout");
  vi.resetModules();
  const { default: FlyoutApp } = await import("./App");
  render(<FlyoutApp />);
  expect(screen.getByRole("button", { name: "Full Stop" })).toBeTruthy();
  expect(screen.queryByText("Analysis and education, not financial advice.")).toBeNull();
  history.replaceState(null, "", "/");
});

const NOT_SET_UP = "◌ Not installed · Powerhouse's background service isn't set up on this computer.";

/** core_link says "not installed"; install_service waits until the test settles it. */
function notInstalled() {
  let settle!: { fail: (r: string) => void };
  vi.mocked(invoke).mockImplementation(((cmd: string) =>
    cmd === "core_link"
      ? Promise.reject("not installed")
      : cmd === "install_service"
        ? new Promise<string>((_, fail) => (settle = { fail }))
        : Promise.reject("no core token: not found")) as typeof invoke);
  return () => settle;
}

test("installed but down offers no install", async () => {
  render(<App />);
  await waitFor(() => expect(invoke).toHaveBeenCalledWith("core_link"));
  await act(async () => {});
  expect(screen.getByRole("status").textContent).toBe("Starting…");
  expect(screen.queryByRole("button", { name: "Install service…" })).toBeNull();
});

test("never installed, on a Mac: the button asks for admin rights, and a failure shows the Terminal command", async () => {
  document.documentElement.dataset.os = "mac";
  const settle = notInstalled();
  render(<App />);
  await waitFor(() => expect(screen.getByRole("status").textContent).toBe(NOT_SET_UP));
  fireEvent.click(screen.getByRole("button", { name: "Install service…" }));
  expect(invoke).toHaveBeenCalledWith("install_service");
  const busy = screen.getByRole("button", { name: "Installing… (first time takes a few minutes)" });
  expect(busy.hasAttribute("disabled")).toBe(true);
  await act(async () => settle().fail("cancelled"));
  expect(screen.getByRole("alert").textContent).toBe(
    "Not installed: cancelled. Or run sudo /Applications/Powerhouse.app/Contents/MacOS/ph install in Terminal.",
  );
  expect(screen.getByRole("button", { name: "Install service…" }).hasAttribute("disabled")).toBe(false);
});

test("never installed, on Windows: a failure shows the administrator-terminal command", async () => {
  document.documentElement.dataset.os = "windows";
  const settle = notInstalled();
  render(<App />);
  await waitFor(() => expect(screen.getByRole("status").textContent).toBe(NOT_SET_UP));
  fireEvent.click(screen.getByRole("button", { name: "Install service…" }));
  await act(async () => settle().fail("ph install failed"));
  expect(screen.getByRole("alert").textContent).toBe(
    'Not installed: ph install failed. Or run "C:\\Program Files\\Powerhouse\\ph.exe" install in a terminal opened as administrator.',
  );
  expect(screen.getByRole("alert").querySelector("code")?.textContent).toBe('"C:\\Program Files\\Powerhouse\\ph.exe" install');
});

test("never installed, in the tray flyout: it points to the main window, with no button", async () => {
  notInstalled();
  history.replaceState(null, "", "/?view=flyout");
  vi.resetModules();
  const { default: FlyoutApp } = await import("./App");
  render(<FlyoutApp />);
  await waitFor(() => expect(screen.getByText("◌ Not installed · open Powerhouse to set it up")).toBeTruthy());
  expect(screen.queryByRole("button", { name: "Install service…" })).toBeNull();
  history.replaceState(null, "", "/");
});

const OUT_OF_DATE = "◌ Background service out of date · it's another version than this app, so new features may not work";

test("a service older than the app: one button updates it, says so while the core is away, then goes", async () => {
  document.documentElement.dataset.os = "mac";
  let stale = true;
  let settle!: { ok: () => void; fail: (r: string) => void };
  vi.mocked(invoke).mockImplementation(((cmd: string) =>
    cmd === "service_stale"
      ? Promise.resolve(stale)
      : cmd === "install_service"
        ? new Promise<string>((ok, fail) => (settle = { ok: () => ok("Powerhouse upgraded"), fail }))
        : Promise.reject("no core token: not found")) as typeof invoke);
  render(<App />);
  await waitFor(() => expect(screen.getByText(OUT_OF_DATE)).toBeTruthy());
  fireEvent.click(screen.getByRole("button", { name: "Update service…" }));
  expect(screen.getByRole("status").textContent).toBe("◌ Updating the background service · Today comes back when it restarts");
  expect(screen.queryByText("Starting…")).toBeNull();
  await act(async () => settle.fail("cancelled"));
  expect(screen.getByRole("alert").textContent).toBe(
    "Not updated: cancelled. Or run sudo /Applications/Powerhouse.app/Contents/MacOS/ph install in Terminal.",
  );
  fireEvent.click(screen.getByRole("button", { name: "Update service…" }));
  stale = false;
  await act(async () => settle.ok());
  expect(screen.queryByText(OUT_OF_DATE)).toBeNull();
  expect(screen.queryByRole("button", { name: "Update service…" })).toBeNull();
});

test("a service older than the app that stopped answering: the alert's one button is the update", async () => {
  vi.useFakeTimers();
  vi.mocked(invoke).mockImplementation(((cmd: string) => (cmd === "service_stale" ? Promise.resolve(true) : Promise.reject("no core token: not found"))) as typeof invoke);
  const { container } = render(<App />);
  await pass(21);
  expect(screen.getByRole("alert").textContent).toBe(`◌ ${STOPPED} It's another version than this app.`);
  expect([...container.querySelectorAll("main button")].map((b) => b.textContent)).toEqual(["Update service…"]);
});
