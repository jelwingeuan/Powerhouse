# Powerhouse: getting your API keys

Checked on the official sites on 2026-11-29, with a second pass on the facts that matter most. Prices and limits change, so recheck before paying for anything. The Asian sources and the public-edition notes come from `prompts/research/asia-market-data.md` and `prompts/research/terms-and-regulation.md`.

You create every account and copy every key yourself. Never paste a key into a chat (this one included), a file you sync, or a screenshot. How to store them safely is near the end of Part A.

**Signing in to moomoo is enough to start.** With OpenD signed in and allowed (Step 3, "Turning on moomoo"), Powerhouse fills in prices, your moomoo watchlist, market posture and earnings dates with no key at all. Every data key below is optional:

- **Finnhub** adds every US trade print as it happens, with its size, for up to 50 names. Its price shows when moomoo's is over a minute behind, and its earnings dates come first.
- **FMP** adds daily bars of your own names, so "near your entry" follows each one's usual daily range instead of a flat 1%, and a second way to run the posture skills when moomoo's bars are missing. moomoo's bars come first while they are up to date.
- **SEC EDGAR** (a contact line, not a key) adds alerts on 8-K filings and share offerings of your names.
- **FRED** adds US macro series kept as first published. No screen shows them yet.
- **Telegram, Pushover and Healthchecks** add alerts on your phone, and one when the host itself stops.

This guide has two parts:

- **Part A, the personal edition:** just you, on your own Mac or Windows PC. Everything "free" or "allowed" in Part A holds only while Powerhouse serves you alone.
- **Part B, public-edition notes:** what each source allows once other people use the app. That edition waits behind the PUBLIC LAUNCH GATE in `prompts/trading-powerhouse.md`.

## Part A: personal edition (just you)

### Step 0: free, no key or account needed

| Source | What it gives Powerhouse | What you do |
|---|---|---|
| SEC EDGAR | 8-K filings, insider purchases (Form 4), 13D | Nothing to sign up for. Put your name and a contact email in `SEC_USER_AGENT`; the SEC requires it. Limit: 10 requests/s in total. |
| Coinbase public websocket | Live crypto prices, 24/7 | Nothing. Limit: 8 messages/s per IP. |
| Kraken public websocket v2 | Live crypto prices and order book, 24/7 | Nothing. Too many reconnects gets your IP banned for 10 minutes. |
| FXMacroData free tier | US macro release calendar and released values (actual vs prior) | Nothing. 100 requests/day, with releases 15 minutes late. Other currencies cost $50/mo. |
| CoinGecko (keyless) | Crypto market caps and dominance | Nothing. About 5 calls/min and unreliable. A free Demo key is better (step 1). |

### Step 1: free, email only (about 15 minutes)

| # | Service | Env var | Sign up | Free tier | Sign-up asks for |
|---|---|---|---|---|---|
| 1 | **FMP** (used by 28 of your trading skills) | `FMP_API_KEY` | site.financialmodelingprep.com/register | 250 calls/day, end-of-day data, 5 years of history. Most endpoints cover only about 87 sample symbols (AAPL, TSLA, AMZN and others). No screener, news, intraday data or economic calendar. | Email or Google sign-in. No card. |
| 2 | **Finnhub** (live US prices, news) | `FINNHUB_API_KEY` | finnhub.io/register | 60 calls/min (30/s hard cap), a websocket with 50 symbols and 1 connection. Real-time quotes, 1 year of company news, earnings calendar, insider transactions. **No historical candles.** | Email or Google sign-in. No card, according to third-party guides. |
| 3 | **FRED / ALFRED** (macro data as it was known at the time) | `FRED_API_KEY` | fredaccount.stlouisfed.org/apikeys | Free with no paid tier. 120 requests/min. The same key returns point-in-time (vintage) values. | A free FRED account (email). |
| 4 | **Healthchecks.io** (watchdog that alerts you if the host dies) | `HEALTHCHECKS_PING_KEY` | healthchecks.io/accounts/signup, then the project's Settings › Ping key | 20 checks free. Can alert you through Telegram. Each process pings `hc-ping.com/<key>/<process>?create=1` every 60 s, which creates its own check on the first ping; keep the total within the free 20. You set each check's schedule once in the dashboard (below). | Email only (magic link). |
| 5 | **CoinGecko Demo** (optional) | `COINGECKO_API_KEY` | coingecko.com/en/api/pricing, then Demo | 10,000 calls/month, 100/min. Attribution required. | Email. No card. |

