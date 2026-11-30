> Research run on 2026-11-29 for Powerhouse. Facts were checked on official sites that day; recheck before relying on prices or terms.

## Scores

The "Native" column scores the middle path that proposal recommends: full SwiftUI on Mac, a "Windows Lite" WinUI app in Phase 1, and the full WinUI app later.

| Criterion | Tauri 2 + Python core | Native per OS (SwiftUI + WinUI) | Electron + Python core |
|---|---|---|---|
| Native feel, Mac | 7: WKWebView keeps SF Pro, SF Mono and New York, and real glass on window regions; sheets and popovers are CSS | 10: stock SwiftUI, as the spec was scored | 5: no SF Mono or New York in Chromium; Liquid Glass only through a private-API addon |
| Native feel, Windows | 7: Mica, native title bar and Segoe UI Variable; Fluent controls are imitated | 9: real WinUI and Fluent | 7: same as Tauri |
| 24/7 reliability | 9: a real service on both OSes; `phd` sends P0 itself if the engine crash-loops | 7: on Windows the default is a supervisor that starts at sign-in, so nothing runs before login | 8: WinSW services; upgrade runs the scenario pack, then switches or rolls back |
| One-developer feasibility | 7: one UI; Rust stays thin; the user already ships Tauri | 4: Python, Swift and C#/XAML; WinUI can't be built or run on the Mac | 8: two languages, highest agent fluency |
| Speed to ship (both OSes) | 7: about 1.5x the Mac-only plan | 5: Mac about 1.2x, but full Windows comes later (about 1.65x total) | 8: about 1.4x |
| Footprint (RAM, battery) | 8: system webview, about 10-15 MB updates | 9: native | 4: Chromium plus Node, about 120-200 MB for the UI alone |
| Keeping the UI spec | 8: every identity element survives; only "SwiftUI parts only" goes | 8: Mac exact; Windows only partial in Phase 1 | 6: loses the mono and serif fonts and real glass |
| Signing and update cost | 9: Tauri updater works with its own key, no Apple account needed (test on day 1) | 7: Sparkle is free, but a sideloaded MSIX needs a trusted certificate even on your own PC; the Store adds review delay | 6: silent Mac updates need Developer ID ($99/yr) |
| **Total (of 80)** | **62** | **59** | **52** |

## Recommendation

**Pick: Tauri 2 shell over a headless Python core that runs as an OS service** (the "Twin Desk" proposal). Add three ideas from the others:
- the core serves a render model (final strings, ages, ring fill, rail positions), so both OSes say the same words;
- the upgrade runs the scenario pack before switching over, or rolls back;
- in Contrast themes, stale and blind states also get a border and a word, because the hatch disappears.

**Why this one:**
- **The core is settled.** All three architects agree on it: Python, the Agent SDK in Python, a JSONL/Parquet/DuckDB tape, a SQLite journal, a loopback API, and Pushover as the P0 guarantee. They also agree that desktop alerts must come from the app in your session, because a service can't post them. Only the window shell is really in question.
- **Both OSes are full from Phase 1.** That is what "run well on both" asks for.
- **One UI codebase** that the agent can work on from the Mac, in a stack you already ship with the ship-mac-app skill.
- **The best 24/7 design:** a real service on both OSes, and a supervisor that pages you itself if the engine crash-loops.
- **Small footprint and $0 to run** for personal use.

**What it costs you:**
- The Mac feels about 85-90% as native as SwiftUI.
- Notifications need small native modules on both OSes. Tauri's plugin can't do actions on desktop. Its tray can't show text next to the icon on Windows (this is a Windows limit everywhere).
- It reverses the prompt line "The Mac app and menu bar are SwiftUI (decided)", so it needs your OK.

**Runner-up: native per OS (middle path).** Choose it if SwiftUI-grade Mac feel can't be given up and Windows can be a tray-plus-essentials app until Phase 1 is done. Electron comes last: heaviest, weakest on the Mac, and silent Mac updates need the paid Apple account.

