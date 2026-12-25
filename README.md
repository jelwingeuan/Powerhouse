<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/logo-wordmark-dark.svg">
    <img src="docs/brand/logo-wordmark-light.svg" alt="Powerhouse" width="220">
  </picture>
</p>

# Powerhouse

[![CI](https://github.com/jelwingeuan/Powerhouse/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/jelwingeuan/Powerhouse/actions/workflows/ci.yml)

A 24/7 trading-analysis assistant. It watches markets, checks the plans you write
against your own rules, explains what it sees and keeps a journal of every call and
how it turned out. It never places orders and never holds broker credentials.

**Status:** personal edition first (one user). A public edition may follow later,
only after written data permissions and a legal review.

**Analysis and education, not financial advice.**

## Screenshots

Synthetic fixture data only (the app's contract goldens), not real markets or a real journal.

![Today: the verdict sentence, posture, what needs you and the plans closest to trigger](docs/screenshots/today.png)
Today: the verdict sentence, posture history, what needs you and the plans closest to trigger.

![Today in the Gauge look: the same facts beside a full sidebar, with exposure as one large figure](docs/screenshots/today-gauge.png)
Today in Gauge, the second look. **Settings** switches between them; Approach is the default.

![Plan detail: your levels on the daily tape, the last price beside them, and what happened on each day](docs/screenshots/plan.png)
Plan detail: your own levels on the daily tape, how far the last price is from them, and the rule check.

![Analysis, Market: the finding in one sentence, four figures, and breadth and regime on one time axis](docs/screenshots/market.png)
Analysis › Market: the finding in a sentence, then breadth and regime on one time axis.

![Analysis, Me: your record in four figures, equity in R and drawdown](docs/screenshots/me.png)
Analysis › Me: your journal in four figures, then equity in R, drawdown and R-multiples.

## What's here

- `prompts/trading-powerhouse.md`: the build prompt
- `prompts/powerhouse-ui-spec.md`: the interface spec
- `prompts/powerhouse-api-keys.md`: how to get the data keys

## Layout

- `core/`: the engine (Python 3.13, uv)
- `phd/`: the `phd` supervisor and the `ph` CLI (Rust)
- `app/`: the desktop app (Tauri 2, React, TypeScript)
- `prompts/`: the build prompt, interface spec and key guide

## Build from source

For installers, see [Packaging and install](#packaging-and-install).

Each line runs from the repo root.

```sh
# core
cd core && uv sync && uv run pytest

# phd
cd phd && cargo test && cargo run --bin phd

# app
cd app && npm ci && npm test && npm run build
cd app/src-tauri && cargo check
cd app && npm run tauri dev
```

## Packaging and install

Download the latest release from
[GitHub Releases](https://github.com/jelwingeuan/Powerhouse/releases/latest).

**Download, Mac.** Pick `Powerhouse_<version>_aarch64.dmg` (Apple silicon) or
`Powerhouse_<version>_x64.dmg` (Intel); macOS 11 or later. Open it and drag Powerhouse
to Applications. It is ad hoc signed, not notarized, so the first launch is blocked:
choose Open Anyway in System Settings > Privacy & Security, or run
`xattr -dr com.apple.quarantine /Applications/Powerhouse.app`. Then install the
service once: see [Install the service](#install-the-service).

**Download, Windows.** Run `Powerhouse_<version>_x64-setup.exe`. It is unsigned, so
SmartScreen warns: choose More info, then Run anyway. Accept the UAC prompt; the
installer runs `ph install` itself.

**Verify.** Each release has checksums beside the installers (v1.0.0's file is named
`SHA256SUMS`). On Mac, run `shasum -a 256 -c SHA256SUMS-mac` in the download folder.
On Windows, compare `Get-FileHash Powerhouse_<version>_x64-setup.exe` with the line in
`SHA256SUMS-windows`.

Releases are built by `.github/workflows/release.yml` when a `v*` tag is pushed.

### Build your own installer

**Build.** Run `npm ci` in `app/` first. The scripts build phd and ph, stage the
tracked core, the setup scripts and uv 0.13.15 as the app's bundle, then run
`tauri build`. uv is downloaded once into `build/uv/` and refused unless its sha256
matches the pinned value.

```sh
# Mac (needs: rustup target add aarch64-apple-darwin x86_64-apple-darwin)
sh scripts/package-mac.sh     # app/src-tauri/target/<triple>/release/bundle/dmg/
```

```powershell
# Windows
.\scripts\package-win.ps1     # app\src-tauri\target\x86_64-pc-windows-msvc\release\bundle\nsis\
```

### Install the service

**First install, Mac.** Open Powerhouse. Until the service is set up it says "Not
installed" and offers **Install service…** (v1.0.1 and later): click it and enter your
Mac password when macOS asks. The first install takes a few minutes. Or run the same
command yourself in Terminal:

```sh
sudo /Applications/Powerhouse.app/Contents/MacOS/ph install
```

The app is ad hoc signed. A DMG copied from another Mac needs
`xattr -dr com.apple.quarantine /Applications/Powerhouse.app` first. With no service
yet, `ph install` runs the bundled `install.sh`, which sets up the data folder, Python,
the LaunchDaemon and the skills. It then waits up to 60 s for the core's heartbeat.

**First install, Windows.** Run the installer and accept the one UAC prompt. It runs
`ph install` itself. If that fails, a message says so; run
`"C:\Program Files\Powerhouse\ph.exe" install` in a terminal opened as administrator
to see why.

**Upgrades.** Install the new version the same way. On Windows the installer also updates
the service. On Mac the new app sees that the service is another version and shows **Update
service…** on Today: one admin prompt runs `ph install` (or run the sudo command above). If the
bundled core differs from the one last installed, `ph install` first builds the next venv
(`venv.next`) from a copy of the current one, so only packages that changed are downloaded,
and the service keeps running meanwhile. Then it stops the service, moves `bin` and the old
venv into `<data folder>/rollback`, puts the new ones in, re-copies the skills, starts the
service and waits up to 60 s for a heartbeat. On Windows, choose "Do not uninstall" on the
installer's upgrade page to upgrade in place. "Uninstall before installing" removes
the service, and the new version sets it up fresh; the data is kept either way.

**Rollback.** If any step after the stop fails, including no heartbeat within 60 s,
`ph install` puts the previous `bin` and venv back, restarts the service and exits
non-zero with the reason. If `ph install` itself is killed halfway, the next run
refuses until `<data folder>/rollback` is moved back or deleted.

**Your plans, watchlist and rules.** They are three files in the data folder, `plans.yaml`,
`watchlist.yaml` and `rules.yaml`: `/Library/Application Support/Powerhouse/` on Mac,
`%ProgramData%\Powerhouse\` (usually `C:\ProgramData\Powerhouse\`) on Windows. The core
only reads them. **Write a plan** on Today (beside each name on your watchlist) or in Your
plans adds one to `plans.yaml`; **Edit…** on a plan changes or removes it. You type every
level; the app only draws them and says what one share risks. **Setup** is an optional short name,
like breakout, that Analysis groups your results by. It counts only for positions you enter after
naming it. A name with a word like "buy" or "sell" in it shows as "(withheld)", as everywhere in the
app. It writes when you save and at
no other time: it cuts in just that plan's change, leaves your other plans and comments as they
are, and first keeps the text as it was in the app's own data folder
(`~/Library/Application Support/app.powerhouse.personal/plans/` on Mac,
`%APPDATA%\app.powerhouse.personal\plans\` on Windows). Removing a plan takes its own lines,
comments on them included; your journal keeps its history. A file that isn't a valid list, or a
link in its place, is left alone and the sheet says why. You can still edit each file by hand.

**What next.** Today opens with one line: the most useful thing to do now, with its button. Plain rules
pick it, in this order: an alert to acknowledge, a stopped feed or unfinished setup, the end-of-day
questions, a blocked plan or one that ends within two trading days, your first plan. When there is
nothing, it says so. It never suggests a position.

**Finding your way.** The sidebar has seven places: Today, Your plans, Events, Journal, Analysis,
Practice and Guide, on ⌘1 to ⌘7 (Ctrl on Windows). Hold ⌘ to see the digits. **Running**, at the top
left, says whether Powerhouse runs and how many feeds it hears; it opens **Health** (⌘0). Every key
is in the **Guide**, and `?` shows the same list anywhere.

**Settings** (⌘, on Mac, Ctrl+, on Windows, and in the sidebar) has the look, Approach or Gauge, which
switches at once. Under it are the two numbers the sizing rule needs: your account size in US dollars and your risk per idea in percent. Until
both are set, a plan stays blocked with "Set 1R in Settings". The app writes them to `rules.yaml`
the same careful way, and your rules check every live plan again within a minute. A Hong Kong
plan is sized in Hong Kong dollars, at 7.75 to the US dollar: the strong end of the official
band, so never more shares than your risk allows. Sizes are single shares, not board lots. The
optional `desk:` limits in `rules.yaml` are still read as if a Hong Kong plan were priced in US
dollars, so there they are stricter than you set. After a stock split, edit your plan's prices:
they still mean the old shares.

From v1.1.1, every `ph install` creates them if missing, with a short commented example, and
hands them to you, so the app, and an editor that saves in place (VS Code, nano, vim), can save
them without sudo or admin rights. On Mac the folder itself stays root's, so an editor that
saves by replacing the file can't. On Mac they belong to the logged-in user, group admin, mode 664; on Windows
the installing user gets Modify on just those files and the service reads them only.
A link in their place is left as it is, with a warning. If you delete `plans.yaml`, the
next `ph install` puts back the empty example, which closes any plans still open.

**Uninstall.** On Mac, run
`sudo sh /Applications/Powerhouse.app/Contents/Resources/bundle/ci/uninstall.sh`,
then delete the app. On Windows, uninstalling the app removes the service. Both keep
the data and the secrets.

**Departures from the build prompt.**

- The Python runtime stays in `python/` and `venv/` under the data folder, where the
  setup scripts already put it, not in `runtime/`.
- The scenario pack isn't built yet, so the core's heartbeat is the health check after
  an install until it exists.
- `uv sync` runs when anything the venv is built from changes (`uv.lock`,
  `pyproject.toml`, `.python-version` or `core/src`), not only `uv.lock`: the venv
  holds a built copy of the core, and `uv.lock` doesn't change when the core's own
  code does.

### moomoo quotes

Signing in to moomoo is enough: no data key to get and no file to fill in. HK and US quotes
come from your own moomoo OpenD, moomoo's local quote gateway. Powerhouse walks you through
it on Today:

1. Open Powerhouse. The **Connect moomoo** card shows on Today until quotes are live.
2. **Get OpenD.** Powerhouse downloads OpenD from moomoo's own download link (HTTPS,
   `www.moomoo.com` and `softwaredownload.futustatic.com` only), checks it and installs it
   for you alone: `~/Applications` on Mac, `%LOCALAPPDATA%\Programs\moomoo OpenD` on
   Windows. No admin rights.
3. **Open OpenD and sign in** with your own moomoo ID, in OpenD's own window.
   Powerhouse never sees or stores your moomoo password and never edits OpenD's
   settings. Leave OpenD running; **Open OpenD at login** keeps it so.
4. **Allow Powerhouse to read moomoo quotes.** One admin prompt (your Mac password, or
   Windows UAC) runs `ph exception grant moomoo`. moomoo is a broker login, so it stays
   off until you allow it.
5. A green check: **Connected: HK and US quotes live**. Health shows "OpenD up" and the
   quota. If you pressed Allow in this step, Powerhouse also turns on **Open OpenD at
   login** (a per-user login item, no admin); the switch on the card turns it off.

**What fills in by itself**, within about two minutes of signing in:

- Prices, asked every 30 seconds, for your plans' symbols, SPY and QQQ, and your watchlist:
  the first 30 names of your moomoo lists, unless `watchlist.yaml` has entries. Today's setup
  steps say which lists those are. Powerhouse only reads your lists.
- Market posture, from about 2½ years of daily bars of 35 US funds plus Monty's public
  breadth CSVs, which need no key. SPY and QQQ stand in for the S&P 500 and the Nasdaq.
  moomoo gives no VIX or Treasury yields, so the parts of a score that need them are left out
  or use the skill's own fallback, never a made-up number.
- The last 90 sessions of the posture band, worked out by your posture rule from past prices
  over the first half hour. They are marked as worked out, and count in no record or hit rate.
- Earnings dates for the rule check and Market's next 2 weeks, from moomoo's calendar.
- Daily history of your plans' symbols and the first 30 watchlist names, for each plan's chart and
  the correlation of your names. Each new name uses one of the 100 history names moomoo allows in
  7 days; the 35 market funds use 35 of them.

Your plans and rules stay yours to write.

**What each optional key still adds.** None is needed. How to get one:
`prompts/powerhouse-api-keys.md`.

| Key | What it adds to moomoo |
|---|---|
| Finnhub | Every US trade print as it happens, with its size, for up to 50 names; the price Today shows when moomoo's is over a minute behind; its earnings dates come first |
| FMP | Daily bars of your own names, so "near your entry" follows each one's usual range, not a flat 1%; a second way to run the posture skills when moomoo's bars are missing |
| SEC contact (`SEC_USER_AGENT`) | Alerts on 8-K filings and share offerings of your names |
| FRED | US macro series kept as first published; no screen shows them yet |
| Telegram, Pushover | Alerts on your phone |
| Healthchecks.io | A message when this computer itself stops |

**What stays local.** OpenD runs on your computer and Powerhouse talks to it only at
`127.0.0.1:11111`. Quote calls only: there is no order code in Powerhouse, and CI
fails the build if any appears. moomoo data never leaves your device.

**What Today showed.** From v1.4.1 the service saves what Today shows once a minute, also while
the app is closed: prices, verdict, plans, alerts and the market chart. A later version will play
it back when you rewind a day, and it can't be worked out afterwards. It stays on your computer, in
`state/shown/` in the data folder: one file per New York day, zipped once the day is over. Expect
under 1 MB a day once zipped. Nothing deletes it. It holds moomoo and Finnhub prices, so delete the
folder yourself if you end those. Health says when the last minute was saved.

**OpenD is never bundled.** moomoo's terms don't allow it, so Powerhouse downloads it
from moomoo each time. On Mac the app must pass `codesign --verify --deep --strict` and
`spctl`, be signed with moomoo's Team ID `6HE4ZULJ45` and have the bundle ID
`com.moomoo.opend`; anything else is deleted and refused. On Windows every `.exe` and
`.dll` in OpenD's folder must have a valid Authenticode signature whose signer names
Futu Network Technology. The exact Windows signer and the archive's layout haven't been
checked against a real download yet. If Windows can't unpack moomoo's archive, or moomoo's
site refuses the download, the card opens moomoo's download page instead.

**When OpenD stops.** Health says "OpenD is closed" or "Sign in to OpenD again". If
that lasts 2 minutes while the HK or US regular session is open, one P2 alert (in the
hourly digest) says so. About 3 minutes after the last price, at any hour, the banner says
moomoo stopped and what to do. Both clear within a minute or so of signing in again, and
what was missed is read by itself.

**By hand.** Install OpenD from moomoo's OpenAPI page yourself (the card finds it in
`/Applications` or `~/Applications` on Mac, or under `%LOCALAPPDATA%\Programs` or Program
Files on Windows, and opens it only after the same signature check) and run
`sudo /Applications/Powerhouse.app/Contents/MacOS/ph exception grant moomoo` (Windows:
`ph.exe exception grant moomoo` in a terminal opened as administrator). Details:
`prompts/powerhouse-api-keys.md`.

**Clean-account test.** To check the whole flow on a fresh Mac account:

- [ ] Create a new macOS user in System Settings > Users & Groups and log in as them.
- [ ] Open the Powerhouse DMG, drag Powerhouse to Applications, open it and install the
      service if asked.
- [ ] On the Connect moomoo card: **Get OpenD** (download, verify, install, then a
      version), **Open OpenD** and sign in in OpenD's window, **Allow…** and approve
      the one admin prompt.
- [ ] In moomoo, have `HK.00700` and `AAPL` in your watchlist. Edit no file.
- [ ] Expected: the card shows the green check; Health shows "OpenD up", push and
      history quota used and left, and both symbols live; within about two minutes Today
      shows both prices and a posture verdict from 5 of 5 inputs, and every setup step but
      the plan is done.
- [ ] Quit OpenD: within two minutes Health shows "OpenD is closed", and within four the
      banner says moomoo stopped. Open it again and both clear.

## Security

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Licence

All rights reserved. The source is public to read, but no licence is granted to use,
copy, modify or distribute it.
