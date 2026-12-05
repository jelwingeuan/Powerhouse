/**
 * The Quiet Tape tokens (today.css) resolved to colours a canvas can use, cached. A change of
 * theme, Increase Contrast or a Contrast theme clears the cache and tells each chart to redraw.
 * Under forced colors the marks take the system colours.
 */
const VARS = { ink: "--ink", ink2: "--ink-2", inkOff: "--ink-off", hairline: "--hairline", content: "--content", accent: "--accent" };
type Name = keyof typeof VARS;
export type Tokens = Record<Name, string>;

const FORCED: Tokens = {
  ink: "CanvasText",
  ink2: "CanvasText",
  inkOff: "CanvasText",
  hairline: "CanvasText",
  content: "Canvas",
  accent: "Highlight",
};
const QUERIES = ["(prefers-color-scheme: dark)", "(prefers-contrast: more)", "(forced-colors: active)"];
const media = (q: string) => (typeof matchMedia === "function" ? matchMedia(q) : null);

let cache: Tokens | null = null;
const listeners = new Set<() => void>();

function resolve(): Tokens {
  const forced = media("(forced-colors: active)")?.matches ?? false;
  const probe = document.createElement("i"); // resolves var() and color-mix() to a colour
  document.body.appendChild(probe);
  const out = {} as Tokens;
  for (const name of Object.keys(VARS) as Name[]) {
    probe.style.color = forced ? FORCED[name] : `var(${VARS[name]})`;
    out[name] = getComputedStyle(probe).color;
  }
  probe.remove();
  return out;
}

export function tokens(): Tokens {
  return (cache ??= resolve());
}

export function onTokens(f: () => void): () => void {
  listeners.add(f);
  return () => listeners.delete(f);
}

for (const q of QUERIES) {
  media(q)?.addEventListener("change", () => {
    cache = null;
    listeners.forEach((f) => f());
  });
}
