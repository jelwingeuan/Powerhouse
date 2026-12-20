import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import { ack, rate } from "./core";
import css from "./today.css?raw";
import { NeedsYou, PlanRow, spoken, Today } from "./Today";
import type { TodayModel } from "./useToday";

vi.mock("./core", () => ({ serviceStale: () => Promise.resolve(false), ack: vi.fn(), rate: vi.fn(), coreGet: vi.fn(() => new Promise(() => {})) }));

// Written by the core's pytest from render.today(), one per scenario; read as they are.
const goldens = import.meta.glob("./contracts/today.*.json", { eager: true, import: "default" }) as Record<
  string,
  TodayModel
>;
const golden = (name: string) => goldens[`./contracts/today.${name}.json`];
const BANNED = /\b(buy|sell|trade|send|execute|place)/i;

afterEach(cleanup);

const row = (plan: TodayModel["closest"][number]) =>
  within(screen.getByText(plan.symbol, { selector: ".ticker" }).closest("li")!);

describe.each(Object.keys(goldens))("%s", (path) => {
  const model = goldens[path];

  test("disclaimer, no banned verb, no green", () => {
    const { container } = render(<Today model={model} />);
    expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
    const said = [
      container.textContent,
      ...[...container.querySelectorAll("[aria-label],[aria-valuetext]")].flatMap((el) => [
        el.getAttribute("aria-label"),
        el.getAttribute("aria-valuetext"),
      ]),
      model.tray.tooltip,
      model.tray.title,
    ].join("\n");
    expect(said).not.toMatch(BANNED);
    expect(container.innerHTML).not.toMatch(/green/i);
  });

  test("every price is read with its value or state, source and age", () => {
    render(<Today model={model} />);
    for (const p of model.closest) {
      const name = row(p).getByRole("group").getAttribute("aria-label")!;
      expect(name).toContain(p.price.source);
      if (p.price.value === null) expect(name).toContain("not shown");
      else expect(name).toContain(`${p.symbol} last ${p.price.text}, ${p.price.source}, `);
      expect(row(p).getByRole("meter").getAttribute("aria-valuetext")).toContain(`stop ${p.stop}`);
    }
  });

  test("blind rows are hatched with a dashed ring and blank timing fields", () => {
    render(<Today model={model} />);
    // The same words as the tray's tooltip, from the core.
    if (model.blind.length) expect(screen.getByRole("status").textContent).toBe(`◌ ${model.tray.tooltip}`);
    for (const p of model.closest.filter((p) => p.price.blind)) {
      const li = screen.getByText(p.symbol, { selector: ".ticker" }).closest("li")!;
      expect(li.classList.contains("hatch")).toBe(true);
      expect(li.querySelector("svg.ring")!.classList.contains("dashed")).toBe(true);
      expect(li.querySelector(".age")!.textContent).toBe("");
      expect(li.querySelector(".rail")).toBeTruthy();
      expect(li.querySelector(".rail .dot")).toBeNull();
    }
  });

  test("a stale price shows its age and no number", () => {
    render(<Today model={model} />);
    for (const p of model.closest.filter((p) => p.price.stale)) {
      const li = screen.getByText(p.symbol, { selector: ".ticker" }).closest("li")!;
      expect(li.querySelector(".num")!.textContent).toMatch(/^stale \d+[smh]$/);
      expect(li.textContent).not.toMatch(/\d\.\d/);
    }
  });
});

test("the goldens cover a blind row and a stale price", () => {
  const plans = Object.values(goldens).flatMap((m) => m.closest);
  expect(golden("blind").closest.some((p) => p.price.blind)).toBe(true);
  expect(plans.some((p) => p.price.stale)).toBe(true);
});

test("the rail reads stop ├──▒▒●──┤ target", () => {
  const p = golden("regular").closest[0];
  const rail = (pos: number | null) => {
    const { container } = render(<PlanRow plan={{ ...p, rail: { pos, entry_lo: 0.36, entry_hi: 0.43 } }} />);
    const at = (sel: string) => container.querySelector<HTMLElement>(`.rail ${sel}`);
    return { band: at(".band")!.style, dot: at(".dot")?.style };
  };
  const r = rail(0.47);
  expect([r.band.left, r.band.right, r.dot!.left]).toEqual(["36%", "calc(57%)", "47%"]);
  expect(rail(-0.2).dot!.left).toBe("0%"); // past the stop: at its end, never off the rail
  expect(rail(1.4).dot!.left).toBe("100%");
  expect(rail(null).dot).toBeUndefined();
  cleanup();
  render(<Today model={golden("regular")} />);
  expect(screen.getByText("stop ├ entry ▒ ┤ target")).toBeTruthy();
});

