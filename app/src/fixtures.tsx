/**
 * Dev only: `npx vite`, then /fixtures.html. The app on the synthetic contract goldens in
 * ./contracts, never live data or a real core (UI spec ruling 13); used for the README
 * screenshots. Not a Vite build input, so it never ships.
 *
 * ?at=<1-7, or 0> opens a place as ⌘1–7 and ⌘0 (Health) do; with at=2 the row whose symbol matches the
 * plan fixture opens in Plan detail; ?tab=Me opens Analysis › Me; ?look=gauge|approach is the look.
 * ?day=first|starting is the first day, set up or still setting up; eod is after the close, with its questions;
 * quiet is a day with nothing left to do, or with ?health=cold only the Connect moomoo card. ?write=<symbol> opens Write a
 * plan with levels made up here. ?link=starting|held|out is a core that never answers, or goes away.
 * ?plan=quiet|stale|blind|cold|fired is the plan at=2 opens, or short: the regular one upside down, or
 * year: the regular one after a year, with a rule check each morning; ?target=none takes its target off;
 * ?last=58640 moves its last close, past the stop or the target or into the zone; ?gate=1 blocks it;
 * ?gone=1 takes it off today's closest once it is open, so its price is the last on your record;
 * ?plan=none stays on the list.
 * ?health=loggedout|starved|cold is Health in that state, ?login has OpenD open at login; ?events adds made-up events to today's.
 * ?press=<name>, as often as needed, presses the buttons whose names start so, in turn: a sheet, a
 * practice replay (press=Resume), Settings. ?row=<n> focuses a list's nth row, so its record opens.
 * ?state=blind|cold|quiet|scored|stale is Analysis, both tabs, on that golden where there is one.
 * ?feed=stopped has OpenD signed out, so moomoo's prices stopped, until Open OpenD is pressed.
 * ?moved shows the line about what this version moved, as an owner from before it sees it.
 * Saves answer from memory and are gone on reload: a plan (its row joins today's closest), an alert
 * acknowledged, the end-of-day answers. Each drops what it settles from what next, down to "Nothing needs you".
 */
import { mockIPC } from "@tauri-apps/api/mocks";
import { fmt, when } from "./kit/format";
import cold from "./contracts/health.cold.json";
import loggedout from "./contracts/health.loggedout.json";
import health from "./contracts/health.regular.json";
import starved from "./contracts/health.starved.json";
import postureCold from "./contracts/analysis.posture.cold.json";
import posturePast from "./contracts/analysis.posture.past.json";
import posture from "./contracts/analysis.posture.regular.json";
import replay from "./contracts/practice.replay.json";
import practice from "./contracts/practice.sessions.json";
import timemachine from "./contracts/analysis.timemachine.regular.json";
import eod from "./contracts/today.eod.json";
import first from "./contracts/today.firstday.json";
import starting from "./contracts/today.starting.json";
import regular from "./contracts/today.regular.json";
import type { PlanFields } from "./core";
import type { Analysis } from "./kit/types";
import type { TodayModel } from "./useToday";

const q = new URLSearchParams(location.search);
if (q.has("look")) localStorage.setItem("powerhouse.look", q.get("look")!); // look.ts reads it as it loads
if (q.has("moved")) localStorage.removeItem("powerhouse.moved.seen");
else localStorage.setItem("powerhouse.moved.seen", "1");

// Headless captures never finish a view transition, so the shot would show the page before it.
if (navigator.userAgent.includes("Headless")) Object.assign(document, { startViewTransition: undefined });

