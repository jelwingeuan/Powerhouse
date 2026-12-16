import { useEffect, useId, useLayoutEffect, useRef, useState, ViewTransition, type ReactNode } from "react";
import { Button, Group, Meter } from "react-aria-components";
import { ack, installService, rate, serviceStale } from "./core";
import { ConnectMoomoo } from "./ConnectMoomoo";
import { firstOpen, MORPH, planName, reduced, spring, useReducedMotion, useVisible } from "./motion";
import { dir as arrow, fmt, spoken } from "./kit/format";
import { Ring } from "./kit/Ring";
import { PostureBand } from "./PostureBand";
import { EodSheet } from "./Sheets";
import { NOT_INSTALLED, useCoreReason, type Price, type Rating, type TodayModel } from "./useToday";

export { Ring, spoken };
export const DISCLAIMER = "Analysis and education, not financial advice.";
const RAIL_CELLS = 16;
const GLYPH: Record<string, string> = { "◉": "P0", "✕": "gate failed", "!": "attention" };

/** stop ├──▒▒●──┤ target: the entry band and the live dot, the same on every surface. */
export function railText(rail: { pos: number | null; entry_lo: number; entry_hi: number }): string {
  const cell = (x: number) => Math.min(RAIL_CELLS - 1, Math.max(0, Math.floor(x * RAIL_CELLS)));
  const lo = cell(rail.entry_lo);
  const hi = Math.max(lo, cell(rail.entry_hi - 1e-9));
  const dot = rail.pos === null ? -1 : cell(rail.pos);
  let line = "";
  for (let i = 0; i < RAIL_CELLS; i++) line += i === dot ? "●" : i >= lo && i <= hi ? "▒" : "─";
  return `├${line}┤`;
}

function Rail({ plan }: { plan: TodayModel["closest"][number] }) {
  const { rail, stop, entry, target } = plan;
  const [before, after] = railText(rail).split("●");
  return (
    <Meter
      className="rail"
      value={(rail.pos ?? 0) * 100}
      aria-label={`${plan.symbol} rail`}
      valueLabel={`${rail.pos === null ? "no position" : `${fmt(rail.pos * 100, "pct", 0)} of the way from stop to target`}, stop ${stop}, entry ${entry}, target ${target ?? "none"}`}
    >
      <span aria-hidden="true">
        {before}
        {after !== undefined && <span className="dot">●</span>}
        {after}
      </span>
    </Meter>
  );
}

/** A number with its ring, read as one element: value, source and age. */
function Quote({ symbol, price }: { symbol: string; price: Price }) {
  const live = price.value !== null && !price.stale && !price.blind;
  const age = /^\d+[smhd]$/.test(price.age) ? `${spoken(price.age)} old` : price.age; // or "close · Fri"
  const name = live
    ? `${symbol} last ${price.text}, ${price.source}, ${age}`
    : `${symbol} price ${spoken(price.text.replace(/^—\s*/, ""))}, not shown, ${price.source}`;
  return (
    <Group className="quote" aria-label={name}>
      <span className={`num${live ? "" : " blank"}`}>{price.text}</span>
      <span className="meta">{price.source}</span>
      <Ring fill={price.ring} blind={price.blind} />
      <span className={`meta age${live && price.ring > 0.5 ? " ageing" : ""}`}>{price.blind ? "" : price.age}</span>
    </Group>
  );
}

function Section({ label, aside, children }: { label: string; aside?: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="label">
        {label}
        {aside && <span className="aside">{aside}</span>}
      </h2>
      {children}
    </section>
  );
}

/** The manual way, for when the button's way fails. */
const MAC_INSTALL = "sudo /Applications/Powerhouse.app/Contents/MacOS/ph install";
const WIN_INSTALL = '"C:\\Program Files\\Powerhouse\\ph.exe" install';

/** No data folder: the service was never set up, which is not an outage. The button asks for admin rights. */
function NotInstalled() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const win = document.documentElement.dataset.os === "windows";
  const run = () => {
    setBusy(true);
    setError(null);
    installService()
      .catch((e) => setError(String(e)))
      .finally(() => setBusy(false));
  };
  return (
    <div className="banner hatch">
      <p role="status">{"◌ Not installed · Powerhouse's background service isn't set up on this computer."}</p>
      <Button className="action" isDisabled={busy} onPress={run}>
        {busy ? "Installing… (first time takes a few minutes)" : "Install service…"}
      </Button>
      {error && (
        <p role="alert">
          Not installed: {error}. Or run <code className="cmd">{win ? WIN_INSTALL : MAC_INSTALL}</code>{" "}
          {win ? "in a terminal opened as administrator." : "in Terminal."}
        </p>
      )}
    </div>
  );
}

