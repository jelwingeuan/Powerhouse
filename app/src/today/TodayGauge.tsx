import { Fragment, useState, type CSSProperties } from "react";
import { Button } from "react-aria-components";
import { inspector } from "../inspect";
import { ChartFrame } from "../kit/ChartFrame";
import { fmt, toSec, when } from "../kit/format";
import { Icon } from "../kit/Icon";
import { tailOf, TailOverlay } from "../kit/overlays";
import { pointAge, pointSource, said, Tip, Value } from "../kit/Provenance";
import { Rail } from "../kit/Rail";
import { read } from "../kit/railmath";
import { Ring } from "../kit/Ring";
import { useRoving } from "../kit/roving";
import { FLAG, type Analysis, type Chart } from "../kit/types";
import { framed } from "../PostureBand";
import { usePosture } from "../usePosture";
import type { TodayModel } from "../useToday";
import { Blocked, Disclaimer, EventList, Item, Mark, NeedAction, NoPlans, PlanItem, PlanLink, PlansTable, Quiet, Rate, Section, Source, TableButton, Unread, Verdict, Watchlist, type LayoutProps, type OpenPlan } from "./parts";
import { blockedPlans, needOf, sinceOf } from "./words";
import "./gauge.css";

/** The gauge look: one wide column, each rail from its stop to its target (docs/design/ui-v3/mockup-a.html). */
export function TodayGauge({ model, onPlan, status, connect, next, table, setTable }: LayoutProps) {
  const blocked = blockedPlans(model);
  const caughtUp = model.since.caught_up;
  return (
    <>
      {status}
      <Hero model={model} onPlan={onPlan} />
      {model.needs_you.length > 0 && (
        <Section title="Needs you" count={model.needs_you.length}>
          <ul className="rows">
            {model.needs_you.map(needOf).map((n) => (
              <Item key={n.id} of={n} className="need">
                <Mark of={n} />
                <b className="sym">{n.symbol}</b>
                <div className="facts">
                  <div className="what">
                    <p>
                      {n.gate && `${n.gate}: `}
                      <span>{n.what}</span>
                    </p>
                    <Rate of={n} />
                  </div>
                  <Source of={n} />
                </div>
                <div className="act">
                  {n.id !== next && <NeedAction of={n} onPlan={onPlan} />}
                </div>
              </Item>
            ))}
          </ul>
        </Section>
      )}
      {connect}
      <Quiet model={model} />
      {model.closest.length > 0 ? (
        <Section title="Closest to trigger" sub="Nearest first, by percent of price." action={<TableButton model={model} on={table} set={setTable} />}>
          {table ? (
            <PlansTable plans={model.closest} />
          ) : (
            <ul className="rows">
              {model.closest.map((p) => {
                const r = read(p);
                return (
                  <PlanItem key={p.plan_id} plan={p} className="near">
                    <div className="who">
                      <PlanLink plan={p} onOpen={onPlan && ((keyboard) => onPlan(p.plan_id, keyboard))} />
                      {blocked.has(p.plan_id) && <Blocked />}
                      <p>{r.side}</p>
                    </div>
                    <Rail row={p} scale="plan" blocked={blocked.has(p.plan_id)} />
                    <div className={r.v === null ? "dist none" : "dist"}>
                      <b>{r.distance}</b>
                      <p>{r.detail}</p>
                    </div>
                  </PlanItem>
                );
              })}
            </ul>
          )}
        </Section>
      ) : (
        <NoPlans model={model} next={next} />
      )}
      <Watchlist names={model.watch} />
      {model.since.items.length > 0 && (
        <Section title="Since you last looked" count={model.since.items.length} sub={caughtUp ? "You're caught up." : "unread"}>
          <ul className="rows">
            {model.since.items.map(sinceOf).map((s) => (
              <Item key={s.id} of={s} className="seen">
                <Unread read={caughtUp} />
                <Icon name={s.icon} />
                <b className="sym">{s.symbol}</b>
                <div className="facts">
                  <p>{s.what}</p>
                  <Source of={s} />
                </div>
                <Rate of={s} />
              </Item>
            ))}
          </ul>
        </Section>
      )}
      {model.events.length > 0 && (
        <Section title="Today" className="events">
          <EventList events={model.events} />
        </Section>
      )}
      <ul className="feeds" aria-label="Feeds">
        <li>{`${model.mode.label === "RUN" ? `${model.mode.words}, ` : ""}${model.feeds.length} feeds`}</li>
        {model.feeds.map((f) => (
          <li key={f.feed}>
            {f.feed}
            <span className="meta">
              <Ring fill={f.ring} blind={f.state === "blind"} /> {f.state === "blind" ? `blind ${f.age}` : f.age}
            </span>
          </li>
        ))}
      </ul>
      <Disclaimer />
    </>
  );
}

