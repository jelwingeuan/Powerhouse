import { Button } from "react-aria-components";
import { pointAge, pointSource } from "./kit/Provenance";
import { toSec, when } from "./kit/format";
import type { Marker } from "./kit/types";
import { Disclaimer, Item, Section, Source, type OpenPlan } from "./today/parts";
import { needOf, type Need } from "./today/words";
import { useAnalysis } from "./usePosture";
import type { TodayModel } from "./useToday";
import "./pages.css";

const DAY = 86400;

/** The New York day `iso` falls on, as epoch seconds. */
const dayOf = (iso: string) => toSec(new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(new Date(iso)));

/** The day a plan's earnings gate says its name reports ("reports Thu 03 Dec · 2 trading days"), whichever of its gates it is.
 *  Null for any other row, and once that day is over: the rule check only runs again in the morning. */
export function reportDay(n: Need, now: number): number | null {
  const said = n.kind === "gate" && /\breports \w+ (\d+ \w+)/.exec((n.failed ?? [n.text]).join("\n"))?.[1];
  if (!said) return null;
  // It has no year: the nearest day so named, as a December may look on to January and a January back.
  const year = new Date(now * 1000).getUTCFullYear();
  const [day] = [year - 1, year, year + 1].map((y) => Date.parse(`${said} ${y} 00:00:00 GMT`) / 1000).sort((p, q) => Math.abs(p - now) - Math.abs(q - now));
  return day < now ? null : day;
}

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
/** "CRWD earnings, after the close": when that day, if the calendar says. */
const hourOf = (m?: Marker) => m?.label.split(", ")[1] ?? "";

/** What the core says about the earnings dates, a sentence each: how old they are and what isn't in yet.
 *  Its count is left out where `counted`: this page also has the days your rule checks gave. */
export function factsOf(headline: string | null | undefined, counted: boolean): string {
  const said = (headline ?? "").replace(/^Stale · /, "Stale, ").replace(/^Next 2 weeks: /, "").split(" · ");
  return said.filter((f) => f && !(counted && /earnings dates? .*in the next 2 weeks/.test(f))).map((f) => `${cap(f)}.`).join(" ");
}

const OpenPlanButton = ({ id, symbol, onPlan }: { id: string; symbol: string; onPlan: OpenPlan }) => (
  <Button className="action" aria-label={`Open plan ${id}, ${symbol}`} onPress={(e) => onPlan(id, e.pointerType === "keyboard")}>
    Open plan
  </Button>
);

/**
 * Events: what Today lists, and the earnings dates of your names two weeks ahead (the ones Analysis
 * draws), by day. A date that holds a plan back is one row with it (Today has those under Needs you).
 */
export function Events({ model, onPlan }: { model: TodayModel | null; onPlan: OpenPlan }) {
  const got = useAnalysis("/analysis/market", model?.as_of ?? "");
  const a = got && "data" in got ? got.data : null;
  const chart = a?.charts?.find((c) => c.id === "market.events");
  const now = model ? dayOf(model.as_of) : 0;
  const dates = (chart?.markers ?? []).map((m) => ({ at: toSec(m.t), m }));
  const same = (at: number, symbol: string) => dates.find((d) => d.at === at && d.m.symbols.includes(symbol))?.m;
  const held = (model?.needs_you ?? []).map(needOf).flatMap((n) => {
    const at = reportDay(n, now);
    return at === null ? [] : [{ at, n, m: same(at, n.symbol) }];
  });
  const rest = dates.filter(({ m }) => !held.some((h) => h.m === m));
  const events = model?.events ?? [];
  const days = [...new Set([...(events.length ? [now] : []), ...held.map((r) => r.at), ...rest.map((r) => r.at)])].sort((x, y) => x - y);
  // Two plans held by one report are two rows, and one date.
  const reports = new Set(held.map((h) => `${h.n.symbol} ${h.at}`)).size;
  const n = reports + rest.length;
  const mine = reports + rest.filter(({ m }) => m.touches?.plans.length).length;
  const facts = factsOf(chart?.headline, n > 0);
  return (
    <main className="page">
      <header className="top">
        <h1 className="section-title">Events</h1>
        {n > 0 && (
          <p className="lead">
            {n === 1 ? "1 earnings date" : `${n} earnings dates`} ahead, {mine ? `${mine} on your plans` : "none on your plans"}.
          </p>
        )}
        {model && facts && <p className="lead">{facts}</p>}
        {model && !a && <p className="lead">{got ? `Earnings dates not read: ${"error" in got && got.error}. They are asked for again every few seconds.` : "Reading the earnings dates…"}</p>}
      </header>
      <div className="board">
        {days.map((day) => (
          <Section key={day} title={when(day)} sub={day === now ? "Today" : day === now + DAY ? "Tomorrow" : undefined} className="day">
            <ul className="rows">
              {day === now &&
                events.map((e) => (
                  <li key={`${e.at} ${e.text}`} className="event" data-item tabIndex={-1}>
                    <span className="kind">{e.at}</span>
                    <p>{e.text}</p>
                  </li>
                ))}
              {held
                .filter((r) => r.at === day)
                .map(({ n, m }) => (
                  <Item key={n.id} of={n} className="event">
                    <span className="kind">Earnings</span>
                    <p>
                      <b>{n.symbol}</b> {cap([hourOf(m), `holds your plan ${n.plan} back`].filter(Boolean).join(", "))}
                    </p>
                    <Source of={n} />
                    <OpenPlanButton id={n.plan!} symbol={n.symbol} onPlan={onPlan} />
                  </Item>
                ))}
              {rest
                .filter((r) => r.at === day)
                .map(({ m }) => {
                  const plans = m.touches?.plans ?? [];
                  return (
                    <li key={m.symbols[0]} className="event" data-item tabIndex={-1} data-ref={m.ref ?? undefined} data-title={m.label}>
                      <span className="kind">{cap(m.kind)}</span>
                      <p>
                        <b>{m.symbols[0]}</b> {cap([hourOf(m), plans.length ? `on your plan ${plans.join(" and ")}` : ""].filter(Boolean).join(", "))}
                      </p>
                      <span className="src meta">
                        <span>{pointSource(a!, m)}</span> <span className="age">{pointAge(a!, m)}</span>
                      </span>
                      {plans.map((id) => (
                        <OpenPlanButton key={id} id={id} symbol={m.symbols[0]} onPlan={onPlan} />
                      ))}
                    </li>
                  );
                })}
            </ul>
          </Section>
        ))}
        <Disclaimer />
      </div>
      {model && (
        <div className="side">
          <Section title="Where the dates come from">
            <p>
              <b>Earnings.</b> Finnhub's calendar first, then moomoo's, for your plans and your watchlist, two weeks ahead.
            </p>
            <p>
              <b>US data and the Fed.</b> No calendar yet: check those dates yourself before you plan around them.
            </p>
          </Section>
        </div>
      )}
    </main>
  );
}
