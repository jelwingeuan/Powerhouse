import { lazy, Suspense, useEffect, useRef, useState, ViewTransition, type FocusEvent, type ReactNode } from "react";
import { Button } from "react-aria-components";
import { inspector, useInspected } from "./inspect";
import { Inspector } from "./Inspector";
import { Journal } from "./Journal";
import { Icon } from "./kit/Icon";
import { LOOKS, useLook, type Look } from "./look";
import { move, PLACE } from "./motion";
import { Plans } from "./Plans";
import { PlanSheet } from "./PlanSheet";
import { settings, SettingsSheet } from "./Settings";
import { Disclaimer, DISCLAIMER, Ring, ServiceLine, Today } from "./Today";
import { linkOf, type Link, type TodayModel } from "./useToday";
import "./shell.css";

/** The sidebar, in the spec's order, on ⌘1–9 and ⌘0 (Ctrl on Windows). */
export const PLACES = [
  { group: "Watch", name: "Today", icon: "sun" },
  { group: "", name: "Your plans", icon: "route" },
  { group: "", name: "Ideas", icon: "lightbulb" },
  { group: "", name: "Holdings", icon: "layers" },
  { group: "", name: "Events", icon: "calendar" },
  { group: "Learn", name: "Journal", icon: "notebook-pen" },
  { group: "", name: "Analysis", icon: "chart-line" },
  { group: "", name: "Review", icon: "history" },
  { group: "", name: "Practice", icon: "graduation-cap" },
  { group: "System", name: "Health", icon: "activity" },
] as const;

// The ? sheet and the look menu (react-aria's overlays) load the first time they open; Analysis with
// its charts, and the places few days need, the first time you go there, so Today never pays for them.
const KeySheet = lazy(() => import("./KeySheet"));
const LookMenu = lazy(() => import("./LookMenu"));
const Analysis = lazy(() => import("./Analysis"));
const Practice = lazy(() => import("./Practice"));
const Events = lazy(() => import("./Events").then((m) => ({ default: m.Events })));
const Health = lazy(() => import("./Health").then((m) => ({ default: m.Health })));

/** A place's digit: 1–9, then 0 for the tenth. */
const digit = (i: number) => (i + 1) % 10;

export const windows = () => document.documentElement.dataset.os === "windows";
const typing = (t: EventTarget | null) => t instanceof HTMLElement && !!t.closest("input:not([type=radio], [type=checkbox]), textarea, select, [contenteditable], [role=menu]");

/** The places the core has no data for yet: that, in one line, and what does its job today, a press away. */
const LATER: Record<string, { not: string; use: string; at: number; tab?: "Me" }> = {
  Ideas: { not: "Powerhouse doesn't look for ideas yet.", use: "Your watchlist on Today has the names you follow, with their last prices. A plan starts from any of them.", at: 0 },
  Holdings: { not: "Powerhouse doesn't read your holdings yet.", use: "Your plans show how far each price is from your entry, stop and target, and keep the fills you record.", at: 1 },
  Review: { not: "Powerhouse doesn't write a review yet.", use: "Analysis has a Me tab: how your plans turned out in R, by setup, and how often Powerhouse's market calls held.", at: 6, tab: "Me" },
};

function Later({ name, onGo }: { name: string; onGo: (at: number, keyboard: boolean, tab?: "Me") => void }) {
  const { not, use, at, tab } = LATER[name];
  return (
    <main className="page">
      <header className="top">
        <h1 className="section-title">{name}</h1>
        <p className="big">{not}</p>
        <p className="lead">{use}</p>
        <Button className="action primary" onPress={(e) => onGo(at, e.pointerType === "keyboard", tab)}>
          {`Open ${PLACES[at].name}`}
        </Button>
      </header>
      <div className="board">
        <Disclaimer />
      </div>
    </main>
  );
}

