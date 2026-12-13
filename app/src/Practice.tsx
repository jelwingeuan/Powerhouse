import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Button, Form, Keyboard, Label, Radio, RadioGroup } from "react-aria-components";
import { coreGet, practice } from "./core";
import { ChartFrame, signed } from "./kit/ChartFrame";
import { age, fmt, toSec, when } from "./kit/format";
import { PAD, TimeChart } from "./kit/TimeChart";
import type { Analysis, Chart, Series } from "./kit/types";
import { number, Typed } from "./Sheets";
import { Disclaimer } from "./Today";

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

export const LINE = "Practice: a replay of a past session from your own recorded bars. Nothing is sent anywhere.";
const HEIGHT = 240;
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
        label: `your recorded bars · ${k}`,
        feed: k,
        as_of: newest,
        age: age(newest, r.as_of),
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
    title: `${r.symbol} · ${when(r.day)} · ${r.interval} replay`,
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
  const domain = useMemo<[number, number]>(() => {
    const lines = open ? [open.stop, ...(open.target === null ? [] : [open.target])] : [];
    const vals = [...r.bars.flatMap((b) => [b.l, b.h]), ...lines];
    const [mn, mx] = [Math.min(...vals), Math.max(...vals)];
    const pad = (mx - mn || 1) * 0.07;
    return [mn - pad, mx + pad];
  }, [r, open]);
  const plot = HEIGHT - PAD.top - PAD.bottom;
  const yPx = (v: number) => ((domain[1] - v) / (domain[1] - domain[0])) * plot;
  return (
    <TimeChart analysis={a} chart={chart} height={HEIGHT} y={domain} from={toSec(r.open)} to={toSec(r.close)} alone>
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
    <section>
      <h2 className="label">
        New practice session <span className="aside">a past day your tape holds in full, never today</span>
      </h2>
      <Form className="sheet-form" validationBehavior="aria" onSubmit={find}>
        <Typed label="Symbol" f={{ value: symbol, set: setSymbol }} hint="Like TSLA or BTC-USD" />
        <div className="plan-actions">
          <Button className="action" type="submit">
            Show past days
          </Button>
        </div>
      </Form>
      {days && !days.days.length && <p className="kit-blank">{`Your tape holds no full past session of ${days.symbol} yet.`}</p>}
      {days && !!days.days.length && (
        <div className="sheet-form">
          <div className="field">
            <label htmlFor="practice-day">Day</label>
            <select id="practice-day" value={day} onChange={(e) => setDay(e.target.value)}>
              {[...days.days].reverse().map((d) => (
                <option key={d} value={d}>
                  {`${when(d)} · ${d}`}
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
          <div className="plan-actions">
            <Button className="action primary" onPress={start} isPending={busy}>
              {`Start practice on ${days.symbol}, ${when(day)}`}
            </Button>
          </div>
        </div>
      )}
      {why && (
        <p className="meta why" role="alert">
          {why}
        </p>
      )}
    </section>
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
  const [why, setWhy] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const write = (body: object, said: (w: Written) => string) => {
    setBusy(true);
    setWhy(null);
    practice<Written>(`/practice/${s.id}/fill`, body)
      .then((w) => onWritten(w, said(w)), (e) => setWhy(`Not journalled: ${e}`))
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
  if (!at) return <p className="kit-blank">No bar has closed yet: Next bar shows the first, then a practice entry can go at its close.</p>;
  return (
    <>
      <section>
        <h2 className="label">
          Practice entry <span className="aside">{`at the ${at} close, ${p2(last.c)} · a journal row about this replay, sent nowhere`}</span>
        </h2>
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
          <Typed label="Quantity" f={{ value: qty, set: setQty, error: errors.qty }} isRequired />
          <Typed label="Stop" hint={side === "LONG" ? "Under the entry" : "Over the entry"} f={{ value: stop, set: setStop, error: errors.stop }} isRequired />
          <Typed label="Target (optional)" f={{ value: target, set: setTarget, error: errors.target }} />
          <div className="plan-actions">
            <Button className="action primary" type="submit" isPending={busy}>
              {`Practice entry at ${at}`}
            </Button>
          </div>
        </Form>
      </section>
      {open && (
        <section>
          <h2 className="label">
            Practice exit <span className="aside">{`${open.side} · ${open.open_qty} open · at the ${at} close`}</span>
          </h2>
          <Form className="sheet-form" validationBehavior="aria" onSubmit={exit}>
            <Typed label="Quantity" hint={`Up to ${open.open_qty}`} f={{ value: outQty, set: setOutQty, error: errors.out }} isRequired />
            <div className="plan-actions">
              <Button className="action primary" type="submit" isPending={busy}>
                {`Practice exit at ${at}`}
              </Button>
            </div>
          </Form>
        </section>
      )}
      {why && (
        <p className="meta why" role="alert">
          {why}
        </p>
      )}
    </>
  );
}

/** The open position with its R at the latest bar's close, then the session's closed ones. */
function Positions({ r, ps }: { r: Replay; ps: PracticePosition[] }) {
  const last = r.bars[r.bars.length - 1];
  const open = ps.find((p) => p.state === "open");
  const closed = ps.filter((p) => p.state === "closed");
  const t = (iso: string | null) => (iso ? hm(iso, r) : "—");
  const now = open && last && open.one_r ? ((open.side === "LONG" ? 1 : -1) * (last.c - open.avg_entry)) / open.one_r : null;
  return (
    <section>
      <h2 className="label">
        This session <span className="aside">practice positions, kept out of your record</span>
      </h2>
      {open ? (
        <p className="row">
          <span className="text">
            <span className="strong">Open</span>
            {` · ${open.side} ${open.open_qty} from ${p2(open.avg_entry)} at ${t(open.opened)} · stop ${p2(open.stop)}${open.target === null ? "" : ` · target ${p2(open.target)}`}`}
          </span>
          <span className="meta">{now === null ? (open.note ?? "1R is not defined") : `R at the ${hm(last.asof, r)} close: ${R(now)}`}</span>
        </p>
      ) : (
        <p className="meta">No open practice position.</p>
      )}
      {closed.length ? (
        <ul>
          {closed.map((p) => (
            <li key={p.fill_ids.join("-")} className="row" data-item tabIndex={-1}>
              <span className="meta kind">closed</span>
              <span className="text">{`${p.side} ${p.qty} · ${p2(p.avg_entry)} to ${p2(p.avg_exit)} · ${t(p.opened)} to ${t(p.closed)}`}</span>
              <span className="strong">{p.r === null ? "R not defined" : R(p.r)}</span>
              {p.note && <span className="meta">{p.note}</span>}
            </li>
          ))}
        </ul>
      ) : (
        <p className="meta">No closed practice position in this session yet.</p>
      )}
    </section>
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
  const [said, setSaid] = useState<{ text: string; failed?: boolean } | null>(null);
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
          setSaid({ text: `Replay clock ${got.time} · ${got.bars.length} bars closed` });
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

  return (
    <main className="today practice">
      <section>
        <h1 className="label">
          Practice <span className="aside">practice only, kept out of your record</span>
        </h1>
        <p className="strong">{LINE}</p>
        <Disclaimer />
      </section>
      {s && r && view && (
        <>
          <ChartFrame
            analysis={view.a}
            chart={view.chart}
            aside={`${s.setup ? `${s.setup} · ` : ""}replay clock ${r.time} ${r.tz === "UTC" ? "UTC" : "New York time"}`}
            caption={r.opening_range ? <span>{`opening range ${p2(r.opening_range.low)} to ${p2(r.opening_range.high)}, first ${r.opening_range.minutes} minutes`}</span> : undefined}
          >
            <Bars a={view.a} chart={view.chart} r={r} open={open} />
          </ChartFrame>
          <div className="plan-actions">
            {/* native buttons: react-aria's Button drops aria-keyshortcuts */}
            <button type="button" className="action" onClick={() => step(1)} disabled={end || busy} aria-keyshortcuts="ArrowRight">
              Next bar <Keyboard className="kd">→</Keyboard>
            </button>
            <button type="button" className="action" onClick={() => step(5)} disabled={end || busy} aria-keyshortcuts="Shift+ArrowRight">
              Next 5 bars <Keyboard className="kd">⇧→</Keyboard>
            </button>
            <Button className="action" onPress={() => (setS(null), setR(null), setSaid(null))}>
              Close replay
            </Button>
          </div>
          {end && <p className="meta">The session's last bar has closed: the replay ends here.</p>}
          <Positions r={r} ps={s.positions} />
          <Fills key={`${s.id}`} s={s} r={r} open={open} onWritten={written} />
        </>
      )}
      <p className={`meta${said?.failed ? " why" : ""}`} role={said?.failed ? "alert" : "status"}>
        {said?.text}
      </p>
      {!s && <Start onStart={(to) => (void reload(), show(to, to.seen))} />}
      <section>
        <h2 className="label">
          Your practice sessions <span className="aside">newest first · journal rows about replays, never edited</span>
        </h2>
        {!list && <p className="meta">Reading your practice sessions…</p>}
        {list && "error" in list && <p className="kit-blank">Practice sessions not read: {list.error}</p>}
        {list && "sessions" in list && !sessions.length && <p className="kit-blank">No practice session yet.</p>}
        {!!sessions.length && (
          <ul>
            {sessions.map((x) => {
              const closed = x.positions.filter((p) => p.state === "closed");
              const open = x.positions.some((p) => p.state === "open");
              const words = [x.symbol, when(x.day), x.interval, x.setup, `${closed.length} closed`, open && "1 open", x.time && `last fill ${x.time}`].filter(Boolean).join(" · ");
              return (
                <li key={x.id} className="row">
                  <span className="text">{words}</span>
                  <Button className="action" onPress={() => resume(x)} aria-label={`Resume ${words}`}>
                    Resume
                  </Button>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </main>
  );
}
