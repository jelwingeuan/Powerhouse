import { act, cleanup, render, screen } from "@testing-library/react";
import { listen } from "@tauri-apps/api/event";
import { afterEach, expect, test, vi } from "vitest";
import App from "./App";

vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn(async () => () => {}) }));
afterEach(cleanup);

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
