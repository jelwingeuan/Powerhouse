import type { IconName } from "../kit/Icon";
import type { NextItem, TodayModel } from "../useToday";

/**
 * Today's rows, split out of the core's one-line texts ("NVDA · P-12 · discipline gate · max
 * entries per session reached") so a layout can give each part its own cell. Every word stays
 * the core's: only the dots between them go and the first letter is raised.
 */

export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
/** "did you enter NVDA?" ends itself, so no comma after it. */
const phrase = (parts: string[]) => cap(parts.join(", ").replace(/\?, /g, "? "));

const ICONS: [RegExp, IconName][] = [
  [/stop breach/i, "octagon-alert"],
  [/\b(entry|zone)\b/i, "locate"],
  [/\bhalt/i, "pause"],
  [/^\d+-[KQ]\b|^S-\d|\bfil(ed|ing)/i, "file-text"],
];
const iconOf = (what: string): IconName => ICONS.find(([re]) => re.test(what))?.[1] ?? "flag";

/** What every row has. `symbol` is the ticker, or "End of day", "Blind"; "" when the core named none. */
type Row = { id: string; text: string; symbol: string; what: string; icon: IconName; source: string; age: string };

export type Need = TodayModel["needs_you"][number] &
  Row & {
    kind: "p0" | "alert" | "eod" | "gate";
    /** The mark's name: what its shape and colour say. */
    label: string;
    /** Act now or blocked: the only two things drawn in red. */
    critical: boolean;
    /** "Discipline gate", and the plan it holds back. */
    gate: string | null;
    plan: string | null;
  };

const LABEL: Record<string, string> = { "◉": "P0", "✕": "gate failed", "!": "attention" };

export function needOf(n: TodayModel["needs_you"][number]): Need {
  const parts = n.text.split(" · ");
  const symbol = parts.length > 1 ? parts.shift()! : "";
  const kind = n.id.startsWith("gate:") ? "gate" : n.id.startsWith("eod:") ? "eod" : n.glyph === "◉" ? "p0" : "alert";
  const [plan, gate] = kind === "gate" ? parts.splice(0, 2) : [];
  const what = phrase(parts);
  const critical = n.glyph !== "!";
  return {
    ...n, kind, symbol, what, critical,
    label: LABEL[n.glyph],
    gate: gate ? cap(gate) : null,
    plan: plan ?? null,
    // A gate that couldn't be checked ("!") hasn't failed, so it gets no cross.
    icon: kind === "p0" ? "octagon-alert" : kind === "eod" ? "clipboard-pen" : kind === "gate" ? (critical ? "circle-x" : "list-checks") : iconOf(what),
  };
}

export type Seen = TodayModel["since"]["items"][number] & Row;

/** A since row's text ends with its source and its age. */
export function sinceOf(s: TodayModel["since"]["items"][number]): Seen {
  const parts = s.text.split(" · ");
  const [source = "", age = ""] = parts.length > 2 ? parts.splice(-2) : [];
  const symbol = parts.length > 1 ? parts.shift()! : "";
  const what = phrase(parts);
  return { ...s, symbol, what, source, age, icon: iconOf(what) };
}

/** The failed gates by plan id: these plans are blocked. A gate that couldn't be checked doesn't count. */
export const blockedPlans = (m: TodayModel): Map<string, Need> =>
  new Map(m.needs_you.map(needOf).flatMap((n) => (n.kind === "gate" && n.critical && n.plan ? [[n.plan, n] as const] : [])));

/** The first of the core's `next` this app can show; `card` says whether that one's card is there. Past a
 *  card you closed, with nothing after it, the day is as calm as the core's quiet line says. */
export function nextOf(m: TodayModel, card: (id: string) => boolean): NextItem | undefined {
  const next = m.next ?? [];
  const shown = next.find(({ id }) => (id === "connect" || id === "setup" ? card(id) : /^(plan:.*|feed|write|calm)$/.test(id) || m.needs_you.some((n) => n.id === id)));
  if (shown || !next.length || !m.quiet_line || m.mode.label !== "RUN") return shown;
  return { id: "calm", text: `${m.quiet_line.split(" · ")[0]}.` };
}

/** Nothing needs you and no feed is blind: the only state the quiet-day drawing shows in. */
export const quietDay = (m: TodayModel) =>
  !!m.quiet_line && !m.needs_you.length && !m.blind.length && !m.banner && m.feeds.every((f) => f.state !== "blind");
