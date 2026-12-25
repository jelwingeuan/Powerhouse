# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Today opens with one line: the most useful thing to do now, with its button, or that nothing needs
  you and this is a normal day. The Guide says how it is chosen.

### Changed

- The sidebar has seven places instead of ten: Today, Your plans, Events, Journal, Analysis, Practice
  and Guide, on ⌘1 to ⌘7. Ideas, Holdings and Review are gone until they do something. The app tells
  you once what moved.
- **Running**, at the top left in both looks, opens Health, also when the service is down.
- The look is chosen in Settings, and the keys are listed in the new **Guide**. `?` still shows them
  anywhere.

### Fixed

- The side panel with a record closes when you go to another place, instead of covering it.

## [1.4.1] - 2026-12-25

This version starts recording things that count only from the day it is installed. After updating
the app, press **Update service…** on Today.

### Added

- What Today shows is saved once a minute on your computer, also while the app is closed, so a later
  version can rewind a day exactly as it was. Health says when the last minute was saved.
- **Setup**, an optional short name in Write a plan, like breakout. Analysis groups your results by it.

### Fixed

- The worst and best price of a closed Hong Kong position no longer miss a dip or a spike between
  two of moomoo's 30-second prices. Positions already closed keep their old figures.
- Editing a plan in the app no longer drops your comment after a value in quotes in `plans.yaml`.

## [1.4.0] - 2026-12-24

### Added

- **Events** lists the earnings dates ahead for your plans and your watchlist, day by day, and
  says which of your plans each one holds back.
- **Health** opens with what is wrong and the one thing to do about it, or "Everything is running."
  It also has the switch that opens moomoo OpenD at login, so prices come back after a restart.
- A plan whose rule check failed names the rules that failed.

### Changed

- **Every place is redesigned in both looks**: the plan page, Your plans, Analysis, Practice,
  Journal, Events and Health. Analysis and Health open with the answer in words, then the figures
  behind it.
- Gains are green and losses are purple, always beside a printed + or − sign.
- While the service is away, every place says so. Today, Your plans and Health mark their last
  prices and states as not live.
- Dates, sources and licences read as plain words. The exact time stamp is in the tooltip.
- With nothing recorded yet, a page says what is missing and the next step, once.

### Fixed

- Practice keeps its chart's time labels when you zoom in.
- Bars under R-multiples are drawn to scale.

## [1.3.0] - 2026-12-23

### Added

- **Sign in to moomoo OpenD and Today fills itself**, with no other key: the market verdict and its
  last 90 sessions, your moomoo watchlist with prices, and earnings dates for the rule check.
- **Two looks** for the app, under **Look** in the sidebar: Approach, the new default, and Gauge.
  Both show the same data, words and keys. Today is redesigned in both; the other screens follow.
- **Write a plan** in the app: from a name on your watchlist, from Your plans or from an empty
  Today. You type every level; the plan draws itself as you type, with its side, the risk per
  share and the reward to risk. Edit… opens the same sheet, where Remove… asks once. The app
  changes only that plan in `plans.yaml`, keeps your comments and other plans as they are, and
  keeps the earlier text in its own data folder.
- **Settings** (⌘, or Ctrl+,): your account size and risk per idea, which the sizing rule needs. A
  plan blocked for want of them has an **Open Settings** button. Before, they could only be set in
  a `rules.yaml` made by hand with admin rights. A change checks every live plan again within a
  minute. `ph install` creates the file and hands it to you.
- **Your watchlist** on Today: each name's last price, its change from the previous close, source
  and age. With no plans yet it fills the place of Closest to trigger.
- Once moomoo is allowed, Today shows how far the setup is and the one next step, in place of the
  Connect moomoo card, until only your first plan is left.

### Changed

- A dropped connection no longer blanks Today: the last numbers stay for up to a minute, hatched
  and ageing, under "Reconnecting…", and a start says "Starting…" for up to 20 seconds. Only then
  does Today say what stopped, with the button for it. The tray and its flyout do the same.
- A moomoo feed that stopped has an **Open OpenD** button beside its line.
- The posture band draws sessions worked out from past prices lighter and dashed, and says which
  they are.
- A plan's chart has a year of daily history as soon as you write the plan, from your moomoo.
  Before, it only had the days since Powerhouse was installed. Each new name uses one of the 100
  history names moomoo allows in 7 days.
- **Market fills in from moomoo**: the correlation of your names from their daily history, and
  the next 2 weeks of earnings dates from moomoo's calendar. Neither needs a Finnhub key or 30 days
  of recording any more. The follow-through line, which was never built, is gone.

### Fixed

- A Hong Kong plan was sized as if its prices were US dollars, about 8 times too few shares. It is
  now sized in Hong Kong dollars.
- A comma typed as a decimal point was dropped, so a fill of "0,5" was logged as 5. It is now
  refused, and a comma only groups thousands.

## [1.2.5] - 2026-12-19

### Fixed

- On Mac, **Update service…** could stay on "Updating…" forever: the admin prompt starts
  `ph install` with a signal blocked that uv needs to notice its helpers have finished.
  `ph install` now clears it. The service kept running while it hung.

## [1.2.4] - 2026-12-16

### Fixed

- `ph install` (and **Update service…**) downloaded every Python package again on each update,
  with the service stopped, so a slow line meant a long outage and a failed update. It now
  builds the new version from a copy of the installed one while the service keeps running,
  downloads only packages that changed, and stops the service just for the swap.
- A failed download leaves the running service as it was, and slow lines get 5 minutes per
  request instead of 30 seconds.

