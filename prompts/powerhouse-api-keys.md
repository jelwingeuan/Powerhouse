# Powerhouse: getting your API keys

Checked on the official sites on 2026-11-29, with a second pass on the facts that matter most. Prices and limits change, so recheck before paying for anything.

You create every account and copy every key yourself. Never paste a key into a chat (this one included), a file you sync, or a screenshot. How to store them safely is at the end.

## Step 0: free, no key or account needed

| Source | What it gives Powerhouse | What you do |
|---|---|---|
| SEC EDGAR | 8-K filings, insider buys (Form 4), 13D | Nothing to sign up for. Put your name and a contact email in `SEC_USER_AGENT`; the SEC requires it. Limit: 10 requests/s in total. |
| Coinbase public websocket | Live crypto prices, 24/7 | Nothing. Limit: 8 messages/s per IP. |
| Kraken public websocket v2 | Live crypto prices and order book, 24/7 | Nothing. Too many reconnects gets your IP banned for 10 minutes. |
| FXMacroData free tier | US macro release calendar | Nothing. 100 requests/day, with releases 15 minutes late. Other currencies cost $50/mo. |
| CoinGecko (keyless) | Crypto market caps and dominance | Nothing. About 5 calls/min and unreliable. A free Demo key is better (step 1). |

## Step 1: free, email only (about 15 minutes)

| # | Service | Env var | Sign up | Free tier | Sign-up asks for |
|---|---|---|---|---|---|
| 1 | **FMP** (used by 28 of your trading skills) | `FMP_API_KEY` | site.financialmodelingprep.com/register | 250 calls/day, end-of-day data, 5 years of history. Most endpoints cover only about 87 sample symbols (AAPL, TSLA, AMZN and others). No screener, news, intraday data or economic calendar. | Email or Google sign-in. No card. |
| 2 | **Finnhub** (live US prices, news) | `FINNHUB_API_KEY` | finnhub.io/register | 60 calls/min (30/s hard cap), a websocket with 50 symbols and 1 connection. Real-time quotes, 1 year of company news, earnings calendar, insider transactions. **No historical candles.** | Email or Google sign-in. No card, according to third-party guides. |
| 3 | **FRED / ALFRED** (macro data as it was known at the time) | `FRED_API_KEY` | fredaccount.stlouisfed.org/apikeys | Free with no paid tier. 120 requests/min. The same key returns point-in-time (vintage) values. | A free FRED account (email). |
| 4 | **Healthchecks.io** (watchdog that alerts you if your Mac dies) | `HEALTHCHECKS_PING_URL` | healthchecks.io/accounts/signup | 20 checks free. Can alert you through Telegram. | Email only (magic link). |
| 5 | **CoinGecko Demo** (optional) | `COINGECKO_API_KEY` | coingecko.com/en/api/pricing, then Demo | 10,000 calls/month, 100/min. Attribution required. | Email. No card. |

**The catch with FMP's free plan:** the about-87-symbol sample means most screeners (VCP, CANSLIM, PEAD and others) can't scan the whole market. The full US market and the screener come with **Starter at $29/mo (about $19/mo if paid yearly)**. Start free and upgrade only once you know the screeners matter to you.

## Step 2: the two that need a phone or a card

| # | Service | Env var | How | Cost |
|---|---|---|---|---|
| 6 | **Telegram bot** (alerts and phone commands) | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | In Telegram, message **@BotFather**, send `/newbot`, pick a name, and copy the token. Then send your bot any message and run the command below in Terminal to find your chat id. | Free. Needs a Telegram account, which uses a phone number. |
| 7 | **Claude API** (the brain) | `ANTHROPIC_API_KEY` | platform.claude.com, then Settings > API keys. Buy a small amount of prepaid credit. Also set a monthly spend limit on the workspace. | Pay as you go. **Credits are non-refundable and expire after 12 months**, so start small (about $10-20). No sign-up credit is confirmed, so don't count on $5. If you're on a **Max plan, it includes $100/mo of API credit** (Ultra: $200), which you claim in claude.ai under Settings > Billing > API credits. Phone verification is required. |

Find your Telegram chat id (replace the token part; this command is in Terminal, so the token stays out of your browser history):

```bash
curl -s "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/getUpdates" | python3 -m json.tool | grep -A3 '"chat"'
```

**Why not use your Claude subscription login instead of an API key?** Anthropic's docs say apps built on the Agent SDK should use an API key. A self-only app on a subscription is a grey area, and an always-on assistant isn't "ordinary individual use". Use the API key.

## Skip for now

- **FinViz Elite** ($39.50/mo, or $299.50/yr, $149 for the first year under the current Black Friday offer). Only 4 skills use the key. `finviz-screener` builds links to the free finviz.com site without one.
- **Alpaca.** A free paper account gives live IEX data and news without funding. But its keys are broker credentials, and Powerhouse's hard rules say no broker keys. Keep it off unless you decide to make a data-only exception.
- **Paid upgrades** (Finnhub from $49.99/mo billed quarterly, Alpaca SIP $99/mo, FXMacroData $50/mo). Only once the journal shows the free data caused bad calls.

## Terms that change the plan

- **FMP bans AI training on its data.** Its AI Use Policy (updated 2026-11-17) forbids training, fine-tuning or building any AI/ML model or dataset with FMP data. **Phase 2 must not train on FMP fields.** Train on your own calls, your labels, and data from sources that allow it, such as SEC filings (public domain) and FRED (check copyrighted series). Using FMP inside your personal assistant is allowed, as long as the AI provider doesn't train on your inputs. FMP also bans building a stored database or archive of its data, so keep FMP data out of the long-term tape.
- **Finnhub** is personal use only. Data must be deleted if you cancel. The terms say nothing about AI training.
- **Telegram's bot terms forbid collecting data to build ML datasets.** Keep journal answers sent through the bot as your own notes, and copy them into the journal from your Mac's side. Better still, answer the end-of-day questions in the Mac app or a local page once one exists.
- **FRED** requires the line "This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis."
- **CoinGecko** requires attribution.

## Storing keys safely (macOS Keychain)

Save each key (Terminal asks you to type the value, so it never appears in your shell history):

```bash
security add-generic-password -a "$USER" -s FMP_API_KEY -w
```

Load it for Powerhouse when it starts:

```bash
export FMP_API_KEY="$(security find-generic-password -a "$USER" -s FMP_API_KEY -w)"
```

Do the same for each env var above. Never put keys in a `.env` file that syncs, in plists, or in git.

## Suggested order

1. Step 0: nothing to do.
2. FMP, Finnhub, FRED and Healthchecks: 15 minutes, all free.
3. Telegram bot: 5 minutes.
4. Claude API key with $10-20 of credit and a monthly limit, or claim Max-plan credit if you have it.

That's a working Powerhouse for **$0/mo in data** and only the AI usage you cap.