**The catch with FMP's free plan:** the about-87-symbol sample means most screeners (VCP, CANSLIM, PEAD and others) can't scan the whole market. The full US market and the screener come with **Starter at $29/mo (about $19/mo if paid yearly)**. Start free and upgrade only once you know the screeners matter to you.

**Set each Healthchecks schedule once, after Turn on.** Powerhouse sends no pings until you press Turn on, so the checks appear only then, one per process on its first ping. A new check gets Healthchecks' defaults (period 1 day, grace 1 hour), so a dead host would alert you a day late. In the healthchecks.io dashboard, open each check, change its schedule to a **Period of 2 minutes** and a **Grace Time of 3 minutes**, and save. While you're there, make sure its notification method (Telegram or email) is on. A dead or sleeping host then alerts you within 5 minutes. Do the same for any check that appears later, for example after `ph install` adds a process, since it starts on the defaults too. Powerhouse needs only the ping key, never a Healthchecks API key.

### Step 2: the three that need a phone or a card

| # | Service | Env var | How | Cost |
|---|---|---|---|---|
| 6 | **Telegram bot** (alerts and phone commands) | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | In Telegram, message **@BotFather** with `/newbot`, pick a name, and copy the token. Then message your bot and run the commands below to find your chat id. | Free. Needs a Telegram account, which uses a phone number. |
| 7 | **Claude API** (the brain) | `ANTHROPIC_API_KEY` | platform.claude.com, then Settings > API keys. Add a small amount of prepaid credit. Also set a monthly spend limit on the workspace. | Pay as you go. **Credits are non-refundable and expire after 12 months**, so start small (about $10-20). No sign-up credit is confirmed, so don't count on $5. If you're on a **Max plan, it includes $100/mo of API credit** (Ultra: $200), which you claim in claude.ai under Settings > Billing > API credits. Phone verification is required. |
| 8 | **Pushover** (P0 alerts that break Do Not Disturb) | `PUSHOVER_APP_TOKEN`, `PUSHOVER_USER_KEY` | pushover.net: sign up with email, install the Pushover app on your phone and log in, and copy your User Key from the dashboard. Then create an application (pushover.net/apps/build) and copy its API token. | Free for a 30-day trial, then $4.99 once per device platform (iOS, Android, desktop); you need only your phone's. On by default because P0 depends on it; decline it and `ph doctor` flags P0 as Telegram-only. |

Find your Telegram chat id. Run it in a terminal, not a browser, so the token stays out of your browser history. Each version asks for the token without showing it, so it stays out of your shell history too.

Mac (Terminal):

```bash
read -rs TELEGRAM_BOT_TOKEN   # paste the token, press Return; nothing shows
curl -s "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/getUpdates" \
  | grep -o '"chat":{"id":-*[0-9]*'
unset TELEGRAM_BOT_TOKEN
```

Windows (PowerShell):

```powershell
$t = [Net.NetworkCredential]::new('', (Read-Host -AsSecureString 'Bot token')).Password
(Invoke-RestMethod "https://api.telegram.org/bot$t/getUpdates").result.message.chat
Remove-Variable t
```

**Why not use your Claude subscription login instead of an API key?** Anthropic's docs say apps built on the Agent SDK should use an API key. A self-only app on a subscription is a grey area, and an always-on assistant isn't "ordinary individual use". Use the API key.

### Step 3 (v1.x): Bursa, HKEX and TSE

Only once US and crypto work. Each source is for your own use on your own host, with your own key or login. Env var names in this table are defaults.

