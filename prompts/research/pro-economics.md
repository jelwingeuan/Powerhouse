> Research run on 2026-11-29 for Powerhouse. Facts were checked on official sites that day; recheck before relying on prices or terms.

# Powerhouse Pro: economics and infrastructure (checked 2026-11-29)

**Key findings**
1. **Most of the Claude cost comes from Sonnet output, including thinking tokens.** Haiku and Opus are minor costs. The agentic skill chains in the build prompt cost about $14/mo for a typical user. Running the chains in code and having Sonnet only write the final note brings that to about $7.6. Sending simple lookups to Haiku brings it to about $5.5.
2. **Caps that keep a 60% gross margin even when a user spends the whole cap** (desktop billing): **$2 for $9, $5.50 for $19, $12.50 for $39.** Through Apple IAP at 30%, the margin at cap falls to roughly 37–42%.
3. **Anthropic's Usage Policy (effective Nov 12, 2026) makes personalised buy, sell, hold or allocate recommendations a "high-risk" use.** That requires review by a qualified person and an AI disclosure. Plan and size outputs for a user's own holdings are the riskiest feature in Pro. This is my reading and needs legal review.
4. **Cloud runner:** shared multi-tenant workers on Hetzner cost about $0.81, $0.18 and $0.08 per user at 100, 1k and 10k users. Per-user containers cost $2.2–10.9 per user. A Cloudflare Durable Object cannot hibernate while it holds an outbound socket, so it costs about $4.05 per user.
5. **Finnhub's terms are personal use only, with no redistribution and no shared access.** Pro cannot pool keys. Running each user's own key in your cloud is a grey area: get Finnhub's written OK, or license a commercial feed.
6. **Billing:**
   - Lemon Squeezy stopped taking new sellers and shuts down on Mar 31, 2027.
   - Paddle's Acceptable Use Policy bans "trading signals and strategies", so Paddle needs to approve Powerhouse first. Paddle also needs custom pricing for products under $10.
   - Stripe Managed Payments only works for sellers based in a listed set of countries.
7. **iOS:** link-outs from US apps are commission-free for now. A court is setting a rate, and Apple has proposed 15%, 10% and 5%. Trading and finance apps should be submitted by an organisation.
8. **Windows:** Artifact Signing is open to individuals only in the US and Canada, and to organisations in 12 regions; Malaysia and Hong Kong aren't on the list. EV certificates no longer skip SmartScreen. Store MSIX packages are signed by Microsoft for free and show no SmartScreen warning.
9. **E2EE sync:** Powerhouse's data is append-only, so an encrypted log on Postgres or R2 is enough; no CRDT library is needed. CloudKit encrypted fields are only end-to-end encrypted when the user turns on Advanced Data Protection. The hosted AI and runner have to see plaintext.

---

## 1. Claude cost per Pro user

### Prices (official page, per million tokens)
| Model | Input | 5-min cache write | 1-hour cache write | Cache hit | Output | Batch in / out |
|---|---|---|---|---|---|---|
| Haiku 5.5 (prompt ≤100k) | $0.10 | $0.125 | $0.20 | $0.01 | $0.50 | $0.05 / $0.25 |
| Haiku 5.5 (prompt >100k) | $0.50 | $0.625 | $1.00 | $0.05 | $2.50 | $0.25 / $1.25 |
| Sonnet 5.5 | $2 | $2.50 | $4 | $0.10 | $10 | $1 / $5 |
| Opus 5.5 | $4 | $5 | $8 | $0.20 | $20 | $2 / $10 |

