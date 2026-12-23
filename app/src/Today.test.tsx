import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import past from "./contracts/analysis.posture.past.json";
import posture from "./contracts/analysis.posture.regular.json";
import { ack, coreGet, opendOpen, rate } from "./core";
import css from "./today.css?raw";
import { read } from "./kit/railmath";
import { look, LOOKS } from "./look";
import { PlanRow, spoken, Today } from "./Today";
import { needOf, sinceOf } from "./today/words";
import type { TodayModel } from "./useToday";

vi.mock("./core", () => ({ serviceStale: () => Promise.resolve(false), ack: vi.fn(), rate: vi.fn(), coreGet: vi.fn(() => new Promise(() => {})), opendStatus: () => new Promise(() => {}), opendOpen: vi.fn(), onOpendProgress: () => Promise.resolve(() => {}) }));

// Written by the core's pytest from render.today(), one per scenario; read as they are.
const goldens = import.meta.glob("./contracts/today.*.json", { eager: true, import: "default" }) as Record<
  string,
  TodayModel
>;
const golden = (name: string) => goldens[`./contracts/today.${name}.json`];
const BANNED = /\b(buy|sell|trade|send|execute|place)/i;

afterEach(() => {
  cleanup();
  look.set("approach");
});

/** The text an element shows or reads out, without the row's hidden sentence. */
const seen = (li: HTMLElement) => {
  const c = li.cloneNode(true) as HTMLElement;
  c.querySelectorAll("[hidden]").forEach((el) => el.remove());
  return c.textContent!;
};
const describing = (b: HTMLElement) => document.getElementById(b.getAttribute("aria-describedby")!)!.textContent;


const said = (root: ParentNode) =>
  [root.textContent, ...[...root.querySelectorAll("[aria-label]")].map((el) => el.getAttribute("aria-label"))].join("\n");
const item = (id: string) => document.querySelector<HTMLElement>(`[data-item][data-id="${id}"]`)!;
const near = (id: string) => document.querySelector<HTMLElement>(`[data-item][data-plan="${id}"]`)!;
const railOf = (id: string) => near(id).querySelector<HTMLElement>(".price-rail")!;