| # | Source (market) | Env var | Where | Personal-use limits | Cost |
|---|---|---|---|---|---|
| 9 | **J-Quants** (TSE; the official JPX retail API) | `JQUANTS_API_KEY` | jpx-jquants.com/en | Free: daily prices **12 weeks delayed**, 2 years of history, 5 calls/min, API only; the plan auto-cancels after a year, so renew it. Light: daily prices around 16:30 JST (never real-time), 5 years, 60 calls/min, adds TOPIX and investor-type data. Limits count per account, so extra keys don't raise them. Data and analysis stay on your device, seen only by you. | Free ¥0. Light ¥1,650/mo, tax included. |
| 10 | **Futu/moomoo OpenD** (HKEX) | None: a broker login | openapi.futunn.com | HK Level 1, real-time, free for global users. Below HK$10k in assets: 100 subscriptions and candle history for 100 symbols per 7 days; snapshots 60 requests per 30 s. No Malaysian or Japanese stocks. moomoo's terms: personal, non-commercial, no redistribution. Unverified: whether Level 1 needs an opened brokerage account. | Level 1 free. |
| 11 | **IBKR** (TWS or IB Gateway; Bursa, SEHK, TSE) | None: a broker login | interactivebrokers.com, market data pricing | Real-time Level 1 at non-professional rates. Reportedly needs a funded account (USD 200 minimum equity for data subscriptions). Historical data: 60 requests per 10 min for bars of 30 s or less. No delayed Bursa feed; SEHK (15 min) and TSE (20 min) delayed data are free. Unverified: whether Malaysian residents can get Bursa data (IBKR reportedly doesn't open Bursa stocks to them). | Bursa Level 1 USD 0.75/mo. SEHK Level 1 fee waived (per IBKR's table; its footnote is unverified). TSE Level 1 ¥300/mo. |
| 12 | **EODHD** (KLSE) | `EODHD_API_KEY` | eodhd.com/pricing | End of day only. Prices are EODHD's own aggregate of 100+ sources, not the exchange feed, so Powerhouse labels them "aggregated, not the exchange feed". Personal plans are private and non-commercial: no redistributing, displaying or granting access. | Free: 20 calls/day, 1 year of end-of-day data. Historian $19.99/mo for more history and screening, only with your OK. |

**IBKR and Futu are broker logins.** They stay off until you grant a named exception (HARD RULES and DATA in `prompts/trading-powerhouse.md`). You sign in to the local gateway (TWS or IB Gateway, or OpenD) yourself. Powerhouse calls quote functions only, has no order functions in its code, and stores no broker credentials. Their gateways carry quotes and orders over one connection, so host blocking can't apply. Instead, keep **Read-Only API** checked in IB Gateway's (or TWS's) API settings, and the code has no Futu trade context or unlock_trade (CI checks for both). Nothing from them goes into `ph secrets`.

**Turning on moomoo (Futu OpenD), HK and US quotes.** Powerhouse guides it on Today's
**Connect moomoo** card:
1. **Get OpenD.** Powerhouse downloads OpenD from moomoo's own download link (HTTPS,
   `www.moomoo.com` and `softwaredownload.futustatic.com` only; OpenD is never bundled
   or mirrored), checks it and installs it for you alone, without admin rights. Mac: it
   must pass `codesign --verify --deep --strict` and `spctl`, with Team ID `6HE4ZULJ45`
   and bundle ID `com.moomoo.opend`, or it's deleted and refused. Windows: every `.exe`
   and `.dll` in OpenD's folder needs a valid Authenticode signature whose signer names
   Futu Network Technology (the exact signer and the archive's layout are unverified until
   checked against a real download). If Windows can't unpack moomoo's archive, or moomoo's
   site refuses the download, the card opens moomoo's download page instead.
2. **Open OpenD and sign in** with your own moomoo ID, in OpenD's own window, and leave it
   running (**Open OpenD at login** keeps it so). It listens on 127.0.0.1:11111; keep that
   default. Powerhouse never edits OpenD's settings and never stores your moomoo password.