/** The service is another version than the app: one admin prompt updates it. The core goes away
 *  while it restarts, so this stands in for the blind line until the update ends. */
function StaleService({ busy, error, onUpdate }: { busy: boolean; error: string | null; onUpdate: () => void }) {
  const win = document.documentElement.dataset.os === "windows";
  return (
    <div className="banner hatch">
      <p role="status">
        {busy
          ? "◌ Updating the background service · Today comes back when it restarts"
          : "◌ Background service out of date · it's another version than this app, so new features may not work"}
      </p>
      <Button className="action" isDisabled={busy} onPress={onUpdate}>
        {busy ? "Updating… (up to a few minutes)" : "Update service…"}
      </Button>
      {error && (
        <p role="alert">
          Not updated: {error}. Or run <code className="cmd">{win ? WIN_INSTALL : MAC_INSTALL}</code>{" "}
          {win ? "in a terminal opened as administrator." : "in Terminal."}
        </p>
      )}
    </div>
  );
}

/** Whether the service needs updating, read again whenever the core comes or goes, and the update. */
function useStaleService(reachable: boolean) {
  const [stale, setStale] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const check = () => serviceStale().then((s) => setStale(s === true), () => {});
  useEffect(() => void check(), [reachable]);
  const onUpdate = () => {
    setBusy(true);
    setError(null);
    installService()
      .catch((e) => setError(String(e)))
      .then(check)
      .finally(() => setBusy(false));
  };
  return { stale, busy, error, onUpdate };
}

/** The core's one line, the same as the tray's; its ages are coarse, so it isn't re-announced every second. */
export function BlindBanner({ model, install = true }: { model: TodayModel | null; install?: boolean }) {
  const reason = useCoreReason();
  if (model && !model.banner) return null;
  if (!model && reason === NOT_INSTALLED) {
    // The flyout can't run the install (main window only): it points there instead.
    return install ? <NotInstalled /> : <p className="banner hatch" role="status">◌ Not installed · open Powerhouse to set it up</p>;
  }
  return (
    <p className="banner hatch" role="status">
      ◌ {model ? model.banner : "Blind · core not reachable"}
    </p>
  );
}

/** The sentence as words, so a flip can dissolve them one by one; its text stays the sentence. */
const words = (text: string) => text.split(" ").map((w, i, all) => <span key={i}>{i < all.length - 1 ? `${w} ` : w}</span>);
/** "Net exposure up to 60% · …": the ceiling, for the delta glyph's direction. */
const ceiling = (change: string | null) => Number(/up to (\d+)%/.exec(change ?? "")?.[1] ?? NaN);
export const FLIP_MS = 300;
/** The last flip this session: "was: …" stays until the app quits. */
let flipped: { was: string; dir: number } | null = null;

/**
 * The verdict. A posture flip is the one orchestrated moment: inside 300 ms the old sentence
 * dissolves word by word into the new one and the delta glyph slides in from the side the
 * ceiling moved toward; "was: …" stays for the session. The words are in the DOM at once,
 * and the numbers snap. Reduce Motion gets a plain 300 ms fade.
 */
