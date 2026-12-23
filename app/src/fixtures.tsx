/**
 * Dev only: `npx vite`, then /fixtures.html. The app on the synthetic contract goldens in
 * ./contracts, never live data or a real core (UI spec ruling 13); used for the README
 * screenshots. Not a Vite build input, so it never ships.
 *
 * ?at=<1-10> opens a sidebar place as ⌘1–9, ⌘0 do; with at=2 the row whose symbol matches the
 * plan fixture opens in Plan detail; ?tab=Me opens Analysis › Me; ?look=gauge|approach is the look.
 * ?day=first|starting is the first day, set up or still setting up. ?write=<symbol> opens Write a
 * plan with levels made up here. ?link=starting|held|out is a core that never answers, or goes away.
 */
import { mockIPC } from "@tauri-apps/api/mocks";
import { fmt, when } from "./kit/format";
import cold from "./contracts/health.cold.json";
import health from "./contracts/health.regular.json";
import market from "./contracts/analysis.market.regular.json";
import me from "./contracts/analysis.me.regular.json";
import plan from "./contracts/analysis.plan.regular.json";
import postureCold from "./contracts/analysis.posture.cold.json";
import posturePast from "./contracts/analysis.posture.past.json";
import posture from "./contracts/analysis.posture.regular.json";
import practice from "./contracts/practice.sessions.json";
import timemachine from "./contracts/analysis.timemachine.regular.json";
import first from "./contracts/today.firstday.json";
import starting from "./contracts/today.starting.json";
import regular from "./contracts/today.regular.json";
import type { TodayModel } from "./useToday";

const q = new URLSearchParams(location.search);
if (q.has("look")) localStorage.setItem("powerhouse.look", q.get("look")!); // look.ts reads it as it loads

// Headless captures never finish a view transition, so the shot would show the page before it.
if (navigator.userAgent.includes("Headless")) Object.assign(document, { startViewTransition: undefined });

const day = q.get("day");
const today = (day === "first" ? first : day === "starting" ? starting : regular) as TodayModel;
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

// The goldens come from separate core tests: with at=2 the plan's row in /today gets the plan
// golden's latest close, so Plan detail's last price sits on its chart. Today keeps its own.
if (q.get("at") === "2") {
  const closes = plan.charts[0].series[0].c;
  const last = closes[closes.length - 1];
  for (const row of today.closest)
    if (row.symbol === plan.plan.symbol) Object.assign(row.price, { value: last, text: fmt(last, "", 2) });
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
    if (!link) setInterval(say, 5000);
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
      const open = `[aria-label^="${plan.plan.symbol},"]`;
      // The scripted click counts as keyboard, so Plan detail's focused back link would show its ring.
      const blur = () => until(() => (document.activeElement?.matches(".kit-link") ? (document.activeElement as HTMLElement) : null), (b) => b.blur());
      if (place === 2) until(() => document.querySelector<HTMLElement>(`.ticker.open${open}`), (b) => (b.click(), blur()));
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
