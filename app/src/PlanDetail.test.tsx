import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { coreGet, runTimeMachine, stampCopy } from "./core";
import { inspector } from "./inspect";
import { Inspector } from "./Inspector";
import { selection } from "./kit/selection";
import { toSec } from "./kit/format";
import { LINE, textWidth } from "./kit/labels";
import type { Analysis } from "./kit/types";
import { look, LOOKS } from "./look";
import { TimeMachine } from "./plan/parts";
import PlanDetail, { Plan } from "./PlanDetail";
import { Plans } from "./Plans";
import regular from "./contracts/today.regular.json";
import type { TodayModel } from "./useToday";

vi.mock("./core", () => ({ coreGet: vi.fn(), stampCopy: vi.fn(), runTimeMachine: vi.fn() }));

// uPlot draws on a canvas, which jsdom lacks: a stand-in with its API and linear scales.
const { made, FakeUPlot } = vi.hoisted(() => {
  const made: unknown[] = [];
  class FakeUPlot {
    static paths = { stepped: () => undefined };
    over = document.createElement("div");
    scales = { x: { min: 0, max: 1 }, y: { min: 0, max: 1 } };
    destroy = vi.fn();
    setSize = vi.fn();
    redraw = vi.fn();
    setScale = vi.fn((_: string, r: { min: number; max: number }) => (this.scales.x = r));
    constructor(
      public opts: { scales: { y?: { range: [number, number] } } },
      public data: number[][],
      target: HTMLElement,
    ) {
      target.appendChild(this.over);
      if (opts.scales.y) this.scales.y = { min: opts.scales.y.range[0], max: opts.scales.y.range[1] };
      made.push(this);
    }
    valToPos(v: number, key: "x" | "y") {
      const { min, max } = this.scales[key];
      return ((v - min) / (max - min || 1)) * 500;
    }
    posToVal(px: number) {
      const { min, max } = this.scales.x;
      return min + (px / 500) * (max - min);
    }
  }
  return { made, FakeUPlot };
});
vi.mock("uplot", () => ({ default: FakeUPlot }));

// Written by the core's pytest, one per scenario (synthetic data); read as they are.
const goldens = import.meta.glob("./contracts/analysis.plan.*.json", { eager: true, import: "default" }) as Record<string, Analysis>;
const golden = (name: string) => goldens[`./contracts/analysis.plan.${name}.json`];
const BANNED = /buy|sell|trade|send|execute|place/i;

beforeEach(() => {
  vi.mocked(coreGet).mockReset(); // in braces: a function returned from beforeEach runs as its teardown
});
afterEach(() => {
  cleanup();
  look.set("approach");
  selection.clear();
  inspector.show(null);
  made.length = 0;
});

/** A live row from /today for the plan, as the Your plans list passes it. */
const live = (a: Analysis, value: number): TodayModel["closest"][number] => ({
  plan_id: a.plan!.id,
  symbol: a.plan!.symbol,
  side: "LONG",
  stop: 0,
  entry: 0,
  target: null,
  price: { value, text: value.toLocaleString("en-US", { minimumFractionDigits: 2 }), source: "Coinbase", age: "3s", ring: 0.1, stale: false, blind: false },
  rail: { pos: 0.4, entry_lo: 0.3, entry_hi: 0.4 },
});

async function plan(a: Analysis, row: TodayModel["closest"][number] | null = null) {
  const view = render(
    <>
      <Plan a={a} row={row} />
      <Inspector />
    </>,
  );
  if (a.charts?.[0].state !== "empty") await waitFor(() => expect(view.container.querySelector(".plan-labels")).toBeTruthy());
  return view.container;
}

test("the goldens cover cold, quiet, regular, stale, blind and fired", () => {
  expect(Object.keys(goldens).map((p) => p.split(".").slice(-2)[0]).sort()).toEqual(["blind", "cold", "fired", "quiet", "regular", "stale"]);
});

