import { useId, useState, type ReactNode } from "react";
import { Button, Group, Meter } from "react-aria-components";
import { ack, rate } from "./core";
import { spoken } from "./kit/format";
import { Ring } from "./kit/Ring";
import { PostureBand } from "./PostureBand";
import { EodSheet } from "./Sheets";
import type { Price, Rating, TodayModel } from "./useToday";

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
      valueLabel={`${rail.pos === null ? "no position" : `${Math.round(rail.pos * 100)}% of the way from stop to target`}, stop ${stop}, entry ${entry}, target ${target ?? "none"}`}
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

/** The core's one line, the same as the tray's; its ages are coarse, so it isn't re-announced every second. */
export function BlindBanner({ model }: { model: TodayModel | null }) {
  if (model && !model.banner) return null;
  return (
    <p className="banner hatch" role="status">
      ◌ {model ? model.banner : "Blind · core not reachable"}
    </p>
  );
}

export function Verdict({ verdict }: { verdict: TodayModel["verdict"] }) {
  const meta = [verdict.record, verdict.rule, verdict.inputs].filter(Boolean).join(" · ");
  return (
    <header className="verdict">
      <h1>{verdict.text}</h1>
      {verdict.change && <p>{verdict.change}</p>}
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

export function SinceLastLooked({ since }: { since: TodayModel["since"] }) {
  if (!since.items.length) return null;
  return (
    <Section label={`Since you last looked · ${since.items.length}`}>
      <ul>
        {since.items.map((s) => (
          <SinceRow key={s.id} s={s} />
        ))}
      </ul>
      {since.caught_up && <p className="meta">You're caught up.</p>}
    </Section>
  );
}

function SinceRow({ s }: { s: TodayModel["since"]["items"][number] }) {
  const tid = useId();
  return (
    <li className="row" data-item tabIndex={-1}>
      <span className="text" id={tid}>
        {s.text}
      </span>
      {s.rating !== undefined && <RateButtons id={s.id} rating={s.rating} describedBy={tid} />}
    </li>
  );
}

/** A plan's row; with onOpen its ticker opens Plan detail. */
export function PlanRow({ plan: p, onOpen }: { plan: TodayModel["closest"][number]; onOpen?: () => void }) {
  return (
    <li className={`row plan${p.price.blind ? " hatch" : ""}`} data-item tabIndex={-1}>
      {onOpen ? (
        <Button className="ticker open" onPress={onOpen} aria-label={`${p.symbol}, open your plan ${p.plan_id}`}>
          {p.symbol}
        </Button>
      ) : (
        <span className="ticker">{p.symbol}</span>
      )}
      <span className="meta side">{p.side}</span>
      <Rail plan={p} />
      <Quote symbol={p.symbol} price={p.price} />
    </li>
  );
}

export function ClosestToTrigger({ plans }: { plans: TodayModel["closest"] }) {
  if (!plans.length) return null;
  // In the core's order: by distance, never confidence.
  return (
    <Section label="Closest to trigger" aside="stop ├ entry ▒ ┤ target">
      <ul>
        {plans.map((p) => (
          <PlanRow key={p.plan_id} plan={p} />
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

export function Today({ model }: { model: TodayModel | null }) {
  // The newest P0, without its age, so the alert speaks only when a new one arrives.
  const p0 = model?.needs_you.find((n) => n.glyph === "◉");
  return (
    <main className="today">
      {model && model.mode.label !== "RUN" && (
        <p className="mode">
          <span aria-hidden="true">{model.mode.label === "FULL_STOP" ? "■ " : "‖ "}</span>
          {model.mode.words}
        </p>
      )}
      <BlindBanner model={model} />
      {model && (
        <>
          <p role="alert" className="sr-only">
            {p0 ? `P0 · ${p0.text}` : ""}
          </p>
          <Verdict verdict={model.verdict} />
          <PostureBand today={model} />
          <NeedsYou items={model.needs_you} />
          {model.quiet_line && <p className="quiet">{model.quiet_line}</p>}
          <SinceLastLooked since={model.since} />
          <ClosestToTrigger plans={model.closest} />
          <Events events={model.events} />
        </>
      )}
      <Disclaimer />
    </main>
  );
}