// What both looks keep, whatever their layout. Only the data attributes and the shared
// parts' own classes are read here, so gauge.css, approach.css and their markup are free.
describe.each(LOOKS.map((l) => l.id))("%s", (id) => {
  beforeEach(() => look.set(id));

  describe.each(Object.keys(goldens))("%s", (path) => {
    const model = goldens[path];

    test("the sentence, the disclaimer, no banned verb, no green", () => {
      const { container } = render(<Today model={model} />);
      expect(container.querySelector(`main.today.today-${id}`)).toBeTruthy();
      expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(model.verdict.text);
      expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
      expect([said(container), model.tray.tooltip, model.tray.title].join("\n")).not.toMatch(BANNED);
      expect(container.innerHTML).not.toMatch(/green/i);
    });

    test("every plan, in the core's order, with its price or state, levels, source and age", () => {
      render(<Today model={model} />);
      expect([...document.querySelectorAll("[data-plan]")].map((li) => (li as HTMLElement).dataset.plan)).toEqual(model.closest.map((p) => p.plan_id));
      for (const p of model.closest) {
        const r = read(p);
        const name = railOf(p.plan_id).getAttribute("aria-label")!;
        for (const part of [p.symbol, r.price, `Stop ${r.stopText}`, r.entryText, p.price.source]) expect(name).toContain(part);
        expect(near(p.plan_id).textContent).toContain(p.symbol);
        for (const t of [r.distance, r.detail, r.side]) expect(near(p.plan_id).textContent).toContain(t);
        if (p.price.value === null) {
          expect(name).toContain("distance not known");
          expect(railOf(p.plan_id).dataset.where).toBe("none"); // hatched or fogged, with no marker
          expect(railOf(p.plan_id).querySelector(".disc")).toBeNull();
        }
      }
    });

    test("every needs-you and since row shows its words, source and age; its record id stays readable", () => {
      render(<Today model={model} />);
      const ids = [...document.querySelectorAll<HTMLElement>("[data-item][data-id]")].map((li) => li.dataset.id);
      expect([...ids].sort()).toEqual([...model.needs_you, ...model.since.items].map((x) => x.id).sort());
      for (const n of model.needs_you.map(needOf)) {
        const li = item(n.id);
        for (const part of [n.symbol, n.what, n.gate ?? "", n.source, n.age, n.row]) expect(seen(li)).toContain(part);
        expect(within(li).getByRole("img", { name: n.label })).toBeTruthy();
      }
      for (const s of model.since.items.map(sinceOf)) for (const part of [s.symbol, s.what, s.source, s.age]) expect(seen(item(s.id))).toContain(part);
    });

    test("a blind core is said once, in the tray's words; a stale price is never a number", () => {
      render(<Today model={model} />);
      if (model.blind.length) expect(screen.getByRole("status").textContent).toBe(`◌ ${model.tray.tooltip}`);
      for (const p of model.closest.filter((p) => p.price.stale)) expect(railOf(p.plan_id).querySelector(".flag b")!.textContent).toBe("Stale price");
    });
  });

  test("what needs you comes first on the page, so J reaches it first", () => {
    const m = golden("regular");
    const { container } = render(<Today model={m} />);
    const first = [...container.querySelectorAll<HTMLElement>("[data-item]")].slice(0, m.needs_you.length);
    expect(first.map((li) => li.dataset.id)).toEqual(m.needs_you.map((n) => n.id));
  });

  test("the sections are titled the same, with their counts; events show with their times", () => {
    const m = golden("regular");
    const { container } = render(<Today model={{ ...m, events: [{ at: "16:30", text: "CPI" }] }} />);
    expect([...container.querySelectorAll(".section-title")].map((h) => h.firstElementChild!.textContent).sort()).toEqual(
      ["Closest to trigger", "Needs you", "Since you last looked", "Today"],
    );
    for (const [name, n] of [["Needs you", m.needs_you.length], ["Since you last looked", m.since.items.length]] as const)
      expect(screen.getByRole("heading", { name: new RegExp(`^${name}`) }).querySelector(".n")!.textContent).toBe(String(n));
    expect(screen.getByText("CPI").closest("li")!.textContent).toContain("16:30");
  });

  test("only a failed gate blocks its plan: its mark, its rail and the button that opens it say so", () => {
    const m = structuredClone(golden("regular"));
    m.needs_you.find((n) => n.id === "gate:P-14")!.glyph = "!"; // this one couldn't be checked
    const onPlan = vi.fn();
    render(<Today model={m} onPlan={onPlan} />);
    expect(railOf("P-12").getAttribute("aria-label")).toMatch(/^Blocked\. NVDA/);
    expect(near("P-12").textContent).toContain("Blocked");
    expect(near("P-14").textContent).not.toContain("Blocked");
    expect([...document.querySelectorAll(".mark.critical")].map((el) => el.closest("li")!.dataset.id)).toEqual(["alert:5", "gate:P-12"]);
    const open = within(item("gate:P-12")).getByRole("button", { name: "Open plan" });
    expect(describing(open)).toBe(m.needs_you.find((n) => n.id === "gate:P-12")!.text);
    fireEvent.click(open);
    fireEvent.click(screen.getByRole("button", { name: "BTC-USD, open your plan P-11" }));
    expect(onPlan.mock.calls.map(([p]) => p)).toEqual(["P-12", "P-11"]);
  });

  test("the closest plans show as a table, every number with its source and age, and back", () => {
    const m = golden("regular");
    render(<Today model={m} />);
    const toggle = screen.getByRole("button", { name: "Show as table, closest plans" });
    fireEvent.click(toggle);
    const rows = within(screen.getByRole("table", { name: "Closest to trigger" })).getAllByRole("row").slice(1);
    expect(rows.map((r) => within(r).getByRole("rowheader").textContent)).toEqual(m.closest.map((p) => p.symbol));
    expect(rows[0].textContent).toBe("NVDAP-12Long137.80140.50 to 141.20146.50141.880.48%, 0.68 above your zoneFinnhub4s");
    expect(rows[2].textContent).toContain("Stale priceNot knownCoinbase41s");
    expect(document.querySelector(".price-rail")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Show as chart/ }));
    expect(document.querySelectorAll(".price-rail")).toHaveLength(m.closest.length);
  });

  test("a quiet day collapses to one line", () => {
    const model = golden("quiet");
    render(<Today model={model} />);
    expect(screen.getByText(model.quiet_line!)).toBeTruthy();
    expect(screen.queryByText(/^Needs you/)).toBeNull();
    expect(screen.getByText("Write your first plan.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Show as table/ })).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });

  test("a P0 is announced, the mode is said, and Since ends caught up", () => {
    const { container } = render(<Today model={golden("regular")} />);
    expect(screen.getByRole("alert").textContent).toBe("P0 · AAPL · stop breached at 189.4");
    expect(screen.getByText("You're caught up.")).toBeTruthy();
    expect(container.querySelector(".verdict .basis")!.textContent).toMatch(/by your posture rule · 5 of 5 inputs · ◔ 1h$/);
    expect(container.querySelector(".verdict .change")!.textContent).toBe(golden("regular").verdict.change);
    cleanup();
    render(<Today model={golden("blind")} />);
    expect(screen.getByText("Paused: alerts + AI").textContent).toBe("‖ Paused: alerts + AI");
    expect(screen.getByRole("alert").textContent).toBe("");
  });

  test("no core: what stopped, as an alert, and the disclaimer, and no number", () => {
    const { container } = render(<Today model={null} />);
    expect(screen.getByRole("alert").textContent).toBe("Powerhouse's background service isn't answering, so nothing is being watched.");
    expect(container.textContent).toBe(`${screen.getByRole("alert").textContent}Try againAnalysis and education, not financial advice.`);
  });

  test("the watchlist: symbol, name, price, signed change, source and age, and a plan one press away", () => {
    const m = golden("firstday");
    render(<Today model={m} />);
    const rows = [...document.querySelectorAll<HTMLElement>("[data-watch]")];
    expect(rows.map((r) => r.dataset.watch)).toEqual(m.watch!.map((w) => w.symbol));
    for (const [i, w] of m.watch!.entries()) {
      for (const part of [w.symbol, w.name, w.price.text, w.price.source, w.price.age, w.change?.text ?? ""]) expect(rows[i].textContent).toContain(part);
      const move = rows[i].querySelector(".move")!;
      expect(move.className).toBe(!w.change ? "move" : w.change.value > 0 ? "move up" : "move down");
      expect(move.textContent).toMatch(w.change ? /^[+\u2212]\d+\.\d\d%$/ : /^$/); // the sign is printed, so colour never says it alone
      within(rows[i]).getByRole("button", { name: `Write a plan for ${w.symbol}` });
    }
    expect(screen.getByText("Write your first plan.").parentElement!.textContent).toBe("Write your first plan. Your entry, stop and target show here against the live price.");
    expect(screen.queryByText("Closest to trigger")).toBeNull();
    cleanup();

    // Beside plans it stands under them, and a price that isn't live is never a number.
    const p = m.watch![0].price;
    const watch = [
      { ...m.watch![0], price: { ...p, value: null, text: "stale 2m", age: "2m", stale: true }, change: null },
      { ...m.watch![1], price: { ...p, value: null, text: "feed blind", age: "", blind: true }, change: null },
    ];
    render(<Today model={{ ...golden("regular"), watch }} />);
    expect([...document.querySelectorAll(".section-title")].map((h) => h.firstElementChild!.textContent)).toEqual(expect.arrayContaining(["Closest to trigger", "Your watchlist"]));
    expect([...document.querySelectorAll(".watch .price")].map((el) => [el.textContent, el.classList.contains("hatch")])).toEqual([["Stale price", true], ["Feed blind", true]]);
  });

  test("what is still being set up, once moomoo is allowed: how far, and the one next thing", async () => {
    const m = golden("starting");
    const { rerender, container } = render(<Today model={m} />);
    const strip = screen.getByRole("region", { name: "Setting up" });
    expect(within(strip).getByRole("progressbar").getAttribute("aria-valuetext")).toBe("3 of 6 done");
    expect(strip.textContent).toBe("Setting up 3 of 6Waiting for the first prices. Nothing for you to do.");
    expect(within(strip).queryByRole("button")).toBeNull();
    expect(coreGet).not.toHaveBeenCalledWith("/analysis/health"); // the Connect moomoo card isn't there

    const step = (id: string, s: object) => ({ ...m, setup: { ...m.setup!, steps: m.setup!.steps.map((x) => (x.id === id ? { ...x, ...s } : x)) } });
    rerender(<Today model={step("opend", { state: "todo", text: "OpenD is open but signed out.", action: "Sign in to OpenD." })} />);
    expect(strip.textContent).toContain("OpenD is open but signed out. Sign in to OpenD.");
    vi.mocked(opendOpen).mockRejectedValueOnce("install OpenD first");
    fireEvent.click(within(strip).getByRole("button", { name: "Open OpenD" }));
    expect((await within(strip).findByRole("alert")).textContent).toBe("OpenD not opened: install OpenD first Open moomoo's download page");

    rerender(<Today model={golden("firstday")} />); // only the plan is left
    expect(screen.queryByRole("region", { name: "Setting up" })).toBeNull();
    rerender(<Today model={{ ...step("quotes", { state: "todo", action: "Open OpenD and sign in." }), banner: "moomoo stopped: open OpenD and sign in · timing calls off" }} />);
    expect(screen.getByRole("status").textContent).toBe("◌ moomoo stopped: open OpenD and sign in · timing calls off");
    expect([...container.querySelectorAll("button")].filter((b) => b.textContent === "Open OpenD")).toHaveLength(1); // said once
  });

  test("Acknowledge sits on alert rows only, sends the row id, and says why when refused", async () => {
    const model = golden("regular");
    render(<Today model={model} />);
    const buttons = screen.getAllByRole("button", { name: "Acknowledge" });
    expect(buttons.map(describing)).toEqual(model.needs_you.filter((n) => n.ack).map((n) => n.text)); // which alert each clears
    vi.mocked(ack).mockRejectedValueOnce("core not reachable");
    fireEvent.click(buttons[0]);
    expect(ack).toHaveBeenCalledWith("alert:5");
    await waitFor(() => expect(within(item("alert:5")).getByRole("alert").textContent).toBe("Not acknowledged: core not reachable"));
    expect(buttons[0].hasAttribute("disabled")).toBe(false); // free to try again
  });

  test("Useful and Noise sit on P1 and P2 alerts only, in Needs you and Since, and call core_rate", async () => {
    const m = golden("regular"); // the core sends rating on P1 and P2 alerts: null, or your newest
    vi.mocked(rate).mockReset().mockResolvedValue(undefined);
    const { container } = render(<Today model={m} />);
    const rated = [...m.needs_you, ...m.since.items].filter((x) => x.rating !== undefined);
    expect(rated.map((x) => x.rating)).toEqual([null, "useful"]);
    const groups = screen.getAllByRole("group", { name: "Rate this alert" }); // not on a P0, a gate or the end-of-day row
    expect(groups.map(describing).sort()).toEqual(rated.map((x) => x.text).sort());
    const [p1, since] = rated.map((x) => item(x.id));
    fireEvent.click(within(p1).getByRole("button", { name: "Useful" }));
    await waitFor(() => expect(rate).toHaveBeenCalledWith(rated[0].id, "useful"));
    await waitFor(() => expect(within(p1).getByRole("button", { name: "Useful" }).getAttribute("aria-pressed")).toBe("true"));
    expect(within(since).getByRole("button", { name: "Useful" }).getAttribute("aria-pressed")).toBe("true");
    vi.mocked(rate).mockRejectedValueOnce("core not reachable");
    fireEvent.click(within(since).getByRole("button", { name: "Noise" }));
    expect(await within(since).findByRole("alert")).toHaveProperty("textContent", "Not rated: core not reachable");
    expect(container.textContent).not.toMatch(BANNED);
  });
});

test("a change of look keeps the table and the Connect moomoo card as they were", async () => {
  vi.mocked(coreGet).mockImplementation((path) => (path === "/analysis/health" ? Promise.resolve({ quota: { opend: null, subscription: null, line: "" } }) : new Promise(() => {})) as never);
  render(<Today model={golden("regular")} />);
  const card = await screen.findByRole("region", { name: /moomoo/ });
  fireEvent.click(screen.getByRole("button", { name: "Show as table, closest plans" }));
  act(() => look.set("gauge"));
  expect(screen.getByRole("table", { name: "Closest to trigger" })).toBeTruthy();
  expect(screen.getByRole("region", { name: /moomoo/ })).toBe(card); // the same element, so its progress stands
});

describe("gauge's ceiling", () => {
  const show = async (a: object) => {
    look.set("gauge");
    vi.mocked(coreGet).mockImplementation((path) => (path === "/analysis/posture" ? Promise.resolve(a) : new Promise(() => {})) as never);
    render(<Today model={golden("regular")} />);
  };

  test("is one Tab stop, the newest stretch; the arrows, Home and End read the others", async () => {
    await show(posture);
    const band = await screen.findByRole("group", { name: /^Your exposure ceiling over 90 sessions/ });
    const all = within(band).getAllByRole("button");
    expect(all).toHaveLength(4);
    expect(all.map((b) => b.tabIndex)).toEqual([-1, -1, -1, 0]);
    const press = (key: string) => fireEvent.keyDown(document.activeElement!, { key });
    act(() => all[3].focus());
    press("ArrowLeft");
    expect(document.activeElement).toBe(all[2]);
    expect(band.querySelector(".kit-tip")!.textContent).toContain("cash priority");
    press("Home");
    expect(document.activeElement).toBe(all[0]);
    press("End");
    expect(all.map((b) => b.tabIndex)).toEqual([-1, -1, -1, 0]);
  });

  test("draws what was worked out from past prices apart from live calls, and says which", async () => {
    await show(past);
    const band = await screen.findByRole("group", { name: /^Your exposure ceiling over 90 sessions/ });
    const d = (c: string) => band.querySelector(`path${c}`)!.getAttribute("d")!;
    expect(d(".line.past")).toMatch(/^M0 63H39V41H89V40$/); // 37%, 59%, and up to the live 60%
    expect(d(".area.now")).toBe("M89 100V40H90V100Z"); // the one live session
    expect(screen.getByText("Before 1 Dec: worked out from past prices, not called live")).toBeTruthy();
    const all = within(band).getAllByRole("button");
    expect(all.map((b) => /worked out from past prices/.test(b.getAttribute("aria-label")!))).toEqual([true, true, false]);
  });

  test("with no sessions says so, and draws no band", async () => {
    const a = structuredClone(posture);
    Object.assign(a.charts[0], { state: "ok", state_text: null, series: a.charts[0].series.map((s) => ({ ...s, t: [], v: [] })) });
    await show(a);
    expect(await screen.findByText("no data")).toBeTruthy();
    expect(document.querySelector(".band")).toBeNull();
  });
});

describe("the core's lines in parts", () => {
  const need = (id: string, text: string, glyph = "!") => needOf({ id, glyph, text, source: "Finnhub", age: "4s", row: "J-1", ack: false });
  const parts = ({ kind, symbol, gate, plan, what, icon }: ReturnType<typeof need>) => [kind, symbol, gate, plan, what, icon];

  test("needs you", () => {
    expect(golden("regular").needs_you.map(needOf).map(parts)).toEqual([
      ["p0", "AAPL", null, null, "Stop breached at 189.4", "octagon-alert"],
      ["alert", "NVDA", null, null, "Near your entry", "locate"],
      ["eod", "End of day", null, null, "Mon 30 Nov, 3 questions", "clipboard-pen"],
      ["gate", "NVDA", "Discipline gate", "P-12", "Max entries per session reached", "circle-x"],
      ["gate", "TSLA", "Earnings gate", "P-14", "Reports Thu 03 Dec, 2 trading days", "circle-x"],
    ]);
    expect(needOf(golden("eod").needs_you[0]).what).toBe("Tue 1 Dec, did you enter NVDA? then 3 questions");
    expect(parts(need("alert:9", "(withheld)"))).toEqual(["alert", "", null, null, "(withheld)", "flag"]); // an alert that names no symbol
    expect(parts(need("gate:P-1", "AMD · P-1 · liquidity gate · not checked"))).toEqual(["gate", "AMD", "Liquidity gate", "P-1", "Not checked", "list-checks"]);
  });

  test("since you last looked", () => {
    const row = (text: string) => {
      const s = sinceOf({ id: "alert:1", text });
      return [s.symbol, s.what, s.source, s.age];
    };
    expect(row("MSFT · S-3 · SEC EDGAR · 6m")).toEqual(["MSFT", "S-3", "SEC EDGAR", "6m"]);
    expect(row("Blind · Finnhub · last tick 5m 0s · watchdog · 12s")).toEqual(["Blind", "Finnhub, last tick 5m 0s", "watchdog", "12s"]);
    expect(row("(withheld) · Powerhouse · 3h")).toEqual(["", "(withheld)", "Powerhouse", "3h"]);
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
});

test("every row of Your plans shares one set of columns, so the rails' ends line up", () => {
  const { container } = render(<PlanRow plan={golden("regular").closest[0]} />);
  const li = container.querySelector(".row.plan")!;
  expect([...li.children].indexOf(li.querySelector(".rail")!)).toBe(2); // the rail's own column
  expect(li.querySelector(".rail")!.textContent).toBe(""); // a character's width is its font's
  expect(css).toMatch(/\.plans \{ display: grid; grid-template-columns: /);
  expect(css).toMatch(/\.plans \.row \{ display: grid; grid-template-columns: subgrid; grid-column: 1 \/ -1; \}/);
});

test("Your plans and the flyout read a price with its value or state, source and age", () => {
  for (const p of [...golden("regular").closest, ...golden("blind").closest]) {
    const { container } = render(<PlanRow plan={p} />);
    const name = screen.getByRole("group").getAttribute("aria-label")!;
    expect(name).toContain(p.price.source);
    expect(name).toContain(p.price.value === null ? "not shown" : `${p.symbol} last ${p.price.text}, ${p.price.source}, `);
    expect(screen.getByRole("meter").getAttribute("aria-valuetext")).toContain(`stop ${p.stop}`);
    if (p.price.blind) {
      expect(container.querySelector(".row")!.classList.contains("hatch")).toBe(true);
      expect(container.querySelector("svg.ring")!.classList.contains("dashed")).toBe(true);
      expect(container.querySelector(".age")!.textContent).toBe("");
      expect(container.querySelector(".rail .dot")).toBeNull();
    }
    if (p.price.stale) expect(container.querySelector(".num")!.textContent).toMatch(/^stale \d+[smh]$/);
    cleanup();
  }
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