// What both looks keep, whatever their layout.
describe.each(LOOKS.map((l) => l.id))("%s", (id) => {
  beforeEach(() => look.set(id));

  describe.each(Object.keys(goldens))("%s", (path) => {
    const a = goldens[path];
    const chart = a.charts![0];

    test("one 17 pt finding from the core, the disclaimer-free body says no banned verb, no green", async () => {
      const c = await plan(a);
      expect(c.querySelectorAll(".kit-headline")).toHaveLength(1);
      expect(c.querySelector(".kit-headline")!.textContent).toBe(chart.headline);
      expect(c.querySelector("h1")!.textContent).toContain(a.plan!.symbol);
      const said = [c.textContent, ...[...c.querySelectorAll("[aria-label]")].map((e) => e.getAttribute("aria-label"))].join("\n");
      expect(said).not.toMatch(BANNED);
      expect(c.innerHTML).not.toMatch(/green/i);
      expect(c.textContent).toContain("Explain this chart");
      expect(c.textContent).toContain("AI off");
    });

    test("the stop is ink unless the core says it was breached; nothing else is red", async () => {
      const c = await plan(a);
      const breached = a.levels!.some((l) => l.kind === "stop" && l.breached);
      expect(c.querySelectorAll(".critical, .breached").length > 0).toBe(breached);
    });

    test("every value has its source and age", async () => {
      const c = await plan(a, live(a, 60_900));
      for (const v of c.querySelectorAll(".pv")) {
        expect(v.getAttribute("data-src")).toBeTruthy();
        expect(v.getAttribute("data-age")).toBeTruthy();
      }
      if (chart.state === "empty") return;
      fireEvent.click(screen.getByRole("button", { name: /^Show as table/ }));
      const rows = [...c.querySelectorAll(".kit-table tbody tr")];
      expect(rows.length).toBe(chart.series[0].t!.length + chart.markers!.length);
      for (const r of rows) {
        const cells = [...r.querySelectorAll("td")].map((td) => td.textContent);
        expect(cells[3]).toBeTruthy(); // Source
        expect(cells[4]).toBeTruthy(); // Age
      }
    });

    test("markers are neutral pills that open their record in the inspector", async () => {
      const c = await plan(a);
      if (chart.state === "empty") return;
      const all = [...c.querySelectorAll<HTMLButtonElement>(".pill")];
      expect(all.length).toBeGreaterThan(0);
      expect(all.map((p) => p.textContent).join("")).not.toMatch(/[▲▼△▽◀▶←→↑↓]/);
      if (!all.some((p) => !p.classList.contains("count"))) fireEvent.click(all[0]); // zoom in to them
      const pills = [...c.querySelectorAll<HTMLButtonElement>(".pill:not(.count)")];
      expect(pills.map((p) => p.textContent).join("")).not.toMatch(/[▲▼△▽◀▶←→↑↓]/);
      const m = chart.markers!.find((m) => m.label === pills[0].textContent)!;
      vi.mocked(coreGet).mockResolvedValue({ ref: m.ref, source: "the record's source", feed: "f", as_of: "2026-11-24T21:05:00+00:00", received_ts: "2026-11-24T21:06:40+00:00", sha256: "9a1e", licence: { personal_ok: true, no_train: true, purge_on_cancel: false } });
      fireEvent.click(pills[0]);
      const insp = screen.getByLabelText("Inspector");
      expect(insp.querySelector("h2")!.textContent).toBe(m.label);
      expect(vi.mocked(coreGet)).toHaveBeenCalledWith(`/record/${encodeURIComponent(m.ref!)}`);
      const s = a.sources[m.src];
      // From the view at once: source, as of and licence; then the record itself.
      expect(insp.textContent).toContain(s.label);
      expect(insp.textContent).toContain(String(m.asof));
      expect(insp.textContent).toMatch(/personal use ok|not for personal use/);
      await waitFor(() => expect(insp.textContent).toContain("the record's source"));
      for (const k of ["As of", "Received", "Licence", "Record id", m.ref]) expect(insp.textContent).toContain(k);
    });
  });

  test("cold: the honest empty state, with your plan, levels as text and no chart", async () => {
    const a = golden("cold");
    const c = await plan(a);
    expect(c.querySelector(".kit-blank")!.textContent).toBe(a.charts![0].state_text);
    expect(made).toHaveLength(0); // uPlot never loads
    expect(c.querySelector(".plantext")!.textContent).toContain("STOP 3.80");
  });

  test("regular: close, ranges, your levels on the chart, the ahead area to expiry", async () => {
    const a = golden("regular");
    const c = await plan(a, live(a, 60_900));
    expect(c.querySelector(".plan-zone")).toBeTruthy();
    for (const k of ["stop", "target", "invalidation"]) expect(c.querySelector(`.plan-lv.${k}`)).toBeTruthy();
    const labels = c.querySelector(".plan-labels")!.textContent!;
    for (const t of ["60,500.00–61,200.00", "58,800.00", "66,000.00", "58,000.00", "60,900.00"]) expect(labels).toContain(t);
    expect(c.querySelector(".plan-ahead")!.textContent).toBe("Ahead · nothing drawn");
    expect([...c.querySelectorAll(".plan-rule")].map((r) => r.textContent)).toContain("expires");
    const u = made[0] as { data: number[][] };
    expect(u.data[1].length).toBe(a.charts![0].series[0].t!.length); // the close line only
    expect(c.querySelector(".kit-overview")).toBeTruthy();
  });

  test("the rail shares the chart's price scale: the stop cap sits where the stop line does", async () => {
    const a = golden("regular");
    const c = await plan(a, live(a, 60_900));
    expect(c.querySelector(".plan-rail .dot")).toBeTruthy();
    expect(c.querySelector(".plan-rail")!.getAttribute("aria-label")).toContain("stop 58,800.00");
    const top = (sel: string) => (c.querySelector(sel) as HTMLElement).style.top;
    expect(top(".plan-rail .cap.stop")).toBe(top(".plan-lv.stop"));
  });

  test("a stale or blind tail hides the last price and its rail dot", async () => {
    const a = golden("stale");
    const row = { ...live(a, 60_100), price: { value: null, text: "stale 41s", source: "Coinbase", age: "41s", ring: 1, stale: true, blind: false } };
    const c = await plan(a, row);
    expect(c.querySelector(".plan-rail .dot")).toBeNull();
    expect(c.querySelector(".plan-labels .blank")!.textContent).toBe("stale 41s");
    expect(c.querySelector("[data-tail]")!.getAttribute("data-tail")).toBe("stale");
  });

  test("a breached stop is the one red line, with a word and a glyph", async () => {
    const a = golden("regular");
    const b = { ...a, levels: a.levels!.map((l) => (l.kind === "stop" ? { ...l, breached: true } : l)) };
    const c = await plan(b);
    expect(c.querySelector(".plan-lv.stop.breached")).toBeTruthy();
    expect(c.querySelector(".plan-labels .critical")!.textContent).toContain("✕ stop breached");
  });

  test("a point picked on the chart opens its record", async () => {
    const a = golden("regular");
    vi.mocked(coreGet).mockResolvedValue({});
    const c = await plan(a);
    const hit = c.querySelector(".kit-hit")!;
    fireEvent.pointerDown(hit, { button: 0, clientX: 10 });
    fireEvent.pointerUp(hit, { clientX: 10 });
    const insp = screen.getByLabelText("Inspector");
    expect(insp.textContent).toContain("Price, daily");
    expect(vi.mocked(coreGet).mock.lastCall![0]).toMatch(/^\/record\/tape%3A/);
  });

  test("PlanDetail reads /analysis/plan/<id> and says when it can't", async () => {
    vi.mocked(coreGet).mockRejectedValue("not found"); // as the Rust side refuses
    render(<PlanDetail id="P-9" row={null} asOf="x" onBack={() => {}} />);
    expect(await screen.findByText("Plan P-9 not read: not found")).toBeTruthy();
    expect(vi.mocked(coreGet).mock.calls).toEqual([["/analysis/plan/P-9"]]);
    expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
    expect(within(document.body).getByRole("button", { name: "‹ Your plans" })).toBeTruthy();
  });

  /** Each pill's centre and its lead's x, px. */
  const pillsAndLeads = (c: HTMLElement) =>
    [...c.querySelectorAll<HTMLElement>(".plan-pills .pill")].map((p) => ({
      text: p.textContent!,
      left: parseFloat(p.style.left),
      at: Number(p.dataset.at),
      w: p.textContent!.length * 6.2 + 18,
    }));

  test("every pill sits within its own width of its time, or a cluster is one count pill that zooms to it", async () => {
    const a = golden("regular");
    const c = await plan(a);
    const all = (cc: HTMLElement) => {
      const got = pillsAndLeads(cc);
      for (const p of got) expect(Math.abs(p.left - p.at)).toBeLessThanOrEqual(p.w);
      return got;
    };
    const whole = all(c);
    // At the full span the eight markers sit in the last few days: the rest is a count pill.
    const count = whole.find((p) => /^\d+ markers$/.test(p.text))!;
    const n = Number(count.text.split(" ")[0]);
    expect(whole.length - 1 + n).toBe(a.charts![0].markers!.length);
    fireEvent.click(screen.getByRole("button", { name: new RegExp(`^${n} markers,`) }));
    const insp = screen.getByLabelText("Inspector");
    expect(insp.querySelector("h2")!.textContent).toBe(`${n} markers`);
    expect(insp.textContent).toContain(" · your journal · ");
    const r = selection.get().range!;
    for (const m of a.charts![0].markers!.slice(-n)) expect(toSec(m.t)).toBeGreaterThanOrEqual(r[0]), expect(toSec(m.t)).toBeLessThanOrEqual(r[1]);
    // Zoomed in, more pills show and the same rule holds for every one.
    await waitFor(() => expect(pillsAndLeads(c).length).toBeGreaterThan(whole.length));
    all(c);
  });

  test("a lead line never cuts through a pill: every lead comes before, so under, every opaque pill", async () => {
    const c = await plan(golden("regular"));
    const kids = [...c.querySelector(".plan-pills")!.children].map((e) => e.classList.contains("lead"));
    expect(kids.lastIndexOf(true)).toBeLessThan(kids.indexOf(false));
    const css = (await import("./shell.css?raw")).default;
    expect(css).toMatch(/\.pill \{[^}]*background: var\(--content\);/);
  });

  /** HK.00700 at seven-figure prices, with every level drawn. */
  const long = (days: number): Analysis => {
    const a: Analysis = JSON.parse(JSON.stringify(golden("regular")));
    a.plan!.symbol = "HK.00700";
    const up = (v: number) => v + 1_173_651.89; // 60,916 is 1,234,567.89
    for (const l of a.levels!) for (const k of ["value", "lo", "hi"] as const) if (typeof l[k] === "number") l[k] = up(l[k]!);
    const s = a.charts![0].series[0];
    for (const k of ["t", "o", "h", "l", "c", "v", "flag", "asof", "srcs", "refs", "n"] as const) if (Array.isArray(s[k])) (s as Record<string, unknown>)[k] = (s[k] as unknown[]).slice(-days);
    for (const k of ["o", "h", "l", "c"] as const) s[k] = s[k]!.map((v) => (typeof v === "number" ? up(v) : v)) as never;
    return a;
  };

  test.each([120, 1])("with long prices and %i day(s) of data no chart label touches another or leaves the chart", async (days) => {
    const a = long(days);
    const c = await plan(a, live(a, 1_234_567.89));
    fireEvent.focus(c.querySelector(".kit-time")!); // the stand-in doesn't draw again by itself
    const W = 500; // the stand-in's plot; the page gives its own words a 600 px one
    const px = (v: string) => parseFloat(v.replace("calc(100% + ", ""));
    const all = (sel: string) => [...c.querySelectorAll<HTMLElement>(sel)];
    const seen = (e: Element) => {
      const copy = e.cloneNode(true) as Element;
      copy.querySelectorAll(".sr-only, .sub").forEach((x) => x.remove());
      return copy.textContent!;
    };
    const right = px(c.querySelector<HTMLElement>(".plan-pills")!.style.marginRight);
    // Dates, in one row under the plot.
    const dates = all(".kit-xtick").map((e) => ({ l: px(e.style.left), r: px(e.style.left) + textWidth(e.textContent!) }));
    expect(dates.length).toBeGreaterThan(0);
    dates.forEach((d, i) => {
      expect(d.l).toBeGreaterThanOrEqual(i ? dates[i - 1].r : 0);
      expect(d.r).toBeLessThanOrEqual(W + right);
    });
    // Right of the plot: the price ticks, the rail, the levels, the chart's end.
    const ticks = all(".kit-ytick").map((e) => textWidth(e.textContent!));
    expect(Math.max(...ticks)).toBeGreaterThan(70); // 1,230,000.00
    const rail = px(c.querySelector<HTMLElement>(".plan-rail")!.style.left);
    const labels = px(c.querySelector<HTMLElement>(".plan-labels")!.style.left);
    expect(rail).toBeGreaterThanOrEqual(6 + Math.max(...ticks));
    expect(labels).toBeGreaterThanOrEqual(rail + 12);
    const levels = all(".plan-labels p");
    expect(levels.map(seen).join()).toContain("1,234,567.89 last");
    for (const p of levels) expect(labels + textWidth(seen(p), true)).toBeLessThanOrEqual(right + 4); // the word isn't bold
    const tops = levels.map((p) => px(p.style.top));
    tops.forEach((t, i) => i && expect(t - tops[i - 1]).toBeGreaterThanOrEqual(LINE));
    // The words for the lines sit above the plot, off every level and tick.
    const words = all(".plan-rule .meta, .plan-ahead .meta").map((e) => {
      const l = (parseFloat(e.parentElement!.style.left) / 100) * 600 + px(e.style.left);
      expect(e.style.bottom).toMatch(/^calc\(100% \+ \d+px\)$/);
      return { l, r: l + textWidth(e.textContent!), row: px(e.style.bottom) };
    });
    expect(words).toHaveLength(days === 1 ? 2 : 3); // one day: the plan was written before it
    words.forEach((w, i) => {
      expect(w.l).toBeGreaterThanOrEqual(0);
      expect(w.r).toBeLessThanOrEqual(600 + right);
      for (const o of words.slice(0, i)) expect(w.row !== o.row || w.l >= o.r || o.l >= w.r).toBe(true);
      // A price tick on the plot's top edge reaches half a line above it, right of the plot.
      expect(w.row).toBeGreaterThanOrEqual(LINE / 2);
    });
  });

  test("a stale or blind tail ends before the ahead area begins", async () => {
    for (const name of ["stale", "blind"]) {
      const c = await plan(golden(name));
      const tail = c.querySelector<HTMLElement>(".kit-tail")!;
      const ahead = c.querySelector<HTMLElement>(".plan-ahead")!;
      expect(Number(tail.dataset.end)).toBeLessThanOrEqual(Number(ahead.dataset.from));
      expect(tail.style.width).toBeTruthy(); // not to the plot's right edge
      cleanup();
    }
  });

  test("cold: with no price, the markers are a plain list that opens each record", async () => {
    const a = golden("cold");
    vi.mocked(coreGet).mockResolvedValue({});
    const c = await plan(a);
    const markers = a.charts![0].markers!;
    const items = [...c.querySelectorAll("section li")].filter((li) => li.querySelector(".kit-link"));
    expect(items).toHaveLength(markers.length);
    expect(made).toHaveLength(0); // still no uPlot
    const m = markers.find((m) => m.kind === "halt")!;
    fireEvent.click(screen.getByRole("button", { name: `${m.label}, opens its record in the inspector` }));
    expect(screen.getByLabelText("Inspector").textContent).toContain(a.sources[m.src].label);
    expect(vi.mocked(coreGet)).toHaveBeenCalledWith(`/record/${encodeURIComponent(m.ref!)}`);
  });

  test("your edited levels are read at once, a moved price not: the text to copy never lags", async () => {
    vi.useFakeTimers();
    const row = regular.closest[0] as unknown as NonNullable<Parameters<typeof PlanDetail>[0]["row"]>;
    vi.mocked(coreGet).mockResolvedValue(golden("regular"));
    const show = (r: typeof row, asOf: string) => <PlanDetail id={row.plan_id} row={r} asOf={asOf} onBack={() => {}} />;
    const view = render(show(row, "1"));
    await act(() => vi.advanceTimersByTimeAsync(100));
    view.rerender(show({ ...row, price: { ...row.price, text: "141.90" } }, "2"));
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(coreGet).toHaveBeenCalledTimes(1);
    view.rerender(show({ ...row, stop: 136 }, "3"));
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(coreGet).toHaveBeenCalledTimes(2);
    vi.useRealTimers();
  });

  test("leaving Plan detail clears its zoom, so the next plan opens whole", async () => {
    vi.mocked(coreGet).mockReturnValue(new Promise(() => {}));
    const view = render(<PlanDetail id="P-1" row={null} asOf="x" onBack={() => {}} />);
    act(() => selection.set({ range: [1, 2] }));
    view.rerender(<PlanDetail id="P-2" row={null} asOf="x" onBack={() => {}} />);
    expect(selection.get().range).toBeNull();
  });

  describe("the desk block", () => {
    const fired = golden("fired");
    const desk = fired.desk!;
    const withTrigger = (status: "waiting" | "expired" | "no-data", why: string): Analysis => ({
      ...fired,
      desk: { ...desk, trigger: { ...desk.trigger!, status, at: null, at_ny: null, price: null, ref: null, why }, ticket: null },
    });
    const status = (c: HTMLElement) => c.querySelector(".plan-desk .status")?.textContent;
    let writeText: ReturnType<typeof vi.fn>;
    beforeEach(() => {
      writeText = vi.fn().mockResolvedValue(undefined);
      Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
      vi.mocked(stampCopy).mockReset().mockResolvedValue(undefined);
    });

    test("plans without a trigger or flat_by show no desk block", async () => {
      for (const name of ["cold", "quiet", "regular", "stale", "blind"]) {
        expect(golden(name).desk).toBeNull();
        expect((await plan(golden(name))).querySelector(".plan-desk")).toBeNull();
        cleanup();
      }
    });

    test("fired: the time of the bar's close, the price and the ticket; Copy Plan Text copies the ticket and stamps the plan", async () => {
      const c = await plan(fired);
      expect(status(c)).toBe("Fired 09:35 at 364.18");
      expect(c.querySelector(".plan-desk .meta")!.textContent).toBe(`${desk.trigger!.why} · flat by 15:55`);
      expect(c.querySelector(".plantext.ticket")!.textContent).toBe(desk.ticket);
      fireEvent.click(screen.getByRole("button", { name: /^Copy Plan Text/ }));
      await waitFor(() => expect(stampCopy).toHaveBeenCalledWith(fired.plan!.id));
      expect(writeText).toHaveBeenCalledWith("LONG 8 EXMP · stop 358.32 · target 370.04 · flat by 15:55");
    });

    test.each([
      ["waiting", "Waiting"],
      ["expired", "Expired"],
      ["no-data", "No data"],
    ] as const)("%s: the status in words, no ticket, and Copy Plan Text copies the plan text", async (s, words) => {
      const c = await plan(withTrigger(s, "your level 364 not reached yet"));
      expect(status(c)).toBe(words);
      expect(c.querySelector(".plan-desk")!.textContent).toContain("your level 364 not reached yet");
      expect(c.querySelector(".plantext.ticket")).toBeNull();
      fireEvent.click(screen.getByRole("button", { name: /^Copy Plan Text/ }));
      await waitFor(() => expect(stampCopy).toHaveBeenCalledTimes(1));
      expect(writeText).toHaveBeenCalledWith(c.querySelector(".plantext:not(.ticket)")!.textContent);
    });

    test("a flat_by alone: no status, just the time", async () => {
      const c = await plan({ ...fired, desk: { trigger: null, flat_by: "12:55", ticket: null } });
      expect(status(c)).toBeUndefined();
      expect(c.querySelector(".plan-desk .meta")!.textContent).toBe("flat by 12:55");
    });
  });

  test("a change of look keeps the focus, the zoom and a Time Machine that is running", async () => {
    vi.mocked(coreGet).mockImplementation(async (path: string) => (path.startsWith("/analysis/plan/") ? golden("fired") : new Promise(() => {})) as never);
    vi.mocked(runTimeMachine).mockReturnValue(new Promise(() => {}));
    const { container } = render(<PlanDetail id="T-1" row={null} asOf="x" onBack={() => {}} />);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "‹ Your plans" }));
    fireEvent.click(await screen.findByRole("button", { name: "Run Time Machine" }));
    const other = LOOKS.find((l) => l.id !== id)!.id;
    act(() => {
      selection.set({ range: [1, 2] });
      (document.activeElement as HTMLElement).blur();
      look.set(other);
    });
    expect(container.querySelector(`main.today.plan.plan-${other}`)).toBeTruthy();
    expect(document.activeElement).toBe(document.body);
    expect(selection.get().range).toEqual([1, 2]);
    expect(screen.getByRole("button", { name: "Run Time Machine" }).hasAttribute("disabled")).toBe(true);
    expect(runTimeMachine).toHaveBeenCalledTimes(1);
  });

  test("Your plans: every plan in the core's order; one opens, and closing it gives its ticker the focus", async () => {
    vi.mocked(coreGet).mockReturnValue(new Promise(() => {}));
    const model = regular as unknown as TodayModel;
    const { container } = render(<Plans model={model} />);
    expect(container.querySelector(`main.today.plans-${id}`)).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toContain(`Your plans · ${model.closest.length}`);
    const names = model.closest.map((p) => `${p.symbol}, open your plan ${p.plan_id}`);
    expect(screen.getAllByRole("button", { name: /open your plan/ }).map((b) => b.getAttribute("aria-label"))).toEqual(names);
    expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: names[1] }));
    fireEvent.click(await screen.findByRole("button", { name: "‹ Your plans" }));
    await waitFor(() => expect(document.activeElement?.getAttribute("aria-label")).toBe(names[1]));
  });

  test("Your plans with none, or with no core, says what to do or why", () => {
    const model = regular as unknown as TodayModel;
    const { rerender } = render(<Plans model={{ ...model, closest: [] }} />);
    expect(screen.getByText("No plans waiting.")).toBeTruthy();
    rerender(<Plans model={null} />);
    expect(screen.getByText("Your plans show here once the background service answers.")).toBeTruthy();
  });
});