/** The verdict, what qualifies it, and the ceiling: its 90 sessions as steps, and the level in force at their end. */
function Hero({ model, onPlan }: { model: TodayModel; onPlan?: OpenPlan }) {
  const got = usePosture(model);
  const chart = got && "data" in got ? got.data.charts?.find((c) => c.id === "posture.ceiling") : undefined;
  const level = last(chart?.series.find((s) => s.id === "ceiling")?.v ?? []);
  return (
    <div className="hero" style={{ "--at": typeof level === "number" ? 1 - level / 100 : 0.4 } as CSSProperties}>
      <Verdict verdict={model.verdict}>
        <GatesInTheWay model={model} onPlan={onPlan} />
      </Verdict>
      {got && "data" in got && chart ? (
        <ChartFrame analysis={got.data} chart={{ ...framed(chart), headline: null }} explain={false}>
          <Band a={got.data} chart={chart} open={!model.verdict.change} />
        </ChartFrame>
      ) : (
        <p className="kit-blank">{got && `Posture not shown: ${"error" in got ? got.error : "no posture chart"}`}</p>
      )}
    </div>
  );
}

/** "New entries allowed" is the posture rule's word, not every gate's: the closest plans a failed gate holds back. */
function GatesInTheWay({ model, onPlan }: { model: TodayModel; onPlan?: OpenPlan }) {
  const gates = blockedPlans(model);
  const shut = model.closest.filter((p) => gates.has(p.plan_id));
  const all = model.closest.length;
  if (!shut.length) return null;
  return (
    <p className="but">
      {all === 1 ? "Your closest plan is" : `${shut.length} of your ${all} closest plans ${shut.length === 1 ? "is" : "are"}`} blocked by a gate:{" "}
      {shut.map((p, i) => (
        <Fragment key={p.plan_id}>
          {i > 0 && (i === shut.length - 1 ? " and " : ", ")}
          {onPlan ? <Button onPress={(e) => onPlan(p.plan_id, e.pointerType === "keyboard")}>{p.symbol}</Button> : <b>{p.symbol}</b>}
        </Fragment>
      ))}
      .
    </p>
  );
}

const last = <T,>(all: T[]): T | undefined => all[all.length - 1];
type Run<T> = { a: number; b: number; v: T };
/** Where a list keeps one value: from a up to, not with, b; `cut` starts a new run whatever the value. */
const runs = <T,>(all: T[], cut?: number) =>
  all.reduce<Run<T>[]>((out, v, i) => {
    const open = last(out);
    if (open?.v === v && i !== cut) open.b++;
    else out.push({ a: i, b: i + 1, v });
    return out;
  }, []);

/** The ceiling, one step a session. Each stretch under one verdict is a button: its days, levels, source and age
 *  on hover and focus, its record in the inspector. One Tab stop, the newest first; the arrows, Home and End go along it. `open`: the verdict has no level of its own, so the band prints its last. */