/** The mode and how many feeds are heard, with the oldest one's ring; the rest is in the tooltip. `held`: none is, for now. */
function Running({ mode, feeds, held }: Pick<TodayModel, "mode" | "feeds"> & { held: boolean }) {
  if (held)
    return (
      <p className="running">
        <strong>
          <Ring fill={1} blind /> Waiting
        </strong>
        <span className="meta">
          0 of {feeds.length} feeds
        </span>
      </p>
    );
  return (
    <p className="running" title={[mode.words, ...feeds.map((f) => `${f.feed} ${f.state === "blind" ? "blind" : f.age}`)].join("\n")}>
      <strong>
        <Ring fill={Math.max(0, ...feeds.map((f) => f.ring))} blind={feeds.some((f) => f.state === "blind")} />
        {mode.words.split(":")[0]}
      </strong>
      <span className="meta">
        {feeds.filter((f) => f.state !== "blind").length} of {feeds.length} feeds
      </span>
    </p>
  );
}

/** The look switch: its menu opens beside it. */
function LookSwitch({ now }: { now: Look }) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const name = LOOKS.find((l) => l.id === now)!.name;
  return (
    <>
      <button type="button" className="loc" ref={button} aria-label={`Look, ${name}`} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="layout-panel-left" />
        <span className="name">Look</span>
        {now === "gauge" && <span className="kd">{name}</span>}
      </button>
      {open && (
        <Suspense>
          <LookMenu trigger={button} onClose={() => setOpen(false)} />
        </Suspense>
      )}
    </>
  );
}

/**
 * The main window: sidebar, content and, once something is selected, the inspector. Keyboard first and instant: ⌘1–9 and ⌘0 (Ctrl+1–9, Ctrl+0)
 * go to a place with no transition (a click crossfades in 200 ms), holding ⌘ (Ctrl) shows the digits, ? lists every key,
 * J/K move through the rows of a list, Esc closes the inspector. Focusing a row that names a
 * record shows it in the inspector.
 */