describe("the Time Machine", () => {
  const tms = import.meta.glob("./contracts/analysis.timemachine.*.json", { eager: true, import: "default" }) as Record<string, Analysis>;
  const tm = (name: string) => tms[`./contracts/analysis.timemachine.${name}.json`];
  const LABEL = "Simulation from your own recorded bars of this symbol, not a prediction.";
  const said = (c: HTMLElement) => [c.textContent, ...[...c.querySelectorAll("[aria-label]")].map((e) => e.getAttribute("aria-label"))].join("\n");
  async function machine(a: Analysis) {
    vi.mocked(coreGet).mockResolvedValue(a);
    const view = render(<TimeMachine id="T-1" asOf="x" />);
    await waitFor(() => expect(view.container.textContent).toContain(LABEL));
    await waitFor(() => expect(view.container.textContent).not.toContain("Reading the last run"));
    return view.container;
  }
  beforeEach(() => {
    vi.mocked(runTimeMachine).mockReset();
  });

  test("the goldens cover never, refused and regular", () => {
    expect(Object.keys(tms).map((p) => p.split(".").slice(-2)[0]).sort()).toEqual(["never", "refused", "regular"]);
  });

  test.each(["never", "refused", "regular"])("%s: reads its own view, says it is a simulation, no banned verb", async (name) => {
    const c = await machine(tm(name));
    expect(vi.mocked(coreGet)).toHaveBeenCalledWith("/analysis/timemachine/T-1");
    expect(c.textContent).toContain(LABEL);
    expect(said(c)).not.toMatch(BANNED);
    expect(screen.getByRole("button", { name: "Run Time Machine" })).toBeTruthy();
  });

  test("never run and refused are plain text: no chart, no uPlot", async () => {
    for (const name of ["never", "refused"]) {
      const a = tm(name);
      const c = await machine(a);
      expect(c.querySelector(".kit-blank")!.textContent).toBe(a.timemachine!.refusal ?? a.charts![0].state_text);
      expect(c.querySelector(".kit-frame")).toBeNull();
      cleanup();
    }
    expect(made).toHaveLength(0);
  });

  test("regular: the verdict, the three shares, the fan with your stop and target, history and sessions", async () => {
    const a = tm("regular");
    const t = a.timemachine!;
    const bars = a.charts![0].series[0].t!.length;
    const c = await machine(a);
    await waitFor(() => expect(made).toHaveLength(1));
    expect(c.querySelectorAll(".kit-headline")).toHaveLength(1);
    expect(c.querySelector(".kit-headline")!.textContent).toBe(t.verdict);
    const [shares, history] = [...c.querySelectorAll(".tm-shares")].map((p) => p.textContent);
    expect(shares).toBe("Target first 47.3% · Stop first 52.7% · Neither by 15:55 0.0%");
    expect(history).toBe("Your rule on 21 past sessions fired 19 times: 9 target, 10 stop, 0 neither · average R −0.053");
    expect(c.textContent).toContain("21 full sessions of Finnhub bars, Thu 29 Oct to Mon 30 Nov · left out Fri 27 Nov");
    expect(c.textContent).toContain("entry 96.14 at 10:15 · stop 95.54 · target 96.74");
    expect(c.querySelector(".plan-lv.stop")!.textContent).toBe("stop 95.54");
    expect(c.querySelector(".plan-lv.target")!.textContent).toBe("target 96.74");
    const u = made[0] as { data: number[][] };
    expect(u.data).toHaveLength(1 + 5); // x, then p5 to p95
    expect(u.data[0].length).toBe(bars);
    // Its own clock: moving on the fan leaves the shared daily cursor alone.
    fireEvent.pointerMove(c.querySelector(".kit-hit")!, { clientX: 10 });
    expect(selection.get().cursor).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Show as table/ }));
    const rows = [...c.querySelectorAll(".kit-table tbody tr")];
    expect(rows).toHaveLength(5 * bars);
    for (const r of rows) {
      const cells = [...r.querySelectorAll("td")].map((td) => td.textContent);
      expect(cells[3]).toBe("your journal"); // Source
      expect(cells[4]).toBeTruthy(); // Age
    }
  });

  test("Run Time Machine posts once, is disabled while it runs, then shows the run, refused or not", async () => {
    let done!: (a: Analysis) => void;
    vi.mocked(runTimeMachine).mockReturnValue(new Promise((r) => (done = r)));
    const c = await machine(tm("never"));
    const button = screen.getByRole("button", { name: "Run Time Machine" });
    fireEvent.click(button);
    expect(runTimeMachine).toHaveBeenCalledWith("T-1");
    expect(button.hasAttribute("disabled")).toBe(true);
    expect(screen.getByRole("status").textContent).toContain("Replaying");
    await act(async () => done(tm("refused")));
    expect(button.hasAttribute("disabled")).toBe(false);
    expect(c.querySelector(".kit-blank")!.textContent).toBe(tm("refused").timemachine!.refusal);
    expect(c.querySelector("h2")!.textContent).toContain("run J-1");
  });

  test("a run the core turns away says why, in words", async () => {
    vi.mocked(runTimeMachine).mockRejectedValue("No such plan.");
    await machine(tm("never"));
    fireEvent.click(screen.getByRole("button", { name: "Run Time Machine" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Not run: No such plan.");
  });

  test.each(LOOKS.map((l) => l.id))("%s: Plan detail shows it only for a plan with a trigger", async (id) => {
    look.set(id);
    vi.mocked(coreGet).mockImplementation(async (path: string) => (path.startsWith("/analysis/plan/") ? golden("fired") : tm("never")) as never);
    render(<PlanDetail id="T-1" row={null} asOf="x" onBack={() => {}} />);
    expect(await screen.findByRole("button", { name: "Run Time Machine" })).toBeTruthy();
    await waitFor(() => expect(vi.mocked(coreGet).mock.calls.map((c) => c[0])).toEqual(["/analysis/plan/T-1", "/analysis/timemachine/T-1"]));
    cleanup();
    vi.mocked(coreGet).mockReset().mockResolvedValue(golden("regular"));
    render(<PlanDetail id="P-1" row={null} asOf="x" onBack={() => {}} />);
    await screen.findByRole("button", { name: /^Copy Plan Text/ });
    expect(screen.queryByRole("button", { name: "Run Time Machine" })).toBeNull();
  });
});
