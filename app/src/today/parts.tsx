import { createContext, Fragment, useContext, useEffect, useId, useLayoutEffect, useRef, useState, ViewTransition, type Dispatch, type ReactNode, type SetStateAction } from "react";
import { Button, Group, Meter } from "react-aria-components";
import { ack, rate } from "../core";
import { Icon } from "../kit/Icon";
import { dir as arrow, fmt, spoken } from "../kit/format";
import { read } from "../kit/railmath";
import { Ring } from "../kit/Ring";
import { MORPH, planName, reduced, spring, useReducedMotion, useVisible } from "../motion";
import { planSheet } from "../PlanSheet";
import { settings } from "../Settings";
import type { NextItem, Price, Rating, TodayModel } from "../useToday";
import { cap, needOf, quietDay, type Need, type Seen } from "./words";

/**
 * Today's pieces, the same in both looks: what they say, do and announce. A layout
 * (TodayGauge, TodayApproach) only arranges them.
 */

type Plan = TodayModel["closest"][number];
/** Opens a plan; `keyboard` skips the morph. */
export type OpenPlan = (id: string, keyboard: boolean) => void;

/** What Today.tsx hands a layout, which returns the children of <main class="today today-…">. */
export type LayoutProps = {
  model: TodayModel;
  onPlan?: OpenPlan;
  /** The mode line, the stale-service banner, what next and the service's line: first, and never hidden. */
  status: ReactNode;
  /** The Connect moomoo card, or what is still being set up; nothing while neither is wanted. */
  connect: ReactNode;
  /** The id of what next: that line has the button, so its row below has none. */
  next?: string;
  /** The closest plans as a table: kept here, so a change of look keeps it. */
  table: boolean;
  setTable: (on: boolean) => void;
};

export const DISCLAIMER = "Analysis and education, not financial advice.";
export function Disclaimer() {
  return <p className="meta disclaimer">{DISCLAIMER}</p>;
}

/** Parts with a middle dot between them, in .sep so a look can use space instead. */
const dotted = (parts: ReactNode[], lead = false) =>
  parts.filter(Boolean).map((p, i) => (
    <Fragment key={i}>
      {(i > 0 || lead) && <span className="sep"> · </span>}
      <span>{p}</span>
    </Fragment>
  ));

/** A section with its title, its count, quiet words after it, and an action at the end of that line. */
export function Section({ title, count, sub, action, className, children }: { title: string; count?: number; sub?: string; action?: ReactNode; className?: string; children: ReactNode }) {
  const id = useId();
  return (
    <section className={className} aria-labelledby={id}>
      <div className="section-head">
        <h2 className="section-title">
          <span id={id}>{title}</span>
          {count !== undefined && <span className="n">{count}</span>}
          {sub && <span className="sub">{sub}</span>}
        </h2>
        {action}
      </div>
      {children}
    </section>
  );
}

const sayId = (id: string) => `say-${id}`;

/** A needs-you or since row: J and K stop on it. It holds the core's whole sentence, unseen,
 *  which its buttons point to, so a screen reader hears which row each one is for. */
export function Item({ of, className, children }: { of: Need | Seen; className?: string; children: ReactNode }) {
  return (
    <li className={className} data-item data-id={of.id} data-kind={"kind" in of ? of.kind : undefined} tabIndex={-1}>
      {children}
      <span id={sayId(of.id)} hidden>
        {of.text}
      </span>
    </li>
  );
}

/** The row's icon, named by what it means: P0, gate failed or attention. Red only for the first two (.critical). */
export function Mark({ of }: { of: Need }) {
  return (
    <span className={`mark${of.critical ? " critical" : ""}`} role="img" aria-label={of.label}>
      <Icon name={of.icon} />
    </span>
  );
}

/** Source and age, always in view; the record's id is read aloud, and seen while Option is held. */
export function Source({ of }: { of: Need | Seen }) {
  return (
    <span className="src meta">
      <span>{of.source}</span> <span className="age">{of.age}</span>
      {"row" in of && <span className="rec"> {of.row}</span>}
    </span>
  );
}