export function Verdict({ verdict }: { verdict: TodayModel["verdict"] }) {
  const meta = [verdict.record, verdict.rule, verdict.inputs].filter(Boolean).join(" · ");
  const last = useRef(verdict);
  const [ghost, setGhost] = useState<string | null>(null);
  const h1 = useRef<HTMLHeadingElement>(null);
  const old = useRef<HTMLParagraphElement>(null);
  const glyph = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const before = last.current;
    last.current = verdict;
    if (before.text === verdict.text) return;
    flipped = { was: before.text.replace(/\.$/, ""), dir: Math.sign(ceiling(verdict.change) - ceiling(before.change)) || 0 };
    setGhost(before.text);
  }, [verdict]);
  useLayoutEffect(() => {
    if (!ghost) return;
    const fade = (el: Element | null | undefined, from: number, o: KeyframeAnimationOptions) =>
      el?.animate?.([{ opacity: from }, { opacity: 1 - from }], { fill: "both", ...o });
    if (reduced()) {
      fade(old.current, 1, { duration: FLIP_MS });
      fade(h1.current, 0, { duration: FLIP_MS });
      fade(glyph.current, 0, { duration: FLIP_MS });
    } else {
      // Old words leave from 0 to 250 ms, new ones arrive from 60 to 300 ms.
      [...(old.current?.children ?? [])].forEach((w, i) => fade(w, 1, { duration: 150, delay: Math.min(i * 25, 100), easing: "ease-out" }));
      [...(h1.current?.children ?? [])].forEach((w, i) => fade(w, 0, { duration: 160, delay: Math.min(60 + i * 30, 140), easing: "ease-out" }));
      const dy = (flipped?.dir ?? 0) > 0 ? 6 : -6; // up: from below
      glyph.current?.animate?.([{ opacity: 0, transform: `translateY(${dy}px)` }, { opacity: 1, transform: "none" }], {
        duration: 240,
        delay: 60,
        easing: spring(),
        fill: "both",
      });
    }
    const t = setTimeout(() => setGhost(null), FLIP_MS);
    return () => clearTimeout(t);
  }, [ghost]);
  const dir = flipped?.dir ?? 0;
  return (
    <header className="verdict">
      <h1 ref={h1}>{words(verdict.text)}</h1>
      {ghost && (
        <p className="ghost" ref={old} aria-hidden="true">
          {words(ghost)}
        </p>
      )}
      {(verdict.change || flipped) && (
        <p>
          {flipped && dir !== 0 && (
            <span className="delta" ref={glyph} role="img" aria-label={dir > 0 ? "up" : "down"}>
              {arrow(dir)}{" "}
            </span>
          )}
          {verdict.change}
          {flipped && !verdict.change?.includes(" · was ") && <span className="meta">{`${verdict.change ? " · " : ""}was: ${flipped.was}`}</span>}
        </p>
      )}
      <p className="meta">
        {meta}
        {verdict.age && (
          <>
            {" · "}
            <span aria-hidden="true">◔ </span>
            {verdict.age}
          </>
        )}
      </p>
    </header>
  );
}

/** Clears the alert through the core; the row goes with the next push. A failure says why. */
export function AckButton({ id, describedBy }: { id: string; describedBy?: string }) {
  const [busy, setBusy] = useState(false);
  const [why, setWhy] = useState<string | null>(null);
  const press = async () => {
    setBusy(true);
    setWhy(null);
    try {
      await ack(id);
    } catch (e) {
      setWhy(`Not acknowledged: ${e}`);
      setBusy(false);
    }
  };
  return (
    <>
      <Button className="action" isPending={busy} aria-describedby={describedBy} onPress={press}>
        Acknowledge
      </Button>
      {why && (
        <span className="meta why" role="alert">
          {why}
        </span>
      )}
    </>
  );
}

/** Useful or Noise on a P1 or P2 alert, through the core; the pressed one is your rating. A failure says why. */
export function RateButtons({ id, rating, describedBy }: { id: string; rating: Rating | null; describedBy?: string }) {
  const [mine, setMine] = useState<Rating | null>(rating);
  const [why, setWhy] = useState<string | null>(null);
  const press = async (r: Rating) => {
    setWhy(null);
    try {
      await rate(id, r);
      setMine(r);
    } catch (e) {
      setWhy(`Not rated: ${e}`);
    }
  };
  return (
    <span className="rate" role="group" aria-label="Rate this alert" aria-describedby={describedBy}>
      {(["useful", "noise"] as const).map((r) => (
        <Button key={r} className="action" aria-pressed={mine === r} onPress={() => press(r)}>
          {r === "useful" ? "Useful" : "Noise"}
        </Button>
      ))}
      {why && (
        <span className="meta why" role="alert">
          {why}
        </span>
      )}
    </span>
  );
}

