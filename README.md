# Powerhouse

A 24/7 trading-analysis assistant. It watches markets, checks the plans you write
against your own rules, explains what it sees and keeps a journal of every call and
how it turned out. It never places orders and never holds broker credentials.

**Status:** personal edition first (one user). A public edition may follow later,
only after written data permissions and a legal review.

**Analysis and education, not financial advice.**

## What's here

- `prompts/trading-powerhouse.md`: the build prompt
- `prompts/powerhouse-ui-spec.md`: the interface spec
- `prompts/powerhouse-api-keys.md`: how to get the data keys

## Layout

- `core/`: the engine (Python 3.13, uv)
- `phd/`: the `phd` supervisor and the `ph` CLI (Rust)
- `app/`: the desktop app (Tauri 2, React, TypeScript)
- `prompts/`: the build prompt, interface spec and key guide

## Develop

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
