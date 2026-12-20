import { expect, test } from "vitest";

/**
 * Whole-app checks on the source text (DONE FOR THE UI MEANS; spec §4, UI v2 decisions). The
 * per-screen tests check what renders; these catch the strings and numbers no golden reaches:
 * the tray menu and tooltip, the flyout, sheets, errors and aria labels.
 */
const raw = (g: Record<string, unknown>) => Object.entries(g as Record<string, string>).filter(([p]) => !/\.test\.tsx?$/.test(p));
const app = raw(import.meta.glob(["./**/*.{ts,tsx}", "!./**/*.test.*"], { eager: true, query: "?raw", import: "default" }));
const rust = raw(import.meta.glob("../src-tauri/src/*.rs", { eager: true, query: "?raw", import: "default" }));
const conf = raw(import.meta.glob("../src-tauri/tauri.conf.json", { eager: true, query: "?raw", import: "default" }));
const css = raw(import.meta.glob(["./**/*.css"], { eager: true, query: "?raw", import: "default" }));

const BANNED = /\b(buy|sell|trade|send|execute|place)/i;
/** View-transition type names (motion.ts): CSS idents no one sees or hears. */
const NOT_SHOWN = new Set(['motion.ts:"place"']);

/** The text a person could see or hear: string and template literals and JSX text, comments dropped. */
function literals(src: string): string[] {
  const code = src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`])\/\/.*$/gm, "$1");
  return [...code.matchAll(/"(?:[^"\\\n]|\\.)*"|`(?:[^`\\]|\\.)*`|>[^<>{}=;()]*[A-Za-z][^<>{}=;()]*</g)].map((m) => words(m[0]));
}

/** A template literal's own words: its ${…} code (identifiers like PLACES) taken out. */
function words(s: string): string {
  if (!s.startsWith("`")) return s;
  for (let prev = ""; prev !== s; ) [prev, s] = [s, s.replace(/\{[^{}]*\}/g, "")];
  return s.replace(/\$/g, "");
}

test("the scan reaches the app, the Rust side and the window config", () => {
  expect(app.length).toBeGreaterThan(20);
  expect(rust.map(([p]) => p.split("/").pop())).toEqual(expect.arrayContaining(["tray.rs", "flyout.rs", "lib.rs"]));
  expect(conf).toHaveLength(1);
  expect(literals('x("Open Powerhouse") // "Sell"\n<b>Full Stop</b> `${PLACES.map((p) => p.name)} places`')).toEqual(['"Open Powerhouse"', ">Full Stop<", "` places`"]);
});

test("no UI, tray, tooltip, flyout or error string says Buy, Sell, Trade, Send, Execute or Place, in any case", () => {
  const hits = [...app, ...rust, ...conf].flatMap(([path, src]) =>
    literals(src)
      .filter((s) => BANNED.test(s) && !NOT_SHOWN.has(`${path.split("/").pop()}:${s}`))
      .map((s) => `${path}: ${s}`),
  );
  expect(hits).toEqual([]);
});

test("no product-tier or upgrade text anywhere in the app", () => {
  const hits = [...app, ...rust].flatMap(([path, src]) =>
    literals(src)
      .filter((s) => /\b(upgrade|premium|pro plan|unlock|free tier|paid tier)\b/i.test(s))
      .map((s) => `${path}: ${s}`),
  );
  expect(hits).toEqual([]);
});

test("numbers are formatted only by the one shared formatter (kit/format.ts)", () => {
  // Overview draws SVG path data with toFixed: coordinates, never shown as text.
  const hits = app
    .filter(([p]) => !p.endsWith("kit/format.ts") && !p.endsWith("kit/Overview.tsx"))
    .filter(([, src]) => /\.toFixed\(|\.toLocaleString\(|\.toPrecision\(|Intl\.NumberFormat/.test(src))
    .map(([p]) => p);
  expect(hits).toEqual([]);
});

test("red is only for act or blocked: a P0, a failed gate or a stop breach", () => {
  const uses = css.flatMap(([path, src]) =>
    [...src.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{[^}]*var\(--critical\)/g)].map((m) => `${path}: ${m[1].trim()}`),
  );
  expect(uses.length).toBeGreaterThan(0);
  expect(uses.filter((u) => !/critical|breach|failed|blocked/.test(u.split(": ")[1]))).toEqual([]);
});