Other rules that affect the model ([pricing](https://platform.claude.com/docs/en/about-claude/pricing), [caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching), [batch](https://platform.claude.com/docs/en/build-with-claude/batch-processing)):
- **Caching:**
  - Cache discounts stack with Batch.
  - The minimum cacheable prefix is 512 tokens on all three 5.5 models.
  - Caches are isolated per workspace on the Claude API. A byte-identical shared prefix across all Pro users should therefore stay warm (inferred, not stated on the page).
- **Thinking and tokenizer:**
  - Thinking tokens are billed as output.
  - Opus 5.5 can't turn thinking off; its default effort is medium. Sonnet 5.5 can limit it with `between_tools`. Haiku 5.5 can turn it off at effort high or below.
  - Models from 4.7 on use a tokenizer that produces about 30% more tokens.
- **Region and long prompts:** US-only inference costs 1.1x. Haiku prompts over 100k tokens cost 5x.
- **Batch:**
  - Most batches finish within 1 hour, and they expire at 24 hours. That makes Batch fine for the weekly review and the night-before event scenarios, but not for the 08:30 brief.
  - Batch is not eligible for zero data retention; results are kept 29 days.

### Unit costs (my token estimates; measure them with `count_tokens`)
| Unit | Model | Shared prefix hit / new input / output incl. thinking | Cost |
|---|---|---|---|
| Triage one event | Haiku | 2.5k / 0.7k / 0.2k | $0.0002 |
| "Consider" note, chain run in code, 1 call | Sonnet | 12k / 4k / 1k | $0.019 |
| "Consider" note, agentic chain as written, 5 calls | Sonnet | about 100k cache reads, 20k cache writes, 5k out | $0.11 |
| Q&A, 2 calls | Sonnet | 28k reads / 6k writes / 1.3k | $0.031 (heavy users $0.05) |
| Q&A sent to Haiku | Haiku | same | $0.002 |
| Brief as written | Sonnet | 12k / 10k / 2.5k | $0.046 |
| Brief with a shared market section (made once a day for everyone) | Sonnet | 12k / 6k / 1.8k | $0.031 (Haiku: $0.0016) |
| Weekly review | Opus Batch | 50k / 10k | $0.20 (light $0.12, heavy $0.39) |
| Event scenarios (earnings on a held name) | Sonnet Batch | 15k / 3k | $0.03 |

A cold prefix (one not shared across users) adds about $0.03 per Sonnet call. That is worth about $3 per typical user per month.

### Three usage profiles (per month)
Volumes per month:
- **Light:** 400 triage events, 8 notes, 25 questions, 42 briefs, 15 digests, 2 events.
- **Typical:** 2,000 triage events, 40 notes, 100 questions, 51 briefs, 40 digests, 5 events.
- **Heavy:** 8,000 triage events, 150 notes, 400 questions, 51 briefs, 90 digests, 12 events.

| Design | Light | Typical | Heavy |
|---|---|---|---|
| As written (agentic Sonnet chains) | $5.18 | $14.38 | $53.22 |
| Lean (chains in code, shared market brief) | $3.14 | $7.56 | $30.00 |
| Tiered (lean, plus half of Q&A and all digests on Haiku) | $2.59 ($1.36 with Haiku briefs) | $5.50 | $18.68 |

### Suggested caps
Assumptions: Paddle fees of 5% + $0.50, and about $0.50 per user for infrastructure at 1k users. Margins are before VAT.

| Price | AI cap | Margin at cap (desktop) | With Apple 15% | With Apple 30% | What the cap buys |
|---|---|---|---|---|---|
| $9 | **$2.00** | 61.7% | 57.2% | 42.2% | Haiku briefs and digests, weekly Opus review, about 25 Sonnet answers or notes, about 100 Haiku lookups |
| $19 | **$5.50** | 60.8% | 53.4% | 38.4% | The full typical tiered profile |
| $39 | **$12.50** | 60.4% | 51.7% | 36.7% | Typical, plus about 200 more Sonnet answers; heavy users hit the cap around day 20 |

What happens at the cap:
- Answers switch to Haiku-only, with a small hard ceiling.
- About 15% of the cap is kept back for briefs.
- Alerts are plain code, so they are never affected.
- The user is offered BYOK or a top-up.
- Meter each user yourself from `usage`. The Console spend limit is per workspace and only works as a global backstop.

**Policy flag:** under the [Usage Policy](https://www.anthropic.com/legal/aup), plans should be authored by the user and only checked and explained by the AI. Don't generate personalised trade recommendations.

---

## 2. Hosted cloud runner

**Shared once for all users:**
- SEC EDGAR (one poller, staying under 10 requests/s in total; public domain)
- Nasdaq halts RSS (once a minute)
- Calendars
- Coinbase and Kraken public sockets (redistribution terms unverified)

**Per user:** one Finnhub socket on the user's own key. The limits are 50 symbols (pricing page, seen in search), 60 REST calls/min with a 30/s cap, and one connection per key. The one-connection rule comes only from a third-party source (unverified).

The terms ([ToS](https://finnhub.io/terms-of-service)) say personal plans are for personal use only, ban redistribution or shared access, and require deletion on cancel. Consequences:
- **No pooling of keys.** This is also why the 50-symbol budget stays per user.
- **One collector per key.** When the runner holds the socket, the Mac can't open its own, so it must take ticks from the runner.
- **Commercial alternative:** a Massive business licence. 2022 figures were $4,000/mo plus exchange fees plus $1 per non-pro user (old, unverified).

| Design (sources) | 100 users | 1,000 | 10,000 |
|---|---|---|---|
| **A. Shared multi-tenant on Hetzner** ([CPX22 €19.99, CPX32 €35.99](https://www.hetzner.com/cloud/regular-performance/), IPv4 and 20 TB EU traffic included). N+1 nodes; about 1,000 sockets per 4 vCPU/8 GB node (needs a load test); DB and misc costs are estimates; 1 EUR ≈ 1.15 USD assumed | about $81 (**$0.81/user**) | about $183 (**$0.18**) | about $760–900 (**$0.08–0.09**) |
| B. Per-user Fly Machine ([256 MB $2.19, 512 MB $3.69](https://docs.fly.io/about/pricing)) | about $254 | about $2,290 | about $22,300 (about $2.2–3.7/user) |
| C. Per-user Fargate ARM, 0.25 vCPU / 0.5 GB ([rates](https://aws.amazon.com/fargate/pricing/)) at $7.21, plus [IPv4](https://aws.amazon.com/vpc/pricing/) at $3.65 | about $1,086 | about $10,860 | about $108,600 |
| D. Per-user Durable Object holding the socket 24/7 ([pricing](https://developers.cloudflare.com/durable-objects/platform/pricing/)): outbound sockets [don't hibernate](https://developers.cloudflare.com/durable-objects/best-practices/websockets/), so 324k GB-s ≈ $4.05/user | about $410 | about $4,055 | about $40,500 (about $1.95/user if connected only during sessions) |

**Recommendation: design A.** Shard users across workers, keep each user's key in KMS, and send only the minimum to the runner (tickers and levels, no size or P&L). Optionally add hibernating Durable Objects for the device-facing relay; outgoing messages aren't charged. Hetzner's US locations cost about 1.6–3x more for the same spec. The Cost-Optimized line is currently unavailable.

---

## 3. E2EE sync

| Option | E2EE | Cost (published) | About 10k users | Complexity and fit |
|---|---|---|---|---|
| [CloudKit](https://developer.apple.com/icloud/cloudkit/) | Encrypted fields are end-to-end encrypted **only with Advanced Data Protection**; otherwise encrypted in transit and on server ([Apple](https://support.apple.com/en-us/102651)) | Free to the developer | $0 | Low, but Apple-only. Windows via web services is unverified |
| **Encrypted append-only log on [Supabase](https://supabase.com/pricing)** (plus [R2](https://developers.cloudflare.com/r2/pricing/) for blobs) | Yes, done on the client | Pro $25: 100k MAU, 8 GB, 250 GB egress, 500 Realtime peak connections; $0.125/GB disk; $10 per 1k extra connections. R2 $0.015/GB-mo, free egress | about $100–150/mo (estimate) | **Low to medium. Recommended.** The journal is immutable; small mutable objects use last-writer-wins with a hybrid logical clock |
| [PowerSync](https://www.powersync.com/pricing) | No (encrypt fields yourself) | Free; Pro $49 (1k peak clients, 30 GB); $1/GB; $30 per 1k clients; self-host Open Edition | about $100–300 | Medium; native SDK coverage unverified |
| [Electric](https://electric.ax/pricing) | No | Pay as you go: $1 per million writes, $0.10/GB-mo, +$2/M for Postgres sync; no egress or connection fees | about $100–300 (estimate) | Medium; TypeScript-first |
| Automerge + [Keyhive](https://automerge.org/docs/keyhive/ark-api-guide/) / Yjs + secsync / Jazz / Evolu | Yes | Mostly self-host or free relays | Infrastructure only | High; alpha or beta, mostly TypeScript. Overkill here |

**Limits of E2EE here:**
- The hosted brain and runner need a plaintext working set; send it per request and never store it.
- Don't sync vendor data: FMP forbids archives, and Finnhub data must be deleted on cancel.
- Keys: a data key wrapped by each device plus a recovery key. Losing every device and the recovery key means the data is gone.

---

## 4. Accounts and billing

**Desktop**

| Option | Fees | Status and restrictions |
|---|---|---|
| [Paddle](https://www.paddle.com/pricing) | 5% + $0.50; custom pricing below $10 | [AUP](https://www.paddle.com/help/start/intro-to-paddle/what-am-i-not-allowed-to-sell-on-paddle) (Apr 13, 2026) bans investment advice including signals and strategies. **Get approval in writing first** |
| [Lemon Squeezy](https://www.lemonsqueezy.com/pricing) | 5% + 50¢ | **No new sign-ups; shuts down Mar 31, 2027** ([news](https://mjtsai.com/blog/2026/11/19/lemon-squeezy-shutting-down/)) |
| [Stripe Managed Payments](https://stripe.com/managed-payments) | Stripe processing + 3.5% (Billing 0.7% extra) | Merchant of record in 80+ countries. Seller must be in the US, Canada, the listed EU/EEA countries, Switzerland, the UK, Norway, Liechtenstein, Australia, Hong Kong, Japan or Singapore ([eligibility](https://docs.stripe.com/payments/managed-payments/eligibility)). Malaysia is not listed |
| Stripe direct + Tax + Billing | US 2.9% + 30¢, +1% international cards, +1% FX (search snippet; the regional page served to me showed 3% + RM1, +1%, +2%); Billing 0.7%; Tax 0.5% | You are the merchant of record and must register for and file tax yourself. Stripe's Japan list bans trading-profit teaching, which matters for the TSE launch ([restricted list](https://stripe.com/legal/restricted-businesses)) |

**iOS rules** ([guidelines](https://developer.apple.com/app-store/review/guidelines/))

| Storefront | Rules and fees |
|---|---|
| US | IAP is required to unlock features (3.1.1), but buttons and links to the web are allowed (3.1.1(a)). No link-out commission for now because of the injunction ([10-K FY2026](https://www.sec.gov/Archives/edgar/data/0000320193/000032019326000026/aapl-20260926.htm)). Dec 11, 2025: the Ninth Circuit allowed "some commission" and sent the rate back to the district court. Aug 13, 2026: Apple proposed 15%, 10% and 5% ([9to5Mac](https://9to5mac.com/2026/08/13/apple-proposes-commissions-of-up-to-15-for-off-app-store-purchases-in-the-us/)). Jun 30, 2026: the Supreme Court took the contempt question |
| EU ([fees](https://developer.apple.com/support/payment-options-on-the-app-store-in-the-eu/)) | IAP 26% (15% reduced); alternative payment provider 20% (10%); link-out 15% (10%) within 7 days |
| Japan ([fees](https://developer.apple.com/support/payment-options-on-the-app-store-in-japan/), partly verified) | Alternative payments 21% (10%); link-out 15% (10%); +5% processing fee on IAP |
| Elsewhere | IAP only, no steering. Small Business Program 15% at ≤$1M ([SBP](https://developer.apple.com/app-store/small-business-program/)) |

- Under 3.1.3(b), content bought elsewhere can be unlocked only if it is also sold as IAP in the app.
- Under 3.2.1(viii) and 5.1.1(ix), finance apps should come from a legal entity. Enrol as an organisation: this needs a D-U-N-S number and no DBAs ([enroll](https://developer.apple.com/programs/enroll/)).

---

## 5. Signing and distribution

| Item | Cost | Eligibility and behaviour |
|---|---|---|
| Apple Developer Program | $99/yr ([included](https://developer.apple.com/programs/whats-included/)) | Includes Developer ID. Notarization is free (Apple's page didn't render, so this is from standard practice) |
| [Azure Artifact Signing](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart) | About $9.99/mo for 5k signatures; Premium $99.99 for 100k (the Azure page shows placeholders; figures from Learn and search) | Organisations: US, CA, EU, UK, AU, NZ, JP, KR, SG, CH, NO, IL. Individuals: US and CA only. Validation takes 1–30 business days. Reputation still has to build up |
| OV / EV certificates ([MS](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options)) | OV $150–300/yr; EV $400+/yr | Hardware key required. EV has had no instant SmartScreen pass since 2024 |
| [Microsoft Store](https://learn.microsoft.com/en-us/windows/apps/publish/partner-center/open-a-developer-account) | Free registration | Microsoft re-signs MSIX packages, so no SmartScreen warning. Non-game apps can use their own billing and keep 100%; Store billing is 15% ([Learn](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/why-distribute-through-store)) |
| Auto-update | Free | Mac: [Sparkle](https://sparkle-project.org/documentation/) with an EdDSA-signed appcast. Windows: Store updates, or App Installer / Velopack (unverified) |

---

## 6. Comparable products

| Product | Price per month | AI included |
|---|---|---|
| TradingView | $14.95 / $34.95 / $69.95 / $239.95, or $12.95 / $29.95 / $59.95 / $199.95 billed annually (third-party, Oct 2026; [official page](https://www.tradingview.com/pricing/) showed me MYR) | AI screener and alert quotas. Copilot is a paid add-on below Ultimate. Real-time data costs extra |
| [TrendSpider](https://trendspider.com/pricing/) | Black Friday promo $32.94–74.90 | Sidekick: $49 for 100, $129 for 300, $349 for 1,000 messages, i.e. **$0.35–0.49 per message** |
| [Koyfin](https://www.koyfin.com/pricing/) | $0 / $39 / $79 / $209 / $299 | None listed |
| [Trade Ideas](https://www.trade-ideas.com/pricing/) | $127 ($1,068/yr); $254 ($2,136/yr) | Holly AI in Premium only |
| Tickeron, Fiscal.ai | About $15–250; about $24 for 100 prompts | **Unverified** |

**What this means for pricing:** at $19 with a $5.50 cap, Powerhouse gives about 100 answers plus briefs, the runner and sync. That is below TradingView Plus and well below TrendSpider's per-message price, so $24–29 for the middle tier would still be competitive. Bill the $9 tier yearly so the fixed fee doesn't eat it.

## Unverified or open items
- Finnhub's one-connection rule, whether it limits by IP, and whether a business may host users' keys.
- Coinbase and Kraken redistribution terms.
- Supabase compute add-on prices.
- How many sockets one node can hold (needs a load test).
- The EUR to USD rate.
- Exact Japan IAP fee.
- Whether Paddle will approve Powerhouse.
- The final US link-out rate.
- CloudKit on Windows.
- Velopack on Windows.