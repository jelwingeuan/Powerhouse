import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import { ack, openMain, quit, safer } from "./core";
import { Flyout } from "./Flyout";
import type { TodayModel } from "./useToday";

vi.mock("./core", () => ({ ack: vi.fn(), safer: vi.fn(), openMain: vi.fn(), quit: vi.fn() }));
const hide = vi.fn();
vi.mock("@tauri-apps/api/window", () => ({ getCurrentWindow: () => ({ hide }) }));

const goldens = import.meta.glob("./contracts/today.*.json", { eager: true, import: "default" }) as Record<
  string,
  TodayModel
>;
const BANNED = /\b(buy|sell|trade|send|execute|place)/i;

afterEach(() => {
  cleanup();
  vi.mocked(safer).mockReset();
});

describe.each(Object.keys(goldens))("%s", (path) => {
  const f = goldens[path].flyout;

  test("renders the panel's rows and nothing but status words", () => {
    const { container } = render(<Flyout model={goldens[path]} />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(f.verdict);
    expect(screen.getByText(f.mode)).toBeTruthy();
    if (f.p0) {
      expect(screen.getByText(f.p0.text)).toBeTruthy();
      expect(screen.getByRole("button", { name: "Acknowledge" })).toBeTruthy();
    } else expect(screen.queryByRole("button", { name: "Acknowledge" })).toBeNull();
    const said = Object.fromEntries([...container.querySelectorAll("dt")].map((t) => [t.textContent, t.nextElementSibling!.textContent]));
    expect(said).toEqual({ "Since you last looked": `${f.since}`, Next: f.next_event ? `${f.next_event.text}, ${f.next_event.at}` : "None" });
    expect(f.closest.length).toBeLessThanOrEqual(2);
    expect([...container.querySelectorAll(".ticker")].map((t) => t.textContent)).toEqual(
      f.closest.map((p) => p.symbol),
    );
    expect(screen.queryAllByRole("img", { name: /Stop .*(target|no target set)/ })).toHaveLength(f.closest.length); // each with the small rail
    expect(screen.getByText("AI off")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /AI|Ask/ })).toBeNull();
    for (const name of ["Open Powerhouse", "Full Stop", "Quit"]) expect(screen.getByRole("button", { name })).toBeTruthy();
    const words = [container.textContent, ...[...container.querySelectorAll("[aria-label]")].map((el) => el.getAttribute("aria-label"))];
    expect(words.join("\n")).not.toMatch(BANNED);
    expect(container.textContent).not.toContain("not financial advice"); // a status-only surface
  });
});

test("the P0's Acknowledge, Open, Full Stop and Quit each take one press", async () => {
  vi.mocked(safer).mockResolvedValue(undefined);
  const regular = goldens["./contracts/today.regular.json"];
  render(<Flyout model={regular} />);
  fireEvent.click(screen.getByRole("button", { name: "Acknowledge" }));
  expect(ack).toHaveBeenCalledWith(regular.flyout.p0!.id);
  fireEvent.click(screen.getByRole("button", { name: "Full Stop" }));
  expect(safer).toHaveBeenCalledWith("FULL_STOP");
  fireEvent.click(screen.getByRole("button", { name: "Open Powerhouse" }));
  fireEvent.click(screen.getByRole("button", { name: "Quit" }));
  expect([vi.mocked(openMain).mock.calls.length, vi.mocked(quit).mock.calls.length]).toEqual([1, 1]);
});

test("with no core it still offers Full Stop, and says why it failed", async () => {
  vi.mocked(safer).mockRejectedValue("core not reachable");
  render(<Flyout model={null} />);
  expect(screen.getByRole("alert").textContent).toContain("isn't answering");
  fireEvent.click(screen.getByRole("button", { name: "Full Stop" }));
  expect(await screen.findByText("Full Stop failed: core not reachable")).toBeTruthy();
});

test("a stopped moomoo feed is said in the core's words, with no button: OpenD opens from the main window", () => {
  const banner = "moomoo stopped: sign in to OpenD again · timing calls off";
  render(<Flyout model={{ ...goldens["./contracts/today.quiet.json"], banner }} />);
  expect(screen.getByRole("status").textContent).toBe(`◌ ${banner}`);
  expect(screen.queryByRole("button", { name: "Open OpenD" })).toBeNull();
});

test("Escape closes it, like a menu", () => {
  render(<Flyout model={null} />);
  fireEvent.keyDown(window, { key: "Escape" });
  expect(hide).toHaveBeenCalledTimes(1);
});

test("while the service is away it says Waiting, not that it is running", () => {
  const model = goldens["./contracts/today.regular.json"];
  render(<Flyout model={model} link={{ state: "held", age: 4, retry() {} }} />);
  expect(screen.getByText("Waiting")).toBeTruthy();
  expect(screen.queryByText(model.flyout.mode)).toBeNull();
});
