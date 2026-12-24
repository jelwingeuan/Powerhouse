import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Button, Form, Keyboard, Label, Radio, RadioGroup } from "react-aria-components";
import { coreGet, practice } from "./core";
import { ChartFrame, signed } from "./kit/ChartFrame";
import { age, fmt, toneOf, toSec, when } from "./kit/format";
import { PAD, TimeChart } from "./kit/TimeChart";
import type { Analysis, Chart, Series } from "./kit/types";
import { number, Typed } from "./Sheets";
import { Disclaimer, Section } from "./today/parts";
import "./pages.css";

/** GET /replay/{symbol}/{day}?until=HH:MM&interval=: that day's bars closed by until, nothing later. */
export type Bar = { start: string; o: number; h: number; l: number; c: number; v: number; n: number; asof: string; src: string; ref: string };
export type Replay = {
  symbol: string;
  day: string;
  interval: "1m" | "5m";
  tz: string;
  open: string;
  close: string;
  until: string;
  time: string;
  bars: Bar[];
  opening_range: { high: number; low: number; minutes: number } | null;
  label: string;
  as_of: string;
};
export type PracticeFill = { id: number; at: string; time: string; side: Side; kind: "entry" | "exit"; qty: number; price: number; stop: number | null; target: number | null; correction_of: number | null };
export type PracticePosition = {
  session: number;
  side: Side;
  state: "open" | "closed";
  opened: string;
  closed: string | null;
  open_qty: number;
  qty: number;
  avg_entry: number;
  avg_exit: number | null;
  stop: number;
  target: number | null;
  one_r: number | null;
  r: number | null;
  note: string | null;
  fill_ids: number[];
};
export type Session = {
  id: number;
  symbol: string;
  day: string;
  interval: "1m" | "5m";
  setup: string | null;
  note: string | null;
  clock: string | null;
  time: string | null;
  /** how far the core says this day's replay has been watched, in any session; no fill goes earlier */
  seen: string | null;
  fills: PracticeFill[];
  positions: PracticePosition[];
};
type Side = "LONG" | "SHORT";
type Written = { fill: number; time: string; price: number; positions: PracticePosition[] };

export const LINE = "A replay of a past session from your own recorded bars. Nothing is sent anywhere.";
const SETUP: Record<string, string> = { orb: "Opening range", level: "Level" };
/** "5-minute bars, opening range". */
const barsOf = ({ interval, setup }: Session) => [`${interval === "1m" ? "1-minute" : "5-minute"} bars`, setup && (SETUP[setup] ?? setup).toLowerCase()].filter(Boolean).join(", ");
const p2 = (v: number | null | undefined) => fmt(v, "", 2);
const R = (v: number) => signed(v, { unit: "r", precision: 2 } as Series);
const replayPath = (s: Session, at: string | null) =>
  `/replay/${encodeURIComponent(s.symbol)}/${s.day}?interval=${s.interval}${at ? `&until=${at}` : ""}`;

/** "10:05" in the replay's zone; a crypto day's end is 24:00, as the core writes it. */
function hm(t: string | number, r: Replay): string {
  const s = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: r.tz }).format(new Date(toSec(t) * 1000));
  return s === "00:00" && toSec(t) > toSec(r.open) ? "24:00" : s;
}

/** The replay clock k bars on, never past the close; null once the close is reached. */
function ahead(r: Replay, k: number): string | null {
  const end = toSec(r.close);
  if (toSec(r.until) >= end) return null;
  return hm(Math.min(toSec(r.until) + k * (r.interval === "1m" ? 60 : 300), end), r);
}

