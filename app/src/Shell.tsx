import { lazy, Suspense, useEffect, useRef, useState, ViewTransition, type FocusEvent, type ReactNode } from "react";
import { Button } from "react-aria-components";
import { inspector, useInspected } from "./inspect";
import { Inspector } from "./Inspector";
import { Journal } from "./Journal";
import { Icon } from "./kit/Icon";
import { useLook } from "./look";
import { move, PLACE } from "./motion";
import { Plans } from "./Plans";
import { PlanSheet } from "./PlanSheet";
import { settings, SettingsSheet } from "./Settings";
import { DISCLAIMER, Ring, ServiceLine, Today } from "./Today";
import { linkOf, NOT_INSTALLED, useCoreReason, type Link, type TodayModel } from "./useToday";
import "./shell.css";

/** The sidebar, in order, on ⌘1–7 (Ctrl on Windows). Health is a place too, on ⌘0, opened from the running state above them. */
export const PLACES = [
  { group: "Watch", name: "Today", icon: "sun" },
  { group: "", name: "Your plans", icon: "route" },
  { group: "", name: "Events", icon: "calendar" },
  { group: "Learn", name: "Journal", icon: "notebook-pen" },
  { group: "", name: "Analysis", icon: "chart-line" },
  { group: "", name: "Practice", icon: "graduation-cap" },
  { group: "", name: "Guide", icon: "book-open" },
] as const;
type Place = (typeof PLACES)[number]["name"] | "Health";

// The ? sheet (react-aria's overlays) loads the first time it opens; Analysis with
// its charts, and the places few days need, the first time you go there, so Today never pays for them.
const KeySheet = lazy(() => import("./KeySheet"));
const Analysis = lazy(() => import("./Analysis"));
const Practice = lazy(() => import("./Practice"));
const Guide = lazy(() => import("./Guide"));
const Events = lazy(() => import("./Events").then((m) => ({ default: m.Events })));
const Health = lazy(() => import("./Health").then((m) => ({ default: m.Health })));

export const windows = () => document.documentElement.dataset.os === "windows";
/** The key held for a digit, as it is written before one. */
export const modKey = () => (windows() ? "Ctrl+" : "⌘");
const typing = (t: EventTarget | null) => t instanceof HTMLElement && !!t.closest("input:not([type=radio], [type=checkbox]), textarea, select, [contenteditable], [role=menu]");

/**
 * Whether Powerhouse runs and how many feeds it hears, with the oldest one's ring; the rest is in the tooltip.
 * It opens Health, so it's there in every state of the link.
 */
function Running({ model, link, digits, current, onOpen }: { model: TodayModel | null; link: Link; digits: boolean; current: boolean; onOpen: (keyboard: boolean) => void }) {
  const installed = useCoreReason() !== NOT_INSTALLED;
  const live = link.state === "live" ? model : null;
  const word = live ? live.mode.words.split(":")[0] : link.state === "held" ? "Waiting" : link.state === "starting" && installed ? "Starting" : "Not running";
  const feeds = model && `${live ? model.feeds.filter((f) => f.state !== "blind").length : 0} of ${model.feeds.length} feeds`;
  return (
    <button
      type="button"
      className="loc running"
      aria-label={`${[word, feeds].filter(Boolean).join(", ")}, opens Health`}
      aria-current={current ? "page" : undefined}
      aria-keyshortcuts={`${windows() ? "Control" : "Meta"}+0`}
      title={live ? [live.mode.words, ...live.feeds.map((f) => `${f.feed} ${f.state === "blind" ? "blind" : f.age}`)].join("\n") : word}
      onClick={(e) => onOpen(e.detail === 0)}
    >
      <strong>
        <Ring fill={live ? Math.max(0, ...live.feeds.map((f) => f.ring)) : 1} blind={!live || live.feeds.some((f) => f.state === "blind")} />
        <span className="name">{word}</span>
      </strong>
      {digits ? <span className="kd digit">{modKey()}0</span> : feeds && <span className="kd">{feeds}</span>}
    </button>
  );
}

const MOVED = "powerhouse.moved.seen";

