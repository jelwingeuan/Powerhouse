import type { ReactNode } from "react";
import { ChartFrame } from "./kit/ChartFrame";
import { MINUS } from "./kit/format";
import type { Analysis, Chart } from "./kit/types";
import "./analysis.css";

/** What Market and Me share: a chart's section, the key figures over them, and the grey ramp. */

const DOT = " · ";
/** "n 6" and "with a gate override" as sentences: "n 6." and "With a gate override." */
const sentence = (s: string) => `${/^n \d/.test(s) ? s : s.charAt(0).toUpperCase() + s.slice(1)}${/[.!?]$/.test(s) ? "" : "."}`;

/** The core joins its facts with middle dots, for one line of text. Here each is a sentence: the
 *  finding, with a stopped feed before it, then what limits it. Those say what "partial" is short of. */
function plain(c: Chart): Chart {
  const facts = c.headline?.split(DOT) ?? [];
  const stopped = /^(Stale|Blind)$/.test(facts[0]) ? [facts.splice(0, 2).join(", ")] : [];
  const notes = [...facts.slice(1), ...(c.state_text?.split(DOT) ?? [])].filter((s) => !facts[0]?.includes(s));
  return {
    ...c,
    headline: [...stopped, ...facts.slice(0, 1)].map(sentence).join(" ") || null,
    state: c.state === "partial" ? "ok" : c.state,
    state_text: notes.map(sentence).join(" ") || null,
  };
}

export const Panel = ({ a, chart, aside, children }: { a: Analysis; chart: Chart; aside?: string; children: ReactNode }) => (
  <ChartFrame analysis={a} chart={plain(chart)} aside={aside} explain={false}>
    {children}
  </ChartFrame>
);

/** What a stopped feed changes everywhere, in the core's words. */
export const Banner = ({ text }: { text?: string | null }) =>
  text ? (
    <p className="banner hatch" role="status">
      <span>{sentence(text.replace(DOT, ": ").split(DOT).join(", "))}</span>
    </p>
  ) : null;

/** One key figure: the quiet word, the value, then its sample (`n`), source and age. */
export const Figure = ({ label, src, age, n, children }: { label: string; src: string; age: string; n?: number; children: ReactNode }) => (
  <div>
    <dt>{label}</dt>
    <dd>{children}</dd>
    <dd className="meta">
      {n !== undefined && <span>n {n}</span>}
      <span>
        {src} {age}
      </span>
    </dd>
  </div>
);

/** The signed pair, by the sign it prints: for results and changes only. */
export const toneOf = (text: string) => (text.startsWith("+") ? "up" : text.startsWith(MINUS) ? "down" : "");

/** A cell's or a swatch's fill on the grey ramp, or a dashed outline when it has no value. */
export const Ramp = ({ step }: { step?: number | null }) => (
  <svg className="mk-ramp" aria-hidden="true" preserveAspectRatio="none">
    {step ? <rect width="100%" height="100%" rx="3" style={{ fill: `var(--ramp-${step})` }} /> : <rect width="100%" height="100%" rx="3" className="mk-dash" />}
  </svg>
);