3. **Allow Powerhouse to read moomoo quotes.** One admin prompt runs
   `ph exception grant moomoo`; the core restarts with the feed on.
4. Nothing more to do. Within about two minutes Powerhouse reads, and only reads:
   - your moomoo lists: it follows the first 30 names, unless `watchlist.yaml` has entries
     (`HK.00700` for Hong Kong, a plain ticker such as `AAPL` for the US), which then win;
   - prices of those names, your plans' symbols, SPY and QQQ, as snapshots every 30 s, so
     the 100-symbol subscription quota doesn't apply. A US price is moomoo's while it is
     fresh, and Finnhub's, with a key, once moomoo's is over a minute behind;
   - about 2½ years of daily bars of 35 US funds, for market posture and its last 90
     sessions. They use 35 of the 100 symbols OpenD allows every 7 days, and asking again
     for the same ones is free. SPY and QQQ stand in for the S&P 500 and the Nasdaq, as
     OpenD gives no US index history, and there is no VIX and no Treasury yields: the parts
     of a score that need them are left out or use the skill's own fallback;
   - the next 30 days of earnings dates, for the rule check.

   If your account has no OpenAPI quote right for a market, that market is skipped and
   logged, and the other keeps working.

Health shows OpenD's state: "OpenD up", "OpenD is closed" or "Sign in to OpenD again". If
OpenD is closed or signed out for 2 minutes while the HK or US regular session is open,
one P2 alert goes to the hourly digest. About 3 minutes after the last price, at any hour,
the feed is blind and the banner says what to do. All of it clears when OpenD is back.

**By hand (fallback).** Install OpenD from moomoo's OpenAPI page, sign in and leave it
running. The card finds it in `/Applications` or `~/Applications` (Mac), or under
`%LOCALAPPDATA%\Programs` or Program Files (Windows), and opens it only after the same
signature check. Then grant the exception (Mac; on Windows, a terminal opened as administrator
without `sudo`):
```bash
sudo /Applications/Powerhouse.app/Contents/MacOS/ph exception grant moomoo
```

`ph exception list` shows what you granted; `ph exception revoke moomoo` turns it off.

**Asian data stays on your device.** It's fetched on your own host and never relayed through a server (so not from a VPS), and it never enters sync or the cloud runner.

### Skip for now

- **FinViz Elite** ($39.50/mo, or $299.50/yr, $149 for the first year under the current Black Friday offer). Only 4 skills use the key. `finviz-screener` builds links to the free finviz.com site without one.
- **Alpaca.** A free paper account gives live IEX data and news without funding. But its keys are broker credentials, and Powerhouse's hard rules say no broker keys. Keep it off unless you decide to make a data-only exception.
- **Paid upgrades** (Finnhub from $49.99/mo billed quarterly, Alpaca SIP $99/mo, FXMacroData $50/mo). Only once the journal shows the free data caused bad calls.

### Terms that change the plan (personal edition)

- **FMP bans AI training on its data.** Its AI Use Policy (updated 2026-11-17) forbids training, fine-tuning or building any AI/ML model or dataset with FMP data. **Phase 2 must not train on FMP fields.** Train only on your own calls, your labels and features derived from them: no vendor fields, SEC and FRED included, until you say otherwise (PHASE 2 in `prompts/trading-powerhouse.md`). In the personal edition, using FMP inside your own assistant is allowed, as long as the AI provider doesn't train on your inputs; Part B explains why this stops holding once others use the app. FMP also bans building a stored database or archive of its data, so keep FMP data out of the long-term tape.
- **Finnhub** is personal use only. Data must be deleted if you cancel; `ph purge --vendor X` does that. The terms say nothing about AI training.
- **Telegram's bot terms forbid collecting data to build ML datasets.** Answers sent through the bot are journalled with source=telegram and kept out of Phase 2. For the label of record, answer the 16:15 sheet in the Powerhouse app (Today shows it until answered), or later in Glance on your iPhone.
- **FRED** requires the line "This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis." Powerhouse shows it in Settings › Feeds.
- **CoinGecko** requires attribution. Powerhouse shows "Data provided by CoinGecko" in Settings › Feeds while that adapter is on.
- **J-Quants** keeps its data and your analysis on your own device and visible only to you, never stored on or relayed through a server. Personal ML training and backtesting are allowed, though Phase 2 leaves vendor fields out anyway. Feeding it to a generative AI is allowed only for your own analysis, with training on inputs off, no third party able to see the inputs, and outputs never published. Your own Claude API key or a local model fits: Anthropic doesn't train on API data by default.
- **EODHD, Futu/moomoo and IBKR** are personal use only, with no redistribution.