/** What a needs-you row asks for: Acknowledge, Answer…, Open Settings or Open plan. One button, then its error if it fails. */
export function NeedAction({ of, onPlan, primary }: { of: Need; onPlan?: OpenPlan; primary?: boolean }) {
  const say = sayId(of.id);
  const look = `action${primary ? " primary" : ""}`;
  if (of.ack) return <AckButton id={of.id} describedBy={say} look={look} />;
  if (of.sheet) return <EodButton id={of.id} describedBy={say} look={look} />;
  if (of.kind === "gate" && /\bin Settings\b/.test(of.what))
    return (
      <Button className={look} aria-describedby={say} onPress={settings.open}>
        Open Settings
      </Button>
    );
  if (of.plan && onPlan)
    return (
      <Button className={look} aria-describedby={say} onPress={(e) => onPlan(of.plan!, e.pointerType === "keyboard")}>
        Open plan
      </Button>
    );
  return null;
}

/** What to do now: the core's sentence and its one button, or that nothing needs you. A stopped feed's line is
 *  the banner (ServiceLine), so nothing more is drawn for it. */
export function NextUp({ item, model, onPlan }: { item: NextItem; model: TodayModel; onPlan?: OpenPlan }) {
  const text = useId();
  if (item.id === "feed") return null;
  const calm = item.id === "calm";
  const row = model.needs_you.find((n) => n.id === item.id);
  const plan = /^plan:(.+)/.exec(item.id)?.[1];
  const checked = calm && cap(model.quiet_line?.split(" · ").slice(1).join(" · ") ?? "");
  return (
    <section className="next-up" data-id={item.id} aria-label="What next" tabIndex={-1}>
      {!calm && <span className="tag">Next</span>}
      <b id={text}>{item.text}</b>{" "}
      {row && <NeedAction of={needOf(row)} onPlan={onPlan} primary />}
      {plan && onPlan && (
        <Button className="action primary" aria-describedby={text} onPress={(e) => onPlan(plan, e.pointerType === "keyboard")}>
          Open plan
        </Button>
      )}
      {item.id === "write" && <WritePlan primary />}
      {checked && <span className="tag">{checked}</span>}
      {calm && <QuietDrawing model={model} />}
    </section>
  );
}

/** Useful and Noise, on the rows the core lets you rate; nothing on the others. */
export function Rate({ of }: { of: Need | Seen }) {
  return of.rating === undefined ? null : <RateButtons id={of.id} rating={of.rating} describedBy={sayId(of.id)} />;
}

/** Since you last looked: the marker of an unread row, which fades out once you're caught up. */
export const Unread = ({ read }: { read: boolean }) => (
  <span className={`unread${read ? " read" : ""}`} aria-hidden="true">
    ●
  </span>
);

/** A closest row; the rail inside it reads the plan out. */
export function PlanItem({ plan, className, children }: { plan: Plan; className?: string; children: ReactNode }) {
  return (
    <li className={className} data-item data-plan={plan.plan_id} tabIndex={-1}>
      {children}
    </li>
  );
}

/** A plan's ticker; with onOpen it opens Plan detail, where it becomes the header. */
export function PlanLink({ plan: p, onOpen }: { plan: Plan; onOpen?: (keyboard: boolean) => void }) {
  if (!onOpen) return <span className="ticker">{p.symbol}</span>;
  return (
    <ViewTransition name={planName(p.plan_id)} share={MORPH} default="none">
      <Button className="ticker open" onPress={(e) => onOpen(e.pointerType === "keyboard")} aria-label={`${p.symbol}, open your plan ${p.plan_id}`}>
        {p.symbol}
      </Button>
    </ViewTransition>
  );
}

export const Blocked = () => (
  <span className="blocked">
    <Icon name="circle-x" />
    Blocked
  </span>
);

/** Shows the closest plans as a table, and back; nothing when there are none. */
export const TableButton = ({ model, on, set }: { model: TodayModel; on: boolean; set: (on: boolean) => void }) => {
  const text = on ? "Show as chart" : "Show as table";
  return model.closest.length ? (
    <Button className="kit-link" aria-label={`${text}, closest plans`} onPress={() => set(!on)}>
      {text}
    </Button>
  ) : null;
};
/** Opens the sheet you write a plan in, for `symbol` when it's on that name's row. */
export const WritePlan = ({ symbol, primary }: { symbol?: string; primary?: boolean }) => (
  <Button className={`action write${primary ? " primary" : ""}`} aria-label={symbol && `Write a plan for ${symbol}`} onPress={() => planSheet.open({ symbol })}>
    Write a plan
  </Button>
);