## [1.2.3] - 2026-12-16

### Added

- Today says when the background service is another version than the app, as after a DMG
  update on Mac, and **Update service…** brings it up to date behind one admin prompt.

### Fixed

- Connect moomoo's Allow granted access on an old service without updating it, so the feed kept
  failing and the card asked again. It updates a service of another version first.
- The Allow step stays done after the core restarts, and OpenD's login item is turned on once
  quotes are live, as intended.

## [1.2.2] - 2026-12-15

### Fixed

- On Mac the moomoo feed stopped at start: the moomoo SDK made its log folder under
  `logs/`, where the core may add files but not folders. It now uses `work/moomoo`.

## [1.2.1] - 2026-12-15

### Fixed

- On Mac, Allow on the Connect moomoo card failed with "unknown request" when the background
  service was older than the app (a DMG update leaves the service as it was). Allow now updates
  the service first, in the same admin prompt, and the card says why Health can't be read yet.

## [1.2.0] - 2026-12-14

### Added

- moomoo quota in Health: OpenD's subscription and history-candle quota (used, left), who gets
  push quota first (open plans and triggers, closest to entry, then the watchlist) and who
  missed out. Read every 5 minutes; nothing is subscribed yet.
- A per-day, per-source data-quality report (`state/quality.json`), starting with quota
  misses, and the Health view at `GET /analysis/health` with its app contracts.
- OpenD's state in Health: up, closed or signed out ("Sign in to OpenD again"), read once a
  minute and written at once when it changes. Closed or signed out for 2 minutes of an open
  HK or US regular session raises one P2 per outage, cleared when OpenD is back.
- CI fails on `login_pwd` in the code and on a Yahoo host in `feeds.yaml` or
  `egress.yaml`. Releases check that the packaged core imports the moomoo SDK before
  publishing.

### Changed

- The README and the API keys guide describe the guided moomoo setup: Get OpenD (from
  moomoo, checked against moomoo's signature, never bundled), sign in in OpenD, one admin
  prompt. `ph exception grant moomoo` by hand stays as the fallback.

## [1.1.1] - 2026-12-14

### Changed

- `ph install` (and `install.sh` / `install.ps1`) creates `plans.yaml` and
  `watchlist.yaml` in the data folder if missing and hands them to the person who
  installed Powerhouse, so they edit them without sudo or an elevated editor. The core
  still only reads them, and on Windows the service can no longer change them. A deleted
  `plans.yaml` comes back as the empty example, which closes any plans still open.

## [1.1.0] - 2026-12-14

### Added

- A quote-only moomoo (Futu OpenD) feed for HK and US stocks, off until you run
  `ph exception grant moomoo`. HK prices use the HKEX session.
- `ph exception grant|revoke|list` for named exceptions.
- A CI check that no order-placement call appears in the code.

### Known limits

- Triggers and flat-by on HK plans don't fire yet: they still use the New York session.
  HK prices, bars and the Today card work.

## [1.0.1] - 2026-12-14

### Added

- An Install service… button in the app when the service was never set up.
- A release workflow that publishes the Mac DMGs and the Windows installer on GitHub
  Releases when a `v*` tag is pushed.

### Changed

- The packaged binaries no longer carry build-machine paths.
- The README leads the Mac service install with the in-app button.

## [1.0.0] - 2026-12-14

### Added

- The core: a Python engine that records market data from Finnhub, FMP, FRED, SEC
  EDGAR, Coinbase and Kraken onto a local tape.
- The `phd` supervisor and the `ph` CLI, which run the core as a service.
- Watchers for halts, filings and your plan levels, with alerts routed to the app,
  Telegram and Pushover.
- A journal of every call and how it turned out.
- Plans you write, checked against your own rules as gates, including the day-trading
  desk's risk checks, triggers, exit helper and size calculator.
- The Time Machine replay, calibration of its odds and a setup scorecard.
- The desktop app (Tauri 2, React) with Today, Analysis and Practice views and a menu
  bar or tray flyout.
- `ph install`, which sets up or upgrades the service from the packaged app and rolls
  back if the new version fails its heartbeat.
- Mac DMGs (ad hoc signed) and a Windows NSIS installer, built by local scripts.

[Unreleased]: https://github.com/jelwingeuan/Powerhouse/compare/v1.4.1...HEAD
[1.4.1]: https://github.com/jelwingeuan/Powerhouse/compare/v1.4.0...v1.4.1
[1.4.0]: https://github.com/jelwingeuan/Powerhouse/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/jelwingeuan/Powerhouse/compare/v1.2.5...v1.3.0
[1.2.5]: https://github.com/jelwingeuan/Powerhouse/compare/v1.2.4...v1.2.5
[1.2.4]: https://github.com/jelwingeuan/Powerhouse/compare/v1.2.3...v1.2.4
[1.2.3]: https://github.com/jelwingeuan/Powerhouse/compare/v1.2.2...v1.2.3
[1.2.2]: https://github.com/jelwingeuan/Powerhouse/compare/v1.2.1...v1.2.2
[1.2.1]: https://github.com/jelwingeuan/Powerhouse/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/jelwingeuan/Powerhouse/compare/v1.1.1...v1.2.0
[1.1.1]: https://github.com/jelwingeuan/Powerhouse/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/jelwingeuan/Powerhouse/compare/v1.0.1...v1.1.0
[1.0.1]: https://github.com/jelwingeuan/Powerhouse/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/jelwingeuan/Powerhouse/releases/tag/v1.0.0
