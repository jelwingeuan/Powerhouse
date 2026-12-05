import type { CSSProperties } from "react";
import { age, spoken } from "./format";
import type { Analysis, When } from "./types";

/** A series or a marker: its source key, per-point source keys and as_of when they vary. */
type Owner = { src: string; srcs?: string[] | null; asof?: When | When[] | null };

/** The display label of point i's source. */
export function pointSource(a: Analysis, o: Owner, i = 0): string {
  const key = o.srcs?.[i] || o.src;
  return a.sources[key]?.label ?? key;
}

/** Point i's age: from its own as_of when the core gives one, else its source's age (or its state, e.g. "off"). */
export function pointAge(a: Analysis, o: Owner, i = 0): string {
  const at = Array.isArray(o.asof) ? o.asof[i] : o.asof;
  if (at != null) return age(at, a.as_of);
  const src = a.sources[o.srcs?.[i] || o.src];
  return src?.age ?? src?.state ?? "";
}

/** A value read as one element with its source and age; holding Alt (Option) shows them beside it. */
export function Value(p: { text: string; src: string; age: string; className?: string; style?: CSSProperties }) {
  const { text, src, age, className = "", style } = p;
  return (
    <span className={`pv ${className}`} style={style} data-src={src} data-age={age}>
      {text}
      <span className="sr-only">{`, ${src}, ${spoken(age)} old`}</span>
    </span>
  );
}

export type TipRow = { label: string; value: string; src: string; age: string };

/** What a keyboard move reads aloud: when, then each value with its source and age in words. */
export const said = (title: string, rows: TipRow[]) =>
  [title, ...rows.map((r) => `${r.label} ${r.value}, ${r.src}, ${spoken(r.age)} old`)].join(". ");

/** The tooltip at `at` (% of the plot width): when, then each value with its source and age.
 *  Silent: the chart's live region reads keyboard moves (`said`), never a hover. */
export function Tip({ at, title, rows }: { at: number; title: string; rows: TipRow[] }) {
  const side = at < 60 ? { left: `calc(${at}% + 12px)` } : { right: `calc(${100 - at}% + 12px)` };
  return (
    <div className="kit-tip" style={side}>
      <p className="kit-tip-when">{title}</p>
      {rows.map((r) => (
        <p key={r.label}>
          <span className="meta">{r.label} </span>
          {r.value}
          <span className="meta">{` · ${r.src} · ${r.age}`}</span>
        </p>
      ))}
    </div>
  );
}

// Hold Alt (Option) for provenance on every visible value. Alt-up is swallowed so it never
// opens the window menu on Windows.
if (typeof window !== "undefined") {
  const show = (on: boolean) => document.documentElement.classList.toggle("prov", on);
  window.addEventListener("keydown", (e) => {
    if (e.key === "Alt") show(true);
  });
  window.addEventListener("keyup", (e) => {
    if (e.key === "Alt") {
      e.preventDefault();
      show(false);
    }
  });
  window.addEventListener("blur", () => show(false));
}