export function AlertRow({ n }: { n: TodayModel["needs_you"][number] }) {
  const tid = useId(); // names which alert its Acknowledge clears
  return (
    <li className="row alert" data-item tabIndex={-1}>
      <span className={n.glyph === "!" ? "glyph" : "glyph critical"} role="img" aria-label={GLYPH[n.glyph]}>
        {n.glyph}
      </span>
      <span className="text" id={tid}>{n.text}</span>
      <span className="meta">{`${n.source} · ${n.age} · ${n.row}`}</span>
      {n.ack && <AckButton id={n.id} describedBy={tid} />}
      {n.rating !== undefined && <RateButtons id={n.id} rating={n.rating} describedBy={tid} />}
      {n.sheet && <EodButton n={n} describedBy={tid} />}
    </li>
  );
}

/** The end-of-day row opens its sheet; the row goes once the core has the answers. */
function EodButton({ n, describedBy }: { n: TodayModel["needs_you"][number]; describedBy: string }) {
  const [open, setOpen] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  return (
    <>
      <Button className="action" aria-describedby={describedBy} onPress={() => setOpen(true)}>
        Answer…
      </Button>
      {said && (
        <span className="meta" role="status">
          {said}
        </span>
      )}
      {open && (
        <EodSheet
          row={n}
          onClose={() => setOpen(false)}
          onDone={(s) => {
            setOpen(false);
            setSaid(s);
          }}
        />
      )}
    </>
  );
}

export function NeedsYou({ items }: { items: TodayModel["needs_you"] }) {
  if (!items.length) return null;
  return (
    <Section label={`Needs you · ${items.length}`}>
      <ul>
        {items.map((n) => (
          <AlertRow key={n.id} n={n} />
        ))}
      </ul>
    </Section>
  );
}

/** Since you last looked: unread rows keep the marker, which fades out once you're caught up. */
export function SinceLastLooked({ since }: { since: TodayModel["since"] }) {
  if (!since.items.length) return null;
  return (
    <Section label={`Since you last looked · ${since.items.length}`} aside={since.caught_up ? undefined : "unread"}>
      <ul>
        {since.items.map((s) => (
          <SinceRow key={s.id} s={s} read={since.caught_up} />
        ))}
      </ul>
      {since.caught_up && <p className="meta">You're caught up.</p>}
    </Section>
  );
}

function SinceRow({ s, read }: { s: TodayModel["since"]["items"][number]; read: boolean }) {
  const tid = useId();
  return (
    <li className="row" data-item tabIndex={-1}>
      <span className={`unread${read ? " read" : ""}`} aria-hidden="true">
        ●
      </span>
      <span className="text" id={tid}>
        {s.text}
      </span>
      {s.rating !== undefined && <RateButtons id={s.id} rating={s.rating} describedBy={tid} />}
    </li>
  );
}

/** A plan's row; with onOpen its ticker opens Plan detail, where it becomes the header. */
export function PlanRow({ plan: p, onOpen }: { plan: TodayModel["closest"][number]; onOpen?: (keyboard: boolean) => void }) {
  return (
    <li className={`row plan${p.price.blind ? " hatch" : ""}`} data-item tabIndex={-1}>
      {onOpen ? (
        <ViewTransition name={planName(p.plan_id)} share={MORPH} default="none">
          <Button className="ticker open" onPress={(e) => onOpen(e.pointerType === "keyboard")} aria-label={`${p.symbol}, open your plan ${p.plan_id}`}>
            {p.symbol}
          </Button>
        </ViewTransition>
      ) : (
        <span className="ticker">{p.symbol}</span>
      )}
      <span className="meta side">{p.side}</span>
      <Rail plan={p} />
      <Quote symbol={p.symbol} price={p.price} />
    </li>
  );
}

export function ClosestToTrigger({ plans, onPlan }: { plans: TodayModel["closest"]; onPlan?: (id: string, keyboard: boolean) => void }) {
  if (!plans.length) return null;
  // In the core's order: by distance, never confidence.
  return (
    <Section label="Closest to trigger" aside="stop ├ entry ▒ ┤ target">
      <ul>
        {plans.map((p) => (
          <PlanRow key={p.plan_id} plan={p} onOpen={onPlan && ((keyboard) => onPlan(p.plan_id, keyboard))} />
        ))}
      </ul>
    </Section>
  );
}

export function Events({ events }: { events: TodayModel["events"] }) {
  if (!events.length) return null;
  return (
    <Section label="Today">
      <ul>
        {events.map((e) => (
          <li key={`${e.at} ${e.text}`} className="row">
            <span className="time">{e.at}</span>
            <span className="text">{e.text}</span>
          </li>
        ))}
      </ul>
    </Section>
  );
}

export function Disclaimer() {
  return <p className="meta disclaimer">{DISCLAIMER}</p>;
}

/** Nothing needs you and no feed is blind: the only state the quiet-day drawing shows in. */
export const quietDay = (m: TodayModel) =>
  !!m.quiet_line && !m.needs_you.length && !m.blind.length && !m.banner && m.feeds.every((f) => f.state !== "blind");

const QUIET_FPS = 12;

/**
 * The quiet-day drawing: slow, low-contrast dots that breathe in a travelling swell, beside
 * (never behind) the "all feeds checked" line. At most 12 frames a second, paused while the
 * window is hidden, gone when the day stops being quiet, off under Reduce Motion.
 */
function QuietField() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current;
    const ctx = cv?.getContext?.("2d");
    if (!cv || !ctx) return;
    const dpr = Math.min(2, devicePixelRatio || 1);
    const [W, H] = [cv.clientWidth, cv.clientHeight];
    cv.width = W * dpr;
    cv.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = getComputedStyle(cv).color;
    const [cols, rows] = [Math.floor(W / 8), Math.floor(H / 8)];
    let raf = 0;
    let timer: ReturnType<typeof setTimeout>;
    const draw = (ms: number) => {
      const t = ms / 1000;
      ctx.clearRect(0, 0, W, H);
      for (let i = 0; i < cols; i++)
        for (let j = 0; j < rows; j++) {
          const swell = Math.sin(i * 0.42 - t * 0.35 + Math.sin(j * 1.3 + t * 0.11) * 1.6);
          ctx.globalAlpha = 0.1 + 0.08 * swell;
          ctx.beginPath();
          ctx.arc(4 + i * 8, 4 + j * 8, 1.1 + 0.5 * swell, 0, 2 * Math.PI);
          ctx.fill();
        }
      timer = setTimeout(() => (raf = requestAnimationFrame(draw)), 1000 / QUIET_FPS);
    };
    raf = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(raf);
      clearTimeout(timer);
    };
  }, []);
  return <canvas ref={ref} className="calm" aria-hidden="true" />;
}

