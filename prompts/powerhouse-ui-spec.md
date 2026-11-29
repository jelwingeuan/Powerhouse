# Powerhouse UI/UX: design director's decision

## 1. Scores

Each direction is scored from 1 to 10 on seven criteria.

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

**The winner is Quiet Tape.** It is the only direction built entirely from stock SwiftUI parts (NavigationSplitView with an inspector, a standard toolbar, a Settings window, MenuBarExtra and Reader windows). It is grounded in the pages of the HIG it cites, and it avoids the two HIG breaks in Dark Cockpit:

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
| G3 | **Copy is not taking the trade.** Copying plan text stamps the plan, and at 16:15 you're asked "Did you place it?" with one tap. | Quiet Verdict | Keeps taken-or-skipped labels clean for Phase 2 |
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
| G18 | **The phone is harder to stare at than the Mac.** No chart, ever. | Quiet Verdict | Sets the scope of the phone |

**Rejected, and why:**

- **Workspace presets, linked panes and G-chords.** They cost too much for a single developer, and the clock-suggested workspace is a second system to learn.
- **Bottom status bar.** It breaks the HIG, and the feed state moves into the toolbar mode control instead.
- **Frosted glass on stale numbers.** It puts glass in the content layer. The hatch does the same job.
- **Needs You as a separate place.** It becomes a section of Today that only appears when it has items.
- **Hold to pause.** Going safer must be one click.
- **A Live Activity for the whole session.** A 6.5-hour lock-screen tape invites staring.
- **Stat-tile sparklines.** They are decoration.
- **contentTransition on prices.** Digits snap; data doesn't animate.

## 3. Phone: decided

**Phase 1 uses Telegram plus Pushover. Phase 1.5 adds a thin native companion called "Glance". There is never a full phone app.**

- **Phase 1 (with the build):**
  - Telegram handles commands (`/brief /since /plan /size /journal /mute /quiet /mode`), P1 pushes, P2 digests and the 16:15 questions with inline buttons.
  - Pushover handles P0 only, at emergency priority. It repeats every 2 minutes until acknowledged, and its receipt is polled so that an ack on the phone clears the P0 on the Mac.
  - Reasons: it costs $0 plus $4.99, it's already specified, and it's two-way. Telegram alone can't get through Silent or Focus, which is why P0 never depends on it.
