import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { afterEach, expect, test, vi } from "vitest";
import App from "./App";

vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn(async () => () => {}) }));
vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn(() => Promise.reject("no core token: not found")) }));
afterEach(() => {
  cleanup();
  vi.mocked(invoke).mockReset().mockImplementation(() => Promise.reject("no core token: not found"));
  delete document.documentElement.dataset.os;
});

test("before the core answers it says blind, not a stale screen", () => {
  render(<App />);
  expect(screen.getByRole("status").textContent).toBe("◌ Blind · core not reachable");
  expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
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

test("installed but down stays blind, with no install button", async () => {
  render(<App />);
  await waitFor(() => expect(invoke).toHaveBeenCalledWith("core_link"));
  await act(async () => {});
  expect(screen.getByRole("status").textContent).toBe("◌ Blind · core not reachable");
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
  expect(screen.queryByText("◌ Blind · core not reachable")).toBeNull();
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
