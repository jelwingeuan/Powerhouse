import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { coreGet } from "./core";
import { inspector } from "./inspect";
import { look, LOOKS } from "./look";
import { PLACES, Shell } from "./Shell";
import shellCss from "./shell.css?raw";
import type { Link, TodayModel } from "./useToday";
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

const NAMES = ["Today", "Your plans", "Events", "Journal", "Analysis", "Practice", "Guide"];
const running = () => screen.getByRole("button", { name: /opens Health$/ });

test("the sidebar lists the seven places in order, on 1 to 7, with Health above them and Settings below", () => {
  render(<Shell model={model} />);
  const nav = screen.getByRole("navigation", { name: "Sidebar" });
  expect(PLACES.map((p) => p.name)).toEqual(NAMES);
  expect(within(nav).getAllByRole("button").map((b) => [b.querySelector(".name")!.textContent, b.getAttribute("aria-keyshortcuts")])).toEqual([["Running", "Meta+0"], ...NAMES.map((n, i) => [n, `Meta+${i + 1}`]), ["Settings", "Meta+,"]]);
  expect(current()).toContain("Today");
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(model.verdict.text); // Today, unchanged
});

test("⌘1–7 go to each place and ⌘0 to Health; ⌘8 and ⌘9 do nothing", async () => {
  render(<Shell model={model} />);
  for (const [i, name] of NAMES.entries()) {
    press(String(i + 1), { metaKey: true });
    await waitFor(() => expect(current()).toContain(name));
  }
  await screen.findByRole("heading", { level: 1, name: "Guide" });
  for (const key of ["8", "9"]) {
    let left = false;
    act(() => void (left = fireEvent.keyDown(window, { key, metaKey: true })));
    expect(left).toBe(true); // not even taken from the system
    expect(current()).toContain("Guide");
  }
  press("0", { metaKey: true });
  await waitFor(() => expect(running().getAttribute("aria-current")).toBe("page"));
  expect(await screen.findByRole("heading", { level: 1, name: "Reading Health…" })).toBeTruthy();
  press("2", { metaKey: true });
  expect(running().getAttribute("aria-current")).toBeNull();
  expect(screen.getByRole("heading", { level: 1 }).textContent).toContain(`Your plans ${model.closest.length}`);
  press("1", { ctrlKey: true }); // Ctrl is Windows' key, not the Mac's
  expect(current()).toContain("Your plans");
});

test("on Windows it is Ctrl+1–7 and holding Ctrl shows the digits", () => {
  document.documentElement.dataset.os = "windows";
  render(<Shell model={model} />);
  press("Control", { ctrlKey: true });
  expect(screen.getByText("Ctrl+5", { exact: false })).toBeTruthy();
  press("5", { ctrlKey: true });
  expect(current()).toContain("Analysis");
  expect(screen.queryByText("Ctrl+5", { exact: false })).toBeNull();
});

test("holding ⌘ shows each place's digit, and Health's, until it is let go", () => {
  render(<Shell model={model} />);
  expect(screen.queryByText("⌘7")).toBeNull();
  press("Meta", { metaKey: true });
  expect([...document.querySelectorAll(".digit")].map((d) => d.textContent)).toEqual(["⌘0", "⌘1", "⌘2", "⌘3", "⌘4", "⌘5", "⌘6", "⌘7"]);
  act(() => void fireEvent.keyUp(window, { key: "Meta" }));
  expect(screen.queryByText("⌘7")).toBeNull();
});

