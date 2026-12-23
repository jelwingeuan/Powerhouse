import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { coreGet } from "./core";
import type { Analysis } from "./kit/types";
import { selection } from "./kit/selection";
import { PostureBand } from "./PostureBand";
import type { TodayModel } from "./useToday";
import today from "./contracts/today.regular.json";

vi.mock("./core", () => ({ coreGet: vi.fn() }));

// Written by the core's pytest, one per scenario; read as they are.
const goldens = import.meta.glob("./contracts/analysis.posture.*.json", { eager: true, import: "default" }) as Record<string, Analysis>;
const golden = (name: string) => goldens[`./contracts/analysis.posture.${name}.json`];
const BANNED = /buy|sell|trade|send|execute|place/i;
const model = today as unknown as TodayModel;

beforeEach(() => void vi.mocked(coreGet).mockReset()); // void: a returned function runs after the test
afterEach(() => {
  cleanup();
  selection.clear();
});

async function band(a: Analysis) {
  vi.mocked(coreGet).mockResolvedValue(a);
  const view = render(<PostureBand today={model} />);
  await waitFor(() => expect(view.container.querySelector(".kit-frame figcaption, .kit-blank:not(:empty)")).toBeTruthy());
  return view.container;
}

/** The right-most x the marks reach, in % of the width. */
const reach = (el: Element) => Math.max(...[...(el.querySelector(".kit-line")!.getAttribute("d") ?? "").matchAll(/[MH]([\d.]+)/g)].map((m) => Number(m[1])));

test("the goldens cover cold, quiet, regular, past, stale and blind", () => {
  expect(Object.keys(goldens).map((p) => p.split(".").slice(-2)[0]).sort()).toEqual(["blind", "cold", "past", "quiet", "regular", "stale"]);
});

describe.each(Object.keys(goldens))("%s", (path) => {
  const a = goldens[path];

  test("no banned word, no green, no arrow or triangle marks", async () => {
    const el = await band(a);
    const said = [el.textContent, ...[...el.querySelectorAll("[aria-label]")].map((e) => e.getAttribute("aria-label"))].join("\n");
    expect(said).not.toMatch(BANNED);
    expect(el.innerHTML).not.toMatch(/green/i);
    for (const svg of el.querySelectorAll("svg")) {
      expect(svg.querySelector("polygon, marker, text")).toBeNull();
      expect(svg.outerHTML).not.toMatch(/marker-(start|mid|end)|[▲▼◀▶△▽]/);
    }
  });

  test("every value shown has its source and age", async () => {
    const el = await band(a);
    for (const v of el.querySelectorAll(".pv")) {
      expect(v.getAttribute("data-src")).toBeTruthy();
      expect(v.getAttribute("data-age")).toMatch(/^\d+[smhd]$/);
      expect(v.querySelector(".sr-only")!.textContent).toContain(v.getAttribute("data-src")!);
    }
    // A percentage on the band (not the core's headline or state line, which the caption's
    // source line covers) sits in a sourced value.
    for (const box of el.querySelectorAll(".kit-band, .kit-flips")) {
      const walk = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
      for (let n = walk.nextNode(); n; n = walk.nextNode()) {
        if (/\d%/.test(n.textContent!)) expect(n.parentElement!.closest(".pv, .kit-tip"), n.textContent!).toBeTruthy();
      }
    }
  });
});

test("cold reads not enough data, with no marks", async () => {
  const el = await band(golden("cold"));
  expect(el.textContent).toContain("not enough data");
  expect(el.querySelector("svg")).toBeNull();
  expect(screen.queryByRole("button", { name: /^Show as table/ })).toBeNull();
});

test("a regular band draws every day, carries the ring on its latest value, and names its flips", async () => {
  const a = golden("regular");
  const el = await band(a);
  expect(el.querySelector(".kit-tail")).toBeNull();
  expect(reach(el)).toBeCloseTo(100);
  const latest = el.querySelector(".kit-now .pv")!;
  expect(latest.textContent).toMatch(/^60%/);
  expect(latest.getAttribute("data-src")).toBe("your journal");
  expect(el.querySelectorAll("svg.ring")).toHaveLength(1);
  const flips = a.charts![0].markers!.filter((m) => m.kind === "flip");
  expect(el.querySelectorAll(".kit-flips .pv")).toHaveLength(flips.length);
  expect(el.querySelector(".kit-flips")!.textContent).toContain(flips[0].label);
});