/** Today's sections reveal in a stagger the first time it opens each New York day. */
function useFirstOpen(ready: boolean) {
  const [on, set] = useState(false);
  useLayoutEffect(() => {
    if (ready && firstOpen()) set(true);
  }, [ready]);
  useEffect(() => {
    if (!on) return;
    const t = setTimeout(() => set(false), 400);
    return () => clearTimeout(t);
  }, [on]);
  return on;
}

export function Today({ model, onPlan }: { model: TodayModel | null; onPlan?: (id: string, keyboard: boolean) => void }) {
  // The newest P0, without its age, so the alert speaks only when a new one arrives.
  const p0 = model?.needs_you.find((n) => n.glyph === "◉");
  const reveal = useFirstOpen(model !== null);
  const still = useReducedMotion();
  const visible = useVisible();
  const { stale, ...service } = useStaleService(model !== null);
  return (
    <main className={`today${reveal ? " reveal" : ""}`}>
      {model && model.mode.label !== "RUN" && (
        <p className="mode">
          <span aria-hidden="true">{model.mode.label === "FULL_STOP" ? "■ " : "‖ "}</span>
          {model.mode.words}
        </p>
      )}
      {stale && <StaleService {...service} />}
      {!(stale && service.busy) && <BlindBanner model={model} />}
      {model && (
        <>
          <p role="alert" className="sr-only">
            {p0 ? `P0 · ${p0.text}` : ""}
          </p>
          <Verdict verdict={model.verdict} />
          <PostureBand today={model} />
          <NeedsYou items={model.needs_you} />
          {!stale && <ConnectMoomoo />}
          {model.quiet_line && (
            <div className="quiet">
              <p>{model.quiet_line}</p>
              {quietDay(model) && !still && visible && <QuietField />}
            </div>
          )}
          <SinceLastLooked since={model.since} />
          <ClosestToTrigger plans={model.closest} onPlan={onPlan} />
          <Events events={model.events} />
        </>
      )}
      <Disclaimer />
    </main>
  );
}