test("? opens the sheet with every key, in words with no banned verb", async () => {
  render(<Shell model={model} />);
  press("?");
  const sheet = await screen.findByRole("dialog", undefined, { timeout: 5000 }); // a lazy chunk, slow under a full run
  const text = sheet.textContent!;
  for (const k of ["⌘1–⌘7", "⌘0", "⌘,", "J K", "Hold ⌥", "Tab", "← →", "+ − 0", "Esc", "T", "?"]) expect(text).toContain(k);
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
  press("4", { metaKey: true });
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

test("Analysis says when the service is away, as every place does", async () => {
  render(<Shell model={model} link={{ state: "held", age: 4, retry() {} }} />);
  press("5", { metaKey: true });
  expect(await screen.findByRole("tab", { name: "Market" })).toBeTruthy();
  expect(screen.getByText("Reconnecting. The numbers on screen are the last ones, not live.")).toBeTruthy();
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

test("the inspector closes when you change place: its record was the last page's", async () => {
  render(<Shell model={model} />);
  act(() => inspector.show({ title: "8-K item 2.02", rows: [] }));
  press("3", { metaKey: true });
  await waitFor(() => expect(current()).toContain("Events"));
  expect(inspector.get()).toBeNull();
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

test("another look keeps the place you are on, and says what needs you on Today's row", () => {
  const { container } = render(<Shell model={model} />);
  press("4", { metaKey: true });
  const page = container.querySelector(".content main");
  act(() => look.set("gauge"));
  expect(current()).toContain("Journal");
  expect(container.querySelector(".content main")).toBe(page); // the same page, not a new one
  const today = screen.getByRole("button", { name: `Today, ${model.needs_you.length} need you` });
  expect(today.getAttribute("aria-keyshortcuts")).toBe("Meta+1");
  expect(within(screen.getByRole("navigation")).getByText("Analysis and education, not financial advice.")).toBeTruthy();
});

test("another window's switch is followed, and an unknown look is the default", () => {
  render(<Shell model={model} />);
  const told = (v: string) =>
    act(() => {
      localStorage.setItem("powerhouse.look", v);
      window.dispatchEvent(new StorageEvent("storage", { key: "powerhouse.look" }));
    });
  told("gauge");
  expect(document.documentElement.dataset.look).toBe("gauge");
  told("other");
  expect(document.documentElement.dataset.look).toBe("approach");
});

describe.each(LOOKS.map((l) => l.id))("the running state, %s", (id) => {
  beforeEach(() => look.set(id));
  const n = model.feeds.length;
  const link = (state: Link["state"]): Link => ({ state, age: null, retry() {} });
  const paused = { ...model, mode: { label: "PAUSE_ENTRIES", words: "Paused: new entries" } };

  test.each([
    ["live", model, link("live"), `Running, ${n} of ${n} feeds, opens Health`],
    ["one feed stopped", { ...model, feeds: [...model.feeds, { feed: "moomoo", state: "blind", age: "11m", ring: 1 }] } as TodayModel, link("live"), `Running, ${n} of ${n + 1} feeds, opens Health`],
    ["paused", paused, link("live"), `Paused, ${n} of ${n} feeds, opens Health`],
    ["held", model, link("held"), `Waiting, 0 of ${n} feeds, opens Health`],
    ["never answered yet", null, link("starting"), "Starting, opens Health"],
    ["down", null, link("out"), "Not running, opens Health"],
  ])("%s: it says so, and opens Health", async (_, m, l, name) => {
    render(<Shell model={m} link={l} />);
    const button = screen.getByRole("button", { name });
    expect(button.getAttribute("aria-current")).toBeNull();
    fireEvent.click(button);
    await waitFor(() => expect(screen.getByRole("button", { current: "page" })).toBe(button));
    expect(document.querySelector(".content main.page")).toBeTruthy();
  });

  test("the tooltip has the whole mode and each feed's age", () => {
    render(<Shell model={paused} />);
    expect(running().querySelector("strong")!.textContent).toBe("Paused");
    expect(running().title).toContain("Paused: new entries\nCoinbase");
  });
});

test("a narrow window keeps the way to Health", () => {
  const narrow = shellCss.slice(shellCss.indexOf("@media (max-width: 700px)"));
  expect(narrow).toContain(".running"); // its ring stands in for an icon
  expect(narrow).not.toMatch(/\.running(, [^{]*)? \{ display: none/);
});

test("the Guide has every key the ? sheet has, from the one list, and the disclaimer", async () => {
  render(<Shell model={model} />);
  press("7", { metaKey: true });
  await screen.findByRole("heading", { level: 2, name: /^Keys/ });
  const rows = (el: Element) => [...el.querySelectorAll("tr")].map((r) => r.textContent);
  const guide = rows(document.querySelector(".content main")!);
  expect(guide).toHaveLength(11);
  expect(guide[0]).toBe(`⌘1–⌘7${NAMES.join(", ")}. Hold ⌘ to see the digits.`);
  expect(screen.getByRole("main").textContent).toContain("Analysis and education, not financial advice.");
  expect(screen.getByRole("main").textContent).not.toMatch(BANNED);
  press("?");
  expect(rows(await screen.findByRole("dialog"))).toEqual(guide);
});

describe("what moved", () => {
  const said = () => screen.queryByText(/^Moved in this version/);
  const planned = (state: "done" | "todo") => ({ ...model, setup: { done: false, steps: [{ id: "plan", state, text: "", action: null }] } }) as TodayModel;

  test("an owner from before is told until Got it, and not again after a restart", () => {
    const first = render(<Shell model={null} />);
    expect(said()).toBeNull();
    first.rerender(<Shell model={planned("done")} />);
    expect(said()!.closest("[role]")).toBeNull(); // no alert or status
    expect(document.activeElement).toBe(document.body);
    first.unmount();
    const second = render(<Shell model={planned("done")} />); // not put away yet
    fireEvent.click(screen.getByRole("button", { name: "Got it" }));
    expect(said()).toBeNull();
    expect(document.activeElement).toBe(document.querySelector(".content")); // the button is gone, the keyboard isn't lost
    second.unmount();
    render(<Shell model={planned("done")} />);
    expect(said()).toBeNull();
  });

  test("it waits while the service reconnects, whose own note would cover it", () => {
    const { rerender } = render(<Shell model={planned("done")} link={{ state: "held", age: 4, retry() {} }} />);
    expect(said()).toBeNull();
    rerender(<Shell model={planned("done")} />);
    expect(said()!.textContent).toContain("hold ⌘ to see them");
  });

  test("a newcomer never is, not even after their first plan or a restart", () => {
    const first = render(<Shell model={planned("todo")} />);
    expect(said()).toBeNull();
    first.rerender(<Shell model={planned("done")} />);
    expect(said()).toBeNull();
    first.unmount();
    render(<Shell model={planned("done")} />);
    expect(said()).toBeNull();
  });
});

test("the shell says no banned verb and shows no green", () => {
  const { container } = render(<Shell model={model} />);
  const said = [container.textContent, ...[...container.querySelectorAll("[aria-label]")].map((e) => e.getAttribute("aria-label"))].join("\n");
  expect(said).not.toMatch(BANNED);
  expect(container.innerHTML).not.toMatch(/green/i);
});