### Storing keys safely (System keychain on Mac, DPAPI on Windows)

Powerhouse's supervisor, `phd`, runs as an OS service and loads every key into the engine's env when it starts it. A service can't read your login keychain, so on Mac the keys live in the **System** keychain, readable by `phd` only. On Windows they're DPAPI blobs under the service account in `%ProgramData%\Powerhouse\secrets`, readable by the service and Administrators only. The app never holds vendor keys. Details: PLATFORMS in `prompts/trading-powerhouse.md` and the Windows mapping in `prompts/research/cross-platform-stack.md`.

Save each key once Powerhouse is installed. `ph` asks for the value without echoing it, so it never shows on screen or lands in your shell history.

Mac (Terminal):

```bash
sudo ph secrets set FMP_API_KEY
```

Windows (a terminal opened with Run as administrator):

```powershell
ph secrets set FMP_API_KEY
```

Do the same for each env var above. IBKR and Futu have none, because you sign in to their gateways yourself. Never put keys in a `.env` file that syncs, in plists or service configs, in logs, or in git.

**Before Powerhouse is installed,** hold each new key in your password manager (default). On Mac your login keychain also works, and it asks for the value, so it stays out of your shell history:

```bash
security add-generic-password -a "$USER" -s FMP_API_KEY -w
```

Neither leaves the key in a plain file you could sync or commit. `phd` can't read either one, so move each key with `ph secrets set` once Powerhouse is installed.

### Suggested order

1. moomoo OpenD, if you have a moomoo ID: sign in and allow it (Step 3). Step 0 needs nothing.
2. Optional: Finnhub, FMP, FRED and Healthchecks: 15 minutes, all free.
3. Telegram bot and Pushover: 10 minutes.
4. Claude API key with $10-20 of credit and a monthly limit, or claim Max-plan credit if you have it.
5. After you press Turn on: the Healthchecks schedules (end of Step 1), 5 minutes.
6. Later, for v1.x: J-Quants Free and an EODHD free key. IBKR, like moomoo, only after you grant the named exception.

That's a working Powerhouse for **$0/mo in data**, $4.99 once for Pushover after its trial, and only the AI usage you cap.

## Part B: public-edition notes (behind the launch gate)

None of this applies while Powerhouse serves only you. Once other people use the app, several "free" and "allowed" points in Part A stop holding. The public edition and the cloud runner use only adapters whose licence tags (app_byok_ok, relay_ok) allow it, enforced in code (DATA in `prompts/trading-powerhouse.md`). The first five rows below are items on the PUBLIC LAUNCH GATE. These are research notes, not legal advice: sections 1 to 3 of `prompts/research/terms-and-regulation.md` (data vendors, Anthropic, Coinbase and Kraken) and sections 2 to 4 and 6 of `prompts/research/asia-market-data.md`.