test("every rail has the same two ends: drawn in one shared column, never typed", () => {
  const m = golden("regular");
  const long = { ...m.closest[0], plan_id: "P-99", symbol: "HK.00700", price: { ...m.closest[0].price, text: "1,234,567.89" } };
  const { container } = render(<Today model={{ ...m, closest: [...m.closest, long] }} />);
  const rows = [...container.querySelectorAll(".row.plan")];
  expect(rows).toHaveLength(m.closest.length + 1);
  for (const li of rows) {
    expect(li.parentElement!.className).toBe("plans");
    expect([...li.children].indexOf(li.querySelector(".rail")!)).toBe(2); // the rail's own column
    expect(li.querySelector(".rail")!.textContent).toBe(""); // a character's width is its font's
  }
  expect(css).toMatch(/\.plans \{ display: grid; grid-template-columns: /);
  expect(css).toMatch(/\.plans \.row \{ display: grid; grid-template-columns: subgrid; grid-column: 1 \/ -1; \}/);
});

test("the words after a leading mark start on one line, whatever the mark's width", () => {
  const m = golden("regular");
  expect(new Set(m.needs_you.map((n) => n.glyph)).size).toBe(3); // ◉, ! and ✕ are all there
  const { container } = render(<Today model={m} />);
  const marks = [...container.querySelectorAll(".glyph, .unread")];
  expect(marks).toHaveLength(m.needs_you.length + m.since.items.length);
  for (const mark of marks) {
    expect(mark.parentElement!.firstElementChild).toBe(mark);
    expect(mark.nextElementSibling!.className).toBe("text");
  }
  expect(css).toMatch(/\.glyph, \.unread \{ flex: 0 0 14px; /); // in px: the two marks differ in font size
});

test("ages are spoken in words", () => {
  expect(spoken("stale 41s")).toBe("stale 41 seconds");
  expect(spoken("1m")).toBe("1 minute");
});

test("the stylesheet has no green", () => {
  expect(css).not.toMatch(/green/i);
  for (const [, r, g, b] of css.matchAll(/#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})\b/gi)) {
    const [R, G, B] = [r, g, b].map((h) => parseInt(h, 16));
    expect(G > R + 32 && G > B + 32, `#${r}${g}${b}`).toBe(false);
  }
});

test("a quiet day collapses to one line", () => {
  const model = golden("quiet");
  render(<Today model={model} />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(model.verdict.text);
  expect(screen.getByText(model.quiet_line!)).toBeTruthy();
  expect(screen.queryByText(/^Needs you/)).toBeNull();
  expect(screen.queryByRole("status")).toBeNull();
});

test("a P0 is announced, every glyph and mode is named, and Since ends caught up", () => {
  const model = golden("regular");
  const { container } = render(<Today model={model} />);
  expect(screen.getByRole("alert").textContent).toBe("P0 · AAPL · stop breached at 189.4");
  const named = screen.getAllByRole("img").map((el) => el.getAttribute("aria-label"));
  expect(named).toEqual(model.needs_you.map((n) => ({ "◉": "P0", "✕": "gate failed", "!": "attention" })[n.glyph]));
  expect(screen.getByText("You're caught up.")).toBeTruthy();
  expect(container.querySelector(".verdict .meta")!.textContent).toMatch(/by your posture rule · 5 of 5 inputs · ◔ 1h$/);
  cleanup();
  render(<Today model={golden("blind")} />);
  expect(screen.getByText("Paused: alerts + AI").textContent).toBe("‖ Paused: alerts + AI");
  expect(screen.getByRole("alert").textContent).toBe("");
});

test("Acknowledge sits on alert rows only, sends the row id, and says why when refused", async () => {
  const model = golden("regular");
  render(<NeedsYou items={model.needs_you} />);
  const buttons = screen.getAllByRole("button", { name: "Acknowledge" });
  expect(buttons.length).toBe(model.needs_you.filter((n) => n.ack).length);
  const said = (b: HTMLElement) => document.getElementById(b.getAttribute("aria-describedby")!)!.textContent;
  expect(buttons.map(said)).toEqual(model.needs_you.filter((n) => n.ack).map((n) => n.text)); // which alert each clears
  expect(model.needs_you.filter((n) => n.id.startsWith("gate:")).every((n) => !n.ack)).toBe(true);
  vi.mocked(ack).mockRejectedValueOnce("core not reachable");
  fireEvent.click(buttons[0]);
  expect(ack).toHaveBeenCalledWith("alert:5");
  await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Not acknowledged: core not reachable"));
  expect(buttons[0].hasAttribute("disabled")).toBe(false); // free to try again
});

test("Useful and Noise sit on P1 and P2 alerts only, in Needs you and Since, and call core_rate", async () => {
  const m = golden("regular"); // the core sends rating on P1 and P2 alerts: null, or your newest
  vi.mocked(rate).mockResolvedValue(undefined);
  const { container } = render(<Today model={m} />);
  const groups = screen.getAllByRole("group", { name: "Rate this alert" });
  const rated = m.since.items.filter((s) => s.rating !== undefined);
  expect(rated.map((s) => s.rating)).toEqual(["useful"]);
  expect(groups).toHaveLength(m.needs_you.filter((n) => n.rating !== undefined).length + rated.length);
  // Not on a P0, a gate or the end-of-day row.
  for (const n of m.needs_you.filter((n) => n.rating === undefined)) {
    const li = screen.getByText(n.text).closest("li")!;
    expect(within(li).queryByRole("group", { name: "Rate this alert" })).toBeNull();
  }
  const p1 = m.needs_you.find((n) => n.rating !== undefined)!;
  const li = screen.getByText(p1.text).closest("li")!;
  fireEvent.click(within(li).getByRole("button", { name: "Useful" }));
  await waitFor(() => expect(rate).toHaveBeenCalledWith(p1.id, "useful"));
  await waitFor(() => expect(within(li).getByRole("button", { name: "Useful" }).getAttribute("aria-pressed")).toBe("true"));
  const since = screen.getByText(rated[0].text).closest("li")!;
  expect(within(since).getByRole("button", { name: "Useful" }).getAttribute("aria-pressed")).toBe("true");
  vi.mocked(rate).mockRejectedValueOnce("core not reachable");
  fireEvent.click(within(since).getByRole("button", { name: "Noise" }));
  expect(await within(since).findByRole("alert")).toHaveProperty("textContent", "Not rated: core not reachable");
  expect(container.textContent).not.toMatch(BANNED);
});
