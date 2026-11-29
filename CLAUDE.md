# Powerhouse

A 24/7 trading-analysis assistant, personal edition (one user, Mac and Windows). It watches
markets, checks the plans the user writes against their rules, explains and journals.
It never places orders. Build prompt: `prompts/trading-powerhouse.md`.

## Layout

- `core/`: Python 3.13 engine, managed by uv (package `powerhouse`, src layout)
- `phd/`: Rust crate with the `phd` supervisor and the `ph` CLI
- `app/`: Tauri 2 + React + TypeScript desktop app (Rust side in `app/src-tauri/`)
- `prompts/`: build prompt, interface spec, data-key guide

## Test

- core: `uv run pytest` in `core/`
- phd: `cargo test` in `phd/`
- app: `npm test` and `npm run build` in `app/`, then `cargo check` in `app/src-tauri/`

## Hard rules (bind every change)

- No order endpoints, order-placement code or broker credentials, ever. No Buy, Sell,
  Trade, Execute or Place in UI strings.
- Keys come only from the System keychain (Mac) or DPAPI (Windows). Never in files, code,
  logs, the journal or the repo.
- The AI never writes trade plans. The user writes the plan; the AI checks it against the
  rules and explains.
- Wording is analysis and education, never advice. "Analysis and education, not financial
  advice." stays on every surface, fixed wording.
- The repo is public: no local paths, emails, keys or tokens, no AI attribution, no LICENSE
  (all rights reserved).
- Commit small: one logical change per commit, Conventional Commits.
- Leave CI to GitHub (`.github/workflows/ci.yml`); don't re-run the full suite locally.