**Checked on the web (2026-11-29):**
- **SmartScreen:** Microsoft says "EV certificates no longer bypass SmartScreen". Smart App Control blocks unsigned files, even ones built on the same PC.
- **Artifact Signing:** from $9.99/mo. Individuals must be in the US or Canada. Organisations are limited to a list of countries. Validation takes 1-30 business days.
- **Tauri:** the notification plugin's actions are mobile-only, and on Windows it only works for installed apps. The tray `title()` is "Unsupported" on Windows (tauri 2.13.0).
- **Agent SDK:** Python and TypeScript only. It runs the Claude Code binary. Third-party products can't offer claude.ai login.
- **Windows urgent toasts** can break through Do Not Disturb if the user allows it. Reminder toasts stay on screen. A toast has at most 5 buttons.

## Approaches for the user

**A. One app on both OSes: Tauri + Python core (recommended)**
- **What it is:** one UI codebase with native chrome per OS. The engine is a Mac LaunchDaemon or a Windows Service, and the app lives in the menu bar or tray.
- **Trade-off:** a slightly less native Mac than SwiftUI, and custom notification code on both OSes.
- **Yearly cost:** $0 for personal use (Pushover is $4.99 once per platform). Shipping to others costs about $219/yr ($99 Apple + about $120 Artifact Signing). Outside the US and Canada, use an OV certificate instead (Microsoft's guide puts these at about $150-300/yr).

**B. Mac-native first, Windows Lite: SwiftUI + WinUI**
- **What it is:** the spec as written on Mac. Windows gets the tray ring, flyout, toasts, Ctrl+K, Reader and Settings in Phase 1, and the full WinUI app later.
- **Trade-off:** the best feel on each OS, but two UIs in three languages, and the agent can only see Windows through a VM.
- **Yearly cost:** $0 personal. $99/yr shipping through the Microsoft Store (free Store account). About $220-400/yr for a direct download.

**C. One app, Electron + Python core**
- **What it is:** the same shared-UI idea on bundled Chromium: identical rendering and the most mature tray and toast APIs.
- **Trade-off:** about 3x the UI memory, no SF Mono or New York on Mac, and silent Mac updates only with Developer ID.
- **Yearly cost:** $0 personal (manual updates on Mac). About $219/yr shipping.

## Windows mapping

| macOS item in the prompt | Windows mechanism | Note |
|---|---|---|
| launchd LaunchDaemons with KeepAlive | Windows Service `phd` as `NT SERVICE\Powerhouse`, Automatic (Delayed Start), recovery restart at 5 s / 5 s / 60 s, reset after 1 day | Starts before sign-in. Session 0 can't show UI, so the tray app posts the toasts |
| `pmset sleep 0` | `powercfg /change standby-timeout-ac 0` and `hibernate-timeout-ac 0`; lid on AC = do nothing; `PowerSetRequest(SystemRequired)` held in `phd` | Check `powercfg /a`: a Modern Standby laptop is a poor host |
| `pmset autorestart 1` | Firmware setting "Restore on AC power loss: On" | Windows has no OS switch for this |
| FileVault, `fdesetup authrestart` | BitLocker with a TPM-only protector unlocks at boot. With TPM+PIN, run `Suspend-BitLocker -MountPoint C: -RebootCount 1` before a planned restart | Windows Update reboots are the real risk: set active hours, pause updates in event weeks, turn on sign-in-after-update (ARSO) |
| macOS Keychain to env | DPAPI blobs under the service account in `%ProgramData%\Powerhouse\secrets`, ACL'd to the service SID and Administrators; set with `ph secrets set` | Mac fix as well: a daemon can't read the login keychain, so use the System keychain |
| `~/.powerhouse/MODE`, `ph stop` | `%ProgramData%\Powerhouse\MODE`; `ph.exe stop` over a named pipe | On Mac, move it to `/Library/Application Support/Powerhouse` (a daemon's `~` is root's home) |
| Egress allowlist, order hosts blocked at the firewall | Defender Firewall outbound block rules on FQDN dynamic keywords (Defender platform 4.18.2209.7+), plus a hosts-file sinkhole | Neither OS does clean per-process allowlists, so the allowlist lives in code. A daily self-test must fail to connect |
| Hourly NTP drift check | ntplib in the core; `w32tm` manual peers and `SpecialPollInterval` 3600 | Windows' default sync is loose enough to trip the 2 s warning |
| Lock file, log rotation | `filelock`; rotate in-process; close handles before rename | Windows can't rename an open file |
| Market clock (`zoneinfo`) | Ship the `tzdata` package | Windows has no IANA time-zone database |
| Skills calling `python3` and bash | Skills as in-process SDK tools; no Bash in the brain; a `python3` shim first on PATH | 72 SKILL.md files call `python3` |
| `kill -9` in the done-checks | `taskkill /F /PID` | |
| MenuBarExtra panel, ⌃⌥Space | Tray icon plus a positioned borderless flyout; Ctrl+Shift+Space | New tray icons go to the overflow; onboarding asks you to show it |
| Menu-bar title text ("◉ STOP AAPL") | Tooltip and flyout text | Text beside a tray icon isn't possible on Windows |
| Dock menu | Jump List tasks plus a taskbar overlay icon and one flash | Jump Lists are flat, so Mode becomes three entries |
| P0 persistent alert / Time Sensitive | Toast `scenario="urgent"` when `IsUrgentScenarioSupported`, otherwise `reminder` | Urgent breaks Do Not Disturb once you allow it. Pushover stays the guarantee |
| P1 banner, P2 no banner | Default toast; `SuppressPopup` (Notification Center only) | |
| Two-note P0 tone | Silent toast, and the app plays the tone | Unpackaged (NSIS) toasts can't use custom audio |
| Quiet hours as a Focus filter | The router's own quiet hours plus the DND priority list | A Mac Focus filter needs App Intents (native code) either way |
| SF Pro, SF Mono, New York | Segoe UI Variable, Cascadia Mono (Consolas fallback), Sitka Text | Never ship SF fonts on Windows (Apple's licence) |
| Liquid Glass chrome | Mica on the window; Acrylic on the flyout only; solid as fallback | Numbers stay on opaque surfaces on both |
| ⌘, ⌥ hold, ⌃⌥⌘. | Ctrl, Alt hold, Ctrl+Shift+F12 | Avoid Ctrl+Alt defaults, which are AltGr on many layouts |
| VoiceOver, Increase Contrast, Reduce Transparency, Reduce Motion, text size | Narrator and NVDA, Contrast themes (`forced-colors`), Transparency effects, Animation effects, system Text size | |
| DMG from GitHub Releases (ad hoc) | NSIS per-machine installer from GitHub Releases, plus the Tauri updater | Unsigned works on your own PC, unless Smart App Control is on |
| APNs from the Mac; CloudKit private DB | APNs token auth sent from the core; state carried in the push payload | Building Glance still needs a Mac |
| "Healthchecks alerts you if your Mac dies" | Same check, wording "if the host dies" | |

## Prompt edits

(1) Replacement for "STACK"

```text
STACK
Plan the stack first and show it for approval: language, storage for the journal,
scheduler, delivery surface and model access. One-line reason each. Prefer boring
choices. Proposed default for Mac and Windows (change only with my OK):
Core: Python 3.13 via uv (python-build-standalone, uv.lock with hashes). Collectors,
  watchers, router and brain are the same code on both OSes. The skills, the
  exchange calendar, DuckDB and the Agent SDK are all Python. Ship tzdata.
Brain: claude-agent-sdk (Python), API key auth. Skill scripts run as in-process SDK
  tools; the brain has no Bash tool, so nothing depends on Git Bash or "python3".
Storage: append-only JSONL tape, nightly Parquet, DuckDB; journal in SQLite (WAL).
Supervisor: phd, one small Rust binary. LaunchDaemon on Mac, Windows Service on
  Windows. Loads secrets into env, starts and restarts the Python processes with
  backoff, holds keep-awake, and sends Pushover P0 "ENGINE DOWN" if the engine
  crash-loops. The ph CLI talks to it: ph stop, ph mode, ph secrets set, ph doctor.
Scheduler: inside the core (asyncio + session_state); the OS only keeps phd alive.
Render model: the core serves final strings, ages, ring fill and rail positions, so
  every surface says the same words.
App: Tauri 2 + React + TypeScript, one UI for both OSes (WKWebView on Mac, WebView2
  on Windows), native chrome per OS. Reaches the core over 127.0.0.1 HTTP +
  WebSocket with a token file only I can read. The app never holds vendor keys.
Native glue (Rust, thin): notifications on UNUserNotificationCenter and WinRT
  toasts (Tauri's notification plugin has no desktop actions), materials, tray.
Delivery: the app with menu bar / tray, Telegram, Pushover for P0.
Model access: Anthropic API key in a Console workspace with a monthly spend limit.
Release: GitHub Releases. Mac DMG (arm64 + x64), Windows NSIS installer (x64,
  per-machine), Tauri updater with its own signing key. CI runs the scenario pack
  on macos-latest and windows-latest. Windows dev loop: a Windows 11 VM on the Mac.
This replaces "The Mac app and menu bar are SwiftUI (decided)". SwiftUI-only items
  in the UI spec map per PLATFORMS and INTERFACE.
```

(2) New "PLATFORMS" section

```text
PLATFORMS (Mac and Windows, both first class)
Host: ask me which machine. Default: a desktop, mini PC or Mac mini on AC power.
  A Windows laptop with Modern Standby (powercfg /a lists S0) is a poor host.
Services:
  Mac: phd as a LaunchDaemon (KeepAlive, RunAtLoad). Data in
    /Library/Application Support/Powerhouse.
  Windows: phd as a Windows Service, account NT SERVICE\Powerhouse, Automatic
    (Delayed Start), recovery restart 5 s / 5 s / 60 s, reset after 1 day. Data in
    %ProgramData%\Powerhouse. Graceful stop over a named pipe (no SIGTERM).
  Both: a service can't show UI or post desktop notifications. The app (login
    item on Mac, HKCU Run on Windows) posts them; with nobody signed in, P0 goes
    by phone only.
Secrets (typed once, no echo, never in a file):
  Mac: System keychain items with an ACL for phd only (a daemon can't read my
    login keychain). Set with sudo ph secrets set NAME.
  Windows: DPAPI blobs under the service account in %ProgramData%\Powerhouse\
    secrets, ACL service SID + Administrators. Set with ph secrets set NAME from
    an elevated prompt. The engine never uses Credential Manager.
Power and sleep:
  Mac: pmset -c sleep 0 and autorestart 1; phd holds an IOPMAssertion.
  Windows: powercfg /change standby-timeout-ac 0 and hibernate-timeout-ac 0; lid
    action on AC = do nothing; phd holds PowerSetRequest(SystemRequired). After a
    power cut: firmware "Restore on AC power loss: On" (Windows has no switch).
Disk encryption and reboots:
  Mac: FileVault blocks an unattended boot. fdesetup authrestart for planned
    restarts.
  Windows: BitLocker with a TPM-only protector unlocks at boot, so phd starts
    unattended. With TPM+PIN run Suspend-BitLocker -MountPoint C: -RebootCount 1
    first. Windows Update restarts are the real risk: set active hours, pause
    updates in event weeks, turn on "Use my sign-in info to automatically finish
    setting up after an update" so the app comes back.
  Both: Healthchecks catches the rest.
Clock: the core measures NTP offset itself. Windows: w32tm manual peers and a 1 h
  poll, since the default sync is too loose for the 2 s check.
Files: filelock for single instance; close handles before rotate or compact
  (Windows can't rename an open file); compaction writes new files, then swaps.
Egress (order hosts blocked at the host firewall, plus an allowlist in code):
  Mac: pf anchor table of broker order hosts, refreshed daily by phd.
  Windows: Defender Firewall outbound block rules on FQDN dynamic keywords
    (Defender platform 4.18.2209.7+), set up once by the installer.
  Both: hosts-file sinkhole, one HTTP client that refuses hosts not in
    feeds.yaml, and a daily self-test that must fail to reach an order host.
Packaging, signing, update:
  Mac: DMG from GitHub Releases (ship-mac-app, ad hoc). Developer ID and
    notarization ($99/yr) only with my OK.
  Windows: NSIS per-machine installer that stops, installs and starts the service
    (one UAC prompt). Unsigned for my own PC. Signing only with my OK: Artifact
    Signing about $120/yr (individuals in US/Canada only) or an OV certificate.
    No EV: it no longer skips SmartScreen. Smart App Control blocks unsigned files,
    so if it is on, signing is needed even for my own PC.
  Both: Tauri updater from GitHub Releases latest.json with its own signing key.
    The Python env sits outside the bundle: phd runs uv sync --frozen when the
    lock changes, runs the scenario pack, then switches over or rolls back.
Menu bar and tray:
  Mac: template ring with words beside it.
  Windows: icon only (Windows can't show text beside it); the words go in the
    tooltip and the flyout. Light and dark icon sets follow the taskbar theme.
    New icons land in the overflow; onboarding asks me to show it. Jump List
    tasks and a taskbar overlay repeat Mode, Ask and Acknowledge.
Notifications (posted by the app, in my session):
  Mac: UNUserNotificationCenter. P0 persistent (onboarding asks me to pick the
    Alerts style); Time Sensitive only with the $99 account. P1 Active, P2
    Passive. Test on day 1 that an ad hoc build can post at all.
  Windows: WinRT toasts. P0 uses scenario urgent when supported (it breaks Do
    Not Disturb once I allow it; onboarding asks), else reminder (stays until
    acted on, needs a button). P1 default toast. P2 SuppressPopup, Notification
    Center only. At most 5 buttons. Unpackaged toasts can't carry custom audio,
    so the app plays the two-note tone itself.
  Both: Pushover stays the P0 guarantee.
Skills on Windows: no Bash in the brain; a python3 shim from the bundled runtime
  goes first on PATH for skill scripts; every skill script runs in Windows CI.
Windows on ARM: the SDK wheel has no bundled Claude Code binary; install Claude
  Code natively and set cli_path, or run x64 Python under emulation.
ph doctor (both OSes) prints, and with my OK fixes: power, encryption protector,
  update settings, time sync, notification permission and DND, tray visibility,
  firewall rules and the Healthchecks ping.
```

(3) Replacement lines (old, then new)

```text
24/7 LIVE ENGINE
OLD:
Host: ask me. Default: this Mac on AC power, collectors as launchd LaunchDaemons with
  KeepAlive, pmset sleep 0 and autorestart 1. If the lid closes or I travel, suggest
  an always-on Mac mini or a small EU VPS (about EUR 6/mo) for collectors only.
NEW:
Host: ask me. Default: this computer (Mac or Windows) on AC power, collectors kept
  alive by phd as an OS service, sleep off (PLATFORMS). If the lid closes or I
  travel, suggest an always-on Mac mini or mini PC, or a small EU VPS (about
  EUR 6/mo) for collectors only.
OLD:
FileVault: after an unattended reboot nothing runs until the disk is unlocked. Use
  fdesetup authrestart for planned restarts; the outside watchdog catches the rest.
NEW:
Disk encryption: on Mac, FileVault blocks an unattended boot (fdesetup authrestart
  for planned restarts). On Windows, BitLocker TPM-only boots unattended and
  Windows Update restarts are the risk (PLATFORMS). The outside watchdog catches
  the rest.
OLD:
One instance per collector (lock file). Rotate logs. Alert at 80% disk.
NEW:
One instance per collector (filelock, works on both OSes). Rotate logs in-process.
  Alert at 80% disk.

LIVE SAFETY
OLD:
Modes in ~/.powerhouse/MODE, also /mode and `ph stop`: RUN, PAUSE_ALERTS, PAUSE_LLM,
NEW:
Modes in the MODE file in the data folder (Mac /Library/Application Support/
  Powerhouse, Windows %ProgramData%\Powerhouse), also /mode and `ph stop`: RUN,
  PAUSE_ALERTS, PAUSE_LLM,
OLD:
Egress allowlist per process: data hosts only. Broker order hosts are blocked at the
  host firewall, not just absent from the code.
NEW:
Egress allowlist in code: one HTTP client that refuses any host not in feeds.yaml.
  Broker order hosts are also blocked at the host firewall (pf on Mac, Defender
  Firewall on Windows) and in the hosts file, not just absent from the code. A
  daily self-test must fail to reach them.
OLD:
Secrets go into env at launch from the macOS Keychain. Never in plists, synced .env
NEW:
Secrets go into env at launch, loaded by phd from the System keychain (Mac) or from
  DPAPI under the service account (Windows). Never in plists, service configs,
  synced .env

HARD RULES
OLD:
No order endpoints in code, and order hosts blocked at the firewall.
NEW:
No order endpoints in code, and order hosts blocked at the host firewall on every
  OS that runs Powerhouse.

DONE FOR PHASE 1 MEANS
OLD:
Collectors run 7 days unattended. A kill -9 or a reboot recovers on its own, or
  Healthchecks alerts me within 5 min (for example when FileVault blocks a restart).
NEW:
Collectors run 7 days unattended on the host OS. A kill -9 (taskkill /F on Windows)
  or a reboot recovers on its own, or Healthchecks alerts me within 5 min (for
  example when FileVault or a Windows Update restart blocks it).
OLD:
The scenario pack passes in full.
NEW:
The scenario pack passes in full on macOS and on Windows (CI on both runners).
ADD:
A Windows Update restart ends with phd running and the app back, or a Healthchecks
  alert within 5 min.
The order-host self-test fails to connect on both OSes, and Settings shows it.
ph doctor reports power, encryption, time sync, tray and notification settings as
  ok on the host, or names what I declined.
OLD:
Onboarding prints the enabled stack and its monthly cost.
NEW:
Onboarding prints the OS, the enabled stack and its monthly cost.

ALSO (Mac-only lines outside those sections)
OLD: Surfaces are decided: a native SwiftUI Mac app + menu bar, Telegram, Pushover for
NEW: Surfaces are decided: the Powerhouse app + menu bar / tray on Mac and Windows,
  Telegram, Pushover for
OLD:   building ML datasets from bot chats, so the journal of record lives on the Mac.
NEW:   building ML datasets from bot chats, so the journal of record lives on the host.
OLD:   age), the 16:15 answer sheet. APNs from the Mac; state via CloudKit private DB
NEW:   age), the 16:15 answer sheet. APNs from the core (token auth, any OS); state in
  the push payload, CloudKit private DB only on a Mac host (ask me). Building Glance
  still needs a Mac.
```

(4) UI additions for Windows

```text
INTERFACE
OLD:
Direction "Quiet Tape": a calm native Mac instrument that says whether to act, how
  sure it is and how it knows. SwiftUI system parts only: NavigationSplitView
  (sidebar, content, inspector), toolbar, Settings window, MenuBarExtra.
NEW:
Direction "Quiet Tape": a calm instrument that feels native on Mac and on Windows
  and says whether to act, how sure it is and how it knows. One Tauri + React UI,
  same layout on both: sidebar, content, inspector, toolbar. Chrome per OS:
  Mac: overlay title bar with traffic lights, Settings window (⌘,), menu-bar panel.
  Windows: native title bar and caption buttons (Snap Layouts keep working), left
    nav that collapses to icons when narrow, Settings at the foot of the sidebar
    (Ctrl+,), Fluent-style controls, tray flyout.
  Keyboard and screen-reader semantics from React Aria; tables on TanStack.
ADD:
Windows keys: Ctrl for ⌘ (Ctrl+1-8, Ctrl+K, Ctrl+B, Ctrl+C). Hold Alt for
  provenance (Fluent's reveal key; swallow Alt-up so it never opens the window
  menu). Full Stop Ctrl+Shift+F12, panel Ctrl+Shift+Space, compact Ctrl+Shift+-,
  all rebindable. No Ctrl+Alt defaults (that is AltGr on many layouts).
Windows sheets are dialogs with Cancel as the default button. The 1.5 s hold
  override is the same custom control on both.

MENU BAR
ADD:
Windows tray: the same ring grammar, icon only (16 px at 100%, assets to 200%),
  light and dark sets that follow the taskbar theme; P0 is the only red icon.
  The words ("STOP AAPL", "CPI 12m", "Alerts") go in the tooltip and the flyout.
  Click opens a borderless flyout above the tray (Acrylic, closes on focus loss,
  edge-aware) with the same rows as the Mac panel. Jump List tasks: Full Stop,
  Ask, Acknowledge, Run, Pause alerts, Pause AI. P0 also sets a taskbar overlay
  and flashes the taskbar button once. Onboarding asks me to show the icon.

VISUAL SYSTEM
ADD:
Windows type: Segoe UI Variable (Display for the verdict, Text elsewhere); verdict
  28 Semibold; body 14; labels 12 Semibold caps; meta and floor 12. Cascadia Mono
  13 (Consolas fallback) for plan text and IDs. Sitka Text 18/28, 64ch, Reader.
  Never ship SF fonts on Windows. On Mac the webview's system-ui, ui-monospace and
  ui-serif resolve to SF Pro, SF Mono and New York.
Numbers: font-variant-numeric: tabular-nums stands in for .monospacedDigit().
Windows materials: Mica on the window base, title bar and sidebar; Acrylic on the
  tray flyout only; solid when Transparency effects are off or on Windows 10.
  Mac: Liquid Glass (macOS 26+) or vibrancy on sidebar, toolbar and panel only.
  Numbers sit on opaque surface.content on both.
Windows colour: the same semantic tokens and hex for critical, caution, paused and
  tints; surfaces tuned to sit on Mica; accent = system accent, controls only.
  Still no green.
Windows rows: Today 32 epx, tables 28/24. Motion rules unchanged; honour Animation
  effects as Reduce Motion.
Windows accessibility: Narrator and NVDA read value, source and age together.
  Contrast themes (forced-colors) wipe the hatch, so stale and blind also get a
  border and a word. The system Text size scales from the 12 floor.

DONE FOR THE UI MEANS
ADD:
On Windows every place passes light, dark, greyscale, a Contrast theme and a
  Narrator review, at 100% and 150% scaling.
Each tray state is told apart at 16 px on light and dark taskbars, and its words
  appear in the tooltip and flyout.
A Windows P0 shows as an urgent (or reminder) toast that stays until acted on,
  plays the P0 tone and gets through Do Not Disturb once I allow it.
Acknowledge on the toast, flyout, Jump List or phone clears P0 everywhere within
  one cadence tick.
Full Stop works from its global shortcut on a US and a German keyboard layout.
No toast, tooltip or Jump List string says Buy, Sell, Trade, Send, Execute, Place.
Mica falls back to solid with Transparency effects off, and no number sits on it.
```

## Open question for the user

1. **Will you trade a little Mac polish for Windows working fully from day one?**
   - **Yes:** Tauri on both. This replaces the "SwiftUI (decided)" line, and the Mac feels about 85-90% as native.
   - **No:** SwiftUI stays on Mac, and Windows gets a lighter WinUI app until Phase 1 is done. That takes longer overall and means building every screen twice.

2. **Is Powerhouse only for you, or will other Mac and Windows users install it?**
   - **Only you:** $0/yr, unsigned or ad hoc builds. If Smart App Control is on on your PC, you'll still need to sign.
   - **Other people:**
     - Signing on both OSes, about $219/yr. Artifact Signing only accepts individuals in the US or Canada, so tell me your country.
     - Every user brings their own Anthropic API key, plus their own FMP and Finnhub keys, because those two are personal-use only.
     - No shared data or tape between users.