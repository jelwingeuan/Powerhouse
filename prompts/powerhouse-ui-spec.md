# Powerhouse UI/UX: design director's decision

## 1. Scores

Each direction is scored from 1 to 10 on seven criteria. These are the v3 scores, from when the Mac app was to be SwiftUI. v4 builds the winner on Mac and Windows with native chrome per OS (see the end of section 2).

| Criterion | Quiet Tape (apple-native) | Dark Cockpit (pro-terminal) | Quiet Verdict (decision-first) |
|---|---|---|---|
| Clarity at a glance | 8: the sentence on top, the ring on every number | 8: the rails are excellent, but the four-tile stat row is noise | 9: L0 to L3 disclosure is the clearest model |
| Speed for daily use | 7: mouse-first, Ask field | 9: ⌘K, J/K/E/H triage, one grammar | 7: ⌘K, but extra friction by design |
| Trust / safety | 9: freshness ring, fog, unequal kill-switch friction | 8: hiding provenance behind ⌥ bends the hard rule | 10: track record on the verdict, own record at override, copy stamp |
| Calm (alert fatigue) | 9: real interruption levels, no flashing tape | 9: "Nothing needs you", gains are silent | 9: Useful/Noise loop, 9+ cap, Needs You empty by default |
| Craft / delight | 8: fog, locked door, lock-screen answers | 9: rails, ⌥ truth, the curtain, storm stack | 8: the struck-through old verdict, override record |
| Feasibility (one SwiftUI dev) | 9: stock split view, inspector, MenuBarExtra | 5: workspaces, linked panes, chords, a material that animates | 7: four surfaces with synced read state |
| Fit with Apple design language | 10: HIG-cited, system parts, no glass under numbers | 6: bottom status bar, glass in the content layer, custom hex chrome | 8: native, but adds an extra sidebar place and a footer |
| **Total (of 70)** | **60** | **54** | **58** |

## 2. Winner and grafts

**The winner is Quiet Tape.** It is the only direction built entirely from standard desktop parts (a split view with an inspector, a standard toolbar, a Settings window, a menu-bar panel and Reader windows), so it maps cleanly onto native chrome per OS. It is grounded in the pages of the HIG it cites, and it avoids the two HIG breaks in Dark Cockpit:

- a bottom status bar carrying critical information;
- Liquid Glass in the content layer.

That makes it the one a single developer can ship well, and it is the language the user asked for. It has two weaknesses:

- It doesn't say why the verdict should be believed.
- It is slow for someone who uses it all day.

The grafts below fix both.

| # | Graft | Source | What it replaces or adds |
|---|---|---|---|
| G1 | **Verdict carries its track record.** "Held 66% at this level (n 212)". Under n 30 it reads "too few calls yet". | Quiet Verdict | Adds the missing "why believe it" |
| G2 | **Own record at override.** Your history with this gate, a typed reason and a 1.5 s hold, with Cancel as the default. | Quiet Verdict | Upgrades Quiet Tape's inline "override with a reason" |
| G3 | **Copy is not taking the trade.** Copying plan text stamps the plan, and at 16:15 you're asked "Did you enter it?" with one tap. | Quiet Verdict | Keeps taken-or-skipped labels clean for Phase 2 |
| G4 | **Closest to trigger is sorted by distance, never by confidence** | Quiet Verdict | Removes the pull to chase high scores |
| G5 | **Red means "act or blocked", never "price fell".** There is no green anywhere. | Quiet Verdict + Dark Cockpit | Replaces Quiet Tape's desaturated green and red |
| G6 | **Useful / Noise on P1 and P2.** The ratio is reported per watcher every Sunday. | Quiet Verdict | Tunes noise with evidence |
| G7 | **"Nothing else needs you before the open."** as the closing line of the brief | Quiet Verdict | The calm-tech promise in words |
| G8 | **Proximity rail.** stop ├──▒▒●──┤ target, identical on every surface. The ladder is the same rail turned vertical. | Dark Cockpit | One visual grammar instead of a ladder plus mini-bars |
| G9 | **Hold ⌥ for the truth.** Every number shows its provenance at once. | Dark Cockpit | Fixes Quiet Tape's "provenance needs a click" weakness |
| G10 | **"Nothing needs you · all feeds checked 2s ago"**, the collapse on a quiet day | Dark Cockpit | Silence that is verified |
| G11 | **One grammar on two devices.** ⌘K accepts the Telegram commands and ticker-first input. | Dark Cockpit + Quiet Verdict | Replaces the plain Ask field |
| G12 | **Superhuman triage.** J/K, E done, H snooze, M mute. The list ends with "You're caught up." | Dark Cockpit | Speed on the one list read every day |
| G13 | **Ring glyph grammar in the menu bar.** The dashed ring ◌ means blind. | Dark Cockpit + Quiet Verdict | Replaces the horizon glyph, which read poorly at 16 pt |
| G14 | **"Claimed:" news and the quarantine badge** | Dark Cockpit | Makes untrusted text look untrusted |
| G15 | **Diff bars in the brief margin.** New since the last brief. | Dark Cockpit | Lets a returning reader skim |
| G16 | **R as the unit on screen.** Dollars appear only in Holdings, and never in a push. | Dark Cockpit | Keeps the screen safe to share and focused on risk |
| G17 | **Stacked storm card** | Dark Cockpit | Shows one card where there would be a flood |
| G18 | **The phone is harder to stare at than the desktop app.** No chart, ever. | Quiet Verdict | Sets the scope of the phone |

**Rejected, and why:**

- **Workspace presets, linked panes and G-chords.** They cost too much for a single developer, and the clock-suggested workspace is a second system to learn.
- **Bottom status bar.** It breaks the HIG, and the feed state moves into the toolbar mode control instead.
- **Frosted glass on stale numbers.** It puts glass in the content layer. The hatch does the same job.
- **Needs You as a separate place.** It becomes a section of Today that only appears when it has items.
- **Hold to pause.** Going safer must be one click.
- **A Live Activity for the whole session.** A 6.5-hour lock-screen tape invites staring.
- **Stat-tile sparklines.** They are decoration.
- **contentTransition on prices.** Digits snap; data doesn't animate.

**What v4 changes (2026-11-29).**

- **Mac and Windows.** The app is one Tauri 2 + React UI with native chrome per OS and the same layout on both (`prompts/research/cross-platform-stack.md`). The identity elements carry over unchanged: the verdict, the rail, the ring, the hatch and the fog. Mac values (SF fonts, ⌘ keys) stay for the Mac, and the Windows equivalents sit alongside them and in the Windows section.
- **You write the plans.** Plan surfaces are now "Your plan". The AI's only part in a plan is the **Rule check**: it checks your plan against your own rules and explains. It never proposes an entry, exit, stop, target or size, and never says whether to buy, sell or hold (`prompts/research/terms-and-regulation.md`). Override friction stays as it was.
- **New surfaces:** onboarding, a calm tier surface for the public edition, and a language switcher.

## 3. Phone: decided

**Phase 1 uses Telegram plus Pushover. Phase 1.5 adds a thin native companion called "Glance". There is never a full phone app.** The phone plan is iPhone first: Glance is iPhone only, and Android uses Telegram (with Pushover for P0) for now.

- **Phase 1 (with the build):**
  - Telegram handles commands (`/brief /since /plan /size /journal /mute /quiet /mode`), P1 pushes, P2 digests and the 16:15 questions with inline buttons. Answers given there are journalled with source=telegram and kept out of Phase 2; the label of record is the 16:15 sheet in the app.
  - Pushover handles P0 only, at emergency priority, and is on by default. It is paid, so onboarding asks once; if you decline, `ph doctor` flags P0 as Telegram-only.
  - It repeats every 2 minutes (retry 120 s) until acknowledged. Pushover stops an emergency after 3 hours at most (expire 10800 s), so a P0 still unacknowledged then goes out again as a new emergency.
  - `phd` polls the receipt every 5 s, so an ack on the phone clears the P0 in the app within 10 s, on Mac or Windows. An ack in the app cancels the phone's retries (`receipts/<id>/cancel.json`).
  - Reasons: it costs $0 plus $4.99, it's already specified, and it's two-way. Telegram alone can't get through Silent or Focus, which is why P0 never depends on it.
