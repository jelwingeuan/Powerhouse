import { toSec, when } from "./kit/format";
import { Disclaimer, Item, NeedAction, Section, Source, type OpenPlan } from "./today/parts";
import { needOf, type Need } from "./today/words";
import type { TodayModel } from "./useToday";
import "./pages.css";

const DAY = 86400;

/** The New York day `iso` falls on, as epoch seconds. */
const dayOf = (iso: string) => toSec(new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(new Date(iso)));

/** The day in an earnings gate's words ("Reports Thu 03 Dec, 2 trading days"), on or after `now`; null for any other row. */
export function reportDay(n: Need, now: number): number | null {
  const said = /^Reports \w+ (\d+ \w+)/.exec(n.what)?.[1];
  if (!said) return null;
  const at = (year: number) => Date.parse(`${said} ${year} 00:00:00 GMT`) / 1000;
  const year = new Date(now * 1000).getUTCFullYear();
  return at(year) < now ? at(year + 1) : at(year);
}

/** Events: what Today lists, as a page by day, with the reports that hold a plan back (Today has them under Needs you). */
export function Events({ model, onPlan }: { model: TodayModel | null; onPlan: OpenPlan }) {
  const now = model ? dayOf(model.as_of) : 0;
  const reports = (model?.needs_you ?? []).map(needOf).flatMap((n) => {
    const at = reportDay(n, now);
    return at === null ? [] : [{ at, n }];
  });
  const events = model?.events ?? [];
  const days = [...new Set([...(events.length ? [now] : []), ...reports.map((r) => r.at)])].sort((a, b) => a - b);
  return (
    <main className="page">
      <header className="top">
        <h1 className="section-title">Events</h1>
      </header>
      <div className="board">
        {model && !days.length && <p className="empty">No event ahead that Powerhouse knows of.</p>}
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
              {reports
                .filter((r) => r.at === day)
                .map(({ n }) => (
                  <Item key={n.id} of={n} className="event">
                    <span className="kind">Earnings</span>
                    <p>
                      <b>{n.symbol}</b> {n.what}
                    </p>
                    <Source of={n} />
                    <NeedAction of={n} onPlan={onPlan} />
                  </Item>
                ))}
            </ul>
          </Section>
        ))}
        <Disclaimer />
      </div>
      {model && (
        <div className="side">
          <Section title="Where the dates come from">
            <p>
              <b>Earnings.</b> Finnhub's calendar first, then moomoo's, for the names you plan. A report shows here once it is close enough to hold a plan back.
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