test("sessions worked out from past prices are drawn apart from live calls, with the core's sentence", async () => {
  const el = await band(golden("past"));
  const [past, live] = [".past", ".live"].map((c) => el.querySelector(`.kit-line${c}`)!.getAttribute("d")!);
  expect(live).toMatch(/^M[\d.]+ [\d.]+V[\d.]+H100$/); // one session, from the level before it
  expect(past.endsWith(`H${/^M([\d.]+)/.exec(live)![1]}`)).toBe(true);
  expect(el.querySelector(".kit-area.past")).toBeTruthy();
  expect(screen.getByText("Before 1 Dec: worked out from past prices, not called live")).toBeTruthy();
  fireEvent.keyDown(screen.getByRole("group"), { key: "Home" });
  expect(el.querySelector(".kit-tip")!.textContent).toContain("37% · worked out from past prices · ");
  cleanup();
  const called = await band(golden("regular"));
  expect(called.querySelector(".past")).toBeNull();
  expect(called.textContent).not.toContain("worked out");
});

test.each([
  ["stale", "hatch"],
  ["blind", "fog"],
] as const)("%s marks only the live tail (%s); the days before stay", async (name, look) => {
  const el = await band(golden(name));
  const tail = el.querySelector(".kit-tail")!;
  expect(tail.classList.contains(look)).toBe(true);
  expect(tail.textContent).toBe(name);
  expect(el.querySelectorAll(".kit-tail")).toHaveLength(1);
  const style = (tail as HTMLElement).style.left;
  expect(style).toMatch(/^min\([\d.]+%, .*12px\)$/); // never thinner than 12 px
  const left = parseFloat(/[\d.]+/.exec(style)![0]);
  expect(left).toBeGreaterThan(90); // only the trailing session(s)
  expect(reach(el)).toBeCloseTo(left); // the marks run right up to it, and no further
  expect(el.querySelector(".kit-now")!.textContent).toMatch(name === "blind" ? /^blind$/ : /^stale \d+[hd]$/);
  expect(el.querySelector(".kit-now .pv")).toBeNull(); // never a frozen number
});

test("the first date sits at the first call, not at the range's left edge", async () => {
  const a = golden("blind");
  const el = await band(a);
  const c = a.charts![0];
  const [from, t0, to] = [c.x!.from, c.series[0].t![0], c.x!.to].map((v) => Date.parse(`${v}T00:00:00Z`));
  const first = el.querySelector<HTMLElement>(".kit-dates span")!;
  expect(first.textContent).toBe("Tue 20 Oct");
  expect(parseFloat(first.style.left)).toBeCloseTo(((t0 - from) / (to + 86400e3 - from)) * 100); // about 66%
  expect(parseFloat(first.style.left)).toBeGreaterThan(60);
});

test("under the verdict the band adds no headline of its own; cold keeps its words", async () => {
  const el = await band(golden("regular"));
  expect(el.querySelector(".kit-headline")).toBeNull();
  expect(el.textContent).not.toContain("ceiling by your posture rule");
  cleanup();
  const cold = await band(golden("cold"));
  expect(cold.querySelector(".kit-headline")!.textContent).toBe("Posture: not enough data on 6 of 6 sessions");
});

test("focus starts on the newest day and reads it; Shift moves five, Home and End; leaving clears; hover is silent", async () => {
  const el = await band(golden("regular"));
  const plot = screen.getByRole("group");
  const live = el.querySelector("[aria-live]")!;
  fireEvent.pointerMove(plot, { clientX: 10 });
  expect(el.querySelector(".kit-tip")).toBeTruthy();
  expect(live.textContent).toBe(""); // a hover is not announced
  fireEvent.pointerLeave(plot);
  fireEvent.focus(plot);
  expect(el.querySelector(".kit-tip-when")!.textContent).toBe("Tue 1 Dec");
  expect(live.textContent).toContain("Tue 1 Dec. Exposure ceiling, by your posture rule 60%, your journal, 1 hour old");
  fireEvent.keyDown(plot, { key: "ArrowLeft", shiftKey: true });
  expect(el.querySelector(".kit-tip-when")!.textContent).toBe("Mon 23 Nov"); // five sessions back
  fireEvent.keyDown(plot, { key: "Home" });
  expect(el.querySelector(".kit-tip-when")!.textContent).toBe("Mon 27 Jul");
  expect(live.textContent).toMatch(/^Mon 27 Jul\. /);
  fireEvent.keyDown(plot, { key: "End" });
  expect(el.querySelector(".kit-tip-when")!.textContent).toBe("Tue 1 Dec");
  expect(el.querySelector("[aria-live]")).toBe(live); // one region, always there
  expect(el.querySelector(".kit-tip [aria-live]")).toBeNull();
  fireEvent.keyDown(plot, { key: "t" });
  expect(screen.getByRole("table")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /^Show as chart/ }));
  fireEvent.blur(screen.getByRole("group"));
  expect(el.querySelector(".kit-tip")).toBeNull();
});

