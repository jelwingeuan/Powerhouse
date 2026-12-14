# UI v2 step 7: polish audit

These are the code-checkable items from `prompts/powerhouse-ui-spec.md` §4 (Rulings 1–13 and
"Settled by rule") and from "DONE FOR THE UI MEANS" in `prompts/trading-powerhouse.md`.
Paths are relative to `app/`. Status is one of: holds, fixed, not code-checkable, out of scope.

| Item | Status | Evidence |
|---|---|---|
| No UI, tray, tooltip, flyout or error string says Buy, Sell, Trade, Send, Execute or Place, in any case | fixed (test added) | The per-screen goldens already checked this. The new `src/strings.test.ts` scans every string literal, template literal and JSX text in `src/`, the `src-tauri/src/*.rs` files (tray menu `tray.rs:72-75`, flyout, errors) and `tauri.conf.json`. Allowed: the `"place"` view-transition type in `motion.ts:50`, which is never shown. Telegram and notification text come from the core, which this audit doesn't cover. |
| No AI-made entry, exit, stop, target or size | holds | The levels shown are the user's own (`PlanDetail.tsx` planText, "nothing added"). The AI has no surface: Explain is disabled (`kit/ChartFrame.tsx:175-179`), and calibration is "stated by code, never by the AI" (`Me.tsx:914`). |
| No product-tier or upgrade text on alert, toast, tray, brief or sheet | holds (test added) | No match in `src/` or `src-tauri/src`. `src/strings.test.ts` guards it. |
| Freshness ring and reachable as_of on every number on Today, Your plan and the panel | holds for prices and charts; out of scope for the rest | Prices: `Today.tsx:57` (Quote with Ring, read as value, source and age). Charts: `kit/TimeChart.tsx:281`, `PostureBand.tsx:154`. The verdict age (`Today.tsx:161`, a static ◔) and Needs you rows (`Today.tsx:235`) show source and age but no ring, because the core's Today model (`useToday.ts`) sends no ring fill or as_of for them. That needs a core field. |
| Ring on a chart's latest value only; tooltips, Alt state and table rows carry source and age; Source and Age columns can't be hidden | holds | `kit/TimeChart.tsx:279-281` (ring only when `lastOk` and no tail), `:182` (tooltip src and age), `kit/kit.css:14` (Alt provenance), `kit/ChartFrame.tsx:34-44` (table rows). Tested in `kit/ChartFrame.test.tsx:64` (no column picker) and `PostureBand.test.tsx:77`. |
| Only the live tail is hatched (stale) or fogged (blind) | holds | `kit/overlays.tsx:9-44` (tailOf, TailOverlay), `PostureBand.tsx:147-149`. |
| Signed values: grey ramp, printed and signed with U+2212 and ▲/▼, through one tested formatter | fixed | `kit/format.ts` with `kit/format.test.ts`, ramp tokens `today.css:17-21`. Routed through it: the rail's percent (`Today.tsx:35`), the verdict's ▲/▼ (`Today.tsx:149`, now `dir()`), and the Time Machine counts (`PlanDetail.tsx:511`, was `toLocaleString`). `src/strings.test.ts` now fails on any `toFixed`, `toLocaleString`, `toPrecision` or `Intl.NumberFormat` outside `kit/format.ts`. `kit/Overview.tsx` is allowed because it uses toFixed only for SVG path coordinates. Left alone: the hyphen in `PlanDetail.tsx:330` (`LIMIT lo-hi`), which is a range separator in the copied plan text and not a minus. |
| link.ink is accent 82% mixed with ink | holds | `today.css:16`, used by `kit/kit.css:8`, `analysis.css:42`, `shell.css:46`. |
| Red only for P0, a failed gate or a stop breach; P1 uncoloured | fixed (test added) | `shell.css:135` drew an invalid form field in `--critical`. It is now ink, and the field's error words carry the meaning (`Sheets.tsx:93`). The other uses are all P0, gate or breach: `Today.tsx:231` (the "!" P1 glyph stays uncoloured), `shell.css:59,67,74`. `src/strings.test.ts` fails if any `--critical` selector isn't a critical, breach or failed one. `shell.css:87` (`.row.failed`) isn't used by any component. It's dead CSS, left in place. |
| Every group statistic shows its n, none under n 30 | holds | `kit/ChartFrame.tsx:9-25` (MIN_N, "hidden · n"), `Analysis.tsx:122-170`, `Me.tsx:593,676`. Tested in `Me.test.tsx:438`. |
| Only the verdict is large type; other headlines 17 pt | holds | `today.css:65,156` (verdict 28 px), `kit/kit.css:4` (17 px headline). Every other heading is `.label` at meta size, and the flyout h1 is body size (`today.css:126`). |
| Keyboard navigation skips transitions; Reduce Motion gets plain fades | holds | `motion.ts:47-52` (keyboard type maps to nothing), `shell.css:158-161`, `today.css:166-169`. Tested in `Motion.test.tsx:47,131`. |
| Quiet-day visual off under Reduce Motion and while hidden | holds | `Today.tsx:456` (`!still && visible`), `motion.ts` useVisible. Tested in `Motion.test.tsx:164`. |
| "Explain this chart" shows "AI off" with no AI | holds | `kit/ChartFrame.tsx:175-179`. Tested in `kit/ChartFrame.test.tsx:78-85`. |
| No stat tiles or sparkline tiles | holds | No tile or sparkline component or class anywhere in `src/`. |
| Analysis ⌘7, Review 8, Health 9 | holds for 7 and 8; Health deviates on purpose | `Shell.tsx:12-23`, tested in `Shell.test.tsx:28-29`. Practice took ⌘9 and Health moved to ⌘0, per `docs/day-trading.md:190`. That decision came after ruling 2, and the owner should confirm it. |
| Today shows at most the one 68 px posture band | holds | `Today.tsx:451` is the only chart on Today. The quiet-day canvas is a decoration (`aria-hidden`), not a chart. |
| Icon-only controls and charts have accessible names | holds | Glyph buttons carry aria-label (`Me.tsx:899`, `Today.tsx:320`, `Analysis.tsx:76,289`, `PlanDetail.tsx:278`). Charts have role and label (`kit/TimeChart.tsx:235`, `kit/Overview.tsx:32`, `PostureBand.tsx:116`, `Me.tsx:676`). Decorative SVG and rings are `aria-hidden`, and glyphs use `role="img"` (`Today.tsx:231`). |
| Since you last looked keeps its unread marker | holds | `Today.tsx:303`, `today.css:160-161`. Tested in `Motion.test.tsx:185`. |
| PR screenshots use synthetic fixtures only (ruling 13) | not code-checkable | This is a process rule. The goldens in `src/contracts/` are synthetic. |
| Feed silenced 3 min: ring, banner and hatch everywhere; numbers vanish | holds in the app | `Today.tsx` BlindBanner, blind row hatch and a blank price (tested in `Today.test.tsx:53-66`). Telegram and the brief belong to the core. |

## Manual OS reviews for the owner

These can't be checked from code:

- VoiceOver on every place (Mac): value, source and age read together.
- Narrator at 100% and 150% text size (Windows).
- A Windows Contrast theme: stale and blind add a border and a word.
- Greyscale on both OSes: no state carried by colour alone.
- P0 toasts on Windows: urgent or reminder, stays until acted on, plays the P0 tone, gets through Do Not Disturb.
- Tray states at 16 px on light and dark taskbars, with their words in the tooltip and flyout.
- Mica falls back to solid with Transparency effects off, and no number sits on it.