function Band({ a, chart, open }: { a: Analysis; chart: Chart; open: boolean }) {
  const [on, setOn] = useState<number | null>(null);
  const s = chart.series.find((x) => x.id === "ceiling") ?? chart.series[0];
  const words = chart.series.find((x) => x.mark === "state") ?? s;
  const t = (s.t ?? []).map(toSec);
  const tail = tailOf(chart);
  const n = t.length;
  const cut = t.findIndex((v) => tail && v >= tail.from); // the live tail: hatched or fogged, never a frozen level
  const end = cut < 0 ? n : cut;
  const at = (i: number) => (i / n) * 100;
  const day = (i: number) => when(t[i]).replace(/^\w+ /, "");
  const pct = (v: number) => fmt(v, s.unit, s.precision);

  const worked = Math.min(s.past ? s.past.lastIndexOf(true) + 1 : 0, end); // up to here from past prices, then called live
  const levels = runs(t.slice(0, end).map((_, i) => ((s.flag?.[i] ?? FLAG.ok) === FLAG.ok ? s.v?.[i] : null)))
    .filter((r): r is Run<number> => typeof r.v === "number");
  const stretches = runs((words.v ?? []).slice(0, end), worked);
  const now = tail || worked === end ? end : (last(stretches)?.a ?? end); // where the verdict in force starts
  const clip = (lo: number, hi: number) => levels.map((r) => ({ ...r, a: Math.max(r.a, lo), b: Math.min(r.b, hi) })).filter((r) => r.a < r.b);
  const area = (rs: Run<number>[]) => rs.map((r) => `M${r.a} 100V${100 - r.v}H${r.b}V100Z`).join("");
  const line = (rs: Run<number>[]) => rs.map((r, i) => `${rs[i - 1]?.b === r.a ? "V" : `M${r.a} `}${100 - r.v}H${r.b}`).join("");
  const [old, past, live] = [clip(0, Math.min(worked, now)), clip(Math.min(worked, now), now), clip(now, end)];
  const rise = (from: Run<number>[], to: Run<number>[]) => (last(from) && last(from)!.b === to[0]?.a ? `V${100 - to[0].v}` : "");
  const level = last(levels);

  const told = stretches.map((r) => {
    const own = levels.filter((l) => l.a < r.b && l.b > r.a).map((l) => pct(l.v));
    const of = { src: pointSource(a, s, r.b - 1), age: pointAge(a, s, r.b - 1) };
    return {
      title: `${when(t[r.a])} to ${r.b === n ? "now" : when(t[r.b - 1])}`,
      rows: [{ label: "Verdict", value: String(r.v), ...of }, { label: "Ceiling", value: own.join(", then ") || "none", ...of }],
      ref: chart.markers?.find((m) => m.kind === "flip" && toSec(m.t) === t[r.a])?.ref,
    };
  });

  const rv = useRoving(`0|${stretches.length - 1}`, chart);
  if (!n) return <p className="kit-blank">{chart.state_text || "no data"}</p>;
  return (
    <div className="band" role="group" aria-label={`Your exposure ceiling over ${n} sessions: arrows read each stretch, Home and End; T shows the table`} onKeyDown={rv.key}>
      <svg viewBox={`0 0 ${n} 100`} preserveAspectRatio="none" aria-hidden="true">
        <path className="area past" d={area(old)} />
        <path className="area" d={area(past)} />
        <path className="area now" d={area(live)} />
        <path className="line past" d={line(old) + rise(old, past.length ? past : live)} />
        <path className="line" d={line(past) + rise(past, live)} />
        <path className="line now" d={line(live)} />
      </svg>
      {levels.map((r) =>
        r === level && r.b === n && !open ? null : (
          <span key={r.a} className="lv" style={{ left: `${at(r.a)}%`, width: `${at(r.b - r.a)}%`, top: `calc(var(--h) * ${1 - r.v / 100})` }}>
            <i />
            <Value text={pct(r.v)} src={pointSource(a, s, r.b - 1)} age={pointAge(a, s, r.b - 1)} />
          </span>
        ),
      )}
      {stretches.map((r, i) => (
        <Button
          key={r.a}
          data-rc={`0|${i}`}
          excludeFromTabOrder={rv.cur !== `0|${i}`}
          className={`stretch${r.a === now ? " now" : ""}`}
          style={{ left: `${at(r.a)}%`, width: `${at(r.b - r.a)}%` }}
          aria-label={said(told[i].title, told[i].rows)}
          onHoverChange={(h) => setOn(h ? i : null)}
          onFocus={() => {
            setOn(i);
            rv.go(`0|${i}`);
          }}
          onBlur={() => setOn(null)}
          onPress={() => {
            const [verdict, ceiling] = told[i].rows;
            inspector.show({ title: told[i].title, ref: told[i].ref, rows: [["Verdict", verdict.value], ["Ceiling", ceiling.value], ["Source", ceiling.src], ["Age", ceiling.age]] });
          }}
        />
      ))}
      <div className="days" aria-hidden="true">
        {/* Short of room, a stretch drops its words, then its day; the last keeps both, clear of the one before it. */}
        {stretches.map((r) =>
          r === last(stretches) ? (
            <p key={r.a} className={r.a === now ? "now" : undefined} style={{ left: `${at(r.a)}%` }}>
              <span>{`${day(r.a)}, ${r.v}`}</span>
            </p>
          ) : (
            <span key={r.a} style={{ left: `${at(r.a)}%`, maxWidth: `calc(min(${at(r.b)}%, 100% - var(--last)) - ${at(r.a)}% - 8px)` }}>
              <i />
              <span>{day(r.a)}</span>
              <span>, {r.v}</span>
            </span>
          ),
        )}
      </div>
      {tail && <TailOverlay tail={tail} left={`${at(end)}%`} />}
      {!tail && level?.b === n && <i className="dot" style={{ top: `calc(var(--h) * ${1 - level.v / 100})` }} />}
      {on !== null && told[on] && <Tip at={at(stretches[on].a)} title={told[on].title} rows={told[on].rows} />}
    </div>
  );
}