- **Phase 1.5 (after DONE FOR PHASE 1 is met, and only with the user's OK to pay $99 a year for the Apple Developer Program):** Glance does exactly four things.
  1. **Notifications with real interruption levels** (P0 Time Sensitive, P1 Active, P2 Passive) and actions (Acknowledge, Mute 2h, Useful/Noise).
  2. **One Live Activity per event window**, starting when the window opens, 30 minutes before CPI, NFP, FOMC or earnings on a held name, and ending when it closes, 15 minutes after (see Alerts by tier).
  3. **A lock-screen widget** with three facts: the verdict, the mode and the age of the oldest feed.
  4. **The 16:15 answer sheet.**

  How it works: the core sends APNs directly with token auth, from either OS, and the state snapshot rides in the push payload. The CloudKit private database is used only on a Mac host. That needs no server, but it is a stack decision and needs the user's OK. Building Glance still needs a Mac (`prompts/research/cross-platform-stack.md`). After Glance ships:
  - Telegram is demoted to the command line only.
  - Pushover stays as the P0 backstop, because Time Sensitive doesn't override the Silent switch and Critical Alerts need an entitlement that Powerhouse won't get.

  **Why Glance is not optional in the end:**
  - Telegram can't set interruption levels.
  - Its lock screen says "Telegram".
  - It can't do widgets or Live Activities.
  - Its bot terms bar using bot chats as ML datasets, and the evening answers are Phase 2 labels. They should be typed into something the user owns.
- **Never:** charts, idea lists, plan creation, sizes, P&L, account values, or anything shaped like a trade button. A rich phone app becomes a second trading screen in bed.

## 4. UI v2 decisions (approved 2026-12-04)

The owner approved these for UI v2. The design material is in `docs/design/ui-v2/`: `mockup-b.html` (the base), `mockup-a.html` (inspector, keys, grey ramps) and `analysis-contract.example.json` (the `/analysis` contract). The mockups are fixture-data prototypes: reuse their ideas and CSS, not their data. Where an older line in this spec disagrees, these win.

**Stack.**

- uPlot 1.6.32 and d3-array 3.2.5, pinned exactly and lazy-loaded with the screens that use them. Nothing else new: no `motion`, visx, d3-scale, GSAP or lightweight-charts, and no state library.
- Analysis charts are hand-written SVG React components. Time series use uPlot behind a thin adapter.
- Canvas draws marks only. Every chart text (axes, level labels, tooltips, markers, provenance) is DOM with tabular figures. Markers are neutral shapes, never an arrow or a triangle, which would read as a signal.
- Data comes from `GET /analysis/{view}` on the loopback API (build prompt, STACK): every value precomputed by the core with its source and as_of.
- Motion is React's built-in ViewTransition plus CSS, in the motion pass (step 6).
- Idle memory: about 178 MB total footprint (M7 debug app, Today open, flyout hidden) is the baseline, and the budget is +20%.

**Direction.** A graft built on mockup B: calm, one focal chart per view, with a 17 pt headline that states the finding. From mockup A it takes the persistent inspector, the keyboard model, grey ramps with every value printed and signed, and the dashed "no feed" honesty.

**Order.**

1. Chart kit and `/analysis`.
2. Plan detail, with the app shell: sidebar, places, inspector.
3. Analysis › Market.
4. Entries and exits (new).
5. Analysis › Me, with linked brushing.
6. Motion pass.
7. Polish.

**UI v3 (December 2026).** The owner chose both final directions, so the app has two looks over one
set of data, words and keys: **Approach**, the default (a narrow icon sidebar, prices approaching
your levels), and **Gauge** (a full sidebar, and each plan as a level gauge from stop to target). Tokens are in
`app/src/kit/kit.css`. Where v3 changed a ruling below, the ruling says so.

**Rulings.**

1. Today may show one 90-day posture band and the rails of the plans closest to trigger, and nothing else chart-like (v3). It reads "not enough data" until posture works.
2. Analysis is a place (its digit: ruling 14).
3. Analysis is the one home for calibration, postmortems, correlation and event timelines. Journal, Review, Holdings and Events link to it.
4. The plan chart is open by default: a close line with daily ranges, your levels and the markers only, no indicators.
5. The quiet-day generative visual is allowed beside, never behind, the "feeds checked" line. It is off under Reduce Motion and while the window is hidden.
6. A posture flip changes the sentence word by word inside the same 300 ms. Reduce Motion gets the plain fade.
7. Since you last looked keeps the unread marker. No sheet.
8. Every signed value is printed with its sign (U+2212 minus). Results and changes are green up and purple down, never a live price, and heatmaps keep the grey ramp (v3).
9. Each place opens with one large sentence or figure. Section titles are 20 px, sentence case (v3).
10. A new link.ink token, accent 82% mixed with ink, because `#007AFF` is 4.0:1 on white.
11. Red only for P0, a failed gate or a stop breach. P1 stays uncoloured.
12. Every group statistic shows its n, and none shows a value under n 30.
13. PR screenshots use synthetic fixtures only. Real-data checks stay local.
14. The sidebar lists only places that work (v1.5.0): Today 1, Your plans 2, Events 3, Journal 4, Analysis 5, Practice 6, Guide 7. Health is on ⌘0 and opens from the running state at the top of the sidebar, in both looks and in every state of the service. The look is chosen in Settings and the keys are listed in the Guide. This replaces the digits in the table below; Ideas, Holdings and Review come back when they work.

**Settled by rule.**

- Keyboard navigation skips transitions.
- The freshness ring sits on a chart's latest value only. Every point carries its source and age in its tooltip, its ⌥ (Alt) provenance state and its table row, whose Source and Age columns can't be hidden.
- Only a chart's live tail is hatched (stale) or fogged (blind). Points before as_of stay.
- No stat tiles or sparkline tiles.
- "Explain this chart" is left out while there is no AI (v3).
- One shared, tested number formatter.

---

# FINAL UI/UX SPEC

## Direction

**Quiet Tape.** Powerhouse is a calm instrument that feels native on Mac and on Windows. It says *whether your rules allow new entries*, how sure it is and how it knows. It goes quiet when nothing needs you, and it shows plainly when it can't see.

Its identity comes from four things:

1. the verdict sentence and its track record;
2. the freshness ring on every number;
3. the proximity rail;
4. the way blindness looks (a dashed ring, a hatch and fogged rows).

Everything else is native chrome per OS, used well: one Tauri + React UI with the same layout on both, standard macOS parts on the Mac and their Fluent equivalents on Windows (see Windows).

## Information architecture

The main window has a sidebar, content and an inspector, with the same layout on both OSes: it looks like a split view on the Mac, and on Windows the sidebar is a left nav that collapses to icons when narrow. It goes at most two levels deep.

| Group | Place | ⌘ / Ctrl | The one question |
|---|---|---|---|
| Watch | **Today** | 1 | Can I take new entries, what needs me, what changed, and what is closest? |
| | **Your plans** | 2 | What am I waiting for? The plans I wrote, grouped as Near, Watching, Triggered, Invalidated, Expired, then my watchlist: names I watch without a plan, kept in `watchlist.yaml` in the data folder (empty by default). |
| | **Ideas** | 3 | Which names passed the screens I defined? Sorted by edge-signal-aggregator score: a screen result, not advice. The AI explains why a name passed, not what to do. The only verbs are Watch, which adds the name to the watchlist (or removes it), and Write plan, which opens an empty plan with only the ticker filled in. |
| | **Holdings** | 4 | How does what I hold stand against my rules? Distance to my stop, open R, events in the window, correlation. |
| | **Events** | 5 | What's scheduled, and is event mode on? |
| Learn | **Journal** | 6 | What did it call, what did I do, and how did it turn out? |
| | **Analysis** | 7 | What do the charts show about the market, my plans and me? One focal chart per view, each under a 17 pt headline that states the finding. |
| | **Review** | 8 | Am I improving, and is the model trustworthy? Also holds the archive of briefs and reviews. |
| System | **Health** | 9 | Can it see, and what does it cost? Feeds, watchers, alert log, spend, trips, backups ("no local backup" until a disk is named) and restore tests. |

The group was called Trade in v3. It is Watch (default) so that no surface string says Trade.

Analysis is the one home for calibration, postmortems, correlation and event timelines. Journal, Review, Holdings and Events link to it and draw none of these charts themselves.

Some things live outside the sidebar:

- **Toolbar (every screen):** the mode control with the feed count (`Run · 6/6 ▾`), the AI spend ring, ⌘K and the inspector toggle.
- **⌘K (Ctrl+K):** one field for tickers, commands and questions. It speaks the Telegram grammar (`/size NVDA 141.2 137.8`) and also accepts ticker-first input (`NVDA ⇥ plan`, or `NVDA ⇥ watch` to add it to the watchlist or remove it).
- **Reader window (⌘B, Ctrl+B):** the morning brief, the evening review and the Sunday review. They are documents, not places.
- **Settings (⌘, on Mac; Ctrl+, and the foot of the sidebar on Windows):** quiet hours, Risk (account size and 1R as an amount or %; sizing reads "set 1R in Settings" until both are set, and the account size shows only in Holdings), Rules (`rules.yaml` in the data folder: the posture thresholds the verdict uses, the Rule check and gate rules, and the guard thresholds), caps (any change is confirmed with its monthly cost), feeds, channels, the direction tint, Language (once a second language ships), and Tier in the public edition. Settings › Feeds shows the FRED notice verbatim ("This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis.") and "Data provided by CoinGecko" while those adapters are on, as plain text with no logo.
- **Menu-bar panel and Dock menu (Mac), tray flyout and Jump List (Windows):** all repeat the mode change, Ask and Acknowledge.

Disclosure has four levels:

- **L0** is the sentence.
- **L1** is the reasons and rows.
- **L2** is the inspector: the skill chain (by display label), the stated probability if the call has one (from code, never the AI), calibration and snapshot.
- **L3** is the raw Quote and tape record (source, feed, as_of, received_at, sha256).

## Today screen (ASCII wireframe, ~80 cols)

This is a regular session at 09:42 ET, with the inspector collapsed. The wireframes show the Mac chrome (traffic lights, ⌘ keys). On Windows the same layout sits under a native title bar with caption buttons, and ⌘ reads Ctrl (see Windows).

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ● ● ●  ◧  Today · Tue 1 Dec · 09:42 ET     Run · 6/6 ▾   ◔ $1.12/$3   ⌘K  ⓘ  │
├───────────────┬──────────────────────────────────────────────────────────────┤
│ WATCH         │                                                              │
│ ◉ Today      1│  New entries allowed.                                        │
│   Your plans 7│  Net exposure up to 60% · was 40% Mon                        │
│   Ideas     12│  At this level it has held 66% of the time (n 212)           │
│   Holdings   4│  by your posture rule · 5 inputs · ◔ 2m              Why ›   │
│   Events     2│                                                              │
│               │  NEEDS YOU · 1 ───────────────────────────────────────────── │
│ LEARN         │  ◉ AAPL  stop breached at 189.40 · held      Acknowledge  E  │
│   Journal     │          Finnhub ◔ 4s · Alpaca ✓ · J-2240                    │
│   Analysis    │                                                              │
│   Review      │  SINCE YOU LAST LOOKED · 14h · 4 ──────────────────────────  │
│               │  MSFT  Claimed: 8-K 2.02 results            EDGAR ◔ 6m   ›   │
│ SYSTEM        │  BTC   crypto regime risk-on → neutral   Coinbase ◔ 1m   ›   │
│   Health      │  XYZ   gap −4.1% ▼ · Claimed: guide cut   Finnhub ◔ 9m   ›   │
│               │  + 1 lower impact                   J K move · E done    ›   │
│               │                                                              │
│               │  CLOSEST TO TRIGGER ────────────── stop ├ entry ▒ ┤ target   │
│               │  NVDA  0.3 ATR  ├──────────▒▒●──────┤  expires 7d   ◔ 4s     │
│               │  AMD   0.9 ATR  ├────●──────▒▒──────┤  expires 9d   ◔ 4s     │
│               │  TSLA  ✕ earnings gate · reports Thu, 3 trading days         │
│               │                                                              │
│               │  TODAY ──────────────────────────────────────────────────────│
│               │  10:00  ISM Manufacturing            FXMacroData · in 18m    │
│               │  14:00  FOMC minutes      event mode from 13:30 · Fed cal    │
│               │  AMC    CRM earnings                    watchlist · Finnhub  │
│               │                                                              │
│               │  Guards clear · 1 entry · 0 losses · today +0.4R             │
│               │  Analysis and education, not financial advice.               │
└───────────────┴──────────────────────────────────────────────────────────────┘
```

The wireframes assume the Alpaca data-only exception is granted, so Alpaca is the second US source. Without it (the default), US stocks have one source: the second-source slot reads `single source` in place of ✓ or ≠, and P0 still fires.

**Quiet-day variant.** The plan, needs and since blocks collapse to:

```
│  New entries allowed.                                                        │
│  Net exposure up to 60% · unchanged · held 66% at this level (n 212)         │
│                                                                              │
│  Nothing needs you · all feeds checked 2s ago.                               │
│  7 plans watching · closest NVDA 1.4 ATR · next: FOMC minutes 14:00          │
```

**Blind variant.** This full-width row sits under the toolbar. It isn't a modal and can't be dismissed. Affected rows are hatched and their timing fields go blank:

```
│ ◌ Blind · US stocks · Finnhub last tick 3m 12s · timing calls off · crypto OK│
│  NVDA  ░░░░░░░░ — feed blind ░░░░░░░░░░░░░░░░░░░░   no timing call           │
```

Rules for Today:

- The verdict is the only large type.
- The verdict and its exposure ceiling are plain code: exposure-coach applied to the posture thresholds you confirmed (see Onboarding), labelled "by your posture rule". The AI only explains them, behind Why ›.
- Sections are hairline dividers, never cards.
- One 68 px, 90-day posture band may sit under the verdict, and nothing else on Today is chart-like. It reads "not enough data" until posture works.
- The trailing column of every row is source and ◔ age.
- Needs You appears only when it has items.
- From 16:15 ET (13:15 on half days), the end-of-day sheet is a Needs You row until you answer it: "Did you enter it?" for each copied plan, then the three questions. This sheet is the label of record. Answers sent through Telegram are journalled with source=telegram and kept out of Phase 2.
- Since you last looked moves like the unread marker in Messages and ends with "You're caught up."
- At narrow widths the inspector collapses first, then the sidebar. The verdict wraps and never truncates.

## Your plan and the Rule check (ASCII wireframe)

Your plans › NVDA, with the sidebar collapsed and the inspector open.

**The plan is yours.** You write every field: ticker, setup, entry zone, stop, target, invalidation, size, expiry and your thesis. Write plan opens an empty plan with only the ticker filled in. The AI never fills in, suggests, completes or rewrites a field (`prompts/research/terms-and-regulation.md`). Position sizing is a calculator on your own entry, stop and risk: it shows size and worst-case loss for your inputs, and nothing of its own.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ● ● ●  ◧  ‹ Your plans   NVDA          Run · 6/6 ▾   ◔ $1.12/$3   ⌘K  ⓘ      │
├────────────────────────────────────────────────────┬─────────────────────────┤
│ Your plan · NVDA · breakout · NEAR        P-0142   │ QUOTE                   │
│ Written by you Mon 30 Nov 21:10 · edited once      │ Last 140.88  ◔ 4s       │
│ Expires Thu 10 Dec · 7 trading days, then scored   │ Finnhub ws · feed IEX   │
│ as "not taken"                                     │ as of 09:42:11 ET       │
│                                                    │ recv  09:42:11 ET       │
│ LADDER               RULE CHECK         3 of 4 ✓   │ limit 60s               │
│ 146.50 ┄ target      ✓ Posture   allowed · ≤60%    │ 2nd   Alpaca 140.91     │
│ 142.00 ┐             ✓ Earnings  Feb 25 · > 5d     │ Δ     0.02% ✓           │
│        ▒ entry       ✓ Drawdown  −0.8R of −4R      │ personal_ok · no_train  │
│ 141.20 ┘             ! Correlated 2 of 3 semis     │                         │
│ 140.88 ● last ◔ 4s                                 │ SNAPSHOT                │
│ 137.80 ━ stop        Size 120 sh · worst case 1.0R │ Frozen 09:41:57 ET      │
│ 136.90 ┄ invalid                                   │ S-88f3 · J-2231         │
│                                                    │                         │
│ ┌ Plan text · not an order ──────────────────────┐ │ YOUR RECORD             │
│ │ LONG NVDA LIMIT 141.20-142.00                  │ │ breakout plans you took │
│ │ STOP 137.80  TARGET 146.50  QTY 120            │ │ hit target 38% (n 34)   │
│ └────────────────────────────────────────────────┘ │                         │
│ Copy Plan Text ⌘C   Edit…   Took It…   Skip…       │ ⌥ shows all provenance  │
│ copied 10:42                                       │                         │
│                                                    │                         │
│ YOUR THESIS                                        │                         │
│ 7-week base, 3 contractions, volume dry-up on the  │                         │
│ last leg. RS line at a new high first.   more ›    │                         │
│                                                    │                         │
│ RULE CHECK NOTE · AI · Sonnet · $0.01              │                         │
│ 3 of your 4 rules pass. Correlation is at your     │                         │
│ limit: NVDA would be your 3rd semi of 3. Earnings  │                         │
│ are Feb 25, outside your 5-day gate.               │                         │
│ ▾ Chart · daily close and ranges, your levels      │                         │
│ Analysis and education, not financial advice.      │                         │
└────────────────────────────────────────────────────┴─────────────────────────┘
```

**The chart** is open by default: the daily close line with daily ranges, your levels and the markers only, and no indicators.

**The Rule check panel.**

- Each row is a glyph, your rule and the fact: posture, earnings, drawdown, correlation, plus the size and worst case from the calculator. The rows are plain code, so they run with AI off (Free, or AI mode Off). The heading then reads `RULE CHECK · code only`.
- The **Rule check note** is the AI's only text about a plan. It checks your plan against your rules and the gates, and explains what it sees in facts ("stop is 0.3 ATR away; your rule is 0.5"). It never proposes an entry, exit, stop, target or size, never says to buy, sell or hold, and never rates the plan or says whether to take it.
- The note carries the AI footnote (`AI · Sonnet · $0.01`). It is rewritten when an input changes (price, events, holdings, your edits), and the old note stays struck through for the session, like the verdict (default).
- Asking about a plan in ⌘K ("should I take NVDA?") gets the Rule check and one plain line: Powerhouse checks your plan against your rules but doesn't advise on positions. Refusing that question is part of what keeps the app outside adviser rules (`prompts/research/terms-and-regulation.md`).
- **Your record** in the inspector is your own history with this setup, descriptive only. It replaces the v3 confidence on plans: a plan you wrote carries no AI confidence.
- **Your thesis** is your text, shown as written, and never edited by the AI.

**Blocked state.**

- The failing gate shows `✕ Earnings  reports Thu · 3 trading days`, with a solid left rule and red as its only colour.
- The entry band on the ladder is hatched and the plan text block locks.
- `Copy Plan Text` becomes `Override earnings gate…`, which opens this sheet:

```
┌──────────────────────────────────────────────────────────┐
│ Override the earnings gate for NVDA?                     │
│                                                          │
│ Your record with this gate: 4 overrides, 1 worked,       │
│ net −2.1R. Gate-respected entries: +0.4R average.        │
│                                                          │
│ Why now? (journalled, at least 20 characters)            │
│ ┌──────────────────────────────────────────────────────┐ │
│ │                                                      │ │
│ └──────────────────────────────────────────────────────┘ │
│                      [ Cancel ]   Hold to override ▓▓░░  │
└──────────────────────────────────────────────────────────┘
```

The sheet's rules:

- Cancel is the default, so pressing Return is always safe.
- The hold takes 1.5 s and fills linearly. Releasing snaps it back in 200 ms.
- There is no override during a cool-down. The sheet shows the timer instead.

## Journal & review (ASCII wireframe)

**Journal (⌘6).** A table, with the frozen inputs in the inspector.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ● ● ●  ◧  Journal          This week ▾  All setups ▾  All regimes ▾   ⌘K  ⓘ  │
├───────────────┬──────────────────────────────────────────────────────────────┤
│ WATCH         │ CALL               VERDICT   PROB  TOOK?    +1d   +5d   +20d │
│   Today       │ NVDA your plan     rules 3/4 —     copied   ···   ···   ···  │
│   Your plans 7│ CRWD your plan     rules 4/4 —     skipped  +1.2% ···   ···  │
│   Ideas     12│ AAPL your plan     rules 4/4 —     took     −0.8% +2.1% ···  │
│   Holdings   4│ Entries allowed    posture   71%   —        ✓     ✓     ···  │
│   Events     2│ TSLA override      gate ✕    —     took     −1.9% ···   ···  │
│               │  "earnings priced in, small size"  · J-2198                  │
│ LEARN         │ ──────────────────────────────────────────────────────────── │
│ ◉ Journal     │ Calibration and postmortems live in Analysis          ⌘7 ›   │
│   Analysis    │ ──────────────────────────────────────────────────────────── │
│   Review      │ PHASE 2  1,240 of ~3,000 labelled calls  ▕██████░░░░░░░░░▏   │
│               │          rising market ✓ · falling market ○ · ~4 months left │
│ SYSTEM        │          Ships only if its calibration (Brier) beats the     │
│   Health      │          assistant and the raw skill scores, walk-forward.   │
└───────────────┴──────────────────────────────────────────────────────────────┘
```

Pending outcomes show `···` and are never estimated. A row for your plan records the AI's only call on it, the rule check (`rules 3/4`), with no confidence. Calibration lives in Analysis (⌘7), linked from here, and covers only calls whose probability (PROB) is stated by code: the posture verdict, from the mapping in `rules.yaml` or the trailing hold rate at its band. The AI never states a probability. If Phase 2 ships, its calibrated probability shows beside the code's, labelled "model view"; the verdict and ceiling stay plain code. A calibration bucket with n under 30 is hidden. The inspector is headed "Frozen at 09:41:57 ET" so point-in-time data is never mistaken for live data.

**Reader (⌘B, Ctrl+B).** The morning brief, evening review and Sunday review all use this one layout: New York 17/26 (Sitka Text 18/28 on Windows) in a 64-character column, no sidebar and nothing ticking.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ● ● ●       Morning Brief · Tue 1 Dec           ‹ Mon    Wed ›       ⌘B      │
├──────────────────────────────────────────────────────────────────────────────┤
│           MORNING BRIEF · 08:30 ET · 3 min read · AI-written                 │
│           data as of 08:29 ET · snapshot S-9a01 · all feeds ok               │
│                                                                              │
│         ▍ New entries allowed. Ceiling up to 60% from 40%.                   │
│           Breadth improved for a fourth day and Friday's follow-             │
│           through day held. No top signal.                                   │
│           ──────────────────────────────────────────────────                 │
│           Three things today                                                 │
│         ▍ 1. FOMC minutes at 14:00. P2 held 13:30 to 14:15.                  │
│           2. NVDA is 0.3 ATR from your entry zone.                           │
│           3. TSLA reports Thursday; your earnings gate blocks entries.       │
│                                                                              │
│           Overnight   BTC −1.1% ▼  ETH −0.6% ▼  futures: no feed             │
│                       Coinbase · 08:29                                       │
│           Gaps > 3%   SMCI +6.2% ▲  Claimed: guidance raise · 8-K            │
│           Closest     NVDA ├──▒▒●─┤  AMD ├●──▒▒──┤                           │
│                                                                              │
│           Nothing else needs you before the open.                            │
│           Analysis and education, not financial advice.                      │
└──────────────────────────────────────────────────────────────────────────────┘
```

How the Reader works:

- `▍` marks content that is new since the previous brief.
- The header says who wrote it: `AI-written` when an AI mode is on, `Template brief · no AI` when it is off or on Free.
- If a feed is blind, the feed-status line goes above the headline, hatched.
- Phase 1 has no futures, options or forex adapter, so the overnight line shows crypto and `futures: no feed` until you add a data-only vendor.
- If the verdict changed, the headline says so first: "Cash priority. Down from 60% to 30%."
- Plans in a brief are always yours ("your entry zone", "your earnings gate"). A brief reports where they stand against your rules and never suggests a new plan, entry or exit.
- **Evening review (16:15):** what happened against each of your plans (triggered, invalidated or expired as "not taken"), the alerts with Useful/Noise, the three questions with your answers, "Did you enter it?" for copied plans, commitments due, and tomorrow.
- **Sunday review:** the headline is the top behaviour leak in one sentence. Then come calibration and the postmortems by skill (display labels), setup and regime, one sentence each with a link to their charts in Analysis, then taken vs skipped, alerts that helped vs noise, the ops note and the Phase 2 bar.

## Menu-bar item (states + popover ASCII)

This is the Mac. Windows shows the same states as tray icons, with the words in the tooltip and the flyout (see Windows).

The item is a monochrome template ring. Shape comes first, words second and colour last, and only P0 is tinted.

```
 Calm         ◯               ring only. Nothing needs you.
 Attention    ◯•              dot: a P1, journal question or due commitment
 P0           ◉ STOP AAPL     filled, red tint, pulses once, holds until acked
 Blind        ◌ Finnhub       dashed ring: the instrument isn't reading
 Paused       ◯‖ Alerts       or ◯‖ AI; the mode name is always shown
 Full stop    ■ Stopped       only you can re-arm
 Cool-down    ◯ 23m           a behaviour guard is active
 Event        ◯ CPI 12m       countdown only inside an event window
```

Clicking it opens a borderless panel 320 pt wide under the item that behaves like a menu: no chrome, it closes when you click outside, full keyboard control, and ⌃⌥Space opens it from anywhere. A keyboard open has no animation.

```
┌────────────────────────────────────────┐
│ New entries allowed · ≤60%      ◔ 2m   │
│ Run · feeds 6/6 ✓ · AI $1.12 of $3     │
├────────────────────────────────────────┤
│ ◉ AAPL stop breached at 189.40         │
│   Finnhub ◔ 4s · Alpaca ✓ · J-2240     │
│                        [Acknowledge E] │
├────────────────────────────────────────┤
│ Since you last looked · 3          ›   │
│ NVDA ├──────▒▒●──┤ 0.3 ATR      ◔ 4s   │
│ AMD  ├──●────▒▒──┤ 0.9 ATR      ◔ 4s   │
│ Next  ISM Manufacturing · in 18m       │
├────────────────────────────────────────┤
│ Ask Powerhouse…                   ⌘K   │
│ Open Today                        ⌘0   │
│ Mode                               ▸   │
└────────────────────────────────────────┘
```

When the app is blind, the top two lines become `◌ Blind · Finnhub · last tick 3m 12s · no timing calls on US stocks`. When it's paused, they name the mode, what tripped it and what is still running ("watchers and alerts running"), followed by `Re-arm…`. The Dock menu repeats Mode, Ask and Acknowledge, because the system can hide a menu-bar extra on a notched display. On Windows the Jump List does this job.

## Phone (phased)

**Phase 1: Telegram and Pushover.**

```
 Pushover · P0 (emergency, repeats 2 min)   Telegram · P1
┌────────────────────────────────────┐     ┌────────────────────────────────────┐
│ ◉ AAPL · Stop breached at 189.40   │     │ NVDA · near your entry · 0.3 ATR   │
│ Held position · stop rule          │     │ Your plan P-0142 · rules 3 of 4    │
│ Finnhub 4s · Alpaca agrees         │     │ Finnhub IEX · 4s · J-2231          │
│ J-2240 · no order path             │     │ Analysis and education, not        │
│ [Acknowledge]                      │     │ financial advice.                  │
└────────────────────────────────────┘     │ [Open plan] [Mute 2h] [Noise]      │
                                           └────────────────────────────────────┘
 Telegram · 16:15
┌────────────────────────────────────┐
│ End of day · Tue 1 Dec             │
│ You copied NVDA plan text at 10:42.│
│ Did you enter it?                  │
│ [As planned] [Changed] [No]        │
│ 1/3 What did you do?   (reply)     │
│ 2/3 Why?               (reply)     │
│ 3/3 How did you feel?              │
│ [Calm] [Focused] [Rushed] [FOMO]   │
│ [Frustrated] [Tilted]              │
│ Analysis and education, not        │
│ financial advice. · J-2251         │
└────────────────────────────────────┘
```

Every Telegram message carries the not-advice line. The Pushover P0 doesn't, because it states status, not analysis (see Trust & safety). Answers to the 16:15 questions sent through Telegram are journalled with source=telegram and kept out of Phase 2; the label of record is the sheet in the app, which Today shows until it is answered.

**Phase 1.5: Glance (native, thin).** Glance is only these four parts.

```
 Lock Screen widget (rectangular)     Live Activity · event window
┌──────────────────────────────┐    ┌─────────────────────────────────────┐
│ ◯ Entries allowed · ≤60%     │    │ CPI · 08:30 ET              in 12:04│
│ Run · oldest feed 4s         │    │ ━━━━━━━━━━━━━━━━━━━━━━━━━━━╸─────   │
│ 0 need you                   │    │ P2 held · new entries flagged       │
└──────────────────────────────┘    │ 2 held names exposed · scenarios 3  │
                                    └─────────────────────────────────────┘
 Dynamic Island  compact ( ◯ CPI 12:04 )   minimal ( ◯ )   blind ( ◌ )
 After release:  "CPI 0.3% vs prior 0.2% · FXMacroData ◔ 15m", then the activity
 ends. Its free tier runs 15 min late, so the actual lands as the window closes.

 16:15 answer sheet: three questions, six large mood chips, "Did you enter it?"
 buttons, under 20 seconds, then it closes itself.
```

Some things are never on the phone: charts, idea lists, plan creation, sizes, P&L and account values. The widget shows the verdict, not prices.

**Android.** Glance is iPhone only. Android uses Telegram for commands, P1, P2 digests and the 16:15 questions, and Pushover for P0, for now.

## Alerts by tier

Every alert has the same four lines: **ticker · event / why you get it / source ◔ age (with a 2nd source on P0 and P1) / J-row**. Alerts are threaded by ticker. The app name is never repeated, and alerts never carry size, P&L or account details.

| Tier | Triggers | Mac | Phone, Phase 1 | Phone, Glance | Sound | Quiet hours | Ends |
|---|---|---|---|---|---|---|---|
| **P0** | Stop breached, halt on a held name, WATCHER BLIND | Banner (macOS sets one alert style per app, so P0 can't be a persistent alert while P1 banners auto-dismiss), menu bar ◉ and a row pinned in Needs You until acknowledged | Pushover emergency, plus Telegram | Time Sensitive, plus the Pushover backstop | One low two-note tone used for nothing else, plus a strong haptic | Gets through | Acknowledge on any device clears it everywhere. Journalled. |
| **P1** | Near a planned entry, material news on a holding, regime flip | Banner that auto-dismisses, menu bar ◯• | One Telegram message | Active (never Time Sensitive) | Soft tick | Held until morning | Expires. At most 5 per hour, 2 h cooldown per ticker. |
| **P2** | Everything else that passes the filters | No banner. Counts into Since you last looked. | In the digest | Passive digest | Silent | Held | Read in the digest. Held during event mode, which says "held until 14:15". |
| **P3** | Context | Journal timeline dot | Nothing | Nothing | Silent | n/a | n/a |
| **Storm** | More than 10 candidates in 10 min, or 20% of the watchlist | One stacked card: "Possible data problem or market-wide event · 23 signals in 10 min · Finnhub vs Alpaca 0.1% apart, so it's likely real" | One message | Time Sensitive, once | Soft tick | Gets through as P0 if it trips a mode | Expand to see the folded items |

The Mac column has a Windows twin in Windows › Toasts. Alerts are posted by the app in your session on both OSes, because a service can't show UI. With nobody signed in, P0 goes by phone only.

Further rules:

- Gains never make a sound. A target hit is a P2 note.
- P1 and P2 carry Useful / Noise, and the Sunday review reports the ratio per watcher.
- Badge counts cap at "9+".
- Quiet hours are the router's own on both OSes: only P0 gets through. There is no Focus filter on the Mac (it would need a Swift App Intents extension). On Windows the Do Not Disturb priority list also lets the urgent P0 toast through.
- **Event window:** T−30 min to T+15 min for each scheduled event. Event mode covers CPI, NFP, FOMC (decision and minutes) and earnings on a held name; other releases, such as ISM, get no window. Earnings come only as BMO or AMC, so T is 09:00 ET for BMO, 16:05 ET for AMC and the regular open when the time is unknown. The Live Activity and the menu-bar countdown start when the window opens. After a release, actual vs prior comes from FXMacroData, whose free tier runs 15 minutes late.
- No alert carries product-tier, upgrade or price text (see Tier and upgrade).

## Visual system

**Type.**

| Role | Mac | Windows |
|---|---|---|
| Verdict (one per view) | SF Pro 28 Semibold, tracking −0.4, proportional figures | Segoe UI Variable Display 28 Semibold, proportional figures |
| Headline (any other, such as the finding over a chart) | SF Pro 17 Semibold, tracking −0.2 | Segoe UI Variable Text 17 Semibold (default) |
| Section label | SF Pro 11 Semibold, caps, +6% tracking, ink.secondary | Segoe UI Variable Text 12 Semibold, caps, ink.secondary |
| Body and rows | SF Pro 13/18 Regular | Segoe UI Variable Text 14 Regular |
| Ticker | SF Pro 13 Semibold, +4% tracking, never coloured | Segoe UI Variable Text 14 Semibold, never coloured (default: body size, as on the Mac) |
| Meta (source, age, n, IDs inline) | SF Pro 11 Regular, ink.secondary. This is also the floor size. | Segoe UI Variable Text 12 Regular, ink.secondary. The floor is 12. |
| Plan text, IDs, raw records | SF Mono 12. Monospace means "you can copy or type this". | Cascadia Mono 13, Consolas as the fallback |
| Reader | New York 17/26, 64-character measure, headings 22 and 28 | Sitka Text 18/28, 64-character measure |

On the Mac the webview's `system-ui`, `ui-monospace` and `ui-serif` resolve to SF Pro, SF Mono and New York. Never ship SF fonts on Windows (Apple's licence). Values from `prompts/research/cross-platform-stack.md`.

**Numbers.**

- Tabular figures everywhere: `font-variant-numeric: tabular-nums`, the web stand-in for `.monospacedDigit()`.
- A true minus sign (U+2212).
- Changes are always signed and paired with ▲ or ▼.
- Prices at tick precision, aligned on the decimal point.
- R to one decimal place.
- Ages as `4s`, `2m`, `1h`.
- Times in 24-hour format with the zone shown. The wireframes use ET; the app uses the time zone picked at onboarding.
- An overnight close reads `close · Fri`, not an age.
- Decimal and group separators and date order follow the locale (see Language).

**Colour tokens.** These are semantic, both themes are designed, and there's no in-app appearance switch.

| Token | Light | Dark | Use |
|---|---|---|---|
| surface.content | `#FFFFFF` | `#1C1C1E` | Content panes. Numbers only ever sit on this. |
| surface.raised | `#F5F5F7` | `#2C2C2E` | Plan text block, sheets, popover rows |
| surface.reader | `#FBFBF8` | `#1F1F1D` | Reader page (barely warm, not cream) |
| ink.primary | `#1D1D1F` | `#F5F5F7` | Text and numbers |
| ink.secondary | `#6E6E73` | `#A1A1A6` | Meta, labels, source and age (≥4.5:1 on content) |
| ink.disabled | `#AEAEB2` | `#636366` | Dimmed (cool-down) and the hatch base, never text that must be read |
| hairline | `#D2D2D7` | `#38383A` | Section dividers, rail track |
| hatch | ink.secondary at 18%, 45° lines every 4 pt | same | Stale, blind, blocked entry band |
| accent | `#007AFF` | `#0A84FF` | Controls, selection, focus, the live rail dot. Never data. |
| link.ink | accent 82% mixed with ink.primary (`#0569D7`, 5.2:1) | the same mix (`#3498FE`, 5.7:1) | Text links such as Why ›, Show as table and Explain this chart. Accent alone is 4.0:1 on white. |
| critical | `#D70015` | `#FF6961` | P0, gate ✕, stop breach. The only red. P1 stays uncoloured. |
| caution | `#C93400` | `#FFB340` | Ageing number, cool-down timer, spend at 80% or more |
| paused | `#5856D6` | `#7D7AFF` | Mode strip under the toolbar when not in Run |
| tint.up (opt-in) | `#0E7C86` | `#5AC8C8` | Direction tint, off by default |
| tint.down (opt-in) | `#9A5B00` | `#E0A458` | Direction tint, off by default |

There is no green token. Clear gates, healthy feeds and gains are ink with a glyph (✓, ▲).

Signed values in charts use a grey ramp of ink on surface.content, with every value printed and signed (U+2212 minus, ▲/▼ on changes). tint.up and tint.down apply only when the direction tint is on.

Windows uses the same hex for every token except accent, which is the system accent, for controls only (default). surface.content stays opaque; Mica shows only through the window base, title bar and sidebar. Still no green.

**Materials.**

- **Mac:** Liquid Glass (macOS 26+) or vibrancy on the sidebar, toolbar and panel chrome only.
- **Windows:** Mica on the window base, title bar and sidebar; Acrylic on the tray flyout only; solid when Transparency effects are off or on Windows 10.
- **Both:** content is opaque, and numbers sit on opaque `surface.content`, never on blur, glass, Mica or Acrylic.

**Density.**

- Today and Reader: comfortable, with 28 pt rows (32 epx on Windows) and 24 pt between sections.
- Tables (Your plans, Ideas, Holdings, Journal, Health): 24 pt rows, with Compact at 20 pt (⌘⌥−). On Windows: 28 epx, Compact 24 epx (Ctrl+Shift+-).
- Today never goes compact.
- Hairlines, not boxes, and no cards inside cards.
- 8 pt grid, 20 pt window margins.

**Motion.**

- Springs are critically damped (response 0.35, damping 1.0) with no bounce.
- **Data never animates.** Digits change in place with no flash and no count-up.
- The rail's live dot glides over 300 ms. Besides it, the only continuous motion is the quiet-day generative visual, which sits beside, never behind, the "feeds checked" line and is off under Reduce Motion and while the window is hidden.
- A posture flip is the one orchestrated moment: the sentence changes word by word inside 300 ms, the delta glyph slides from the side the band moved toward, and the old sentence stays as `was: Cash priority` for the session.
- P0 pulses once, and nothing loops.
- The blind hatch fades out over 250 ms on recovery.
- Keyboard actions (⌘K, ⌘1–9, J/K; Ctrl on Windows) are instant, and keyboard navigation skips transitions.
- Feedback happens on pointer-down.
- Reduce Motion turns all of this into opacity changes (the posture flip becomes a plain fade). On Windows, Animation effects off does the same.

## Trust & safety UX

- **Source and age on every number.**
  - Every number has a 10 pt freshness ring that fills toward its stale limit (60 s for US regular hours, 30 s for crypto).
  - Hovering shows the Quote card. Holding ⌥ (Alt on Windows) reveals source, feed, as_of and the 2nd source on every number at once.
  - Tables have a Source column that can't be hidden.
  - In a chart the ring sits on the latest value only. Every point carries its source and age in its tooltip, its ⌥ (Alt) provenance state and its table row, whose Source and Age columns can't be hidden. Only the live tail is hatched (stale) or fogged (blind); points before as_of stay.
  - IEX volume always reads `feed: IEX · indicative`.
- **Stale is visibly stale.** There are four steps:
  1. **Fresh:** the ring.
  2. **Ageing (over 50% of the limit):** the age label goes semibold in the caution colour.
  3. **Stale:** the number is *removed* and replaced by a hatched blank with `stale 41s`.
  4. **Sources more than 0.5% apart:** `≠ 0.7% apart` instead of a number. An unverified value gets an `UNVERIFIED` small-caps tag.
- **Blind.**
  - A full-width banner that can't be dismissed sits on every affected surface: window, panel or flyout, brief, Telegram, widget. They all use identical words.
  - The menu-bar ring (the tray icon on Windows) goes dashed, affected rows are hatched, and timing fields read `— feed blind`.
  - In a Windows Contrast theme the hatch disappears, so stale and blind rows also get a border and a word (see Windows).
  - The banner clears itself on the first fresh tick and journals "Recovered after 4m 40s".
- **Modes.**
  - Going *safer* takes one action from anywhere: ⌃⌥⌘. on the Mac or Ctrl+Shift+F12 on Windows (Full Stop), the panel or flyout, the Dock menu or Jump List, `/mode`, `ph stop`.
  - The mode sheet lists the four modes and what each one keeps running.
  - *Re-arming* is a sheet that names the trip ("Spend cap hit 14:12") and shows each auto-trip condition live. Re-arm is enabled only when all of them are clear, it needs a typed reason, and Cancel is the default. Trips never reset themselves.
- **Small samples.** Every group statistic shows its n, and none shows a value under n 30.
- **Gates.** Each gate is a row in the Rule check, with its glyph, rule and reason. A blocked plan locks its text block, and an override goes through the record sheet.
- **Plans are yours.** No surface shows an entry, exit, stop, target, size or buy/sell/hold that the AI came up with. AI text about a plan is the Rule check note, stated as facts against your rules.
- **Cool-down.** Your plans and Ideas dim behind one sentence and a timer ("Cool-down until 11:40 · two losses this session · you can still journal"). No red, no modal.
- **Cost.**
  - The toolbar ring reads `$1.12/$3`. At 80% it turns the caution colour and shows "80%".
  - At the cap, the strip reads "AI paused for today: spend cap. Watchers and alerts still running." It's said once.
  - Every AI answer has a footnote such as `AI · Sonnet · $0.03`.
  - Cap changes are confirmed with the new monthly maximum.
- **AI is disclosed.**
  - At the start of every session, one line under the toolbar names the AI mode, for example "AI on · Claude via your key · it checks your plans against your rules and explains". It is said once and is never a modal.
  - Every AI-written text says so: the `AI ·` footnote on answers and the Rule check note, `AI-written` on briefs and reviews, and the same tag on AI-written Telegram text.
  - With AI off, nothing is labelled AI, and briefs read `Template brief · no AI`.
- **No order path.**
  - There are no Buy, Sell, Trade, Send, Execute or Place controls, no surface string uses those words in any case, and there are no broker links and no broker logos.
  - Raw skill IDs, vendor names and `rules.yaml` keys never reach a surface. The render model maps each to a display label with none of those words (`pre-trade-discipline-gate` → "discipline gate", "Coinbase Advanced Trade" → "Coinbase", Form 4 code P → "insider purchase (Form 4 P)", "trades per session" → "entries per session"), and the string test covers the labels.
  - The clipboard copy starts with `# TEXT ONLY, not sent anywhere. Powerhouse has no order path.`
  - Settings shows a permanent line: `Order hosts blocked for Powerhouse at the firewall ✓ (checked 09:00)`. The block covers only Powerhouse's own processes, so broker apps you use yourself on the same computer still work.
- **Untrusted text looks untrusted.** News shows as `Claimed: <fact> · <publisher> · <age>`. An item with `injection_suspected` gets a quarantine badge and is never shown next to a plan.
- **"Not advice."** One fixed line per surface (brief, review, plan, Ask answer, every Telegram message), plus a single acknowledgement at onboarding. It is never a modal. Surfaces that state status, not analysis, are exempt: the menu-bar panel, tray flyout, Dock menu and Jump List, OS notifications (banners, toasts, the Pushover P0 and Glance pushes), the lock widget and the Live Activity.
- **Onboarding** ends on a sheet listing the OS, the enabled stack and its monthly cost, before anything turns on (see Onboarding).

## Onboarding

Onboarding runs once, one step per screen, with Back on every step, before anything turns on. It covers what the build prompt asks at onboarding (`prompts/trading-powerhouse.md`) plus the v4 steps.

The installer starts `phd` at once, and it starts again at every boot, but until you press Turn on it stays in a SETUP state: no collectors, no Healthchecks pings and no outbound traffic except the first-install runtime fetch (`uv sync --frozen` from phd's hosts in egress.yaml) and the step 9 test alerts. Only the loopback API that onboarding uses and `ph secrets set` work. Turn on switches it to RUN and starts the pings.

The order:

1. **Confirm 18+.** "Powerhouse is for adults. I'm 18 or older." Nothing else opens until it is confirmed (`prompts/research/terms-and-regulation.md`).
2. **Pick markets.** US stocks and options, crypto, forex and US futures. Options, forex and futures read "needs a data-only vendor" until you add one, since Phase 1 has no adapter for them. Bursa, HKEX and TSE are listed as "coming in v1.x" until they ship. Each market shows its session times in your time zone.
3. **Time zone.** Read from the OS; confirm or change it. Briefs fire before each market you follow opens, and quiet hours (default 22:00-07:00) are set in this zone.
4. **Language.** en, zh-Hans, zh-Hant, ja or ms (see Language). Steps 1 to 3 already show in the OS language if it is one of the five, otherwise in English (default). Phase 1 ships en only, so this step stays hidden until a second language ships.
5. **Tier.** Public edition only: Free, BYOK or Pro, one line each (see Tier and upgrade). Free is selected (default). The personal edition skips this step.
6. **Connect data.** The sources for your markets, each with its licence tags, cost per month and limits, from feeds.yaml. Keyless sources are on. Keys are never typed into the app: each row shows its `ph secrets set NAME` command (sudo on the Mac, an elevated prompt on Windows) and ticks ✓ once `phd` reports the key, by name only. Broker data gateways (IBKR, Futu OpenD) stay off until you grant a named exception. Powerhouse never asks for a broker, wallet or exchange login. It also asks your monthly data budget (default $0), and any paid source over it stays off.
7. **Choose AI mode.** Off, a local open-weight model (Ollama), your own Claude key, or hosted Claude (Pro, public edition). Each shows its monthly cost or cap and the daily and monthly spend caps (default $3/day, $60/month). If you are in Hong Kong, the Claude options are shown disabled with one line: "Claude isn't available in Hong Kong. Use a local model or no AI." This step asks which country or region you're in, since the time zone only hints at it (default).
8. **Accept the AI disclosure.** Shown when an AI mode is on, and again the first time one is turned on later (default). One screen, accepted with "I understand": "Powerhouse uses AI to check the plans you write against your rules and to explain what it sees. It doesn't write plans or tell you what to do with any position. Everything it writes is labelled AI."
9. **Alerts on this computer.** Telegram and Pushover, then the OS step. Pushover is on by default; it costs $4.99 once per platform after a 30-day trial, so this step asks once, and if you decline, `ph doctor` flags P0 as Telegram-only. Mac: allow notifications, as Banners (macOS sets one style per app, so P0 persists through the menu bar ◉, the pinned Needs You row, the tone and Pushover). Windows: show the tray icon (new icons land in the overflow) and allow urgent notifications through Do Not Disturb. A test alert at each level, P0 to P2, follows (default).
10. **Not advice, then turn on.** The single "Analysis and education, not financial advice." acknowledgement, then the final sheet: the OS, the enabled stack and its monthly cost, and the posture thresholds the verdict will use (exposure-coach's defaults), which you confirm or change here. Nothing runs until you press Turn on.

```
┌──────────────────────────────────────────────────────────────┐
│ Set up Powerhouse · 6 of 9                          English ▾│
│                                                              │
│ How should AI help?                                          │
│                                                              │
│ ○ Off. Watchers, gates and template briefs still run.        │
│ ○ Local model (Ollama) · on this computer · $0               │
│ ● My Claude key · caps $3/day, $60/month                     │
│                                                              │
│ AI checks the plans you write against your rules and         │
│ explains what it sees. It never writes a plan for you.       │
│                                                              │
│                                    [ Back ]   [ Continue ]   │
└──────────────────────────────────────────────────────────────┘
```

This is the personal edition, so the tier step is skipped and hosted Claude isn't offered. It shows a build with a second language; the en-only Phase 1 build also skips the language step and menu, so it reads 5 of 8.

## Tier and upgrade (public edition only)

The personal edition has no tiers, accounts or billing, so none of this appears in it. In the public edition the tiers are Free, BYOK and Pro (`prompts/trading-powerhouse.md`, PRODUCT AND TIERS). The surface is calm: it is there when you go to it, and it never comes to you.

- **One place: Settings › Tier.**
  - It shows your tier, the three tiers in one line each, and one control, `Change tier…`.
  - Free: the 24/7 engine, watchers, gates and template briefs, with no AI.
  - BYOK: your own data keys, plus your own Claude key or a local model.
  - Pro: hosted Claude with a monthly meter, the cloud runner and end-to-end encrypted sync.
  - On Pro it also shows the AI meter, spent of cap, with its reset date. The price shows only here, with its cap and billing period (default).
- **At the Pro cap**, the spend strip says it once: "AI at this month's cap. Answers use a smaller model until 1 Jan. Briefs and alerts are unaffected. Use your own key or top up in Settings › Tier." Answers switch to Haiku with a small ceiling, about 15% of the cap is kept back for briefs, and alerts are plain code, so they never stop (`prompts/research/pro-economics.md`). If a P0, blind state, event window or cool-down is active, the line waits until it clears (default).
- **On Free**, places that would hold AI text show the plain-code result and one small meta line, "No AI on Free". There is no button, lock icon or blur over content (default). ⌘K still runs commands, and the rule check rows still run.
- **Never** in an alert, toast, push, Telegram or Pushover message, the menu bar or tray, Glance, a brief, the Reader or a sheet. No badges, trial countdowns, "limited time" offers or teaser features (default). Glance sells nothing and shows no tier (default).

## Language

- **Phase 1 ships en only**, with the string tables and the render model in place (`prompts/trading-powerhouse.md`, LOCALISATION (later)). The Language step and the switcher stay hidden until a second table ships. The rest of this section is the target from then on.
- **Five languages:** English (en), Simplified Chinese (zh-Hans), Traditional Chinese (zh-Hant), Japanese (ja) and Malay (ms) (`prompts/trading-powerhouse.md`, LOCALISATION).
- **Switcher:** Settings › Language and the onboarding step, plus a compact menu at the top right of every onboarding screen (default). Each language is listed in its own name: English, 简体中文, 繁體中文, 日本語, Bahasa Melayu. The choice applies at once, with no restart, to the app, the Reader, Telegram and push text (default).
- **Strings:** all UI, Telegram and push strings live in string tables, so a translation needs no code change. The core's render model serves the final strings in the chosen language, so every surface says the same words.
- **Fixed lines** ("Analysis and education, not financial advice.", the clipboard header, the AI disclosure) have one fixed wording per language (default).
- **Not translated:** tickers, IDs (J-, P-, S-), your plan text and raw records (default).
- **Formats:** numbers and dates follow the locale. Times stay 24-hour.
- **Colour stays glyph-first** (▲/▼ plus words). That already works with Asian conventions where red means up, and red still means only P0, gate ✕ and stop breach.
- **Type:** caps and letter tracking apply to Latin scripts only. CJK text uses the OS font for that language (default): PingFang SC, PingFang TC and Hiragino Sans on the Mac; Microsoft YaHei UI, Microsoft JhengHei UI and Yu Gothic UI on Windows.
- **Length:** Malay and Japanese strings run longer or shorter than English. Labels wrap and never truncate, like the verdict (default).

## Signature moments (ranked, 6-10)

1. **The verdict carries its track record.** "New entries allowed. Net exposure up to 60%. Held 66% at this level (n 212)." It's one sentence, and it is the only large type in the app.
2. **Numbers age honestly.** The ring fills, the label turns caution-coloured, then the number dissolves into a hatched blank. It never lies about being live.
3. **"Nothing needs you · all feeds checked 2s ago."** Silence you can trust, because it is checked.
4. **The proximity rail.** stop ├──▒▒●──┤ target looks the same on every surface. Seven plans' readiness reads in one glance.
5. **Blindness looks like not seeing.** The ring goes dashed, the rows fog, and the same sentence appears everywhere. Recovery fades back in.
6. **Your own record at the moment you override.** The friction isn't a scolding. It's your own data, a reason and a hold.
7. **Copy is not taking the trade.** The stamp at 10:42 becomes "Did you enter it?" at 16:15, on Today and on the phone, answered in one tap.
8. **Hold ⌥ (Alt on Windows) for the truth.** Every number turns into its provenance, then back.
9. **Cool-down is a calm room.** Things dim, one sentence explains, and you can still journal.
10. **Event mode shrinks the world.** Today narrows to the event, its scenarios and the held names. The countdown sits in the menu bar and the Live Activity, then collapses into one "actual vs prior" line.

## Accessibility

- **VoiceOver** reads value, source and age as one element ("NVDA last 140.88, Finnhub, 4 seconds old"). A stale value is read as "NVDA price stale 41 seconds, not shown". Rails are read as "0.3 ATR below entry zone, stop 137.80, target 146.50".
- **Announcements:** P0 is announced at high priority. P1 and P2 are never announced.
- **Colour is never the only signal.** Every state has a glyph and a word. Red always comes with ✕ or ◉, and hatch patterns survive greyscale. Differentiate Without Color is honoured by construction.
- **System settings:**
  - Increase Contrast adds borders to chips, rails and the ladder.
  - Reduce Transparency makes the chrome solid.
  - Reduce Motion switches to opacity only.
- **Text:** Dynamic Type on iOS (the widget and Live Activity use system text styles). A Mac text-size setting (Small, Default, Large) scales everything from the 11 pt floor.
- **Keyboard:** full keyboard access, a visible focus ring, every action reachable without a pointer, and a `?` overlay that lists the shortcuts.
- **Targets:** at least 28 pt on the Mac, 32 epx on Windows (default, matching the Today row) and 44 pt on iOS. Mood chips are 44 pt.
- **Sound:** the P0 tone is always paired with a visual and a haptic, so it never relies on hearing alone.
- **Windows:** Narrator and NVDA read value, source and age together, like VoiceOver. Contrast themes (`forced-colors`) wipe the hatch, so stale and blind also get a border and a word. Transparency effects off acts as Reduce Transparency, Animation effects off as Reduce Motion, and the system Text size scales everything from the 12 floor (see Windows).

## Windows

The same layout and the same identity (verdict, rail, ring, hatch and fog), with native chrome for Windows. Values come from "(4) UI additions for Windows" and the "Windows mapping" table in `prompts/research/cross-platform-stack.md`.

**Chrome (Fluent equivalents).**

| Mac | Windows |
|---|---|
| Overlay title bar with traffic lights | Native title bar and caption buttons. Snap Layouts keep working. |
| Sidebar | Left nav that collapses to icons when narrow |
| Settings window (⌘,) | Settings at the foot of the sidebar (Ctrl+,) |
| Sheets | Dialogs with Cancel as the default button. The 1.5 s hold override is the same custom control on both. |
| Stock macOS controls | Fluent-style controls |
| Menu-bar panel | Tray flyout |
| Dock menu | Jump List tasks, a taskbar overlay icon and one flash |
| Liquid Glass or vibrancy | Mica; Acrylic on the tray flyout only |

Keyboard and screen-reader semantics come from React Aria on both, and tables are built on TanStack.

**Keys.**

| Action | Mac | Windows |
|---|---|---|
| Places | ⌘1-⌘9 | Ctrl+1-Ctrl+9 |
| Ask | ⌘K | Ctrl+K |
| Reader | ⌘B | Ctrl+B |
| Copy Plan Text | ⌘C | Ctrl+C |
| Settings | ⌘, | Ctrl+, |
| Provenance on every number | Hold ⌥ | Hold Alt (Fluent's reveal key). Swallow Alt-up so it never opens the window menu. |
| Full Stop | ⌃⌥⌘. | Ctrl+Shift+F12 |
| Panel or flyout from anywhere | ⌃⌥Space | Ctrl+Shift+Space |
| Compact tables | ⌘⌥− | Ctrl+Shift+- |
| Open Today | ⌘0 | Ctrl+0 (default) |
| Triage and the `?` overlay | J/K, E, H, M, ? | The same |

Every Windows shortcut can be rebound. There are no Ctrl+Alt defaults, because that is AltGr on many layouts.

**Tray.** The same ring grammar as the menu bar, icon only, because Windows can't show text beside a tray icon. The words go in the tooltip and the flyout.

- 16 px at 100%, with assets up to 200%. Light and dark sets follow the taskbar theme. P0 is the only red icon.
- On the Mac, cool-down and event are told apart by their words. On Windows each needs its own icon, so cool-down is `⊖` and event is `◷` (default).
- Click opens a borderless flyout above the tray with the same rows as the Mac panel. It uses Acrylic, closes on focus loss and is edge-aware. Ctrl+Shift+Space opens it from anywhere, and a keyboard open has no animation.
- New icons land in the overflow, so onboarding asks you to show it.
- P0 also sets a taskbar overlay icon and flashes the taskbar button once.

```
 State        Icon   Tooltip (the flyout shows the same words)
 Calm         ◯      Nothing needs you
 Attention    ◯•     1 needs you: P1 NVDA near your entry
 P0           ◉      STOP AAPL · breached at 189.40 · Acknowledge in the flyout
 Blind        ◌      Blind · Finnhub · last tick 3m 12s
 Paused       ◯‖     Paused: alerts · watchers running (or Paused: AI)
 Full stop    ■      Stopped · only you can re-arm
 Cool-down    ⊖      Cool-down 23m · a behaviour guard is active
 Event        ◷      CPI in 12m
```

**Jump List.** Jump Lists are flat, so Mode becomes separate tasks: Full Stop, Ask, Acknowledge, Run, Pause alerts and Pause AI. Run opens the re-arm sheet and never re-arms in one click (default, from the re-arm rules above).

**Toasts.** WinRT toasts, posted by the app in your session. A toast has at most 5 buttons.

| Alert tier | Windows toast |
|---|---|
| P0 | `scenario="urgent"` when `IsUrgentScenarioSupported`, otherwise `reminder`. It stays until acted on and carries Acknowledge. Urgent breaks Do Not Disturb once you allow it, and onboarding asks. The toast is silent and the app plays the two-note P0 tone itself, because unpackaged (NSIS) toasts can't carry custom audio. Pushover stays the guarantee. |
| P1 | Default toast with Open plan, Mute 2h, Useful and Noise (default). The app plays the soft tick (default). |
| P2 | `SuppressPopup`: Notification Center only |
| P3 | No toast |
| Storm | One toast for the stacked card |

No toast, tooltip or Jump List string says Buy, Sell, Trade, Send, Execute or Place, or carries size, P&L or account details.

**Type, colour, materials and density.** These are in the Windows column of the Type table and under Colour tokens, Materials and Density in the Visual system. In short: Segoe UI Variable (Display for the verdict, Text elsewhere), Cascadia Mono 13 and Sitka Text 18/28. Never SF fonts. Mica on the window, Acrylic on the flyout only, numbers on opaque surfaces. Today rows 32 epx, tables 28/24 epx.

**Contrast themes.** Contrast themes (`forced-colors`) wipe the hatch. Stale and blind states then also get a 1 px border in the theme's text colour and a word: `stale 41s` in place of the number, `blind` on the row (default for the border width and colour).

**Review.** Every place passes light, dark, greyscale, a Contrast theme and a Narrator review, at 100% and 150% scaling.

## Anti-patterns we refuse

- Buy, Sell, Trade, Send, Execute or Place controls. Broker deep links or logos. Anything that looks like an order ticket.
- An AI that writes, fills in, suggests, completes or rates a plan, or offers an entry, exit, stop, target, size or buy/sell/hold of its own. A confidence score on a plan you wrote.
- Flashing cells, tick-wash, rolling digits or count-up numbers.
- Green and red for direction by default, red for a price that fell, or green anywhere.
- Confetti, sounds or celebration on gains. Streaks or any other gamification.
- P&L in large type. Size, P&L or account details in any push, widget or Live Activity.
- Dashboards of tiles, cards inside cards, stat tiles or sparkline tiles, any chart on Today beyond its one posture band, or a chart on the phone.
- Indicator menus or a charting platform (that's what TradingView is for).
- A number without a source and age. A stale number that looks live. Confidence shown without its history.
- Blind banners that can be dismissed, trips that reset themselves, one-click re-arm, or hold-to-pause.
- "Not advice" as a nagging modal.
- Liquid Glass, Mica or Acrylic under numbers, a bottom status bar, or a brand colour in content.
- SF fonts shipped on Windows, or Ctrl+Alt default shortcuts.
- Upgrade or tier prompts in an alert, toast, push, the menu bar or tray, a brief or a sheet. Trial countdowns, upgrade badges, or blurred and locked teaser content.
- AI text that isn't labelled as AI.
- Loops, bounces or pulses that repeat.
- Badge counts over 9+, or Time Sensitive used for P1.
- A full phone app, or P0 that depends on Telegram alone.
- AI sparkle icons or "magic" language. The brain is an instrument, not a personality.

## Prompt block

```
INTERFACE (full spec and wireframes: prompts/powerhouse-ui-spec.md)
Direction "Quiet Tape": a calm instrument that feels native on Mac and on Windows
  and says whether my rules allow new entries, how sure it is and how it knows.
  One Tauri + React UI, same layout on both (sidebar, content, inspector,
  toolbar), with chrome per OS:
  Mac: overlay title bar with traffic lights, Settings window (⌘,), menu-bar panel.
  Windows: native title bar and caption buttons (Snap Layouts keep working), left
    nav that collapses to icons when narrow, Settings at the foot of the sidebar
    (Ctrl+,), Fluent-style controls, tray flyout.
  Keyboard and screen-reader semantics from React Aria; tables on TanStack.
  Identity on both: verdict, proximity rail, freshness ring, hatch, blind fog.
Windows keys: Ctrl for ⌘ (Ctrl+1-9, Ctrl+K, Ctrl+B, Ctrl+C). Hold Alt for
  provenance (swallow Alt-up so it never opens the window menu). Full Stop
  Ctrl+Shift+F12, panel Ctrl+Shift+Space, compact Ctrl+Shift+-, all rebindable.
  No Ctrl+Alt defaults (that is AltGr on many layouts). Windows sheets are dialogs
  with Cancel as the default; the 1.5 s hold override is the same control on both.
Places: Today, Your plans, Ideas, Holdings, Events | Journal, Analysis, Review |
  Health (⌘1-⌘9). Briefs and reviews open in a Reader window (⌘B). Toolbar
  everywhere: mode with feed count, AI spend ring, ⌘K, inspector. ⌘K takes the
  Telegram grammar too. No surface string says Trade, so the first group is
  "Watch".
Settings: quiet hours; Risk (account size and 1R; until both are set, sizing
  reads "set 1R in Settings"); Rules (rules.yaml in the data folder: the posture
  thresholds, Rule check and gate rules, guard thresholds); caps, each change
  confirmed with its monthly cost; feeds; channels; the direction tint.
Today, top to bottom: verdict; Needs you (only when non-empty; from 16:15 it holds
  the end-of-day sheet until I answer it); Since you last looked (unread-style
  divider, ranked by impact on my book, J/K E H M triage, ends "You're caught
  up"); Closest to trigger (by distance, never confidence); events; guards.
  Hairlines, no cards. No chart except one 68 px, 90-day posture band under the
  verdict ("not enough data" until posture works). Quiet day: "Nothing needs you
  · all feeds checked 2s ago".
Verdict: the only large type, with change vs yesterday and its track record ("held
  66% at this level, n 212"; under n 30 "too few calls yet"). The verdict and its
  exposure ceiling are plain code: exposure-coach on posture thresholds I confirm
  at onboarding, labelled "by your posture rule". The AI only explains them.
Your plan: I write every field (ticker, setup, entry zone, stop, target,
  invalidation, size, expiry, thesis). Write plan opens it empty except the ticker.
  The AI never fills, suggests, completes or rates a field. Sizing is a calculator
  on my own entry, stop and risk.
Proximity rail stop ├──▒▒●──┤ target, identical on every surface; vertical in Your
  plan (the ladder), beside the Rule check, a monospace block "Plan text · not an
  order", my thesis, and a chart open by default (daily close line with daily
  ranges, my levels and markers only, no indicators).
Rule check: rows of glyph, my rule and the fact (plain code, so they run with AI
  off), plus an AI note that explains them as facts ("stop is 0.3 ATR away; your
  rule is 0.5"). It never proposes an entry, exit, stop, target or size, never says
  buy, sell or hold, and never says whether to take the plan. The inspector shows
  my own record with the setup, not an AI confidence.
Ideas: screens I define, sorted by edge-signal-aggregator score; the AI explains
  why a name passed, not what to do. Its only verbs are Watch and Write plan.
Watchlist: watchlist.yaml in the data folder, empty by default, listed under Your
  plans; Watch in Ideas or ⌘K ("NVDA ⇥ watch") adds or removes a name.
Verbs: watch, write, edit, plan, copy, took it, skip, override, journal, mute,
  pause, acknowledge, re-arm. Never Buy, Sell, Trade, Send, Execute, Place, or
  broker links.
Copy Plan Text stamps the plan. At 16:15 (13:15 on half days) the end-of-day sheet
  asks "Did you enter it?" for each copied plan, then the three questions. That
  sheet, in the app (later Glance), is the label of record; answers sent through
  Telegram carry source=telegram and stay out of Phase 2.
Journal: pending outcomes show "···"; calibration hides n < 30 and covers only
  calls with a code-stated % (the rules.yaml mapping or the trailing hold rate);
  the AI never states one. Plan rows record the rule check, not a confidence.
  Phase 2 is a quiet progress bar, never an early score; if it ships, its
  calibrated % shows as "model view" and never sets the verdict or ceiling.
Analysis (⌘7): the one home for calibration, postmortems, correlation and event
  timelines; Journal, Review, Holdings and Events link to it. One focal chart per
  view under a 17 pt headline that states the finding, and a persistent
  inspector. "Explain this chart" is left out while there is no AI.

ONBOARDING
One step per screen, in order: confirm 18+; markets (options, forex and futures
  read "needs a data-only vendor" until I add one); time zone (from the OS);
  language (hidden while only en ships); tier (public edition only); connect data
  (sources with licence tags and cost; my monthly data budget, default $0, and
  paid sources over it stay off; keys go in with ph secrets set, never typed into
  the app; ✓ by name only); AI mode (off, local model, my Claude key, hosted Claude
  on Pro); the AI disclosure, accepted with "I understand"; alerts: Telegram, then
  Pushover (on by default; it's paid, so asked once; if I decline, ph doctor flags
  P0 as Telegram-only), then this OS (Mac: allow notifications, Banners style;
  Windows: show the tray icon, allow urgent toasts through Do Not Disturb); the
  not-advice line; a final sheet with the OS, stack, monthly cost and the posture
  thresholds for me to confirm. In Hong Kong the Claude modes are disabled: local
  or none.
Nothing turns on before the final sheet. The installer starts phd at once and it
  starts at every boot, but until I press Turn on it stays in a SETUP state: no
  collectors, no Healthchecks pings and no outbound traffic except the
  first-install runtime fetch (uv sync --frozen from phd's egress.yaml hosts) and
  the onboarding test alerts; only the loopback API and ph secrets set work. Turn
  on switches it to RUN and starts the pings.

TIER (public edition only; the personal edition has none)
Settings › Tier only: my tier, Free / BYOK / Pro in one line each, the Pro meter
  with its reset date, and a Change tier… control. At the Pro cap the spend strip
  says once that answers use a smaller model and alerts are unaffected. Never in
  an alert, toast, push, menu bar, tray, Glance, brief or sheet. No badges,
  countdowns or locked teasers. On Free, AI places show the plain-code result and
  "No AI on Free".

LANGUAGE
Phase 1 ships en only, with string tables and the render model in place; the
  Language step and switcher stay hidden until a second table ships. Then: en,
  zh-Hans, zh-Hant, ja, ms. Switcher in Settings › Language and in onboarding,
  each language in its own name. Applies at once to the app, Reader, Telegram and
  push text. Strings from string tables via the render model; numbers and dates
  per locale, times 24 h. Tickers, IDs and my plan text are never translated.
  Caps and tracking for Latin scripts only. Colour stays glyph-first.

MENU BAR AND TRAY
Template ring, shape first, colour last: calm ◯, attention ◯•, P0 ◉ + ticker (red,
  pulses once), blind ◌ dashed, paused ◯‖ + mode, full stop ■, cool-down ◯ 23m,
  event ◯ CPI 12m. Click opens a menu-like panel: verdict, P0 + Acknowledge, since
  count, two closest rails, next event, Ask, Mode. Dock menu repeats the actions.
Windows tray: the same grammar, icon only (Windows can't show text beside it), 16 px
  at 100% with assets to 200%, light and dark sets that follow the taskbar theme;
  P0 is the only red icon; cool-down ⊖ and event ◷ get their own icons. The words
  go in the tooltip and the flyout. Click opens a borderless flyout above the tray
  (Acrylic, closes on focus loss, edge-aware) with the panel's rows. Jump List
  tasks: Full Stop, Ask, Acknowledge, Run (opens re-arm), Pause alerts, Pause AI.
  P0 also sets a taskbar overlay and flashes the button once. Onboarding asks me
  to show the icon (new icons land in the overflow).

PHONE
Phase 1: Telegram for commands, P1, P2 digests and the 16:15 questions. Pushover
  emergency for P0 only, retry 120 s and expire 3 h (its maximum); a P0 still
  unacked at expiry goes out again as a new emergency. phd polls the receipt every
  5 s, so a phone ack clears the app; an ack in the app cancels the phone's
  retries (receipts/<id>/cancel.json).
Phase 1.5, after DONE FOR PHASE 1 and my OK for the $99/yr Apple account: "Glance",
  a thin native iPhone companion. Only: notifications with interruption levels and
  actions, one Live Activity per event window, a lock widget (verdict, mode,
  oldest feed age), the 16:15 answer sheet. APNs from the core (token auth, any
  OS); state in the push payload, CloudKit private DB only on a Mac host (ask me).
  Building Glance still needs a Mac. Telegram stays as the command line; evening
  answers move to Glance (bot chats can't be training data). Pushover stays the P0
  backstop. Android: Telegram, plus Pushover for P0, for now.
Never on the phone: charts, idea lists, plan creation, sizes, P&L, account values.

ALERTS
Every alert: ticker · event / why I get it / source and age / journal row.
P0: ring ◉ and a row pinned in Needs you until acked; a Mac banner (macOS sets one
  alert style per app, so no persistent P0 alert), a Windows urgent or reminder
  toast; the phone repeats every 2 min until acked anywhere; a two-note tone used
  for nothing else (on Windows the app plays it; the toast is silent). Only P0
  passes quiet hours, which the router enforces (no Mac Focus filter). P1: banner
  or default toast, one push (never Time Sensitive). P2: no banner (Windows
  SuppressPopup), digest only, held in event mode. P3: journal only. Toasts carry
  at most 5 buttons. Gains never make a sound. P1/P2 carry Useful / Noise. Storm:
  one stacked card with the price check. Badges cap at 9+. No product-tier,
  upgrade or price text in any alert.
Event window: T−30 min to T+15 min for each scheduled event. Event mode covers CPI,
  NFP, FOMC (decision and minutes) and earnings on a held name; other releases,
  such as ISM, get no window. Earnings T: 09:00 ET for BMO, 16:05 ET for AMC, the
  regular open when unknown. The Live Activity and the menu-bar countdown start
  when the window opens. Actual vs prior comes from FXMacroData (free tier, 15 min
  late).

VISUAL SYSTEM
Type, Mac: SF Pro; verdict 28 Semibold; labels 11 Semibold caps; body 13; meta 11;
  floor 11. SF Mono 12 for plan text and IDs. New York 17/26, 64ch, Reader only.
Type, Windows: Segoe UI Variable (Display for the verdict, Text elsewhere); verdict
  28 Semibold; body 14; labels 12 Semibold caps; meta and floor 12. Cascadia Mono
  13 (Consolas fallback) for plan text and IDs. Sitka Text 18/28, 64ch, Reader.
  Never ship SF fonts on Windows. On Mac the webview's system-ui, ui-monospace and
  ui-serif resolve to SF Pro, SF Mono and New York.
Headlines: only the verdict is large type; every other headline is 17 pt Semibold.
Numbers: tabular-nums, true minus, signed with ▲/▼, decimal aligned, R to one
  decimal, ages 4s/2m/1h, 24 h with the zone, overnight "close · Fri".
Colour: near-monochrome tokens, light and dark (hex in the spec), the same hex on
  both OSes except the accent. No green. Red only for P0, gate ✕, stop breach,
  never a falling price; P1 stays uncoloured. Orange: ageing, cool-down, 80%
  spend. Indigo: paused strip. Accent: controls only (system accent on Windows).
  Text links: link.ink, accent 82% mixed with ink (#007AFF is 4.0:1 on white).
  Signed values in charts: a grey ramp, every value printed and signed (true
  minus, ▲/▼ on changes). Teal/amber tint opt-in only.
Charts: canvas draws marks only; every chart text (axes, level labels, tooltips,
  markers, provenance) is DOM with tabular figures. Markers are neutral shapes,
  never an arrow or a triangle. No stat tiles or sparkline tiles.
Materials: Mac Liquid Glass or vibrancy on chrome only. Windows Mica on the window
  base, title bar and sidebar; Acrylic on the tray flyout only; solid when
  Transparency effects are off or on Windows 10. Numbers on opaque surfaces.
Rows: Today 28 pt, tables 24/20 (Windows 32 epx, 28/24).
Motion: critically damped, no bounce. Data never animates; only the rail dot glides,
  plus the quiet-day generative visual beside (never behind) the "feeds checked"
  line, off under Reduce Motion and while the window is hidden. Posture flip is
  the one orchestrated moment: the sentence changes word by word inside 300 ms.
  P0 pulses once. Keyboard navigation skips transitions. Reduce Motion (Windows:
  Animation effects off): fades; the posture flip becomes a plain fade.

TRUST AND SAFETY UX
A freshness ring beside every number fills toward its stale limit; past it the
  number becomes a hatched blank "stale 41s". Sources over 0.5% apart show "≠".
  An asset with one enabled source (US stocks while Alpaca is off, the default)
  shows "single source" instead, and P0 still fires.
  Hover shows the Quote; holding ⌥ (Alt) shows provenance on every number at once.
  In a chart the ring sits on the latest value only; every point carries source
  and age in its tooltip, its ⌥ (Alt) provenance state and its table row (Source
  and Age columns that can't be hidden). Only the live tail is hatched (stale) or
  fogged (blind); points before as_of stay.
Every group statistic shows its n, and none shows a value under n 30.
Blind: undismissable banner, hatched rows, dashed ring, timing fields blank, same
  words on every surface; clears itself on the first fresh tick and logs it.
Going safer is one action from anywhere (⌃⌥⌘. or Ctrl+Shift+F12 = Full Stop).
  Re-arm: a sheet naming the trip and each condition, enabled only when clear,
  typed reason, Cancel default. Never one click, from any surface.
Gate override: my own record for that gate, typed reason (20+ chars), 1.5 s hold,
  Cancel default, unavailable in cool-down. Cool-down dims Your plans and Ideas,
  no red.
AI disclosure: one line naming the AI mode at the start of every session; every
  AI-written text is tagged AI (answers, Rule check note, briefs, Telegram).
News reads "Claimed: ..."; injection_suspected gets a quarantine badge.
"Analysis and education, not financial advice." once per surface, fixed wording:
  briefs, reviews, plans, Ask answers and every Telegram message. Status-only
  surfaces are exempt: the menu bar and tray (panel, flyout, Dock menu, Jump
  List), OS notifications (banners, toasts, Pushover P0, Glance pushes), the lock
  widget and the Live Activity.
Display labels: the render model maps raw skill IDs, vendor names and rules.yaml
  keys to labels with no banned word (pre-trade-discipline-gate -> "discipline
  gate", Coinbase Advanced Trade -> "Coinbase", Form 4 code P -> "insider
  purchase"); raw IDs never reach a surface.
Settings shows "Order hosts blocked for Powerhouse at the firewall ✓ (checked
  09:00)". The block covers only Powerhouse's own processes, so broker apps I use
  myself on the same computer still work.
Settings › Feeds shows the FRED notice verbatim and the CoinGecko attribution
  while those adapters are on.
Accessibility: VoiceOver, Narrator and NVDA read value, source and age together;
  every state has a glyph and a word; honour Increase Contrast, Reduce
  Transparency, Reduce Motion, Dynamic Type (iOS), a Mac text-size setting, and on
  Windows Contrast themes (stale and blind add a border and a word, since the hatch
  disappears), Transparency and Animation effects, and the system Text size.

DONE FOR THE UI MEANS
No UI, Telegram, notification, toast, tooltip or Jump List string, display labels
  included, contains the word Buy, Sell, Trade, Send, Execute or Place, in any
  case.
No surface shows an entry, exit, stop, target, size or buy/sell/hold the AI came
  up with; asking "should I take it?" returns the Rule check and a plain refusal.
A feed silenced for 3 min shows ring, banner and hatch on window, menu bar or tray,
  Telegram and brief; its numbers vanish instead of freezing.
Every number on Today, Your plan and the panel has a ring and reachable as_of.
A normal session produces no P2 banner; in quiet hours only P0 makes a sound.
A phone ack clears the app's P0 within 10 s, and Acknowledge in the app, on a
  toast, the flyout or the Jump List cancels the phone's retries. Full Stop takes
  one action, from its global shortcut on a US and a German layout; re-arm cannot.
Copy Plan Text round-trips to "Did you enter it?" on Today's 16:15 sheet and lands
  in the journal; a Telegram answer lands tagged source=telegram.
Onboarding can't finish without 18+ and, with AI on, the AI disclosure; in Hong
  Kong no Claude mode can be picked. Before Turn on, phd makes no outbound call
  except the first-install runtime fetch and the test alerts.
No product-tier or upgrade text appears in an alert, toast, push, tray, brief or
  sheet.
Every place passes a light, dark, greyscale and VoiceOver review on Mac, and light,
  dark, greyscale, a Contrast theme and Narrator at 100% and 150% on Windows.
A Windows P0 shows as an urgent (or reminder) toast that stays until acted on,
  plays the P0 tone and gets through Do Not Disturb once I allow it. Each tray
  state is told apart at 16 px on light and dark taskbars, and its words appear in
  the tooltip and flyout. Mica falls back to solid with Transparency effects off,
  and no number sits on it.

DONE FOR LOCALISATION MEANS (later, once a second string table ships)
Switching among the five languages changes app, Telegram and push text at once.
```