| Source | BYOK in our desktop app (key stays on the device) | Relay through our server or cloud runner | Permission to request |
|---|---|---|---|
| FMP | Not covered unless Powerhouse is an Official FMP Integration. Sharing keys is banned (ToS §1.2) | **Prohibited**: FMP counts it as redistribution | An Official FMP Integration listing, or an Enterprise "Display and Redistribution" licence |
| Finnhub | Not addressed, so a grey area. Plans are personal only, with no sharing of data or "derived results" | Probably breaches the no-third-party rule | Written approval, or an Enterprise licence (through Contact Sales) |
| Alpaca | Pasted keys aren't the approved route | Allowed only through Alpaca Connect (OAuth 2.0) | A registered Connect app, `data` scope only, with written approval for commercial use. Never fan one user's data out to others |
| Coinbase public feed | Not free for a commercial app, even when each client connects from the user's machine: the terms target the app maker | No redistribution of data or derived works (charts, analytics) without written consent | Written permission from marketdata@coinbase.com or a redistribution partner, or a licensed replacement such as a paid CoinGecko plan |
| Kraken public feed | Prior permission is needed for any non-personal commercial use of its public endpoints | Same permission needed | Written permission from marketdata@kraken.com, or a licensed replacement |
| CoinGecko | The Demo plan is a trial plan; commercial use isn't stated | Resale or redistribution of access is barred | Powerhouse holds a paid Commercial plan, shows "Powered by CoinGecko" per the Attribution Guide, and has user terms that name the API as CoinGecko's, exclude its liability and warn about crypto risk |
| FRED | Allowed: apps for other users are expected | Allowed, ideally with our own key | Nothing to request. Show the FRED Terms of Use link and the required notice. Copyrighted series need the owner's permission |
| SEC EDGAR | No key needed | Allowed: the data is public, and a shared cache is fine | Nothing to request. An app-level User-Agent with the company's contact address, not each user's email; 10 requests/s per user |
| Claude API | Allowed with the user's own Console API key, billed to them. Subscription login ("Sign in with Claude") is not | Hosted Pro on the Messages API with Powerhouse's own key. Whether the Agent SDK (which runs the Claude Code binary) is allowed for hosted Pro is to be confirmed with Anthropic at the gate | Confirm with Anthropic that individual BYOK users fit the Commercial Terms and that hosted Pro is outside the "no intermediating" rule. No Claude for users in Hong Kong |
| J-Quants (TSE) | Allowed, even in a paid app, if: data and analysis are seen only by the subscriber; the intro page and terms say each user subscribes with their own key; no J-Quants logo and no "official", "partner" or "Powered by"; a data-deletion function on cancel or downgrade; its four AI rules in our terms | **Not allowed**: nothing stored on or relayed through our server. Keep it out of the cloud runner, sync and a server-proxied hosted Claude (a cautious reading) | Nothing to request for BYOK; J-Quants gives no individual rulings. Its AI features run only on the user's own Claude key or a local model. No insights or models from its data in the product |
| Futu/moomoo OpenD (HKEX) | The user's own OpenD login on their device. moomoo's terms: personal, non-commercial, no redistribution. The OpenAPI agreement is unverified | Not by default: on-device only | Ask Futu/moomoo whether a third-party app may use a user's own OpenD for quotes, after reading the OpenAPI agreement |
| IBKR (Bursa, SEHK, TSE) | The TWS API supports third-party platforms, with the user's own login | Not by default: personal use, no redistribution, on-device only | Confirm the data terms for third-party apps, and whether Malaysian residents can get Bursa data |
| EODHD (KLSE) | Unclear: personal plans only, no BYOK clause, and a ban on redistributing, displaying or granting access | Not by default: on-device only | Ask EODHD to confirm the app-tool (BYOK) case |

- **Built-in exchange data.** Passing Bursa, HKEX or TSE data on to users needs an exchange licence: an HKEX vendor licence even for 15-minute-delayed data, a Bursa information-vendor licence, or JPX vendor fees. So "built-in free data" for these markets can only mean data fetched on each user's device with their own free key or login.
- **Unverified:** whether data stored on our runner counts as "granting access" for EODHD, Finnhub, IBKR and moomoo. The safe default is on-device only.
- **Not researched for multi-user use:** FXMacroData, Telegram bots, Pushover and Healthchecks.io. Their terms are still to check.