/** The bars as a chart for the kit: closes with their ranges, each bar's source and age. */
function chartOf(r: Replay): { a: Analysis; chart: Chart } {
  const b = r.bars;
  const newest = b.length ? b[b.length - 1].asof : r.as_of;
  const keys = [...new Set(b.map((x) => x.src))];
  const sources = Object.fromEntries(
    keys.map((k) => [
      k,
      {
        label: `your recorded bars, ${k}`,
        feed: k,
        as_of: newest,
        age: age(newest, r.as_of),
        ring: 0, // a past day: old is what it should be
        state: "ok",
        since: null,
        licence: { personal_ok: true, no_train: true, purge_on_cancel: false },
        expires: null,
        note: null,
      },
    ]),
  );
  const a: Analysis = { schema: "powerhouse.analysis/1", view: "practice", as_of: r.as_of, tz: r.tz, sources };
  const s: Series = {
    id: "bars",
    label: `${r.symbol} ${r.interval} bar, open / high / low / close`,
    unit: "",
    precision: 2,
    src: keys[0] ?? "tape",
    srcs: b.map((x) => x.src),
    refs: b.map((x) => x.ref),
    t: b.map((x) => x.start),
    asof: b.map((x) => x.asof),
    o: b.map((x) => x.o),
    h: b.map((x) => x.h),
    l: b.map((x) => x.l),
    c: b.map((x) => x.c),
  };
  const chart: Chart = {
    id: "practice.replay",
    title: `${r.symbol}, ${when(r.day)}`,
    kind: "time",
    x: { kind: "time", from: r.open, to: r.close },
    state: b.length ? "ok" : "empty",
    state_text: b.length ? null : `No bar has closed yet at ${r.time}. Next bar shows the first.`,
    n: b.length,
    series: [s],
    table: { caption: `${r.symbol} bars closed by ${r.time}` },
  };
  return { a, chart };
}

/** The replay's bars on a clock of their own, with the open position's stop and target as lines. */
function Bars({ a, chart, r, open }: { a: Analysis; chart: Chart; r: Replay; open: PracticePosition | undefined }) {
  const height = Math.max(280, window.innerHeight - 400); // the chart is the page: all but the bar above it and what's under it
  const domain = useMemo<[number, number]>(() => {
    const lines = open ? [open.stop, ...(open.target === null ? [] : [open.target])] : [];
    const vals = [...r.bars.flatMap((b) => [b.l, b.h]), ...lines];
    const [mn, mx] = [Math.min(...vals), Math.max(...vals)];
    const pad = (mx - mn || 1) * 0.07;
    return [mn - pad, mx + pad];
  }, [r, open]);
  const plot = height - PAD.top - PAD.bottom;
  const yPx = (v: number) => ((domain[1] - v) / (domain[1] - domain[0])) * plot;
  const [from, to] = [toSec(r.open), toSec(r.close)];
  const every = Math.ceil((to - from) / 3600 / 8) * 3600; // the whole day's hours, so what is still ahead shows
  const hours = useMemo(() => Array.from({ length: Math.ceil((to - from) / every) }, (_, i) => from + i * every), [from, to, every]);
  return (
    <TimeChart analysis={a} chart={chart} height={height} y={domain} from={from} to={to} xAxis={hours} alone>
      {open && (
        <div className="plan-marks" aria-hidden="true">
          <div className="plan-lv stop" style={{ top: yPx(open.stop) }}>
            <span className="meta">your stop {p2(open.stop)}</span>
          </div>
          {open.target !== null && (
            <div className="plan-lv target" style={{ top: yPx(open.target) }}>
              <span className="meta">your target {p2(open.target)}</span>
            </div>
          )}
        </div>
      )}
    </TimeChart>
  );
}

const typing = (t: EventTarget | null) => t instanceof HTMLElement && !!t.closest("input, textarea, select, [contenteditable], .kit-time");

