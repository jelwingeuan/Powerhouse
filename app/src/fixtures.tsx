/**
 * Dev only: `npx vite`, then /fixtures.html. The app on the synthetic contract goldens in
 * ./contracts, never live data or a real core (UI spec ruling 13); used for the README
 * screenshots. Not a Vite build input, so it never ships.
 *
 * ?at=<1-10> opens a sidebar place as ⌘1–9, ⌘0 do; with at=2 the row whose symbol matches the
 * plan fixture opens in Plan detail; ?tab=Me opens Analysis › Me; ?look=gauge|approach is the look.
 * ?day=first|starting is the first day, set up or still setting up. ?write=<symbol> opens Write a
 * plan with levels made up here. ?link=starting|held|out is a core that never answers, or goes away.
 * ?plan=quiet|stale|blind|cold|fired is the plan at=2 opens, or short: the regular one upside down;
 * ?last=58640 moves its last close, past the stop or the target or into the zone; ?gate=1 blocks it;
 * ?gone=1 takes it off today's closest once it is open, so its price is the last on your record;
 * ?plan=none stays on the list.
 */
import { mockIPC } from "@tauri-apps/api/mocks";
import { fmt, when } from "./kit/format";
import cold from "./contracts/health.cold.json";
import health from "./contracts/health.regular.json";
import market from "./contracts/analysis.market.regular.json";
import me from "./contracts/analysis.me.regular.json";
import postureCold from "./contracts/analysis.posture.cold.json";
import posturePast from "./contracts/analysis.posture.past.json";
import posture from "./contracts/analysis.posture.regular.json";
import practice from "./contracts/practice.sessions.json";
import timemachine from "./contracts/analysis.timemachine.regular.json";
import first from "./contracts/today.firstday.json";
import starting from "./contracts/today.starting.json";
import regular from "./contracts/today.regular.json";
import type { Analysis } from "./kit/types";
import type { TodayModel } from "./useToday";

const q = new URLSearchParams(location.search);
if (q.has("look")) localStorage.setItem("powerhouse.look", q.get("look")!); // look.ts reads it as it loads

// Headless captures never finish a view transition, so the shot would show the page before it.
if (navigator.userAgent.includes("Headless")) Object.assign(document, { startViewTransition: undefined });

const day = q.get("day");
const today = (day === "first" ? first : day === "starting" ? starting : regular) as TodayModel;
const plan = planFixture(q.get("plan") ?? "regular", Number(q.get("last")));
const link = q.get("link");
let up = link !== "starting"; // false: the core doesn't answer