export function Shell({ model, link = linkOf(model) }: { model: TodayModel | null; link?: Link }) {
  const [at, go] = useState(0);
  const [plan, setPlan] = useState<string | null>(null); // a plan another place asked to open
  const [tab, setTab] = useState<"Me">(); // the Analysis tab Review asked for
  const setAt = (i: number, keyboard: boolean, tab?: "Me") =>
    move(() => {
      setPlan(null);
      setTab(tab);
      go(i);
    }, keyboard);
  // A plan another place asked to open: its row morphs into Plan detail's header.
  const openPlan = (id: string, keyboard: boolean) =>
    move(() => {
      go(1);
      setPlan(id);
    }, keyboard, "plan");
  const [digits, setDigits] = useState(false);
  const [sheet, setSheet] = useState(false);
  const inspecting = useInspected() !== null;
  const now = useLook();
  const needs = now === "gauge" ? (model?.needs_you.length ?? 0) : 0; // approach keeps Needs you in view
  const main = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const hold = (e: KeyboardEvent) => e.key === (windows() ? "Control" : "Meta");
    const down = (e: KeyboardEvent) => {
      if (hold(e)) setDigits(true);
      const mod = windows() ? e.ctrlKey : e.metaKey;
      if (mod && !e.altKey && /^[0-9]$/.test(e.key)) {
        e.preventDefault();
        setDigits(false);
        setAt((Number(e.key) + 9) % 10, true);
        requestAnimationFrame(() => main.current?.focus({ preventScroll: true }));
        return;
      }
      if (mod && !e.altKey && e.key === ",") {
        e.preventDefault();
        setDigits(false);
        settings.open();
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey || typing(e.target)) return;
      if (e.key === "Escape") inspector.close();
      else if (e.key === "?") {
        e.preventDefault();
        setSheet(true);
      } else if (e.key === "j" || e.key === "k") {
        const rows = [...(main.current?.querySelectorAll<HTMLElement>("[data-item]") ?? [])];
        if (!rows.length) return;
        e.preventDefault();
        const now = rows.findIndex((r) => r.contains(document.activeElement));
        const next = now < 0 ? 0 : Math.max(0, Math.min(rows.length - 1, now + (e.key === "j" ? 1 : -1)));
        rows[next].focus();
      }
    };
    const up = (e: KeyboardEvent) => hold(e) && setDigits(false);
    const off = () => setDigits(false);
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", off);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
      window.removeEventListener("blur", off);
    };
  }, []);

  // A row that names a record (data-ref) opens it in the inspector when it takes focus.
  const focus = (e: FocusEvent) => {
    const row = (e.target as HTMLElement).closest<HTMLElement>("[data-ref]");
    if (row) inspector.show({ title: row.dataset.title ?? row.dataset.ref!, rows: [], ref: row.dataset.ref });
  };

  const mod = windows() ? "Ctrl+" : "⌘";
  const place = PLACES[at].name;
  const held = link.state === "held"; // the numbers are the last ones: every place marks them (kit/rail.css, today.css)
  let body: ReactNode;
  if (at === 0) body = <Today model={model} link={link} onPlan={openPlan} />;
  else if (at === 1)
    body = (
      <>
        <ServiceLine model={model} link={link} />
        <Plans key={plan ?? ""} model={model} initial={plan} />
      </>
    );
  else
    body = (
      <>
        {/* Only whether the service answers: what a feed is up to is Today's and Health's to say. */}
        <ServiceLine model={model && { ...model, banner: null }} link={link} />
        {place === "Analysis" ? (
          <Suspense fallback={<p className="meta pad">Reading the market view…</p>}>
            <Analysis asOf={model?.as_of ?? ""} onPlan={openPlan} tab={tab} />
          </Suspense>
        ) : place === "Events" ? (
          <Events model={model} onPlan={openPlan} />
        ) : place === "Journal" ? (
          <Journal asOf={model?.as_of ?? ""} />
        ) : place === "Health" ? (
          <Health model={model} link={link} onToday={(keyboard) => setAt(0, keyboard)} />
        ) : place === "Practice" ? (
          <Suspense fallback={<p className="meta pad">Reading your practice sessions…</p>}>
            <Practice />
          </Suspense>
        ) : (
          <Later name={place} onGo={setAt} />
        )}
      </>
    );

  return (
    <div className={`shell${digits ? " digits" : ""}${inspecting ? " inspecting" : ""}${held ? " held" : ""}`}>
      <nav className="sidebar" aria-label="Sidebar">
        {now === "approach" && model && <Running mode={model.mode} feeds={model.feeds} held={held} />}
        {PLACES.map((p, i) => (
          <div key={p.name} className={p.group && i ? "gap" : undefined}>
            {p.group && <h2 className="sr-only">{p.group}</h2>}
            <button
              type="button"
              className="loc"
              aria-label={i === 0 && needs ? `Today, ${needs} need you` : undefined}
              aria-current={i === at ? "page" : undefined}
              aria-keyshortcuts={`${windows() ? "Control" : "Meta"}+${digit(i)}`}
              onClick={(e) => setAt(i, e.detail === 0) /* detail 0: Enter or Space */}
            >
              <Icon name={p.icon} />
              <span className="name">{p.name}</span>
              {digits ? (
                <span className="kd digit" aria-hidden="true">
                  {mod}
                  {digit(i)}
                </span>
              ) : (
                i === 0 && needs > 0 && <span className="kd">{needs}</span>
              )}
            </button>
          </div>
        ))}
        <div className="side-foot">
          <button type="button" className="loc" aria-keyshortcuts={`${windows() ? "Control" : "Meta"}+,`} onClick={settings.open}>
            <Icon name="settings" />
            <span className="name">Settings</span>
            {now === "gauge" && <span className="kd">{mod},</span>}
          </button>
          <LookSwitch now={now} />
          <button type="button" className="loc" onClick={() => setSheet(true)}>
            <Icon name="keyboard" />
            <span className="name">Keys</span>
            {now === "gauge" && <span className="kd">?</span>}
          </button>
          {now === "gauge" && <p className="side-note">{DISCLAIMER}</p>}
        </div>
      </nav>
      <div className="content" ref={main} tabIndex={-1} onFocus={focus}>
        {/* One stable boundary, so a move into a plan keeps the list until Plan detail is ready. */}
        <Suspense fallback={<p className="meta pad">Reading…</p>}>
          <ViewTransition default={PLACE}>
            <div>{body}</div>
          </ViewTransition>
        </Suspense>
      </div>
      <Inspector />
      <PlanSheet model={model} />
      <SettingsSheet />
      {sheet && (
        <Suspense>
          <KeySheet mod={mod} onClose={() => setSheet(false)} />
        </Suspense>
      )}
    </div>
  );
}