/** In place of the closest plans: none is a fact, not a failed read, and the next step is yours. */
export function NoPlans({ model, next }: { model: TodayModel; next?: string }) {
  const first = model.setup?.steps.some((s) => s.id === "plan" && s.state !== "done");
  return (
    <div className="no-plans" data-id="write">
      <p>
        <b>{first ? "Write your first plan." : "No plans waiting."}</b> Your entry, stop and target show here against the live price.
      </p>
      {next !== "write" && <WritePlan primary />}
    </div>
  );
}

/** The names you follow that no plan covers: last price, change, source and age, and a plan one press away. */
export function Watchlist({ names }: { names: TodayModel["watch"] }) {
  if (!names?.length) return null;
  const of = names.find((w) => w.change)?.change?.of;
  return (
    <Section title="Your watchlist" count={names.length} sub={of && `Change is from the ${of}.`} className="watchlist">
      <ul className="rows">
        {names.map(({ symbol, name, price: p, change }) => (
          <li key={symbol} className="watch" data-item data-watch={symbol} tabIndex={-1}>
            <div className="who">
              <b className="ticker">{symbol}</b>
              {name && <p title={name}>{name}</p>}
            </div>
            <b className={`price${p.value !== null ? "" : p.stale || p.blind ? " none hatch" : " none"}`}>{p.value !== null ? p.text : p.stale ? "Stale price" : p.text[0].toUpperCase() + p.text.slice(1)}</b>
            <span className={`move${!change || !change.value ? "" : change.value > 0 ? " up" : " down"}`}>{change?.text}</span>
            <span className="from meta">
              {p.source} {p.age !== "never" && <><Ring fill={p.ring} blind={p.blind} /> {p.age}</>}
            </span>
            <WritePlan symbol={symbol} />
          </li>
        ))}
      </ul>
    </Section>
  );
}