- **Phase 1.5 (after DONE FOR PHASE 1 is met, and only with the user's OK to pay $99 a year for the Apple Developer Program):** Glance does exactly four things.
  1. **Notifications with real interruption levels** (P0 Time Sensitive, P1 Active, P2 Passive) and actions (Acknowledge, Mute 2h, Useful/Noise).
  2. **One Live Activity per event window**, starting 60 minutes before CPI, NFP, FOMC or earnings on a held name, and ending when the window closes.
  3. **A lock-screen widget** with three facts: the verdict, the mode and the age of the oldest feed.
  4. **The 16:15 answer sheet.**

  How it works: the Mac sends APNs directly with token auth, and the state snapshot syncs through the CloudKit private database. That needs no server, but it is a stack decision and needs the user's OK. After Glance ships:
  - Telegram is demoted to the command line only.
  - Pushover stays as the P0 backstop, because Time Sensitive doesn't override the Silent switch and Critical Alerts need an entitlement that Powerhouse won't get.

  **Why Glance is not optional in the end:**
  - Telegram can't set interruption levels.
  - Its lock screen says "Telegram".
  - It can't do widgets or Live Activities.
  - Its bot terms bar using bot chats as ML datasets, and the evening answers are Phase 2 labels. They should be typed into something the user owns.
- **Never:** charts, idea lists, plan creation, sizes, P&L, account values, or anything shaped like a trade button. A rich phone app becomes a second trading screen in bed.

---

# FINAL UI/UX SPEC

## Direction

**Quiet Tape.** Powerhouse is a calm Apple instrument. It tells you *whether* to act, how sure it is and how it knows. It goes quiet when nothing needs you, and it shows plainly when it can't see.

Its identity comes from four things:

1. the verdict sentence and its track record;
2. the freshness ring on every number;
3. the proximity rail;
4. the way blindness looks (a dashed ring and a hatch).

Everything else is a stock macOS part, used well.

## Information architecture

The main window is a `NavigationSplitView` with a sidebar, content and an inspector. It goes at most two levels deep.

| Group | Place | ⌘ | The one question |
|---|---|---|---|
| Trade | **Today** | 1 | Can I take new entries, what needs me, what changed, and what is closest? |
| | **Plans** | 2 | What am I waiting for? Grouped as Near, Watching, Triggered, Invalidated, Expired. |
| | **Ideas** | 3 | Is anything worth a plan? Ranked by edge-signal-aggregator. The only verb is Draft plan. |
| | **Holdings** | 4 | Is what I hold OK? Distance to stop, open R, events in the window, correlation. |
| | **Events** | 5 | What's scheduled, and is event mode on? |
| Learn | **Journal** | 6 | What did it call, what did I do, and how did it turn out? |
| | **Review** | 7 | Am I improving, and is the model trustworthy? Also holds the archive of briefs and reviews. |
| System | **Health** | 8 | Can it see, and what does it cost? Feeds, watchers, alert log, spend, trips, restore tests. |

Some things live outside the sidebar:

- **Toolbar (every screen):** the mode control with the feed count (`Run · 6/6 ▾`), the AI spend ring, ⌘K and the inspector toggle.
- **⌘K:** one field for tickers, commands and questions. It speaks the Telegram grammar (`/size NVDA 141.2 137.8`) and also accepts ticker-first input (`NVDA ⇥ plan`).
- **Reader window (⌘B):** the morning brief, the evening review and the Sunday review. They are documents, not places.
- **Settings (⌘,):** quiet hours, guard thresholds, caps (any change is confirmed with its monthly cost), feeds, channels and the direction tint.
- **Menu-bar panel and Dock menu:** both repeat the mode change, Ask and Acknowledge.

Disclosure has four levels:

- **L0** is the sentence.
- **L1** is the reasons and rows.
- **L2** is the inspector: skill chain, confidence, calibration and snapshot.
- **L3** is the raw Quote and tape record (source, feed, as_of, received_at, sha256).

## Today screen (ASCII wireframe, ~80 cols)

This is a regular session at 09:42 ET, with the inspector collapsed.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ● ● ●  ◧  Today · Tue 1 Dec · 09:42 ET     Run · 6/6 ▾   ◔ $1.12/$3   ⌘K  ⓘ  │
├───────────────┬──────────────────────────────────────────────────────────────┤
│ TRADE         │                                                              │
│ ◉ Today     1 │  New entries allowed.                                        │
│   Plans     7 │  Net exposure up to 60% · was 40% Mon                        │
│   Ideas    12 │  At this level it has held 66% of the time (n 212)           │
│   Holdings  4 │  exposure-coach · 5 inputs · ◔ 2m                    Why ›   │
│   Events    2 │                                                              │
│               │  NEEDS YOU · 1 ───────────────────────────────────────────── │
│ LEARN         │  ◉ AAPL  stop traded through 189.40 · held   Acknowledge  E  │
│   Journal     │          Finnhub ◔ 4s · Alpaca ✓ · J-2240                    │
│   Review      │                                                              │
│               │  SINCE YOU LAST LOOKED · 14h · 4 ──────────────────────────  │
│ SYSTEM        │  MSFT  Claimed: 8-K 2.02 results            EDGAR ◔ 6m   ›   │
│   Health      │  BTC   crypto regime risk-on → neutral   Coinbase ◔ 1m   ›   │
│               │  XYZ   gap −4.1% ▼ · Claimed: guide cut   Finnhub ◔ 9m   ›   │
│               │  + 1 lower impact                   J K move · E done    ›   │
│               │                                                              │
│               │  CLOSEST TO TRIGGER ────────────── stop ├ entry ▒ ┤ target   │
│               │  NVDA  0.3 ATR  ├──────────▒▒●──────┤  expires 7d   ◔ 4s     │
│               │  AMD   0.9 ATR  ├────●──────▒▒──────┤  expires 9d   ◔ 4s     │
│               │  TSLA  ✕ earnings gate · reports Thu, 3 trading days         │
│               │                                                              │
│               │  TODAY ──────────────────────────────────────────────────────│
│               │  10:00  ISM Manufacturing                BLS cal · in 18m    │
│               │  14:00  FOMC minutes      event mode from 13:30 · Fed cal    │
│               │  AMC    CRM earnings                    watchlist · Finnhub  │
│               │                                                              │
│               │  Guards clear · 1 trade · 0 losses · today +0.4R             │
│               │  Analysis and education, not financial advice.               │
└───────────────┴──────────────────────────────────────────────────────────────┘
```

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
- Sections are hairline dividers, never cards.
- The trailing column of every row is source and ◔ age.
- Needs You appears only when it has items.
- Since you last looked moves like the unread marker in Messages and ends with "You're caught up."
- At narrow widths the inspector collapses first, then the sidebar. The verdict wraps and never truncates.

## Ticker / plan detail (ASCII wireframe)

Plans › NVDA, with the sidebar collapsed and the inspector open.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ● ● ●  ◧  ‹ Plans   NVDA               Run · 6/6 ▾   ◔ $1.12/$3   ⌘K  ⓘ      │
├────────────────────────────────────────────────────┬─────────────────────────┤
│ NVDA · breakout · NEAR                    P-0142   │ QUOTE                   │
│ vcp-screener → breakout-planner → position-sizer   │ Last 140.88  ◔ 4s       │
│ Expires Thu 10 Dec · 7 trading days, then scored   │ Finnhub ws · feed IEX   │
│ as "not taken"                                     │ as of 09:42:11 ET       │
│                                                    │ recv  09:42:11 ET       │
│ LADDER               GATES              3 of 4 ✓   │ limit 60s               │
│ 146.50 ┄ target      ✓ Posture   allowed · ≤60%    │ 2nd   Alpaca 140.91     │
│ 142.00 ┐             ✓ Earnings  Feb 25 · > 5d     │ Δ     0.02% ✓           │
│        ▒ entry       ✓ Drawdown  −0.8R of −4R      │ licence free · no_train │
│ 141.20 ┘             ! Correlated 2 of 3 semis     │                         │
│ 140.88 ● last ◔ 4s                                 │ SNAPSHOT                │
│ 137.80 ━ stop        Size 120 sh · worst case 1.0R │ Frozen 09:41:57 ET      │
│ 136.90 ┄ invalid                                   │ S-88f3 · J-2231         │
│                                                    │                         │
│ ┌ Plan text · not an order ──────────────────────┐ │ CONFIDENCE              │
│ │ LONG NVDA LIMIT 141.20-142.00                  │ │ 62% · calls at 60-70%   │
│ │ STOP 137.80  TARGET 146.50  QTY 120            │ │ hit 61% (n 118)         │
│ └────────────────────────────────────────────────┘ │                         │
│ Copy Plan Text ⌘C     Took It…     Skip…           │ ⌥ shows all provenance  │
│ copied 10:42                                       │                         │
│                                                    │                         │
│ WHY                                                │                         │
│ 7-week base, 3 contractions, volume dry-up on the  │                         │
│ last leg. RS line at a new high first.   more ›    │                         │
│ ▸ Chart · daily, plan levels only                  │                         │
│ Analysis and education, not financial advice.      │                         │
└────────────────────────────────────────────────────┴─────────────────────────┘
```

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
│ TRADE         │ CALIBRATION        stated   50%    60%    70%    80%         │
│   Today       │                    actual   48%    61%    66%    ···         │
│   Plans     7 │                    n        140    118    212    9 (hidden)  │
│   Ideas    12 │ ──────────────────────────────────────────────────────────── │
│   Holdings  4 │ CALL               VERDICT   CONF  TOOK?    +1d   +5d   +20d │
│   Events    2 │ NVDA breakout      plan      62%   copied   ···   ···   ···  │
│               │ CRWD breakout      plan      64%   skipped  +1.2% ···   ···  │
│ LEARN         │ AAPL hold-through  consider  55%   took     −0.8% +2.1% ···  │
│ ◉ Journal     │ Entries allowed    posture   71%   —        ✓     ✓     ···  │
│   Review      │ TSLA override      gate ✕    —     took     −1.9% ···   ···  │
│               │  "earnings priced in, small size"  · J-2198                  │
│ SYSTEM        │ ──────────────────────────────────────────────────────────── │
│   Health      │ PHASE 2  1,240 of ~3,000 labelled calls  ▕██████░░░░░░░░░▏   │
│               │          rising market ✓ · falling market ○ · ~4 months left │
│               │          Ships only if it beats the assistant, raw scores    │
│               │          and buy-and-hold, out of sample, after costs.       │
└───────────────┴──────────────────────────────────────────────────────────────┘
```

Pending outcomes show `···` and are never estimated. A calibration bucket with n under 30 is hidden. The inspector is headed "Frozen at 09:41:57 ET" so point-in-time data is never mistaken for live data.

**Reader (⌘B).** The morning brief, evening review and Sunday review all use this one layout: New York 17/26 in a 64-character column, no sidebar and nothing ticking.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ● ● ●       Morning Brief · Tue 1 Dec           ‹ Mon    Wed ›       ⌘B      │
├──────────────────────────────────────────────────────────────────────────────┤
│           MORNING BRIEF · 08:30 ET · 3 min read                              │
│           data as of 08:29 ET · snapshot S-9a01 · all feeds ok               │
│                                                                              │
│         ▍ New entries allowed. Ceiling up to 60% from 40%.                   │
│           Breadth improved for a fourth day and Friday's follow-             │
│           through day held. No top signal.                                   │
│           ──────────────────────────────────────────────────                 │
│           Three things today                                                 │
│         ▍ 1. ISM at 10:00. P2 held 09:55 to 10:15.                           │
│           2. NVDA is 0.3 ATR from its entry zone.                            │
│           3. TSLA reports Thursday; new entries are blocked.                 │
│                                                                              │
│           Overnight   ES +0.4% ▲  NQ +0.6% ▲  BTC −1.1% ▼                    │
│                       CME delayed · Coinbase · 08:29                         │
│           Gaps > 3%   SMCI +6.2% ▲  Claimed: guidance raise · 8-K            │
│           Closest     NVDA ├──▒▒●─┤  AMD ├●──▒▒──┤                           │
│                                                                              │
│           Nothing else needs you before the open.                            │
│           Analysis and education, not financial advice.                      │
└──────────────────────────────────────────────────────────────────────────────┘
```

How the Reader works:

- `▍` marks content that is new since the previous brief.
- If a feed is blind, the feed-status line goes above the headline, hatched.
- If the verdict changed, the headline says so first: "Cash priority. Down from 60% to 30%."
- **Evening review (16:15):** what happened against each plan (triggered, invalidated or expired as "not taken"), the alerts with Useful/Noise, the three questions with your answers, "Did you place it?" for copied plans, commitments due, and tomorrow.
- **Sunday review:** the headline is the top behaviour leak in one sentence. Then come the calibration diagram, postmortems by skill, setup and regime (small multiples, at most 3 series), taken vs skipped, alerts that helped vs noise, the ops note and the Phase 2 bar.

## Menu-bar item (states + popover ASCII)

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

Clicking it opens a `MenuBarExtra(.window)` panel 320 pt wide that behaves like a menu: no chrome, it closes when you click outside, full keyboard control, and ⌃⌥Space opens it from anywhere. A keyboard open has no animation.

```
┌────────────────────────────────────────┐
│ New entries allowed · ≤60%      ◔ 2m   │
│ Run · feeds 6/6 ✓ · AI $1.12 of $3     │
├────────────────────────────────────────┤
│ ◉ AAPL stop traded through 189.40      │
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

When the app is blind, the top two lines become `◌ Blind · Finnhub · last tick 3m 12s · no timing calls on US stocks`. When it's paused, they name the mode, what tripped it and what is still running ("watchers and alerts running"), followed by `Re-arm…`. The Dock menu repeats Mode, Ask and Acknowledge, because the system can hide a menu-bar extra on a notched display.

## Phone (phased)

**Phase 1: Telegram and Pushover.**

```
 Pushover · P0 (emergency, repeats 2 min)   Telegram · P1
┌────────────────────────────────────┐     ┌────────────────────────────────────┐
│ ◉ AAPL · Stop traded through 189.40│     │ NVDA · near planned entry 0.3 ATR  │
│ Held position · stop rule          │     │ Plan P-0142 · gates 3 of 4         │
│ Finnhub 4s · Alpaca agrees         │     │ Finnhub IEX · 4s · J-2231          │
│ J-2240 · act in your broker        │     │ [Open plan] [Mute 2h] [Noise]      │
│ [Acknowledge]                      │     └────────────────────────────────────┘
└────────────────────────────────────┘
 Telegram · 16:15
┌────────────────────────────────────┐
│ End of day · Tue 1 Dec             │
│ You copied NVDA plan text at 10:42.│
│ Did you place it?                  │
│ [As planned] [Changed] [No]        │
│ 1/3 What did you do?   (reply)     │
│ 2/3 Why?               (reply)     │
│ 3/3 How did you feel?              │
│ [Calm] [Focused] [Rushed] [FOMO]   │
│ [Frustrated] [Tilted]              │
│ Not financial advice · J-2251      │
└────────────────────────────────────┘
```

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
 After release:  "CPI 0.3% vs prior 0.2% · BLS ◔ 20s", then the activity ends.

 16:15 answer sheet: three questions, six large mood chips, "Did you place it?"
 buttons, under 20 seconds, then it closes itself.
```

Some things are never on the phone: charts, idea lists, plan creation, sizes, P&L and account values. The widget shows the verdict, not prices.

## Alerts by tier

Every alert has the same four lines: **ticker · event / why you get it / source ◔ age (with a 2nd source on P0 and P1) / J-row**. Alerts are threaded by ticker. The app name is never repeated, and alerts never carry size, P&L or account details.

| Tier | Triggers | Mac | Phone, Phase 1 | Phone, Glance | Sound | Quiet hours | Ends |
|---|---|---|---|---|---|---|---|
| **P0** | Stop breached, halt on a held name, WATCHER BLIND | Persistent alert notification, menu bar ◉, row pinned in Needs You | Pushover emergency, plus Telegram | Time Sensitive, plus the Pushover backstop | One low two-note tone used for nothing else, plus a strong haptic | Gets through | Acknowledge on any device clears it everywhere. Journalled. |
| **P1** | Near a planned entry, material news on a holding, regime flip | Banner that auto-dismisses, menu bar ◯• | One Telegram message | Active (never Time Sensitive) | Soft tick | Held until morning | Expires. At most 5 per hour, 2 h cooldown per ticker. |
| **P2** | Everything else that passes the filters | No banner. Counts into Since you last looked. | In the digest | Passive digest | Silent | Held | Read in the digest. Held during event mode, which says "held until 14:30". |
| **P3** | Context | Journal timeline dot | Nothing | Nothing | Silent | n/a | n/a |
| **Storm** | More than 10 candidates in 10 min, or 20% of the watchlist | One stacked card: "Possible data problem or market-wide event · 23 signals in 10 min · Finnhub vs Alpaca 0.1% apart, so it's likely real" | One message | Time Sensitive, once | Soft tick | Gets through as P0 if it trips a mode | Expand to see the folded items |

Further rules:

- Gains never make a sound. A target hit is a P2 note.
- P1 and P2 carry Useful / Noise, and the Sunday review reports the ratio per watcher.
- Badge counts cap at "9+".
- Quiet hours also ship as a Focus filter: in Sleep, only P0 gets through.

## Visual system

**Type.**

| Role | Spec |
|---|---|
| Verdict (one per view) | SF Pro 28 Semibold, tracking −0.4, proportional figures |
| Section label | SF Pro 11 Semibold, caps, +6% tracking, ink.secondary |
| Body and rows | SF Pro 13/18 Regular |
| Ticker | SF Pro 13 Semibold, +4% tracking, never coloured |
| Meta (source, age, n, IDs inline) | SF Pro 11 Regular, ink.secondary. This is also the floor size. |
| Plan text, IDs, raw records | SF Mono 12. Monospace means "you can copy or type this". |
| Reader | New York 17/26, 64-character measure, headings 22 and 28 |

**Numbers.**

- `.monospacedDigit()` everywhere.
- A true minus sign (U+2212).
- Changes are always signed and paired with ▲ or ▼.
- Prices at tick precision, aligned on the decimal point.
- R to one decimal place.
- Ages as `4s`, `2m`, `1h`.
- Times in 24-hour format with ET.
- An overnight close reads `close · Fri`, not an age.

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
| critical | `#D70015` | `#FF6961` | P0, gate ✕, stop breach. The only red. |
| caution | `#C93400` | `#FFB340` | Ageing number, cool-down timer, spend at 80% or more |
| paused | `#5856D6` | `#7D7AFF` | Mode strip under the toolbar when not in Run |
| tint.up (opt-in) | `#0E7C86` | `#5AC8C8` | Direction tint, off by default |
| tint.down (opt-in) | `#9A5B00` | `#E0A458` | Direction tint, off by default |

There is no green token. Clear gates, healthy feeds and gains are ink with a glyph (✓, ▲).

**Materials.** Liquid Glass goes on the sidebar, toolbar and popover chrome only. Content is opaque, and numbers never sit on blur.

**Density.**

- Today and Reader: comfortable, with 28 pt rows and 24 pt between sections.
- Tables (Plans, Ideas, Holdings, Journal, Health): 24 pt rows, with Compact at 20 pt (⌘⌥−).
- Today never goes compact.
- Hairlines, not boxes, and no cards inside cards.
- 8 pt grid, 20 pt window margins.

**Motion.**

- Springs are critically damped (response 0.35, damping 1.0) with no bounce.
- **Data never animates.** Digits change in place with no flash and no count-up.
- The rail's live dot glides over 300 ms. It is the only continuous motion.
- A posture flip is the one orchestrated moment: a 300 ms crossfade of the sentence, the delta glyph slides from the side the band moved toward, and the old sentence stays as `was: Cash priority` for the session.
- P0 pulses once, and nothing loops.
- The blind hatch fades out over 250 ms on recovery.
- Keyboard actions (⌘K, ⌘1–8, J/K) are instant.
- Feedback happens on pointer-down.
- Reduce Motion turns all of this into opacity changes.

## Trust & safety UX

- **Source and age on every number.**
  - Every number has a 10 pt freshness ring that fills toward its stale limit (60 s for US regular hours, 30 s for crypto).
  - Hovering shows the Quote card. Holding ⌥ reveals source, feed, as_of and the 2nd source on every number at once.
  - Tables have a Source column that can't be hidden.
  - IEX volume always reads `feed: IEX · indicative`.
- **Stale is visibly stale.** There are four steps:
  1. **Fresh:** the ring.
  2. **Ageing (over 50% of the limit):** the age label goes semibold in the caution colour.
  3. **Stale:** the number is *removed* and replaced by a hatched blank with `stale 41s`.
  4. **Sources more than 0.5% apart:** `≠ 0.7% apart` instead of a number. An unverified value gets an `UNVERIFIED` small-caps tag.
- **Blind.**
  - A full-width banner that can't be dismissed sits on every affected surface: window, panel, brief, Telegram, widget. They all use identical words.
  - The menu-bar ring goes dashed, affected rows are hatched, and timing fields read `— feed blind`.
  - The banner clears itself on the first fresh tick and journals "Recovered after 4m 40s".
- **Modes.**
  - Going *safer* takes one action from anywhere: ⌃⌥⌘. (Full Stop), the panel, the Dock menu, `/mode`, `ph stop`.
  - The mode sheet lists the four modes and what each one keeps running.
  - *Re-arming* is a sheet that names the trip ("Spend cap hit 14:12") and shows each auto-trip condition live. Re-arm is enabled only when all of them are clear, it needs a typed reason, and Cancel is the default. Trips never reset themselves.
- **Gates.** Each gate shows its glyph, rule and reason. A blocked plan locks its text block, and an override goes through the record sheet.
- **Cool-down.** Plans and Ideas dim behind one sentence and a timer ("Cool-down until 11:40 · two losses this session · you can still journal"). No red, no modal.
- **Cost.**
  - The toolbar ring reads `$1.12/$3`. At 80% it turns the caution colour and shows "80%".
  - At the cap, the strip reads "AI paused for today: spend cap. Watchers and alerts still running." It's said once.
  - Every AI answer has a footnote such as `Sonnet · $0.03`.
  - Cap changes are confirmed with the new monthly maximum.
- **No order path.**
  - There are no Buy, Sell, Trade, Send, Execute or Place controls, no broker links and no broker logos.
  - The clipboard copy starts with `# TEXT ONLY, not sent anywhere. Place it yourself.`
  - Settings shows a permanent line: `Broker order hosts blocked at the firewall ✓ (checked 09:00)`.
- **Untrusted text looks untrusted.** News shows as `Claimed: <fact> · <publisher> · <age>`. An item with `injection_suspected` gets a quarantine badge and is never shown next to a plan.
- **"Not advice."** One fixed line per surface (brief, review, plan, Ask answer, push), plus a single acknowledgement at onboarding. It is never a modal.
- **Onboarding** ends on a sheet listing the enabled stack and its monthly cost, before anything turns on.

## Signature moments (ranked, 6-10)

1. **The verdict carries its track record.** "New entries allowed. Net exposure up to 60%. Held 66% at this level (n 212)." It's one sentence, and it is the only large type in the app.
2. **Numbers age honestly.** The ring fills, the label turns caution-coloured, then the number dissolves into a hatched blank. It never lies about being live.
3. **"Nothing needs you · all feeds checked 2s ago."** Silence you can trust, because it is checked.
4. **The proximity rail.** stop ├──▒▒●──┤ target looks the same on every surface. Seven plans' readiness reads in one glance.
5. **Blindness looks like not seeing.** The ring goes dashed, the rows fog, and the same sentence appears everywhere. Recovery fades back in.
6. **Your own record at the moment you override.** The friction isn't a scolding. It's your own data, a reason and a hold.
7. **Copy is not taking the trade.** The stamp at 10:42 becomes "Did you place it?" on the phone at 16:15, answered in one tap.
8. **Hold ⌥ for the truth.** Every number turns into its provenance, then back.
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
- **Targets:** at least 28 pt on the Mac and 44 pt on iOS. Mood chips are 44 pt.
- **Sound:** the P0 tone is always paired with a visual and a haptic, so it never relies on hearing alone.

## Anti-patterns we refuse

- Buy, Sell, Trade, Send, Execute or Place controls. Broker deep links or logos. Anything that looks like an order ticket.
- Flashing cells, tick-wash, rolling digits or count-up numbers.
- Green and red for direction by default, red for a price that fell, or green anywhere.
- Confetti, sounds or celebration on gains. Streaks or any other gamification.
- P&L in large type. Size, P&L or account details in any push, widget or Live Activity.
- Dashboards of tiles, cards inside cards, stat-tile sparklines, or a chart on Today or on the phone.
- Indicator menus or a charting platform (that's what TradingView is for).
- A number without a source and age. A stale number that looks live. Confidence shown without its history.
- Blind banners that can be dismissed, trips that reset themselves, one-click re-arm, or hold-to-pause.
- "Not advice" as a nagging modal.
- Liquid Glass under numbers, a bottom status bar, or a brand colour in content.
- Loops, bounces or pulses that repeat.
- Badge counts over 9+, or Time Sensitive used for P1.
- A full phone app, or P0 that depends on Telegram alone.
- AI sparkle icons or "magic" language. The brain is an instrument, not a personality.

## Prompt block

```
INTERFACE (full spec and wireframes: prompts/powerhouse-ui-spec.md)
Direction "Quiet Tape": a calm native Mac instrument that says whether to act, how
  sure it is and how it knows. SwiftUI system parts only: NavigationSplitView
  (sidebar, content, inspector), toolbar, Settings window, MenuBarExtra.
Places: Today, Plans, Ideas, Holdings, Events | Journal, Review | Health (⌘1-⌘8).
  Briefs and reviews open in a Reader window (⌘B). Toolbar everywhere: mode with
  feed count, AI spend ring, ⌘K, inspector. ⌘K takes the Telegram grammar too.
Today, top to bottom: verdict; Needs you (only when non-empty); Since you last
  looked (unread-style divider, ranked by impact on my book, J/K E H M triage, ends
  "You're caught up"); Closest to trigger (by distance, never confidence); events;
  guards. Hairlines, no cards, no charts. Quiet day: "Nothing needs you · all feeds
  checked 2s ago".
Verdict: the only large type, with change vs yesterday and its track record ("held
  66% at this level, n 212"; under n 30 "too few calls yet").
Proximity rail stop ├──▒▒●──┤ target, identical on every surface; vertical in plan
  detail (the ladder), beside a gates checklist (glyph, rule, reason), an SF Mono
  block "Plan text · not an order", the why, and a collapsed levels-only chart.
Verbs: watch, plan, copy, took it, skip, override, journal, mute, pause, acknowledge,
  re-arm. Never Buy, Sell, Trade, Send, Execute, Place, or broker links.
Copy Plan Text stamps the plan; at 16:15 the phone asks "Did you place it?".
Journal: pending outcomes show "···"; calibration hides n < 30; Phase 2 is a quiet
  progress bar, never an early score.

MENU BAR
Template ring, shape first, colour last: calm ◯, attention ◯•, P0 ◉ + ticker (red,
  pulses once), blind ◌ dashed, paused ◯‖ + mode, full stop ■, cool-down ◯ 23m,
  event ◯ CPI 12m. Click opens a menu-like panel: verdict, P0 + Acknowledge, since
  count, two closest rails, next event, Ask, Mode. Dock menu repeats the actions.

PHONE
Phase 1: Telegram for commands, P1, P2 digests and the 16:15 questions. Pushover
  emergency for P0 only, repeating until acked; poll its receipt so a phone ack
  clears the Mac.
Phase 1.5, after DONE FOR PHASE 1 and my OK for the $99/yr Apple account: "Glance",
  a thin native companion. Only: notifications with interruption levels and actions,
  one Live Activity per event window, a lock widget (verdict, mode, oldest feed
  age), the 16:15 answer sheet. APNs from the Mac; state via CloudKit private DB
  (ask me). Telegram stays as the command line; evening answers move to Glance (bot
  chats can't be training data). Pushover stays the P0 backstop.
Never on the phone: charts, idea lists, plan creation, sizes, P&L, account values.

ALERTS
Every alert: ticker · event / why I get it / source and age / journal row.
P0: persistent Mac alert, menu bar ◉, row in Needs you, phone repeats every 2 min
  until acked anywhere, a two-note tone used for nothing else. Only P0 passes quiet
  hours. P1: banner, one push (never Time Sensitive). P2: no banner, digest only,
  held in event mode. P3: journal only. Gains never make a sound. P1/P2 carry
  Useful / Noise. Storm: one stacked card with the price check. Badges cap at 9+.

VISUAL SYSTEM
Type: SF Pro; verdict 28 Semibold; labels 11 Semibold caps; body 13; meta 11; floor
  11. SF Mono 12 for plan text and IDs. New York 17/26, 64ch, Reader only.
Numbers: monospaced digits, true minus, signed with ▲/▼, decimal aligned, R to one
  decimal, ages 4s/2m/1h, 24 h ET, overnight "close · Fri".
Colour: near-monochrome tokens, light and dark (hex in the spec). No green. Red only
  for P0, gate ✕, stop breach, never a falling price. Orange: ageing, cool-down, 80%
  spend. Indigo: paused strip. Accent: controls only. Teal/amber tint opt-in.
Glass on chrome only; numbers on opaque surfaces. Rows: Today 28 pt, tables 24/20.
Motion: critically damped, no bounce. Data never animates; only the rail dot glides.
  Posture flip is the one orchestrated moment. P0 pulses once. Reduce Motion: fades.

TRUST AND SAFETY UX
A freshness ring beside every number fills toward its stale limit; past it the
  number becomes a hatched blank "stale 41s". Sources over 0.5% apart show "≠".
  Hover shows the Quote; holding ⌥ shows provenance on every number at once.
Blind: undismissable banner, hatched rows, dashed ring, timing fields blank, same
  words on every surface; clears itself on the first fresh tick and logs it.
Going safer is one action from anywhere (⌃⌥⌘. = Full Stop). Re-arm: a sheet naming
  the trip and each condition, enabled only when clear, typed reason, Cancel default.
Gate override: my own record for that gate, typed reason (20+ chars), 1.5 s hold,
  Cancel default, unavailable in cool-down. Cool-down dims Plans and Ideas, no red.
News reads "Claimed: ..."; injection_suspected gets a quarantine badge.
"Analysis and education, not financial advice." once per surface, fixed wording.
Accessibility: VoiceOver reads value, source and age together; every state has a
  glyph and a word; honour Increase Contrast, Reduce Transparency, Reduce Motion,
  Dynamic Type (iOS) and a Mac text-size setting.

DONE FOR THE UI MEANS
No UI, Telegram or notification string says Buy, Sell, Trade, Send, Execute, Place.
A feed silenced for 3 min shows ring, banner and hatch on window, menu bar, Telegram
  and brief; its numbers vanish instead of freezing.
Every number on Today, plan detail and the panel has a ring and reachable as_of.
A normal session produces no P2 banner; in quiet hours only P0 makes a sound.
A phone ack clears the Mac P0 within one cadence tick. Full Stop takes one action;
  re-arm cannot.
Copy Plan Text round-trips to "Did you place it?" and lands in the journal.
Every place passes a light, dark, greyscale and VoiceOver review.
```