const day = q.get("day");
const today = (day === "first" ? first : day === "starting" ? starting : day === "eod" ? eod : regular) as TodayModel;
const plan = planFixture(q.get("plan") ?? "regular", Number(q.get("last")));
const link = q.get("link");
/** Takes what a save settled out of today, and says so once nothing is left. */
const settle = (gone: (id: string) => boolean) => {
  today.needs_you = today.needs_you.filter((n) => !gone(n.id));
  today.next = today.next!.filter((n) => !gone(n.id));
  if (today.needs_you.length || today.blind.length) return;
  today.quiet_line = "Nothing needs you · all feeds checked 2s ago"; // render.py's words, both
  if (!today.next.length) today.next = [{ id: "calm", text: "Nothing needs you. This is a normal day." }];
};
const fresh = q.has("health"); // else Health has moomoo connected here, so there's no card to connect it
if (!day || day === "eod") settle((id) => !fresh && (id === "connect" || id === "setup"));
if (day === "quiet") settle((id) => !fresh || id !== "connect");
let signedOut = q.get("feed") === "stopped";
if (signedOut) {
  today.feeds.push({ feed: "moomoo", state: "blind", age: "11m", ring: 1 });
  today.blind = ["moomoo"];
  today.banner = "moomoo stopped: sign in to OpenD again · timing calls off"; // render.py's words
  const alerts = today.next!.filter((n) => n.id.startsWith("alert:"));
  const rest = today.next!.slice(alerts.length).filter((n) => n.id !== "calm");
  today.next = [...alerts, { id: "feed", text: "moomoo stopped: sign in to OpenD again." }, ...rest];
  today.quiet_line = null;
  for (const s of today.setup!.steps) Object.assign(s, s.id === "opend" ? { text: "OpenD is open but signed out.", action: "Sign in to OpenD." } : { state: "done", action: null });
}
let up = link !== "starting"; // false: the core doesn't answer

/** GET /journal, made up: every kind the core lists, in its words. */
const journal = {
  as_of: today.as_of,
  entries: [
    ["plan:P-14@1", "plan", "TSLA · P-14 · plan written", "plans.yaml", "35m"],
    ["event:31", "copy", "NVDA · P-12 · plan text copied", "you, in the app", "41m"],
    ["eod:22", "end of day", "Mon 30 Nov · How did you feel? Focused", "you, in the app", "17h"],
    ["eod:21", "end of day", "Mon 30 Nov · Why? The range held twice, so I waited for the third test before I did anything.", "you, in the app", "17h"],
    ["eod:20", "end of day", "Mon 30 Nov · did you enter AAPL? As planned", "you, in the app", "17h"],
    ["excursion:9", "MAE/MFE", "AAPL · P-9 · closed · MAE −0.40R · MFE +1.80R", "tape: finnhub", "18h"],
    ["fill:18", "fill", "AAPL · P-9 · exit 40 at 193.80 · Mon 30 Nov 15:12 ET · fees 1.00", "you, in the app", "18h"],
    ["fill:17", "correction", "AAPL · P-9 · entry 40 at 190.45 · Mon 30 Nov 10:08 ET · fees 1.00 · corrects fill:16", "you, in the app", "23h"],
    ["fill:16", "fill", "AAPL · P-9 · entry 40 at 190.54 · Mon 30 Nov 10:08 ET · fees 1.00", "you, via Telegram", "23h"],
    ["plan:P-12@2", "plan", "NVDA · P-12 · plan edited, version 2", "plans.yaml", "3d"],
    ["event:28", "skip", "MSFT · P-8 · skipped: earnings too close", "you, via Telegram", "3d"],
    ["plan:P-12@1", "plan", "NVDA · P-12 · plan written", "plans.yaml", "4d"],
    ["plan:P-11@1", "plan", "BTC-USD · P-11 · plan written", "plans.yaml", "4d"],
  ].map(([ref, kind, text, source, age]) => ({ ref, kind, text, source, age })),
};
/** GET /record/<ref>, made up: a fill as the journal keeps it. */
const record = {
  ref: "fill:18", source: "your journal", feed: "journal", as_of: "2026-11-30T20:12:00+00:00", received_ts: "2026-11-30T20:14:31+00:00",
  licence: { personal_ok: true, no_train: false, purge_on_cancel: false }, sha256: "9a1e5f2c7b40d8e36c12", note: null,
  payload: { plan_id: "P-9", kind: "exit", qty: 40, price: 193.8, fees: 1 },
};
if (q.has("events")) today.events = [{ at: "08:30", text: "US payrolls" }, { at: "14:00", text: "Fed minutes" }];
/** GET /replay/<sym>/<day>?until=: the golden's first bars, then a made-up walk to the clock that's asked for. */
const replayTo = (path: string) => {
  const [h, m] = (new URLSearchParams(path.split("?")[1]).get("until") ?? "09:30").split(":").map(Number);
  const open = Date.parse(replay.open);
  const bars = Array.from({ length: (h * 60 + m - 570) / 5 }, (_, i) => {
    const c = (k: number) => 102.9 + 4 * Math.sin((k - 5) / 9) + 0.6 * Math.sin((k - 5) * 1.7);
    const [o, cl] = [c(i - 1), c(i)];
    const at = (k: number) => new Date(open + k * 300_000).toISOString();
    return replay.bars[i] ?? { ...replay.bars[5], start: at(i), asof: at(i + 1), o, c: cl, h: Math.max(o, cl) + 0.3, l: Math.min(o, cl) - 0.3 };
  });
  return { ...replay, bars, until: new Date(open + bars.length * 300_000).toISOString(), time: `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`, opening_range: bars.length > 2 ? replay.opening_range : null };
};
const healths: Record<string, unknown> = { cold, loggedout, starved };

