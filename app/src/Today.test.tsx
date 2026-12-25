import { StrictMode } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import past from "./contracts/analysis.posture.past.json";
import posture from "./contracts/analysis.posture.regular.json";
import { ack, coreGet, opendOpen, rate } from "./core";
import css from "./today.css?raw";
import approachCss from "./today/approach.css?raw";
import { read } from "./kit/railmath";
import { look, LOOKS } from "./look";
import { PlanRow, spoken, Today } from "./Today";
import { needOf, sinceOf } from "./today/words";
import { hold, type TodayModel } from "./useToday";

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
  localStorage.removeItem("powerhouse.connect-moomoo.not-now");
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

  test("a service too old to say what next: the quiet line, and every row keeps its button", () => {
    render(<Today model={{ ...golden("regular"), next: undefined }} />);
    expect(screen.queryByRole("region", { name: "What next" })).toBeNull();
    expect(within(item("alert:5")).getByRole("button", { name: "Acknowledge" }).className).toBe("action");
    cleanup();
    const model = { ...golden("quiet"), next: undefined };
    render(<Today model={model} />);
    expect(screen.getByText(model.quiet_line!)).toBeTruthy();
    expect(screen.queryByText(/^Needs you/)).toBeNull();
    expect(screen.getByText("Write your first plan.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Write a plan" })).toBeTruthy();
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

  test("Acknowledge is for alerts only, sends the row id, and says why when refused", async () => {
    const model = golden("regular");
    render(<Today model={model} />);
    const buttons = screen.getAllByRole("button", { name: "Acknowledge" });
    expect(buttons.map(describing)).toEqual(model.needs_you.filter((n) => n.ack).map((n) => n.text)); // which alert each clears
    vi.mocked(ack).mockRejectedValueOnce("core not reachable");
    fireEvent.click(buttons[0]);
    expect(ack).toHaveBeenCalledWith("alert:5");
    await waitFor(() => expect(within(screen.getByRole("region", { name: "What next" })).getByRole("alert").textContent).toBe("Not acknowledged: core not reachable"));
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

describe.each(LOOKS.map((l) => l.id))("what next, %s", (id) => {
  beforeEach(() => look.set(id));
  const line = () => screen.getByRole("region", { name: "What next" });
  const buttons = (el: HTMLElement) => [...el.querySelectorAll("button")].map((b) => b.textContent);
  const model = (next: TodayModel["next"], m: Partial<TodayModel> = {}): TodayModel => ({ ...golden("regular"), next, ...m });
  const from = (name: string, first: string) => {
    const m = golden(name);
    return { ...m, next: m.next!.slice(m.next!.findIndex((n) => n.id === first)) };
  };
  const calm = { needs_you: [], quiet_line: "Nothing needs you · all feeds checked 2s ago" };
  /** Connect moomoo asks for this, and draws its card once it's read. */
  const notConnected = () => vi.mocked(coreGet).mockImplementation((path) => (path === "/analysis/health" ? Promise.resolve({ quota: { opend: null, subscription: null, line: "" } }) : new Promise(() => {})) as never);

  test.each([
    ["alert:5", "Next AAPL: stop breached at 189.4. ", "Acknowledge"],
    ["alert:4", "Next NVDA: near your entry. ", "Acknowledge"],
    ["eod:2026-11-30", "Next The end-of-day questions for Mon 30 Nov are waiting. ", "Answer…"],
    ["gate:P-12", "Next NVDA is blocked: max entries per session reached. ", "Open plan"],
  ])("%s: the core's sentence and its button, which its row gives up", (first, text, button) => {
    const m = from("regular", first);
    render(<Today model={m} onPlan={() => {}} />);
    expect(line().textContent!.replace("Next", "Next ")).toBe(text + button);
    expect(buttons(line())).toEqual([button]);
    expect(line().querySelector("button")!.className).toBe("action primary");
    expect(line().getAttribute("aria-live") ?? line().querySelector("[aria-live], [role=status], [role=alert]")).toBeNull();
    for (const n of m.needs_you) {
      const left = [...item(n.id).querySelectorAll("button")].filter((b) => !b.closest(".rate"));
      expect(left).toHaveLength(n.id === first ? 0 : 1);
    }
    if (first === "alert:4") expect(within(item(first)).getByRole("button", { name: "Useful" })).toBeTruthy();
  });

  test("a plan about to end opens; no plan yet is written from here, not from below", () => {
    const onPlan = vi.fn();
    render(<Today model={model([{ id: "plan:P-11", text: "Your BTC-USD plan ends today." }])} onPlan={onPlan} />);
    fireEvent.click(within(line()).getByRole("button", { name: "Open plan" }));
    expect(onPlan.mock.calls[0][0]).toBe("P-11");
    cleanup();
    render(<Today model={golden("firstday")} />);
    expect(buttons(line())).toEqual(["Write a plan"]);
    expect(document.querySelector(".no-plans")!.textContent).toMatch(/^Write your first plan/);
    expect(document.querySelector(".no-plans button")).toBeNull();
  });

  test("a stopped feed is the banner alone, and an id this app doesn't know is passed over", () => {
    const m = model([{ id: "later", text: "?" }, { id: "feed", text: "moomoo stopped: open OpenD and sign in." }], { banner: "moomoo stopped: open OpenD and sign in · timing calls off" });
    render(<Today model={m} />);
    expect(screen.queryByRole("region", { name: "What next" })).toBeNull();
    expect(screen.getAllByText(/moomoo stopped/)).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Open OpenD" })).toHaveLength(1);
  });

  test("Connect moomoo moves up; Not now passes the turn on, and focus with it", async () => {
    notConnected();
    render(<Today model={from("regular", "connect")} onPlan={() => {}} />);
    expect(screen.queryByRole("region", { name: "What next" })).toBeNull(); // still asking, and nothing else flashes by
    const card = await screen.findByRole("region", { name: /moomoo/ });
    expect(line().contains(card)).toBe(true);
    expect(line().textContent).not.toContain("isn't allowed");
    const no = within(card).getByRole("button", { name: "Not now" });
    act(() => no.focus());
    fireEvent.click(no);
    await waitFor(() => expect(line().textContent).toContain("NVDA is blocked"));
    expect(document.activeElement).toBe(within(line()).getByRole("button", { name: "Open plan" }));
  });

  test("after Not now, with nothing else to do, the day is calm; paused, the mode line says it", () => {
    localStorage.setItem("powerhouse.connect-moomoo.not-now", "1");
    const only = [{ id: "connect", text: "Powerhouse isn't allowed to read moomoo quotes yet. Allow moomoo quotes." }];
    const { rerender } = render(<Today model={model(only, calm)} />);
    expect(line().textContent).toBe("Nothing needs you. All feeds checked 2s ago");
    rerender(<Today model={model(only, { ...calm, mode: { label: "PAUSE_ALERTS", words: "Paused: alerts" } })} />);
    expect(screen.queryByRole("region", { name: "What next" })).toBeNull();
    expect(screen.getByText("Paused: alerts")).toBeTruthy();
  });

  test("unfinished setup's strip moves up too", () => {
    const m = structuredClone(golden("starting"));
    Object.assign(m.setup!.steps.find((s) => s.id === "opend")!, { state: "todo", text: "OpenD is open but signed out.", action: "Sign in to OpenD." });
    render(<Today model={{ ...m, next: [{ id: "setup", text: "OpenD is open but signed out. Sign in to OpenD." }, ...m.next!] }} />);
    expect(within(line()).getByRole("region", { name: "Setting up" })).toBeTruthy();
    expect(buttons(line())).toEqual(["Open OpenD"]);
    expect(document.querySelector(".no-plans button")).toBeTruthy(); // not what next, so it keeps its own
  });

  test("calm: nothing needs you, the feeds in quiet words, once; and what it was while the core is away", () => {
    const m = model([{ id: "calm", text: "Nothing needs you. This is a normal day." }], calm);
    const { rerender } = render(<Today model={m} />);
    expect(line().textContent).toBe("Nothing needs you. This is a normal day. All feeds checked 2s ago");
    expect(line().querySelector("canvas.calm")).toBeTruthy();
    expect(screen.getAllByText(/Nothing needs you/)).toHaveLength(1);
    rerender(<Today model={hold(m, 5)} />);
    expect(line().textContent!.trim()).toBe("Nothing needed you at the last update.");
  });

  test("once acknowledged, focus goes on to the next button, or to the line when it has none", () => {
    vi.mocked(ack).mockResolvedValue(undefined);
    const m = from("regular", "alert:5");
    const { rerender } = render(<Today model={m} onPlan={() => {}} />);
    act(() => within(line()).getByRole("button", { name: "Acknowledge" }).focus());
    rerender(<Today model={from("regular", "gate:P-12")} onPlan={() => {}} />);
    expect(document.activeElement).toBe(within(line()).getByRole("button", { name: "Open plan" }));
    rerender(<Today model={model([{ id: "calm", text: "Nothing needs you. This is a normal day." }], calm)} />);
    expect(document.activeElement).toBe(line());
    rerender(<Today model={m} />);
    act(() => (document.activeElement as HTMLElement).blur());
    rerender(<Today model={from("regular", "alert:4")} />);
    expect(document.activeElement).toBe(document.body); // it wasn't there, so it isn't taken
  });

  test("a P0 that takes the line doesn't take focus: it stays with the item it was on, in its row and back", () => {
    const { rerender } = render(<Today model={from("regular", "alert:4")} onPlan={() => {}} />);
    act(() => within(line()).getByRole("button", { name: "Acknowledge" }).focus());
    rerender(<Today model={golden("regular")} onPlan={() => {}} />);
    expect(line().textContent).toContain("AAPL: stop breached");
    expect(document.activeElement).toBe(within(item("alert:4")).getByRole("button", { name: "Acknowledge" }));
    rerender(<Today model={from("regular", "alert:4")} onPlan={() => {}} />);
    expect(document.activeElement).toBe(within(line()).getByRole("button", { name: "Acknowledge" }));
    rerender(<Today model={golden("regular")} onPlan={() => {}} />);
    const m = golden("regular");
    const without = (id: string) => ({ ...m, needs_you: m.needs_you.filter((n) => n.id !== id), next: m.next!.filter((n) => n.id !== id) });
    rerender(<Today model={without("alert:4")} onPlan={() => {}} />); // its row went: not on to the P0's button
    expect(document.activeElement).toBe(line());
  });

  test("a P0 over a plan about to end, or no plan yet, leaves focus on that plan or its button", () => {
    const p0 = golden("regular").next![0];
    const plan = { id: "plan:P-11", text: "Your BTC-USD plan ends today." };
    const { rerender } = render(<Today model={model([plan])} onPlan={() => {}} />);
    act(() => within(line()).getByRole("button", { name: "Open plan" }).focus());
    rerender(<Today model={model([p0, plan])} onPlan={() => {}} />);
    expect(document.activeElement).toBe(within(near("P-11")).getByRole("button"));
    cleanup();
    const write = { id: "write", text: "You have no plan yet. Its levels are yours to write." };
    const { rerender: again } = render(<Today model={model([write], { closest: [] })} />);
    act(() => within(line()).getByRole("button", { name: "Write a plan" }).focus());
    again(<Today model={model([p0, write], { closest: [] })} />);
    expect(document.activeElement).toBe(document.querySelector(".no-plans button"));
  });

  test("a P0 that moves the Connect moomoo card down leaves focus in it", async () => {
    notConnected();
    const { rerender } = render(<Today model={from("regular", "connect")} />, { wrapper: StrictMode }); // as main.tsx has it
    const no = await screen.findByRole("button", { name: "Not now" });
    act(() => no.focus());
    rerender(<Today model={golden("regular")} />);
    expect(line().textContent).toContain("AAPL: stop breached");
    expect(no.isConnected).toBe(true);
    expect(document.activeElement).toBe(no);
    rerender(<Today model={from("regular", "connect")} />);
    expect(line().contains(no)).toBe(true);
    expect(document.activeElement).toBe(no);
  });

  test("an acknowledge under way, or refused, goes with its button when a P0 takes the line", async () => {
    let refuse = (_: string) => {};
    vi.mocked(ack).mockReturnValueOnce(new Promise((_, no) => (refuse = no)));
    const { rerender } = render(<Today model={from("regular", "alert:4")} />);
    fireEvent.click(within(line()).getByRole("button", { name: "Acknowledge" }));
    rerender(<Today model={golden("regular")} />);
    expect(within(item("alert:4")).getByRole("button", { name: "Acknowledge" }).hasAttribute("data-pending")).toBe(true);
    expect(within(line()).getByRole("button", { name: "Acknowledge" }).hasAttribute("data-pending")).toBe(false);
    await act(async () => refuse("core busy"));
    expect(within(item("alert:4")).getByRole("alert").textContent).toBe("Not acknowledged: core busy");
    rerender(<Today model={from("regular", "alert:4")} />);
    expect(within(line()).getByRole("alert").textContent).toBe("Not acknowledged: core busy");
  });

  test("the end-of-day sheet closes when the core goes out, and stays closed when it's back", () => {
    const m = from("regular", "eod:2026-11-30");
    const { rerender } = render(<Today model={m} />);
    fireEvent.click(within(line()).getByRole("button", { name: "Answer…" }));
    expect(screen.getByRole("dialog")).toBeTruthy();
    rerender(<Today model={null} />);
    rerender(<Today model={m} />);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  test("a P0 that takes the line leaves the end-of-day answers you are typing", () => {
    const { rerender } = render(<Today model={from("regular", "eod:2026-11-30")} />);
    fireEvent.click(within(line()).getByRole("button", { name: "Answer…" }));
    fireEvent.change(screen.getByLabelText("2/3 Why?"), { target: { value: "The range held." } });
    rerender(<Today model={golden("regular")} />);
    expect((screen.getByLabelText("2/3 Why?") as HTMLTextAreaElement).value).toBe("The range held.");
  });
});

test("approach, narrow: the side panel goes only when it's empty, not when it holds an older service's quiet line", () => {
  const hides = /(\.today-approach \.side-panel:not\(.*\)) \{ display: none; \}/.exec(approachCss)![1];
  const bare = { ...golden("quiet"), since: { ...golden("quiet").since, items: [] }, events: [] };
  localStorage.setItem("powerhouse.connect-moomoo.not-now", "1");
  const { rerender } = render(<Today model={{ ...bare, next: undefined }} />);
  expect(document.querySelector(".side-panel .quiet")).toBeTruthy();
  expect(document.querySelector(hides)).toBeNull();
  rerender(<Today model={{ ...bare, next: [{ id: "calm", text: "Nothing needs you. This is a normal day." }] }} />);
  expect(document.querySelector(hides)).toBeTruthy();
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
