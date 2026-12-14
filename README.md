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

![Plan detail: your levels on the daily tape, with markers and the rule check](docs/screenshots/plan.png)
Plan detail: your own levels on the daily tape, with event markers and the rule check.

![Analysis, Market: breadth and regime lanes on one time axis](docs/screenshots/market.png)
Analysis › Market: breadth and regime lanes on one time axis.

![Analysis, Me: your equity in R, drawdown and R-multiples](docs/screenshots/me.png)
Analysis › Me: your journal as charts, equity in R, drawdown and R-multiples.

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

**Upgrades.** Install the new version the same way and run `ph install` again (on Mac,
the sudo command above; on Windows, the installer runs it). `ph install` stops the
service and moves `bin` into `<data folder>/rollback`. It also moves the venv there if
the bundled core differs from the one last installed. Then it copies in the new phd
and ph, runs `uv sync` if the core changed, re-copies the skills, starts the service
and waits up to 60 s for a heartbeat. On Windows, choose "Do not uninstall" on the
installer's upgrade page to upgrade in place. "Uninstall before installing" removes
the service, and the new version sets it up fresh; the data is kept either way.

**Rollback.** If any step after the stop fails, including no heartbeat within 60 s,
`ph install` puts the previous `bin` and venv back, restarts the service and exits
non-zero with the reason. If `ph install` itself is killed halfway, the next run
refuses until `<data folder>/rollback` is moved back or deleted.

**Your plans and watchlist.** You write them in `plans.yaml` and `watchlist.yaml` in the
data folder: `/Library/Application Support/Powerhouse/` on Mac,
`%ProgramData%\Powerhouse\` (usually `C:\ProgramData\Powerhouse\`) on Windows. The core
only reads them. From v1.1.1, every `ph install` creates them if missing, with a short
commented example, and hands them to you, so an editor that saves in place (VS Code, nano, vim) saves
them without sudo or admin rights. On Mac the folder itself stays root's, so an editor that
saves by replacing the file can't. On Mac they belong to the logged-in user, group admin, mode 664; on Windows
the installing user gets Modify on just those two files and the service reads them only.
A link in their place is left as it is, with a warning. If you delete `plans.yaml`, the
next `ph install` puts back the empty example, which closes any plans still open.

**Uninstall.** On Mac, run
`sudo sh /Applications/Powerhouse.app/Contents/Resources/bundle/ci/uninstall.sh`,
then delete the app. On Windows, uninstalling the app removes the service. Both keep
the data and the secrets.

**moomoo quotes (optional).** HK and US quotes can come from your own moomoo OpenD.
It's a broker login, so it stays off until you run
`sudo /Applications/Powerhouse.app/Contents/MacOS/ph exception grant moomoo`. Quote
calls only; Powerhouse stores no moomoo login. Setup: `prompts/powerhouse-api-keys.md`.

**Departures from the build prompt.**

- The Python runtime stays in `python/` and `venv/` under the data folder, where the
  setup scripts already put it, not in `runtime/`.
- The scenario pack isn't built yet, so the core's heartbeat is the health check after
  an install until it exists.
- `uv sync` runs when anything the venv is built from changes (`uv.lock`,
  `pyproject.toml`, `.python-version` or `core/src`), not only `uv.lock`: the venv
  holds a built copy of the core, and `uv.lock` doesn't change when the core's own
  code does.

## Security

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Licence

All rights reserved. The source is public to read, but no licence is granted to use,
copy, modify or distribute it.
