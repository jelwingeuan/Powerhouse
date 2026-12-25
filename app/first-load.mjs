// Adds up the JS and CSS the first page loads at once, from dist/index.html (after vite build), and fails above LIMIT.
import { readFileSync } from "node:fs";

// v1.4.0's sum, 525466 bytes, plus 5%
const LIMIT = 551739;

const dist = new URL("dist/", import.meta.url);
const html = readFileSync(new URL("index.html", dist), "utf8");
const files = new Set();
const add = (url) => {
  if (files.has(url.href)) return;
  files.add(url.href);
  // What it imports statically; import("…") is loaded later, so it doesn't count.
  if (url.pathname.endsWith(".js")) for (const [, to] of readFileSync(url, "utf8").matchAll(/\b(?:import|from)\s*["'`](\.{1,2}\/[^"'`]+\.js)["'`]/g)) add(new URL(to, url));
};
for (const [, path] of html.matchAll(/(?:src|href)="\/?([^"]+\.(?:js|css))"/g)) add(new URL(path, dist));
if (!files.size) throw new Error("no JS or CSS found in dist/index.html");

const sum = [...files].reduce((n, f) => n + readFileSync(new URL(f)).length, 0);
console.log(`First load: ${sum} bytes in ${files.size} files, limit ${LIMIT}`);
if (sum > LIMIT) process.exit(1);