/** What this version moved, said once to an owner from before it: one whose first plan is already written. */
function Moved({ model, onDone }: { model: TodayModel | null; onDone: () => void }) {
  const [seen, setSeen] = useState(() => localStorage.getItem(MOVED) === "1");
  const plan = model?.setup?.steps.find((s) => s.id === "plan")?.state;
  const done = () => {
    localStorage.setItem(MOVED, "1");
    setSeen(true);
  };
  useEffect(() => {
    if (plan && plan !== "done") done(); // new here: nothing moved for them, and their first plan mustn't bring it up
  }, [plan]);
  if (seen || plan !== "done") return null;
  return (
    <div className="moved">
      <p>
        Moved in this version: Health opens from Running, at the top left. Look is in Settings. Keys are in the Guide. The digits changed: hold {modKey().replace("+", "")} to see them.
      </p>
      <Button
        className="action"
        onPress={() => {
          done();
          onDone();
        }}
      >
        Got it
      </Button>
    </div>
  );
}

/**
 * The main window: sidebar, content and, once something is selected, the inspector. Keyboard first and instant: ⌘1–7 and ⌘0 (Ctrl+1–7, Ctrl+0)
 * go to a place with no transition (a click crossfades in 200 ms), holding ⌘ (Ctrl) shows the digits, ? lists every key,
 * J/K move through the rows of a list, Esc closes the inspector. Focusing a row that names a
 * record shows it in the inspector.
 */
export function Shell({ model, link = linkOf(model) }: { model: TodayModel | null; link?: Link }) {
  const [at, go] = useState<Place>("Today");
  const [plan, setPlan] = useState<string | null>(null); // a plan another place asked to open
  const setAt = (place: Place, keyboard: boolean) =>
    move(() => {
      inspector.show(null); // its record was the last page's
      setPlan(null);
      go(place);
    }, keyboard);
  // A plan another place asked to open: its row morphs into Plan detail's header.
  const openPlan = (id: string, keyboard: boolean) =>
    move(() => {
      inspector.show(null);
      go("Your plans");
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
      if (mod && !e.altKey && /^[0-7]$/.test(e.key)) {
        e.preventDefault();
        setDigits(false);
        setAt(e.key === "0" ? "Health" : PLACES[Number(e.key) - 1].name, true);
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

  const mod = modKey();
  const held = link.state === "held"; // the numbers are the last ones: every place marks them (kit/rail.css, today.css)
  let body: ReactNode;
  if (at === "Today") body = <Today model={model} link={link} onPlan={openPlan} />;
  else if (at === "Your plans")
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
        {at === "Analysis" ? (
          <Suspense fallback={<p className="meta pad">Reading the market view…</p>}>
            <Analysis asOf={model?.as_of ?? ""} onPlan={openPlan} />
          </Suspense>
        ) : at === "Events" ? (
          <Events model={model} onPlan={openPlan} />
        ) : at === "Journal" ? (
          <Journal asOf={model?.as_of ?? ""} />
        ) : at === "Health" ? (
          <Health model={model} link={link} onToday={(keyboard) => setAt("Today", keyboard)} />
        ) : at === "Practice" ? (
          <Suspense fallback={<p className="meta pad">Reading your practice sessions…</p>}>
            <Practice />
          </Suspense>
        ) : (
          <Guide />
        )}
      </>
    );

  return (
    <div className={`shell${digits ? " digits" : ""}${inspecting ? " inspecting" : ""}${held ? " held" : ""}`}>
      <nav className="sidebar" aria-label="Sidebar">
        <Running model={model} link={link} digits={digits} current={at === "Health"} onOpen={(keyboard) => setAt("Health", keyboard)} />
        {PLACES.map((p, i) => (
          <div key={p.name} className={p.group && i ? "gap" : undefined}>
            {p.group && <h2 className="sr-only">{p.group}</h2>}
            <button
              type="button"
              className="loc"
              aria-label={i === 0 && needs ? `Today, ${needs} need you` : undefined}
              aria-current={p.name === at ? "page" : undefined}
              aria-keyshortcuts={`${windows() ? "Control" : "Meta"}+${i + 1}`}
              onClick={(e) => setAt(p.name, e.detail === 0) /* detail 0: Enter or Space */}
            >
              <Icon name={p.icon} />
              <span className="name">{p.name}</span>
              {digits ? (
                <span className="kd digit" aria-hidden="true">
                  {mod}
                  {i + 1}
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
          {now === "gauge" && <p className="side-note">{DISCLAIMER}</p>}
        </div>
      </nav>
      <div className="content" ref={main} tabIndex={-1} onFocus={focus}>
        {/* While it reconnects, the service's own note is drawn there. */}
        {!held && <Moved model={model} onDone={() => main.current?.focus({ preventScroll: true })} />}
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
          <KeySheet onClose={() => setSheet(false)} />
        </Suspense>
      )}
    </div>
  );
}