/** The closest plans as a table: every number on the rails, with its source and age. */
export function PlansTable({ plans }: { plans: Plan[] }) {
  return (
    <table className="kit-table" aria-label="Closest to trigger">
      <thead>
        <tr>
          {["Symbol", "Plan", "Side", "Stop", "Entry", "Target", "Price", "Distance", "Source", "Age"].map((h) => (
            <th key={h} scope="col" className={/Stop|Entry|Target|Price/.test(h) ? "num" : undefined}>
              {h}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {plans.map((p) => {
          const r = read(p);
          return (
            <tr key={p.plan_id}>
              <th scope="row">{p.symbol}</th>
              <td>{p.plan_id}</td>
              <td>{r.side}</td>
              <td className="num">{r.stopText}</td>
              <td className="num">{r.entryText}</td>
              <td className="num">{r.targetText ?? "none"}</td>
              <td className="num">{r.price}</td>
              <td>{[r.distance, r.detail].filter(Boolean).join(", ")}</td>
              <td>{p.price.source}</td>
              <td>{p.price.age}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** Today's events, with their times. */
export function EventList({ events }: { events: TodayModel["events"] }) {
  return (
    <ul>
      {events.map((e) => (
        <li key={`${e.at} ${e.text}`} className="row">
          <span className="time">{e.at}</span>
          <span className="text">{e.text}</span>
        </li>
      ))}
    </ul>
  );
}

/** The quiet day's one line, from a service too old to say what next, and its drawing. */
export function Quiet({ model }: { model: TodayModel }) {
  if (!model.quiet_line || model.next) return null;
  return (
    <div className="quiet">
      <p>{model.quiet_line}</p>
      <QuietDrawing model={model} />
    </div>
  );
}

/** Only while nothing at all needs you. */
function QuietDrawing({ model }: { model: TodayModel }) {
  const still = useReducedMotion();
  const visible = useVisible();
  return quietDay(model) && !still && visible ? <QuietField /> : null;
}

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
 *
 * Both looks style the same parts: h1 (and .ghost, always alike), .change with .level and its
 * <b>60%</b> and .was, then .basis. `children` go under the sentence.
 */
export function Verdict({ verdict, children }: { verdict: TodayModel["verdict"]; children?: ReactNode }) {
  const [level = "", ...was] = verdict.change?.split(" · ") ?? [];
  const number = /\d+%$/.exec(level)?.[0] ?? "";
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
      {children}
      {(verdict.change || flipped) && (
        <p className="change">
          {flipped && dir !== 0 && (
            <span className="delta" ref={glyph} role="img" aria-label={dir > 0 ? "up" : "down"}>
              {arrow(dir)}{" "}
            </span>
          )}
          {level && (
            <span className="level">
              {level.slice(0, level.length - number.length)}
              <b>{number}</b>
            </span>
          )}
          {was.length > 0 && <span className="was">{dotted(was, true)}</span>}
          {flipped && !verdict.change?.includes(" · was ") && <span className="was meta">{dotted([`was: ${flipped.was}`], !!verdict.change)}</span>}
        </p>
      )}
      <p className="basis meta">
        {dotted([verdict.record, verdict.rule, verdict.inputs, verdict.age && <><span aria-hidden="true">◔ </span>{verdict.age}</>])}
      </p>
    </header>
  );
}

export type AckState = { busy: boolean; why: string | null };
/** Each alert's acknowledge, by row id: Today's, for the same reason as Eod below. */
export const Acks = createContext<[Record<string, AckState>, Dispatch<SetStateAction<Record<string, AckState>>>]>([{}, () => {}]);

/** Clears the alert through the core; the row goes with the next push. A failure says why. */
function AckButton({ id, describedBy, look }: { id: string; describedBy?: string; look: string }) {
  const [acks, setAcks] = useContext(Acks);
  const { busy = false, why = null } = acks[id] ?? {};
  const set = (s: AckState) => setAcks((all) => ({ ...all, [id]: s }));
  const press = async () => {
    set({ busy: true, why: null });
    try {
      await ack(id);
    } catch (e) {
      set({ busy: false, why: `Not acknowledged: ${e}` });
    }
  };
  return (
    <>
      <Button className={look} isPending={busy} aria-describedby={describedBy} onPress={press}>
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
function RateButtons({ id, rating, describedBy }: { id: string; rating: Rating | null; describedBy?: string }) {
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

/** The end-of-day sheet is Today's (Today.tsx), so what you typed stays when its button moves between the
 *  row and what next. `said`: what came of it. */
export const Eod = createContext<{ said: (id: string) => string | null; open: (id: string) => void }>({ said: () => null, open() {} });

/** Opens the end-of-day sheet; the row goes once the core has the answers. */
function EodButton({ id, describedBy, look }: { id: string; describedBy: string; look: string }) {
  const { said, open } = useContext(Eod);
  const done = said(id);
  return (
    <>
      <Button className={look} aria-describedby={describedBy} onPress={() => open(id)}>
        Answer…
      </Button>
      {done && (
        <span className="meta" role="status">
          {done}
        </span>
      )}
    </>
  );
}

/* The flyout's rows. */

const along = (x: number) => `${Math.min(1, Math.max(0, x)) * 100}%`;

/** stop ├──▒▒●──┤ target: the entry band and the live dot, the same on every surface. Drawn,
 *  not typed: characters have each font's own widths, so the ends never lined up. */
function OldRail({ plan }: { plan: Plan }) {
  const { rail, stop, entry, target } = plan;
  return (
    <Meter
      className="rail"
      value={(rail.pos ?? 0) * 100}
      aria-label={`${plan.symbol} rail`}
      valueLabel={`${rail.pos === null ? "no position" : `${fmt(rail.pos * 100, "pct", 0)} of the way from stop to target`}, stop ${stop}, entry ${entry}, target ${target ?? "none"}`}
    >
      <span className="band" style={{ left: along(rail.entry_lo), right: `calc(100% - ${along(rail.entry_hi)})` }} />
      {rail.pos !== null && <span className="dot" style={{ left: along(rail.pos) }} />}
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

export function PlanRow({ plan: p }: { plan: Plan }) {
  return (
    <li className={`row plan${p.price.blind ? " hatch" : ""}`} data-item tabIndex={-1}>
      <PlanLink plan={p} />
      <span className="meta side">{p.side}</span>
      <OldRail plan={p} />
      <Quote symbol={p.symbol} price={p.price} />
    </li>
  );
}