/** Start a session: a symbol, one of the past days your tape holds in full, 5m or 1m bars. */
function Start({ onStart }: { onStart: (s: Session) => void }) {
  const [symbol, setSymbol] = useState("");
  const [days, setDays] = useState<{ symbol: string; days: string[] } | null>(null);
  const [day, setDay] = useState("");
  const [interval, setBars] = useState<"5m" | "1m">("5m");
  const [setup, setSetup] = useState("none");
  const [why, setWhy] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const find = (e: FormEvent) => {
    e.preventDefault();
    const sym = symbol.trim().toUpperCase();
    if (!sym) return setWhy("Type a symbol, like TSLA or BTC-USD.");
    setWhy(null);
    coreGet<{ symbol: string; days: string[] }>(`/replay/${encodeURIComponent(sym)}`).then(
      (r) => {
        setDays({ symbol: r.symbol, days: r.days ?? [] });
        setDay(r.days?.[r.days.length - 1] ?? "");
      },
      (err) => setWhy(`Days not read: ${err}`),
    );
  };
  const start = () => {
    if (!days || !day) return;
    setBusy(true);
    setWhy(null);
    practice<Session>("/practice", { symbol: days.symbol, day, interval, ...(setup !== "none" && { setup }) })
      .then(onStart, (err) => setWhy(`Not started: ${err}`))
      .finally(() => setBusy(false));
  };
  return (
    <Section title="New practice session">
      <p>A past day your tape holds in full, never today.</p>
      <Form className="sheet-form ask" validationBehavior="aria" onSubmit={find}>
        <Typed label="Symbol" f={{ value: symbol, set: setSymbol }} hint="Like TSLA or BTC-USD" />
        <Button className="action" type="submit">
          Show past days
        </Button>
      </Form>
      {days && !days.days.length && <p className="kit-blank">{`Your tape holds no full past session of ${days.symbol} yet.`}</p>}
      {days && !!days.days.length && (
        <div className="sheet-form">
          <div className="field">
            <label htmlFor="practice-day">Day</label>
            <select id="practice-day" value={day} onChange={(e) => setDay(e.target.value)}>
              {[...days.days].reverse().map((d) => (
                <option key={d} value={d}>
                  {when(d)}
                </option>
              ))}
            </select>
          </div>
          <RadioGroup className="chips" value={interval} onChange={(v) => setBars(v as "5m" | "1m")} orientation="horizontal">
            <Label>Bars</Label>
            <Radio className="chip" value="5m">
              5 minutes
            </Radio>
            <Radio className="chip" value="1m">
              1 minute
            </Radio>
          </RadioGroup>
          <RadioGroup className="chips" value={setup} onChange={setSetup} orientation="horizontal">
            <Label>Setup you are practising (optional)</Label>
            <Radio className="chip" value="none">
              None
            </Radio>
            <Radio className="chip" value="orb">
              Opening range
            </Radio>
            <Radio className="chip" value="level">
              Level
            </Radio>
          </RadioGroup>
          <Button className="action primary" onPress={start} isPending={busy}>
            {`Start practice on ${days.symbol}, ${when(day)}`}
          </Button>
        </div>
      )}
      {why && (
        <p className="why" role="alert">
          {why}
        </p>
      )}
    </Section>
  );
}

