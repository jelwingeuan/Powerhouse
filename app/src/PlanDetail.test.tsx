import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { coreGet, runTimeMachine, stampCopy } from "./core";
import { inspector } from "./inspect";
import { Inspector } from "./Inspector";
import { selection } from "./kit/selection";
import { toSec } from "./kit/format";
import { textWidth } from "./kit/labels";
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
  const gauge = id === "gauge";

  describe.each(Object.keys(goldens))("%s", (path) => {
    const a = goldens[path];
    const chart = a.charts![0];

    test("the finding from the core, whole, the disclaimer-free body says no banned verb, no green", async () => {
      const c = await plan(a);
      for (const part of chart.headline!.split(/: | · /)) expect(c.textContent!.toLowerCase()).toContain(part.toLowerCase());
      expect(c.querySelector("h1")!.textContent).toContain(a.plan!.symbol);
      const said = [c.textContent, ...[...c.querySelectorAll("[aria-label]")].map((e) => e.getAttribute("aria-label"))].join("\n");
      expect(said).not.toMatch(BANNED);
      expect(c.innerHTML).not.toMatch(/green/i);
      expect(c.textContent).not.toContain("Explain this chart");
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

    test("markers are neutral marks that open their record in the inspector", async () => {
      const c = await plan(a);
      if (chart.state === "empty") return;
      const all = [...c.querySelectorAll<HTMLButtonElement>(".lane .mark")];
      expect(all.length).toBeGreaterThan(0);
      expect(all.map((p) => p.textContent).join("")).not.toMatch(/[▲▼△▽◀▶←→↑↓]/);
      if (!all.some((p) => !p.classList.contains("count"))) fireEvent.click(all[0]); // zoom in to them
      const marks = [...c.querySelectorAll<HTMLButtonElement>(".lane .mark:not(.count)")];
      expect(marks.map((p) => p.textContent).join("")).not.toMatch(/[▲▼△▽◀▶←→↑↓]/);
      const m = chart.markers!.find((m) => marks[0].getAttribute("aria-label")!.startsWith(m.label))!;
      vi.mocked(coreGet).mockResolvedValue({ ref: m.ref, source: "the record's source", feed: "f", as_of: "2026-11-24T21:05:00+00:00", received_ts: "2026-11-24T21:06:40+00:00", sha256: "9a1e", licence: { personal_ok: true, no_train: true, purge_on_cancel: false } });
      fireEvent.click(marks[0]);
      const insp = screen.getByLabelText("Inspector");
      expect(insp.querySelector("h2")!.textContent).toBe(m.label);
      expect(vi.mocked(coreGet)).toHaveBeenCalledWith(`/record/${encodeURIComponent(m.ref!)}`);
      const s = a.sources[m.src];
      // From the view at once: source, as of and licence; then the record itself.
      expect(insp.textContent).toContain(s.label);
      expect([...insp.querySelectorAll("time")].map((t) => t.title)).toContain(String(m.asof)); // the exact stamp is its tooltip
      expect(insp.textContent).toMatch(/For your own use|Not for personal use/);
      await waitFor(() => expect(insp.textContent).toContain("the record's source"));
      for (const k of ["As of24 Nov, 16:05, New York", "Received24 Nov, 16:06, New York", "Not for training AI\nKept if you cancel the source", "Record id", m.ref]) expect(insp.textContent).toContain(k);
    });
  });

  test("cold: the honest empty state, with your plan, levels as text and no chart", async () => {
    const a = golden("cold");
    const c = await plan(a);
    expect(c.textContent!.toLowerCase()).toContain(a.charts![0].state_text);
    expect(made).toHaveLength(0); // uPlot never loads
    expect(c.querySelector(".plantext")!.textContent).toContain("STOP 3.80");
  });

  test("regular: close, ranges, your levels on the chart, the ahead area to expiry", async () => {
    const a = golden("regular");
    const c = await plan(a, live(a, 60_900));
    expect(c.querySelector(".plan-zone")).toBeTruthy();
    for (const k of ["stop", "target", "invalidation"]) expect(c.querySelector(`.plan-lv.${k}`)).toBeTruthy();
    const labels = c.querySelector(".plan-labels")!.textContent!;
    for (const t of ["60,500.00 to 61,200.00", "58,800.00", "66,000.00", "58,000.00", "60,900.00"]) expect(labels).toContain(t);
    expect(c.querySelector(".plan-ahead")).toBeTruthy();
    expect([...c.querySelectorAll(".plan-day")].map((r) => r.textContent)).toContain("10 Dec, expires");
    const u = made[0] as { data: number[][] };
    expect(u.data[1].length).toBe(a.charts![0].series[0].t!.length); // the close line only
    expect(c.querySelector(".kit-overview")).toBeTruthy();
  });

  test.runIf(!gauge)("the rail shares the chart's price scale: the stop cap sits where the stop line does", async () => {
    const a = golden("regular");
    const c = await plan(a, live(a, 60_900));
    const rail = c.querySelector(".price-rail.upright")!;
    expect(rail.querySelector(".disc")).toBeTruthy();
    expect(rail.getAttribute("aria-label")).toMatch(/stop 58,800\.00/i);
    expect(parseFloat(rail.querySelector(".stop")!.getAttribute("y1")!)).toBeCloseTo(parseFloat(c.querySelector<HTMLElement>(".plan-lv.stop")!.style.top), 3);
  });

  test.runIf(gauge)("the rail across the page: the price, its age in words and its signed change; 1R is your risk, stop to entry", async () => {
    const a = golden("regular"); // stop 58,800, zone to 61,200, target 66,000
    const wide = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(1140);
    const c = await plan(a, live(a, 61_600));
    const rail = c.querySelector<HTMLElement>(".big-rail")!;
    expect(rail.querySelector(".aside-under")).toBeNull(); // beside the price there is room
    expect(rail.querySelector(".price-rail")!.getAttribute("aria-label")).toMatch(/stop 58,800\.00/i);
    expect(rail.querySelector(".since")!.textContent!.replace(/\s+/g, " ")).toBe("Coinbase 3 seconds ago−73.28 (−0.12%) since Mon’s close");
    expect(rail.style.getPropertyValue("--reward")).toBe('", 2R"');
    expect(parseFloat(rail.querySelector<HTMLElement>(".one")!.style.left)).toBeCloseTo((100 * (63_600 - 58_800)) / (66_000 - 58_800));
    cleanup();
    expect((await plan(a)).querySelector(".since")!.textContent).toMatch(/^Coinbase\s+37 minutes ago, not live\+243\.71 \(\+0\.40%\) since Mon 30 Nov’s close$/);
    wide.mockRestore();
  });

  test.runIf(gauge)("a target more than 10R away keeps a mark at each whole R", async () => {
    const a = structuredClone(golden("regular"));
    const zone = a.levels!.find((l) => l.kind === "entry_zone")!;
    const target = a.levels!.find((l) => l.kind === "target")!;
    const stop = a.levels!.find((l) => l.kind === "stop")!;
    target.value = zone.hi! + 12 * (zone.hi! - stop.value!);
    const rail = (await plan(a, live(a, 61_600))).querySelector(".big-rail")!;
    const marks = [...rail.querySelectorAll<HTMLElement>("i[style]")].filter((i) => i.parentElement === rail);
    expect(marks.length).toBeGreaterThan(9);
    expect(marks.every((i) => !i.classList.contains("half"))).toBe(true);
    expect(marks[0].style.left).toBe(rail.querySelector<HTMLElement>(".one")!.style.left);
  });

  test("your levels and the round prices sit on the scale the line is drawn to", async () => {
    const a = golden("regular");
    const c = await plan(a, live(a, 61_199));
    const { opts } = made.find((u) => (u as { opts: { scales: { y?: unknown } } }).opts.scales.y) as { opts: { height: number; padding: [number, unknown, number, number]; scales: { y: { range: [number, number] } } } };
    const [lo, hi] = opts.scales.y.range;
    const plot = opts.height - opts.padding[0] - opts.padding[2]; // uPlot's own: what the padding leaves
    const stop = a.levels!.find((l) => l.kind === "stop")!.value!;
    expect(parseFloat(c.querySelector<HTMLElement>(".plan-lv.stop")!.style.top)).toBeCloseTo(((hi - stop) / (hi - lo)) * plot, 3);
  });

  test("a stale or blind tail hides the last price and its rail dot", async () => {
    const a = golden("stale");
    const row = { ...live(a, 60_100), price: { value: null, text: "stale 41s", source: "Coinbase", age: "41s", ring: 1, stale: true, blind: false } };
    const c = await plan(a, row);
    expect(c.querySelector(".price-rail .disc")).toBeNull();
    expect(c.querySelector(gauge ? ".figures dd" : ".plan-labels .none .pv")!.textContent).toMatch(/^Not known/);
    expect(c.querySelector(gauge ? ".price-rail .flag" : ".now")!.textContent).toMatch(/^Stale price.*Coinbase\s*41s$/);
    expect(c.querySelector("[data-tail]")!.getAttribute("data-tail")).toBe("stale");
  });

  test("a breached stop is the one red line, with a word and a glyph", async () => {
    const a = golden("regular");
    const b = { ...a, levels: a.levels!.map((l) => (l.kind === "stop" ? { ...l, breached: true } : l)) };
    const c = await plan(b);
    expect(c.querySelector(".plan-lv.stop.breached")).toBeTruthy();
    expect(c.querySelector(".plan-labels .critical")!.textContent).toMatch(/✕ (Your )?stop,? breached/);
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

  test("two lanes, Market and You: every marker is on one, a crowd is one count that zooms to it and lists it", async () => {
    const c = await plan(golden("regular"));
    const marks = () => [...c.querySelectorAll<HTMLElement>(".lane .mark")];
    const total = () => marks().reduce((n, m) => n + (Number(m.textContent) || 1), 0);
    expect(within(screen.getByRole("group", { name: "Market" })).getAllByRole("button").map((b) => b.getAttribute("aria-label")!.split(/ · | item|,/)[0])).toEqual(["halt", "8-K", "earnings"]);
    expect(total()).toBe(8);
    const crowd = marks().find((m) => m.classList.contains("count"))!;
    const n = Number(crowd.textContent);
    fireEvent.click(crowd);
    expect(screen.getByLabelText("Inspector").querySelector("h2")!.textContent).toBe(`${n} markers`);
    const [from, to] = selection.get().range!;
    const those = golden("regular").charts![0].markers!.filter((m) => m.src === "journal").slice(-n);
    for (const m of those) expect(toSec(m.t) >= from && toSec(m.t) <= to).toBe(true);
    // Each opens from that list, and the focus stays in the inspector.
    const listed = [...screen.getByLabelText("Inspector").querySelectorAll<HTMLElement>("li button")];
    expect(listed).toHaveLength(n);
    vi.mocked(coreGet).mockResolvedValue({});
    screen.getByLabelText("Inspector").style.display = "block"; // as the Shell shows it
    fireEvent.click(listed[0]);
    expect(vi.mocked(coreGet)).toHaveBeenCalledWith(`/record/${encodeURIComponent(those[0].ref!)}`);
    expect(document.activeElement).toBe(within(screen.getByLabelText("Inspector")).getByText("Close"));
    // No mark is under another, zoomed in or not.
    for (const lane of c.querySelectorAll(".lane")) {
      const at = [...lane.querySelectorAll<HTMLElement>(".mark")].map((m) => parseFloat(m.style.left));
      at.forEach((x, i) => i && expect(x - at[i - 1]).toBeGreaterThanOrEqual(24));
    }
  });

  test.runIf(!gauge)("the price with its signed change since the close before, its source and age; off today's list, the last close, not called live", async () => {
    const a = golden("regular");
    const now = async (row: Parameters<typeof plan>[1]) => (await plan(a, row)).querySelector(".now")!.textContent;
    expect(await now(live(a, 61_600))).toBe("61,600.00−73.28 (−0.12%) since Mon 30 Nov’s close Coinbase 3s");
    cleanup();
    expect(await now(null)).toBe("61,916.99+243.71 (+0.40%) since Mon 30 Nov’s close Coinbase 37mLast on your record, not live");
  });

  test("the figures: the latest rule check opens its record; a gate that blocks the plan takes its place", async () => {
    const a = golden("regular");
    vi.mocked(coreGet).mockResolvedValue({});
    const c = await plan(a);
    const figures = () => [...c.querySelectorAll(".figures dt")].map((e) => `${e.textContent}: ${e.nextElementSibling!.textContent}`);
    const [checks, last] = [["Latest rule check: 2 of 3 rules pass", "Override: Earnings gate"], "Expires: Thu 10 Dec"];
    expect(figures()).toEqual(gauge ? ["Distance: 1.16%, 716.99 above your zone", "Stage: Watching", ...checks, "Written by you: 20 Nov, edited once", last] : [...checks, last]);
    fireEvent.click(screen.getByRole("button", { name: /^2 of 3 rules pass/ }));
    expect(screen.getByLabelText("Inspector").querySelector("h2")!.textContent).toBe("rule check, rules 2/3");
    cleanup();
    const model = regular as unknown as TodayModel;
    vi.mocked(coreGet).mockResolvedValue(a);
    render(<Plans model={model} initial="P-12" />);
    expect((await screen.findByText("Discipline gate")).closest("div")!.textContent).toBe("BlockedDiscipline gaterule check 30m");
  });

  test.runIf(!gauge).each([120, 1])("with long prices and %i day(s) of data no word on the chart touches another or leaves the page", async (days) => {
    const a = long(days);
    const c = await plan(a, live(a, 1_234_567.89));
    fireEvent.focus(c.querySelector(".kit-time")!);
    const all = (sel: string) => [...c.querySelectorAll<HTMLElement>(sel)];
    const px = (v: string) => parseFloat(v.replace("calc(100% + ", ""));
    const right = px(c.querySelector<HTMLElement>(".plan-lanes")!.style.marginRight);
    const labels = px(c.querySelector<HTMLElement>(".plan-labels")!.style.left);
    const notes = all(".plan-labels p");
    expect(notes.map((p) => p.querySelector(".word")!.textContent)).toEqual(["Your target", "1,234,567.89, last price", "Your entry zone", "Your stop", "Your invalidation"]);
    notes.forEach((p, i) => i && expect(px(p.style.top) - px(notes[i - 1].style.top)).toBeGreaterThanOrEqual(44));
    for (const p of notes) expect(labels + (textWidth(p.querySelector("[aria-hidden]")?.textContent ?? "", true) * 15) / 11).toBeLessThanOrEqual(right);
    const left = px(c.querySelector<HTMLElement>(".plan-plot")!.style.marginLeft);
    for (const t of all(".plan-grid p")) expect((textWidth(t.textContent!) * 14) / 11).toBeLessThanOrEqual(left - 8);
    const dates = all(".plan-day").map((e) => ({ l: px(e.style.left), r: px(e.style.left) + (textWidth(e.textContent!) * 14) / 11 })).sort((p, q) => p.l - q.l);
    expect(dates.length).toBeGreaterThan(1);
    dates.forEach((d, i) => i && expect(d.l).toBeGreaterThanOrEqual(dates[i - 1].r));
  });

  test.runIf(gauge).each([[1440, 120], [1440, 1], [1024, 120]])("in a window %i px wide, with long prices and %i day(s) of data, no word on the chart touches another or leaves the page", async (wide, days) => {
    vi.stubGlobal("innerWidth", wide);
    const a = long(days);
    const c = await plan(a, live(a, 1_234_567.89));
    vi.unstubAllGlobals();
    const all = (sel: string) => [...c.querySelectorAll<HTMLElement>(sel)];
    const px = (v: string) => parseFloat(v.replace("calc(100% + ", ""));
    const w = (e: Element | null, bold = false) => (textWidth(e?.textContent ?? "", bold) * 13) / 11;
    const right = px(c.querySelector<HTMLElement>(".plan-plot")!.style.getPropertyValue("--right"));
    const left = px(c.querySelector<HTMLElement>(".plan-labels")!.style.left);
    const notes = all(".plan-labels p");
    expect(notes.map((p) => p.querySelector(".word")!.textContent)).toEqual(["Your target", "Last price", "Your entry zone", "Your stop", "Your invalidation"]);
    const [one, h] = [wide === 1440, wide === 1440 ? 22 : 44]; // figure and word on one line, or two
    const tops = notes.map((p) => px(p.style.top));
    tops.forEach((t, i) => i && expect(t - tops[i - 1]).toBeGreaterThanOrEqual(h));
    for (const p of notes) expect(left + w(p.querySelector("[aria-hidden]"), true) + (one ? 8 + w(p.querySelector(".word")) : 0)).toBeLessThanOrEqual(right);
    const ticks = all(".plan-grid p");
    expect(ticks.length).toBeGreaterThan(0);
    for (const t of ticks) for (const y of tops) expect(Math.abs(px(t.style.top) - y)).toBeGreaterThanOrEqual(h / 2 + 10);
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

  /** The regular plan, a year old: a bar for every day, a rule check every morning, and 11 weeks to run. */
  const yearOld = (): Analysis => {
    const a: Analysis = JSON.parse(JSON.stringify(golden("regular")));
    a.plan!.expires = "2027-02-19";
    const [chart] = a.charts!;
    const s = chart.series[0];
    const n = s.t!.length;
    const days = Array.from({ length: 365 }, (_, i) => new Date((toSec("2026-12-01") - (364 - i) * 86400) * 1000).toISOString().slice(0, 10));
    for (const k of ["o", "h", "l", "c", "v", "flag", "asof", "srcs", "refs", "n"] as const) if (Array.isArray(s[k])) (s as Record<string, unknown>)[k] = days.map((_, i) => (s[k] as unknown[])[i % n]);
    s.t = days;
    const check = chart.markers!.find((m) => m.label === "rule check, rules 3/3")!;
    chart.markers = [
      ...chart.markers!.filter((m) => m !== check),
      ...Array.from({ length: 45 }, (_, i) => ({ ...check, t: `${days[318 + i]}T13:30:00+00:00`, ref: `J-${100 + i}` })),
    ].sort((p, q) => toSec(p.t) - toSec(q.t));
    return a;
  };

  test("a year of days with a month named twice: a zoom and back leaves no label behind", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    const c = await plan(yearOld());
    const days = () => [...c.querySelectorAll(".plan-day")].map((e) => e.textContent);
    const whole = days();
    expect(whole.length).toBeGreaterThan(6);
    for (let i = 0; i < 3; i++) {
      act(() => selection.set({ range: [toSec("2026-09-10"), toSec("2026-12-20")] }));
      expect(days()).toEqual(["10 Sept", "Oct", "Nov", "Dec"]);
      act(() => selection.set({ range: null }));
      expect(days()).toEqual(whole);
    }
    expect(error).not.toHaveBeenCalled(); // no two children with one key
    error.mockRestore();
  });

  test("45 mornings of rule checks that changed nothing are dots, never a crowd over what you did", async () => {
    const c = await plan(yearOld());
    const you = screen.getByRole("group", { name: "You" });
    expect(you.querySelectorAll(".dot")).toHaveLength(44); // the first is a mark
    const says = () => within(you).getAllByRole("button").map((b) => b.getAttribute("aria-label")!).join();
    for (const what of ["plan written", "plan edited, version 2", "rule check, rules 2/3", "override, earnings gate"]) expect(says()).toContain(what);
    // Each press on a count comes closer, or lists what lies on one spot.
    for (let was = Infinity; ; ) {
      const count = you.querySelector<HTMLElement>(".mark.count");
      if (!count) break;
      const closer = /Zooms to them/.test(count.getAttribute("aria-label")!);
      fireEvent.click(count);
      const [from, to] = selection.get().range!;
      if (!closer) break;
      expect(to - from).toBeLessThan(was);
      was = to - from;
    }
    // Under the chart: the latest and every change, the rest behind one button.
    const rows = () => [...c.querySelectorAll("[data-title^='rule check']")];
    expect(rows().length).toBeLessThan(6);
    expect(rows()[0].textContent).toMatch(/2 of 3 rules pass.*Earnings gate: reports Tue 08 Dec/);
    fireEvent.click(screen.getByRole("button", { name: /^Show all 46/ }));
    expect(rows()).toHaveLength(46);
    fireEvent.click(screen.getByRole("button", { name: "Show fewer" }));
    expect(rows().length).toBeLessThan(6);
  });

  test("a rule check where another rule failed is a change, though as many passed", async () => {
    const a = yearOld();
    const [one, next] = a.charts![0].markers!.filter((m) => m.label === "rule check, rules 3/3").slice(10);
    Object.assign(one, { label: "rule check, rules 2/3", failed: ["earnings gate · reports Tue 08 Dec · 5 trading days"] });
    Object.assign(next, { label: "rule check, rules 2/3", failed: ["discipline gate · max entries per session reached"] });
    const c = await plan(a);
    const shown = [...c.querySelectorAll("[data-title^='rule check']")].map((e) => e.textContent!);
    expect(shown.filter((t) => t.includes("Discipline gate"))).toHaveLength(1);
  });

  test("a new window height or a ticking price sizes the chart there is, and never makes another", async () => {
    const a = golden("regular");
    const view = render(<Plan a={a} row={live(a, 61_199)} />);
    await waitFor(() => expect(made).toHaveLength(1));
    const u = made[0] as { setSize: ReturnType<typeof vi.fn>; destroy: ReturnType<typeof vi.fn> };
    const room = () => view.container.querySelector<HTMLElement>(".plan-lanes")!.style.marginRight;
    const was = room();
    for (const v of [61_201, 61_199, 61_260]) view.rerender(<Plan a={a} row={live(a, v)} />); // in your zone, above it
    if (!gauge) expect(room()).toBe(was);
    const h = innerHeight;
    for (const height of [900, 1000, 1100]) act(() => (Object.assign(window, { innerHeight: height }), void window.dispatchEvent(new Event("resize"))));
    expect(u.setSize.mock.lastCall![0].height).toBeGreaterThan(600);
    Object.assign(window, { innerHeight: h });
    expect(made).toHaveLength(1);
    expect(u.destroy).not.toHaveBeenCalled();
  });

  test("a change too small to print has no sign and no colour", async () => {
    const a: Analysis = JSON.parse(JSON.stringify(golden("regular")));
    const close = a.charts![0].series[0].c!.slice(-2)[0]!;
    const move = async (by: number) => {
      const c = await plan(a, live(a, close + by));
      const el = c.querySelector<HTMLElement>(".since .move")!;
      const said = [el.textContent, el.className.trim()];
      cleanup();
      return said;
    };
    expect(await move(1.2)).toEqual(["+1.20 (0.00%)", "move up"]);
    expect(await move(-1.2)).toEqual(["−1.20 (0.00%)", "move down"]);
    expect(await move(0.001)).toEqual(["0.00 (0.00%)", "move"]);
  });

  test("a short with no target: the rail's scale runs from its stop to the plot's end", async () => {
    const a: Analysis = JSON.parse(JSON.stringify(golden("regular")));
    a.plan!.side = "SHORT";
    a.levels = a.levels!.filter((l) => l.kind !== "target").map((l) => (l.kind === "stop" ? { ...l, value: 62_500 } : l));
    const c = await plan(a, { ...live(a, 60_900), side: "SHORT" });
    if (gauge) return expect(c.querySelector(".price-rail")!.getAttribute("aria-label")).toContain("no target set");
    const stop = parseFloat(c.querySelector<HTMLElement>(".plan-lv.stop")!.style.top);
    const at = [...c.querySelectorAll(".plan-ticks path")].map((p) => parseFloat(p.getAttribute("d")!.split(" ")[1]));
    expect(at.length).toBeGreaterThan(5);
    for (const y of at) expect(y).toBeGreaterThan(stop);
  });

  test.runIf(gauge)("a rail with no room beside the price prints its change, source, age and \"not live\" under it", async () => {
    const a = golden("regular");
    const wide = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(420);
    let c = await plan(a, live(a, 61_600));
    expect(c.querySelector(".flag .since")).toBeNull();
    expect(c.querySelector(".aside-under")!.textContent!.replace(/\s+/g, " ")).toBe("Coinbase 3 seconds ago−73.28 (−0.12%) since Mon’s close");
    cleanup();
    c = await plan(a);
    expect(c.querySelector(".aside-under")!.textContent).toContain("not live");
    wide.mockRestore();
  });

  test("an earnings day is that day, in the list, on its mark and in its record", async () => {
    const c = await plan(golden("cold"));
    const row = [...c.querySelectorAll("section li")].find((li) => /Earnings/.test(li.textContent!))!;
    expect(row.querySelector(".time")!.textContent).toBe("Tue 8 Dec");
    vi.mocked(coreGet).mockResolvedValue({});
    fireEvent.click(within(row as HTMLElement).getByRole("button"));
    expect(screen.getByLabelText("Inspector").textContent).toContain("WhenTue 8 Dec");
    cleanup();
    await plan(golden("regular"));
    expect(screen.getByRole("button", { name: /^earnings, after the close, Tue 8 Dec,/ })).toBeTruthy();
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
    expect(screen.getByRole("heading", { level: 1 }).textContent).toMatch(new RegExp(`^Your plans ${model.closest.length}`));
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
    expect([...c.querySelectorAll(".tm-shares div")].map((e) => [...e.children].map((x) => x.textContent))).toEqual([["Target first", "47.3%"], ["Stop first", "52.7%"], ["Neither by 15:55", "0.0%"]]);
    const history = c.querySelector("p.tm-shares")!.textContent;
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