const goldens = import.meta.glob("./contracts/analysis.{market,me}.*.json", { eager: true, import: "default" });
const golden = (view: string) => goldens[`./contracts/analysis.${view}.${q.get("state")}.json`] ?? goldens[`./contracts/analysis.${view}.regular.json`];

const GET: [RegExp, unknown][] = [
  [/^\/analysis\/health$/, () => (signedOut ? loggedout : (healths[q.get("health") ?? (day === "starting" ? "cold" : "")] ?? health))],
  [/^\/journal$/, journal],
  [/^\/record\//, record],
  [/^\/replay\/[^/]+$/, { symbol: replay.symbol, days: ["2026-11-25", "2026-11-27", "2026-11-30"] }],
  [/^\/replay\//, replayTo],
  [/^\/analysis\/market$/, golden("market")],
  [/^\/analysis\/me$/, golden("me")],
  [/^\/analysis\/posture$/, day === "first" ? posturePast : day === "starting" ? postureCold : posture],
  [/^\/analysis\/plan\//, planOf],
  [/^\/analysis\/timemachine\//, timemachine],
  [/^\/practice$/, practice],
];

/** What a save does here, in memory. */
const saves: Record<string, (args: never) => unknown> = {
  opend_open: () => {
    signedOut = false;
    today.feeds = today.feeds.filter((f) => f.feed !== "moomoo").concat({ feed: "moomoo", state: "ok", age: "3s", ring: 0.1 });
    for (const s of today.setup!.steps) Object.assign(s, { state: "done", action: null });
    Object.assign(today, { blind: [], banner: null });
    settle((id) => id === "feed");
    return "";
  },
  plan_save: ({ id, symbol, entry, stop, target }: { id: string | null } & PlanFields) => {
    const [lo, hi] = [Math.min(...entry), Math.max(...entry)];
    const side = stop < lo ? "LONG" : "SHORT";
    const row = today.closest.find((r) => r.plan_id === id) ?? structuredClone(today.closest[0]);
    if (!today.closest.includes(row)) {
      Object.assign(row, { plan_id: "P-15", symbol, price: today.closest.find((r) => r.symbol === symbol)?.price ?? { ...row.price, value: null, text: "no price source", age: "never", ring: 1 } });
      today.closest = [...today.closest, row];
    }
    Object.assign(row, { side, stop, target, zone: { lo, hi }, entry: side === "SHORT" ? lo : hi });
    settle((id) => ["write", `plan:${row.plan_id}`, `gate:${row.plan_id}`].includes(id)); // as if its checks passed
    return row.plan_id;
  },
  risk_read: () => JSON.stringify({}),
  risk_save: () => undefined,
  core_ack: ({ id }: { id: number }) => settle((x) => x === `alert:${id}`),
  core_eod: () => settle((id) => id.startsWith("eod:")),
};

mockIPC(
  (cmd, args) => {
    if (cmd in saves) return saves[cmd](args as never);
    if (cmd === "core_link") return up ? ["fixture", 0] : Promise.reject("core not reachable");
    if (cmd === "tray_update") return null;
    if (cmd === "opend_status" && !q.has("day")) return JSON.stringify({ installed: true, path: null, version: "10.12", running: true, autostart: q.has("login") });
    if (cmd === "opend_autostart") return "";
    if (cmd === "core_get") {
      const path = (args as { path: string }).path;
      const hit = GET.find(([re]) => re.test(path));
      return hit ? JSON.stringify(typeof hit[1] === "function" ? hit[1](path) : hit[1]) : Promise.reject("no fixture for " + path);
    }
    return Promise.reject("fixtures only");
  },
  { shouldMockEvents: true },
);

function end<T>(xs?: T[] | null): T | undefined {
  return xs?.[xs.length - 1];
}

/** GET /analysis/plan/<id>: ?plan's golden for its own id; for a row of today's closest, the regular one
 *  with that row's name, levels and failed checks, its bars moved to fit between them. */
function planOf(path: string): Analysis {
  const id = path.split("/").pop()!;
  const row = id === plan.plan!.id ? undefined : today.closest.find((r) => r.plan_id === id);
  if (!row) return plan;
  const golden = planFixture("regular", 0);
  const a = JSON.parse(JSON.stringify(golden).split(golden.plan!.id).join(id).split(golden.plan!.symbol).join(row.symbol)) as Analysis;
  a.plan!.side = row.side;
  const at = (kind: string) => a.levels!.find((l) => l.kind === kind)!;
  const [zone, stop, target] = [at("entry_zone"), at("stop"), at("target")];
  const [from, to] = [stop.value!, row.target ? target.value! : zone.hi!];
  const by = ((row.target ?? row.entry) - row.stop) / (to - from); // below 0 for a short: the bars turn over
  const move = (v: number | null) => (v === null ? null : Math.round((row.stop + (v - from) * by) * 100) / 100);
  const s = a.charts![0].series[0];
  const [h, l] = by < 0 ? [s.l!, s.h!] : [s.h!, s.l!];
  Object.assign(s, { o: s.o!.map(move), c: s.c!.map(move), h: h.map(move), l: l.map(move) });
  const out = at("invalidation");
  Object.assign(out, { value: move(out.value!), text: undefined });
  Object.assign(zone, row.zone);
  stop.value = row.stop;
  if (row.target) target.value = row.target;
  else a.levels = a.levels!.filter((x) => x !== target);
  if (a.rail?.atr) a.rail.atr *= Math.abs(by);
  const failed = today.needs_you.find((n) => n.id === `gate:${id}`)?.failed;
  const reports = failed?.some((f) => f.startsWith("earnings"));
  const chart = a.charts![0];
  chart.markers = chart.markers!.filter((m) => m.kind !== "override" && (m.kind !== "earnings" || reports));
  for (const m of chart.markers) if (m.kind === "earnings") m.t = "2026-12-03"; // the day TSLA's check names
    else if (m.failed) Object.assign(m, failed ? { failed } : { label: "rule check, rules 3/3", failed: undefined });
  return a;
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
  if (name === "year") {
    const day = (i: number) => new Date(Date.parse("2026-12-01") - (364 - i) * 86_400_000).toISOString().slice(0, 10);
    const n = s.t!.length;
    const back = (k: number) => n - 1 - Math.min(k % (2 * n - 2), 2 * n - 2 - (k % (2 * n - 2))); // the bars there and back, so no day jumps
    for (const k of ["o", "h", "l", "c", "v", "flag", "asof", "srcs", "refs"] as const) if (Array.isArray(s[k])) Object.assign(s, { [k]: Array.from({ length: 365 }, (_, i) => (s[k] as unknown[])[back(364 - i)]) });
    s.t = Array.from({ length: 365 }, (_, i) => day(i));
    a.plan!.expires = "2027-02-19";
    const markers = a.charts![0].markers!;
    const check = markers.find((m) => m.label === "rule check, rules 3/3")!;
    markers.push(...Array.from({ length: 45 }, (_, i) => ({ ...check, t: `${day(317 + i)}T13:30:00+00:00`, ref: `J-${100 + i}` })));
    markers.sort((p, q) => Date.parse(String(p.t)) - Date.parse(String(q.t)));
  }
  if (q.get("target") === "none") a.levels = a.levels!.filter((l) => l.kind !== "target");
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
if (!day || day === "quiet") {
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
if (q.has("at") && place >= 0 && place <= 7)
  until(
    () => document.querySelector<HTMLElement>(".sidebar"),
    () => setTimeout(() => {
      // after the Shell's key listener is attached
      const mac = document.documentElement.dataset.os !== "windows";
      window.dispatchEvent(new KeyboardEvent("keydown", { key: String(place), metaKey: mac, ctrlKey: !mac }));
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

// One at a time, each once the one before has shown its button.
const byName = (name: string) => [...document.querySelectorAll<HTMLElement>("button")].reverse().find((b) => (b.getAttribute("aria-label") ?? b.textContent)!.startsWith(name));
const press = ([name, ...rest]: string[]) => name && until(() => byName(name), (b) => (b.click(), setTimeout(() => press(rest), 100)));
setTimeout(() => {
  press(q.getAll("press"));
  if (q.has("row")) until(() => document.querySelectorAll<HTMLElement>(".content [data-item]")[Number(q.get("row")) - 1], (el) => el.focus());
}, 600);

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