/** Practice entry and Practice exit, at the close of the replay's latest bar. The price is that bar's close, never typed. */
function Fills({ s, r, open, onWritten }: { s: Session; r: Replay; open: PracticePosition | undefined; onWritten: (w: Written, said: string) => void }) {
  const last = r.bars[r.bars.length - 1];
  const at = last ? hm(last.asof, r) : null;
  const [side, setSide] = useState<Side>("LONG");
  const [qty, setQty] = useState("");
  const [stop, setStop] = useState("");
  const [target, setTarget] = useState("");
  const [outQty, setOutQty] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [why, setWhy] = useState<{ kind: "entry" | "exit"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const write = (body: { kind: "entry" | "exit" } & Record<string, unknown>, said: (w: Written) => string) => {
    setBusy(true);
    setWhy(null);
    practice<Written>(`/practice/${s.id}/fill`, body)
      .then((w) => onWritten(w, said(w)), (e) => setWhy({ kind: body.kind, text: `Not journalled: ${e}` }))
      .finally(() => setBusy(false));
  };
  const entry = (e: FormEvent) => {
    e.preventDefault();
    const q = number(qty);
    const st = number(stop);
    const tg = target.trim() ? number(target) : null;
    const errs: Record<string, string> = {};
    if (!(q > 0)) errs.qty = "Type the quantity, a number above 0.";
    if (!(st > 0)) errs.stop = "Type your stop, a number above 0.";
    if (tg !== null && !(tg > 0)) errs.target = "Your target is a number above 0, or leave it empty.";
    setErrors(errs);
    if (Object.keys(errs).length || !at) return;
    write({ kind: "entry", side, qty: q, at, stop: st, ...(tg !== null && { target: tg }) }, (w) => `Practice entry journalled: ${side} ${q} at ${p2(w.price)}, the ${w.time} close.`);
  };
  const exit = (e: FormEvent) => {
    e.preventDefault();
    const q = number(outQty);
    setErrors(q > 0 ? {} : { out: "Type the quantity, a number above 0." });
    if (!(q > 0) || !at || !open) return;
    write({ kind: "exit", side: open.side, qty: q, at }, (w) => `Practice exit journalled: ${q} at ${p2(w.price)}, the ${w.time} close.`);
  };
  /** Under the button that asked. */
  const refused = (kind: "entry" | "exit") =>
    why?.kind === kind && (
      <p className="why" role="alert">
        {why.text}
      </p>
    );
  if (!at)
    return (
      <Section title="Practice entry">
        <p>No bar has closed yet: Next bar shows the first, then a practice entry can go at its close.</p>
      </Section>
    );
  return (
    <>
      {open && (
        <Section title="Practice exit">
          <p>{`At the ${at} close, ${p2(last.c)}.`}</p>
          <Form className="sheet-form" validationBehavior="aria" onSubmit={exit}>
            <Typed label="Quantity" hint={`Up to ${open.open_qty}`} f={{ value: outQty, set: setOutQty, error: errors.out }} isRequired />
            <Button className="action" type="submit" isPending={busy}>
              {`Practice exit at ${at}`}
            </Button>
            {refused("exit")}
          </Form>
        </Section>
      )}
      <Section title="Practice entry">
        <p>{`At the ${at} close, ${p2(last.c)}. A journal row about this replay, sent nowhere.`}</p>
        <Form className="sheet-form" validationBehavior="aria" onSubmit={entry}>
          <RadioGroup className="chips" value={side} onChange={(v) => setSide(v as Side)} orientation="horizontal">
            <Label>Side</Label>
            <Radio className="chip" value="LONG">
              LONG
            </Radio>
            <Radio className="chip" value="SHORT">
              SHORT
            </Radio>
          </RadioGroup>
          <div className="two">
            <Typed label="Quantity" f={{ value: qty, set: setQty, error: errors.qty }} isRequired />
            <Typed label="Stop" hint={side === "LONG" ? "Under the entry" : "Over the entry"} f={{ value: stop, set: setStop, error: errors.stop }} isRequired />
          </div>
          <Typed label="Target (optional)" f={{ value: target, set: setTarget, error: errors.target }} />
          <Button className="action" type="submit" isPending={busy}>
            {`Practice entry at ${at}`}
          </Button>
          {refused("entry")}
        </Form>
      </Section>
    </>
  );
}

/** One figure: what it is, its value, and what it rests on. */
const Fig = ({ label, value, sub, className }: { label: string; value: string; sub?: ReactNode; className?: string }) => (
  <p className="fig">
    <span>{label}</span> <b className={className}>{value}</b> {sub && <span>{sub}</span>}
  </p>
);

/** The open position, with its R at the latest bar's close. */
function OpenPosition({ r, open }: { r: Replay; open: PracticePosition | undefined }) {
  const last = r.bars[r.bars.length - 1];
  if (!open)
    return (
      <Section title="Open position">
        <p>No open practice position.</p>
      </Section>
    );
  const now = last && open.one_r ? ((open.side === "LONG" ? 1 : -1) * (last.c - open.avg_entry)) / open.one_r : null;
  return (
    <Section title="Open position">
      <div className="figs">
        {now === null ? <p>{open.note ?? "1R is not defined."}</p> : <Fig label={`R at the ${hm(last.asof, r)} close`} value={R(now)} className={`now ${toneOf(R(now))}`} />}
        <Fig label="Side" value={`${open.side} ${open.open_qty}`} />
        <Fig label="Entry" value={p2(open.avg_entry)} sub={`at ${hm(open.opened, r)}`} />
        <Fig label="Stop" value={p2(open.stop)} />
        {open.target !== null && <Fig label="Target" value={p2(open.target)} />}
      </div>
    </Section>
  );
}

/** The session's closed positions. */
function Positions({ r, ps }: { r: Replay; ps: PracticePosition[] }) {
  const closed = ps.filter((p) => p.state === "closed");
  const t = (iso: string | null) => (iso ? hm(iso, r) : "—");
  return (
    <Section title="Closed in this session" count={closed.length}>
      {!closed.length && <p>None yet.</p>}
      {closed.length > 0 && (
        <table className="cells">
          <thead>
            <tr>
              <th scope="col">Position</th>
              <th scope="col">Entry</th>
              <th scope="col">Exit</th>
              <th scope="col">Stop</th>
              <th scope="col" className="num">
                Result
              </th>
            </tr>
          </thead>
          <tbody>
            {closed.map((p) => (
              <tr key={p.fill_ids.join("-")} data-item tabIndex={-1}>
                <th scope="row">{`${p.side} ${p.qty}`}</th>
                <td>{`${p2(p.avg_entry)} at ${t(p.opened)}`}</td>
                <td>{`${p2(p.avg_exit)} at ${t(p.closed)}`}</td>
                <td>{p2(p.stop)}</td>
                <td className="num">{p.r === null ? (p.note ?? "R not defined") : <b className={toneOf(R(p.r))}>{R(p.r)}</b>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Section>
  );
}

/** Your sessions, each with what its closed positions came to and a way back in. */
function Sessions({ sessions, onResume }: { sessions: Session[]; onResume: (s: Session) => void }) {
  return (
    <table className="cells">
      <thead>
        <tr>
          <th scope="col">Session</th>
          <th scope="col">Positions</th>
          <th scope="col" className="num">
            Result
          </th>
          <td />
        </tr>
      </thead>
      <tbody>
        {sessions.map((x) => {
          const closed = x.positions.filter((p) => p.state === "closed");
          const open = x.positions.some((p) => p.state === "open");
          const sum = closed.length && closed.every((p) => p.r !== null) ? closed.reduce((n, p) => n + p.r!, 0) : null;
          const words = [x.symbol, when(x.day), x.interval, x.setup, `${closed.length} closed`, open && "1 open", x.time && `last fill ${x.time}`].filter(Boolean).join(" · ");
          return (
            <tr key={x.id}>
              <th scope="row">
                <b>{x.symbol}</b> {when(x.day)}
                <span>{barsOf(x)}</span>
              </th>
              <td>
                {[closed.length > 0 && `${closed.length} closed`, open && "1 open"].filter(Boolean).join(", ") || "None yet"}
                {x.time && <span>Last fill {x.time}</span>}
              </td>
              <td className="num">{sum === null ? "—" : <b className={toneOf(R(sum))}>{R(sum)}</b>}</td>
              <td className="num">
                <Button className="action" onPress={() => onResume(x)} aria-label={`Resume ${words}`}>
                  Resume
                </Button>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/**
 * Practice: a bar-by-bar replay of a past session from your own recorded bars (GET
 * /replay/{symbol}/{day}?until=), practice entries and exits at the latest bar's close (POST
 * /practice/{session}/fill). Next bar → and Next 5 bars ⇧→ move the clock forward only. The
 * rows are journal rows about the replay: kept out of your record, the scorecard and
 * calibration, never sent anywhere.
 */
export default function Practice() {
  const [list, setList] = useState<{ sessions: Session[] } | { error: string } | null>(null);
  const [s, setS] = useState<Session | null>(null);
  const [r, setR] = useState<Replay | null>(null);
  const [said, setSaid] = useState<{ text: string; failed?: boolean; clock?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const reload = () =>
    coreGet<{ sessions: Session[] }>("/practice").then(
      (got) => setList({ sessions: got.sessions ?? [] }),
      (e) => setList({ error: String(e) }),
    );
  useEffect(() => void reload(), []);
  // the furthest replay clock shown per session in this run, so Resume doesn't rewind to the last fill
  const seen = useRef(new Map<number, string>());

  const show = (to: Session, at: string | null) => {
    setBusy(true);
    coreGet<Replay>(replayPath(to, at))
      .then(
        (got) => {
          if (got.time > (seen.current.get(to.id) ?? "")) seen.current.set(to.id, got.time);
          setS(to);
          setR(got);
          setSaid({ text: `Replay clock ${got.time} · ${got.bars.length} bars closed`, clock: true });
        },
        (e) => setSaid({ text: `Replay not read: ${e}`, failed: true }),
      )
      .finally(() => setBusy(false));
  };
  const resume = (x: Session) => {
    // the furthest of this run's memo, the day's watched clock and the last fill (HH:MM sorts as text)
    show(x, [seen.current.get(x.id), x.seen, x.time].filter(Boolean).sort().pop() ?? null);
  };
  const step = (k: number) => {
    const at = r && ahead(r, k);
    if (s && at && !busy) show(s, at);
  };
  const latest = useRef(step);
  latest.current = step;
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.key !== "ArrowRight" || e.metaKey || e.ctrlKey || e.altKey || typing(e.target) || document.querySelector("[role=dialog]")) return;
      e.preventDefault();
      latest.current(e.shiftKey ? 5 : 1);
    };
    window.addEventListener("keydown", down);
    return () => window.removeEventListener("keydown", down);
  }, []);

  const view = useMemo(() => (r ? chartOf(r) : null), [r]);
  const open = s?.positions.find((p) => p.state === "open");
  const end = r ? ahead(r, 1) === null : false;
  const written = (w: Written, text: string) => {
    if (s) setS({ ...s, positions: w.positions });
    setSaid({ text });
    void reload();
  };
  const sessions = list && "sessions" in list ? list.sessions : [];

  const last = r?.bars[r.bars.length - 1];
  return (
    <main className="page practice">
      <header className="top">
        <h1 className="section-title">
          Practice <span className="sub">Kept out of your record</span>
        </h1>
        <p className="line">{LINE}</p>
        {r && (
          <div className="clock">
            <Fig label={r.tz === "UTC" ? "UTC" : "New York time"} value={r.time} sub={`${r.bars.length} ${r.bars.length === 1 ? "bar" : "bars"} closed`} />
            {last && (
              <Fig
                label="Last close"
                value={p2(last.c)}
                sub={
                  <span className="meta">
                    {last.src} {age(last.asof, r.as_of)}
                  </span>
                }
              />
            )}
            <div className="acts">
              {/* native buttons: react-aria's Button drops aria-keyshortcuts */}
              <button type="button" className="action primary" onClick={() => step(1)} disabled={end || busy} aria-keyshortcuts="ArrowRight">
                Next bar <Keyboard className="kd">→</Keyboard>
              </button>
              <button type="button" className="action" onClick={() => step(5)} disabled={end || busy} aria-keyshortcuts="Shift+ArrowRight">
                Next 5 bars <Keyboard className="kd">⇧→</Keyboard>
              </button>
              <Button className="action" onPress={() => (setS(null), setR(null), setSaid(null))}>
                Close replay
              </Button>
            </div>
          </div>
        )}
        {/* The bar shows the clock already, so its line is for a screen reader. */}
        <p className={said?.failed ? "why" : said?.clock ? "sr-only" : "said"} role={said?.failed ? "alert" : "status"}>
          {said?.text}
        </p>
        {end && <p className="said">The session's last bar has closed: the replay ends here.</p>}
      </header>
      {/* In this order down one column: the bars, what you do about them, then the lists. */}
      {s && r && view && (
        <div className="board">
          <ChartFrame
            analysis={view.a}
            chart={view.chart}
            aside={barsOf(s)}
            caption={r.opening_range ? <span>{`opening range ${p2(r.opening_range.low)} to ${p2(r.opening_range.high)}, first ${r.opening_range.minutes} minutes`}</span> : undefined}
            explain={false}
          >
            <Bars a={view.a} chart={view.chart} r={r} open={open} />
          </ChartFrame>
        </div>
      )}
      <div className="side">
        {s && r ? (
          <>
            <OpenPosition r={r} open={open} />
            <Fills key={s.id} s={s} r={r} open={open} onWritten={written} />
          </>
        ) : (
          <Start onStart={(to) => (void reload(), show(to, to.seen))} />
        )}
      </div>
      <div className="board lists">
        {s && r && <Positions r={r} ps={s.positions} />}
        <Section title="Your practice sessions" count={sessions.length || undefined} sub="Newest first. Rows are never edited.">
          {!list && <p>Reading your practice sessions…</p>}
          {list && "error" in list && <p>Practice sessions not read: {list.error}</p>}
          {list && "sessions" in list && !sessions.length && <p>No practice session yet. Type a symbol to start one.</p>}
          {sessions.length > 0 && <Sessions sessions={sessions} onResume={resume} />}
        </Section>
        <Disclaimer />
      </div>
    </main>
  );
}