const GET: [RegExp, unknown][] = [
  [/^\/analysis\/health$/, day === "starting" ? cold : health],
  [/^\/analysis\/market$/, market],
  [/^\/analysis\/me$/, me],
  [/^\/analysis\/posture$/, day === "first" ? posturePast : day === "starting" ? postureCold : posture],
  [/^\/analysis\/plan\//, plan],
  [/^\/analysis\/timemachine\//, timemachine],
  [/^\/practice$/, practice],
];

mockIPC(
  (cmd, args) => {
    if (cmd === "core_link") return up ? ["fixture", 0] : Promise.reject("core not reachable");
    if (cmd === "tray_update") return null;
    if (cmd === "core_get") {
      const path = (args as { path: string }).path;
      const hit = GET.find(([re]) => re.test(path));
      return hit ? JSON.stringify(hit[1]) : Promise.reject("no fixture for " + path);
    }
    return Promise.reject("fixtures only");
  },
  { shouldMockEvents: true },
);

function end<T>(xs?: T[] | null): T | undefined {
  return xs?.[xs.length - 1];
}

/** A plan golden; the regular one can be mirrored, so a long becomes a short, and its last close moved. */
function planFixture(name: string, last: number): Analysis {
  const goldens = import.meta.glob("./contracts/analysis.plan.*.json", { eager: true, import: "default" }) as Record<string, Analysis>;
  const a = structuredClone(goldens[`./contracts/analysis.plan.${name}.json`] ?? goldens["./contracts/analysis.plan.regular.json"]);
  const s = a.charts![0].series[0];
  if (last) for (const bar of [s.c!, s.h!, s.l!]) bar[bar.length - 1] = last;
  if (name === "short") {
    const flip = (v: number) => Math.round((122_000 - v) * 100) / 100;
    a.plan!.side = "SHORT";
    Object.assign(s, { c: s.c!.map((v) => flip(v!)), h: s.l!.map(flip), l: s.h!.map(flip) });
    for (const l of a.levels!) Object.assign(l, l.kind === "entry_zone" ? { lo: flip(l.hi!), hi: flip(l.lo!) } : { value: flip(l.value!), text: undefined });
  }
  for (const l of a.levels!) if (l.kind === "stop") l.breached = (end(s.c)! - l.value!) * (a.plan!.side === "SHORT" ? -1 : 1) < 0;
  return a;
}

// The goldens come from separate core tests: with at=2 the row of the plan's symbol, or the last, becomes
// the plan golden's, with its latest close as the price, so both say the same. Today keeps its own.
if (q.get("at") === "2" && q.get("plan") !== "none") {
  const s = plan.charts![0].series[0];
  const last = end(s.flag) ? null : (end(s.c) ?? null);
  const level = (kind: string) => plan.levels!.find((l) => l.kind === kind);
  const { lo, hi } = level("entry_zone")!;
  const { id: plan_id, symbol, side } = plan.plan!;
  const row = today.closest.find((r) => r.symbol === symbol) ?? end(today.closest)!;
  Object.assign(row, { plan_id, symbol, side, stop: level("stop")!.value, zone: { lo, hi }, entry: side === "SHORT" ? lo : hi, target: level("target")?.value ?? null });
  Object.assign(row.price, { value: last, stale: false, blind: false, ...(last !== null ? { text: fmt(last, "", 2), age: "3s", ring: 0.1 } : { text: "no price source", age: "never", ring: 1 }) });
  if (end(s.flag) === 1) Object.assign(row.price, { text: "stale 4d", age: "4d", stale: true });
  if (end(s.flag) === 2) Object.assign(row.price, { text: "feed blind", age: "", blind: true });
  if (q.has("gate")) today.needs_you.push({ ...today.needs_you.find((n) => n.id === "gate:P-14")!, id: `gate:${plan_id}`, text: `${symbol} · ${plan_id} · earnings gate · reports Tue 08 Dec · 5 trading days` });
}
// And the verdict's "was" is the posture golden's last flip, the one its chart draws.
if (!day) {
  const ceiling = posture.charts.find((c) => c.id === "posture.ceiling")!;
  const flip = ceiling.markers[ceiling.markers.length - 1];
  const days = ceiling.series[0].t;
  today.verdict.change = `${today.verdict.change!.split(" · ")[0]} · was ${flip.from} until ${when(days[days.indexOf(flip.t) - 1])}`;
}

/** Sends /today on "open" and every 5 s after; with ?link, it closes. */
class FixtureSocket {
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  constructor() {
    const say = () => this.onmessage?.({ data: JSON.stringify(today) });
    setTimeout(say);
    if (!link) setInterval(say, q.has("gone") ? 1000 : 5000);
    else
      setTimeout(() => {
        up = false;
        this.onclose?.();
        const real = Date.now;
        if (link === "out") Date.now = () => real() + 61_000; // a minute on
      }, 500);
  }
  close() {}
}
window.WebSocket = FixtureSocket as unknown as typeof WebSocket;

await import("./main");

const place = Number(q.get("at"));
const until = (find: () => HTMLElement | null | undefined, then: (el: HTMLElement) => void, tries = 100) => {
  const el = find();
  if (el) then(el);
  else if (tries) setTimeout(() => until(find, then, tries - 1), 50);
};
if (place >= 1 && place <= 10)
  until(
    () => document.querySelector<HTMLElement>(".sidebar"),
    () => setTimeout(() => {
      // after the Shell's key listener is attached
      const mac = document.documentElement.dataset.os !== "windows";
      window.dispatchEvent(new KeyboardEvent("keydown", { key: String(place % 10), metaKey: mac, ctrlKey: !mac }));
      const open = `[aria-label$="your plan ${plan.plan!.id}"]`;
      // The scripted click counts as keyboard, so Plan detail's focused back link would show its ring.
      const blur = () => until(() => (document.activeElement?.matches(".kit-link") ? (document.activeElement as HTMLElement) : null), (b) => b.blur());
      if (place === 2 && q.get("plan") !== "none") until(() => document.querySelector<HTMLElement>(`.ticker.open${open}`), (b) => {
        b.click();
        blur();
        if (q.has("gone")) today.closest = today.closest.filter((r) => r.plan_id !== plan.plan!.id);
      });
      if (q.get("tab")) until(() => document.getElementById(`an-tab-${q.get("tab")}`), (b) => b.click());
    }, 100),
  );

const write = q.get("write");
if (write) {
  const { planSheet } = await import("./PlanSheet"); // late: it loads look.ts
  const set = (label: string, value: string) =>
    until(
      () => [...document.querySelectorAll("label")].find((l) => l.textContent === label)?.control,
      (el) => {
        Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value")!.set!.call(el, value); // React keeps its own setter
        el.dispatchEvent(new Event("input", { bubbles: true }));
      },
    );
  until(
    () => document.querySelector<HTMLElement>(".today h1"),
    () => {
      planSheet.open({ symbol: write });
      // Made up, around the made-up golden's last price.
      const last = [...(today.watch ?? []), ...today.closest].find((x) => x.symbol === write)?.price.value ?? 100;
      const at = (x: number) => fmt(last * x, "", 1);
      for (const [label, value] of [["Entry", at(0.98)], ["To (optional)", at(0.99)], ["Stop", at(0.95)], ["Target (optional)", at(1.06)], ["Why (optional)", "Retest of the breakout, with the market's posture behind it."]]) set(label, value);
    },
  );
}