test("arrows read each day with its source and age; Esc clears", async () => {
  const el = await band(golden("regular"));
  const plot = screen.getByRole("group");
  fireEvent.keyDown(plot, { key: "ArrowLeft" }); // the latest day first
  expect(el.querySelector(".kit-tip")!.textContent).toContain("Tue 1 Dec");
  fireEvent.keyDown(plot, { key: "ArrowLeft" });
  const tip = el.querySelector(".kit-tip")!;
  expect(tip.textContent).toContain("Mon 30 Nov");
  expect(tip.textContent).toContain("60% · your journal · 1d");
  expect(tip.textContent).toContain("new entries allowed · your journal · 1d");
  fireEvent.keyDown(window, { key: "Escape" });
  expect(el.querySelector(".kit-tip")).toBeNull();
});

test("the view is read again when the verdict or as_of changes, at most once a minute, in memory only", async () => {
  vi.useFakeTimers();
  const store = vi.spyOn(Storage.prototype, "setItem");
  vi.mocked(coreGet).mockResolvedValue(golden("regular"));
  const { rerender } = render(<PostureBand today={model} />);
  await act(async () => vi.advanceTimersByTimeAsync(0));
  expect(coreGet).toHaveBeenCalledTimes(1);
  expect(coreGet).toHaveBeenLastCalledWith("/analysis/posture");
  rerender(<PostureBand today={{ ...model, as_of: "2026-12-01T14:42:02+00:00" }} />);
  rerender(<PostureBand today={{ ...model, as_of: "2026-12-01T14:42:04+00:00" }} />);
  await act(async () => vi.advanceTimersByTimeAsync(30_000));
  expect(coreGet).toHaveBeenCalledTimes(1);
  await act(async () => vi.advanceTimersByTimeAsync(30_000));
  expect(coreGet).toHaveBeenCalledTimes(2);
  rerender(<PostureBand today={{ ...model, as_of: "2026-12-01T14:42:04+00:00", verdict: { ...model.verdict, text: "Cash priority." } }} />);
  await act(async () => vi.advanceTimersByTimeAsync(60_000));
  expect(coreGet).toHaveBeenCalledTimes(3);
  await act(async () => vi.advanceTimersByTimeAsync(600_000)); // nothing changed: no reads
  expect(coreGet).toHaveBeenCalledTimes(3);
  expect(store).not.toHaveBeenCalled();
  vi.useRealTimers();
});

test("a failed read is tried again in seconds, and the chart read before stays meanwhile", async () => {
  vi.useFakeTimers();
  const read = vi.mocked(coreGet);
  read.mockReset().mockRejectedValue("core not reachable");
  const { rerender } = render(<PostureBand today={{ ...model, as_of: "2026-12-01T14:42:00+00:00" }} />);
  await act(() => vi.advanceTimersByTimeAsync(10));
  expect(screen.getByText("Waiting for the background service…")).toBeTruthy();
  read.mockResolvedValue(golden("regular"));
  // The core is back and says a new as_of at once: still seconds, not the rest of the minute.
  rerender(<PostureBand today={{ ...model, as_of: "2026-12-01T14:43:00+00:00" }} />);
  await act(() => vi.advanceTimersByTimeAsync(3100));
  expect(screen.queryByText("Waiting for the background service…")).toBeNull();
  expect(read).toHaveBeenCalledTimes(2);

  read.mockRejectedValue("core not reachable");
  rerender(<PostureBand today={{ ...model, as_of: "2026-12-01T14:44:00+00:00" }} />);
  await act(() => vi.advanceTimersByTimeAsync(61_000));
  expect(read.mock.calls.length).toBeGreaterThan(2);
  expect(screen.queryByText("Waiting for the background service…")).toBeNull();
  vi.useRealTimers();
});
