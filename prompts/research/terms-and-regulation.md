> Research run on 2026-11-29 for Powerhouse. Facts were checked on official sites that day; recheck before relying on prices or terms.

# Powerhouse: vendor, platform and regulatory terms for a multi-user product

Checked 2026-11-29. These are general research notes, not legal advice. Each claim carries a label:

- **[V]**: verified on the official page this session.
- **[P]**: partly verified, or taken from a reputable secondary source.
- **[U]**: unverified.

Vendor contracts are paraphrased with their clause numbers rather than quoted at length, because of copyright. Statutes, court opinions and government pages are quoted where useful. The existing keys guide (`prompts/powerhouse-api-keys.md`) was written for one person using the app. Several of its "allowed" conclusions do not hold once Powerhouse becomes a public product.

## Headline findings

1. **FMP blocks the BYOK model unless Powerhouse is an "Official FMP Integration" or holds a commercial licence.** Using the cloud runner with a user's key is expressly prohibited. [V]
2. **Finnhub plans are personal-only.** Users may not share data or "derived results" with any third party without written approval, and the cloud runner would be a third party. [V]
3. **Alpaca's approved route for third-party apps is OAuth through Alpaca Connect, not pasted keys.** Commercial apps need written approval, and Alpaca data cannot be redistributed. [V]
4. **FRED and SEC EDGAR expect multi-user apps.** Both are usable with conditions. [V]
5. **The free Coinbase and Kraken public feeds are not free for a commercial app.** Both need permission. [P]
6. **Anthropic allows a paid consumer product that includes Claude, and does not train on API data by default.** But:
   - Its Usage Policy treats personalised buy/sell/hold recommendations as "High-risk". Those need a qualified human to review them and a notice that AI was used. A consumer app with no human in the loop must not produce them.
   - **Hong Kong is not a supported region.** [V]
7. **Adviser rules differ by market.** The US publisher's exclusion fits impersonal content published on a regular schedule. Malaysia is the strictest: even "analyses or reports" issued as part of a business count as investment advice. Japan treats subscription or membership services that need a continuous data feed as possibly needing registration. Hong Kong allows tools that only filter public data.
8. **Privacy across all four laws:**
   - Training on journals needs a separate, explicit opt-in that is easy to withdraw.
   - Journals probably contain health or mental-state data.
   - "Anonymous model" is a very high bar.
   - Japan's 2026 change to the APPI (its privacy law) that eases AI-training consent is **not in force yet**.

---

## 1. BYOK data vendors

| Vendor | User's own key in our desktop app (key stays on the device) | Our cloud runner uses the user's key | What Powerhouse needs |
|---|---|---|---|
| FMP | Not covered unless Powerhouse is an Official FMP Integration | **Prohibited** | Official Integration listing, or an Enterprise "Display and Redistribution" licence |
| Finnhub | Not addressed. Grey area. | Probably breaches the "no sharing with any third party" rule | Written approval or an Enterprise licence |
| Alpaca | Pasted keys are not the approved route | Allowed only through OAuth | Register a Connect app, request only the `data` scope, get written approval |
| CoinGecko | Demo plan is a trial plan, and commercial use isn't stated | Resale and redistribution of access are barred | Powerhouse holds a paid "Commercial" plan |
| FRED | Allowed. Apps for other users are expected. | Allowed, ideally with our own key | Show the ToU link and the required notice |
| SEC EDGAR | No key needed | Allowed. Data is public. | Declare a User-Agent and stay within 10 requests/s per user |

### FMP [V] (Terms effective 2026-11-17)

**Personal licence.** ToS §2 gives a licence only for the user's personal, non-business, non-commercial purposes, and §2.3.1 bars making FMP data available to anyone else. Two parts of the Acceptable Data Use Policy (ADUP) widen the definition of "Commercial Use":

- §2(c): building or operating any app made available to others.
- §2(e): making "analysis, signals, recommendations" derived from FMP data available to others, paid or free.

**Key sharing.** ToS §1.2 bars sharing API keys with any person or entity. The one exception is an **"Official FMP Integration"**: one that FMP publishes or expressly authorises in its documentation. ADUP §3(c) repeats the ban.

**Cloud runner.** ADUP §3(b) bars using the service to host, store, transmit or deliver FMP data on behalf of anyone else. AI Use Policy §4(a) bars users from making their account or keys available so others can "proxy, relay, or otherwise make available your subscription account or API keys" through any third-party AI platform or service. This is the one vendor quote in these notes. A hosted runner that uses a user's FMP key is squarely inside this ban. **Using the key on our server is a relay, which FMP counts as redistribution.**

**AI.** AI Use Policy §1 bans any training, fine-tuning, benchmarking or dataset-building on FMP data. §2 allows a personal AI assistant only if:

- outputs are not provided to others (§3(b));
- no archive or database of FMP data is built (§3(c));
- the AI provider does not train on inputs, unless that is turned off (§3(f)). The Anthropic API does not train by default.

**Other terms.**

- Market Data Terms §4: no redistribution or display. Users must also represent that they are non-professional.
- On termination, all FMP data and caches must be deleted.

**Verdict.**

- A desktop-only BYOK setup where the key never leaves the device and nothing is cached or shared is the least-bad grey zone. Even so, the Official-Integration carve-out implies that unlisted apps are not approved.
- FMP's own pricing page sells "Display and Redistribution" only on its Enterprise plan.
- I could not find FMP's list of Official Integrations or Authorized AI Partners. **[U]**

### Finnhub [V] (the page shows no date)

**Personal use.** Under "Redistribution Rights and Personal Use":

- Every listed plan is personal-use only unless stated otherwise.
- A business cannot use a personal plan, even internally, without written approval.
- Users agree not to redistribute or share access to "data or derived results" with anyone, or any third party, without written approval.

**Deletion.** Under "Intellectual Property", data must be deleted when the subscription ends. Powerhouse therefore needs a per-vendor purge.

**Gaps.** Key sharing and caching are not addressed.

**Cloud runner.** Finnhub data would pass through our servers, and derived results might reach the shared model. That is most likely "sharing access with a third party".

**Commercial route.** Finnhub's enterprise page reportedly lists commercial use and redistribution rights through "Contact Sales". **[P]** The page body did not load for me.

### Alpaca [V]

**Connect terms.** Developers must accept the terms and register. "All API clients must authenticate with OAuth 2.0." A commercial app (ads, in-app purchases and so on) must be disclosed at registration and receive written approval.

**Scopes.** OAuth scopes include `data` (Data API) as well as `trading` and `account:write`. Request **`data` only**, which fits Powerhouse's rule against broker keys.

**Server-side use.** OAuth is designed for acting on a user's behalf, so the runner is allowed to use a user's OAuth token. Most users get only one active stream connection, and a second one returns a 406 error.

**Redistribution.** Alpaca's support FAQ (Nov 2022) says the data cannot be redistributed. Never fan one user's Alpaca data out to other users or to a shared cache.

### CoinGecko [V] (API Terms dated 2025-09-05)

**Licence scope.**

- §4.1.1: the scope of use depends on the plan.
- §4.1.6: no selling, sub-licensing, redistributing or syndicating *access* to the API. Products that incorporate the API may be paid.
- The pricing page labels only paid plans "Commercial". The Demo plan's licence cell is blank, and the page calls Demo a free plan "to try out" the API. **[V]** Whether Demo allows commercial use is **[U]**.

**Attribution.**

- §4.3 requires "Powered by CoinGecko", prominent, at font size 10 or larger, following the Attribution Guide.
- The pricing FAQ for commercial plans says "Data provided by CoinGecko" with a link instead. The two wordings differ, so follow the Attribution Guide.

**Caching (§6.1).** CoinGecko discourages caching. If you cache:

- refresh at least every 24 hours;
- encrypt stored data;
- delete user data on request;
- delete everything on termination (also §10.4).

**User agreement (§7.1).** Powerhouse must have a binding user agreement and privacy policy that:

- name the API as CoinGecko's property;
- exclude CoinGecko's liability;
- warn about crypto volatility and risk.

### FRED [V]

- **Apps for other users** must show users the link to the FRED Terms of Use. The app's own terms must state that users agree to be bound by them.
- **Required notice:** "This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis."
- **Copyrighted series:** any use beyond personal use needs the data owner's permission.
- **No replicating FRED:** no app may replicate the "essential user experience" of FRED.
- **Gaps:** caching and AI training are not addressed. **[V]** (absence confirmed)

### SEC EDGAR [V]

- **No key.** Information on sec.gov "is considered public information and may be copied or further distributed".
- **Rate limit:** 10 requests per second **per user, "regardless of the number of machines"**. The SEC reserves the right to block IP addresses that send excessive requests.
- **User-Agent:** must be declared.
- **Design:** EDGAR is the one source where a shared server-side cache across users is clearly fine. Use an app-level User-Agent with the company's contact address, not each user's email. That User-Agent choice is my interpretation.

---

## 2. Anthropic

**A paid consumer product that includes Claude is allowed.** [V] Commercial Terms (effective 2025-06-17):

- **§A.1:** permits using the Services "to power products and services Customer makes available to its own customers and end users".
- **§B:** "Anthropic may not train models on Customer Content from Services."
- **§D.2:** our users must comply with the Usage Policy, the Supported Regions Policy and the Service Specific Terms.
- **§D.4:** no building a competing product, training competing models, or reselling the Services without approval. Keep hosted Claude task-scoped, not a raw API passthrough. That is my interpretation.
- **§K.2:** we indemnify Anthropic against claims arising from our users' Usage Policy violations.

**Finance and high-risk rules.** [V] Usage Policy effective 2026-11-12:

- **High-risk Finance** means a personalised recommendation to buy, sell, hold or allocate among specific investment products, digital assets included. It also covers personal tax advice.
- For a High-risk recommendation:
  - a qualified person, licensed where the law requires, must meaningfully review it and be able to change it before it is delivered;
  - the person receiving it must be told AI produced it.
- Powerhouse has no human in the loop, so it **must not produce personalised buy/sell/hold output at all.** Impersonal education and analysis are outside this category.
- **Consumer chatbot disclosure:** any consumer chatbot must say users are talking to AI, at least at the start of each session or in the interface.
- **Minors:** products serving minors have extra rules. Set the app to 18+.
- **Agents:** we are responsible for what our agents do through tools.
- **Other platforms' terms:** using Claude to circumvent other platforms' terms is prohibited, which ties the data-vendor breaches above to our Anthropic standing.

**BYOK.** [V] Claude Code "Legal and compliance" page:

- Developers building products should use API keys from the Console.
- Third-party developers may not offer Claude.ai login, route users' requests through Free/Pro/Max/Ultra subscription credentials, or collect Claude.ai credentials.
- Customers provisioning their **own API keys** is fine if the usage is billed to the key owner and not resold or intermediated.

So BYOK with a user's Console API key is allowed, and "Sign in with Claude" for subscription plans is not.

- **Claude Code binary:** if the cloud runner embeds the Claude Code binary, Anthropic says customers may not pay for, resell or intermediate end users' usage. Build hosted Pro on the Messages API or Agent SDK with Powerhouse's own key instead.
- **[U]:** the Commercial Terms say they are "not for consumer use". How that applies to individual BYOK traders is a question for Anthropic.

**Training and retention.** [V]

- Privacy Center (updated 2026-08-18): commercial and API inputs and outputs are not used for training by default. Exceptions are explicit feedback (kept 5 years) or an opt-in.
- API data is deleted within 30 days by default (updated 2026-07-01). Exceptions: the Files API, separate agreements, Usage Policy enforcement, and legal requirements.
- "Covered models" (from 2026-06-09) mainly affect organisations with zero data retention (ZDR).

**Regions.** [V] Supported Regions Policy (effective 2026-11-12):

- Hong Kong is **not listed**. Use is blocked for people physically located in an unsupported region.
- Malaysia, Japan and the US are listed.

For HK users, Powerhouse can offer no hosted Claude and no BYOK Claude. Only the local-model path remains.

---

## 3. Coinbase and Kraken public feeds

**Coinbase.** [P] Coinbase's Exchange docs **[V]** say that accessing the Exchange Market Data API means agreeing to the Market Data Terms of Use. The official terms page returned 403, so its content comes from secondary sources:

- use is limited to personal or research purposes;
- data may not be used to build an app for end users other than your own staff;
- data and "Derived Works" (charts, analytics) may not be redistributed without written consent;
- a version dated 2026-08-07 reportedly adds a ban on AI training.

Licensing goes through Coinbase's redistribution partners or marketdata@coinbase.com. Whether the Advanced Trade websocket falls under the same document is **[U]**.

**Kraken.** [V] Kraken's legacy API guide says prior permission is required for any "non-personal commercial use of data from publicly accessible endpoints". Requests go to marketdata@kraken.com. API use is also subject to the Kraken Terms & Conditions. The current docs page does not repeat the clause.

**Effect.** Each client connecting directly from the user's machine does not cure the problem. Both sets of terms target the *app maker's* commercial use. Get written permission, or source crypto through a commercially licensed aggregator such as a paid CoinGecko plan with attribution.

---

## 4. Investment-adviser rules (research notes, not legal advice)

### United States

**SEC: Advisers Act.** [V]

- 15 U.S.C. §80b-2(a)(11) defines an investment adviser as someone who advises "either directly or through publications or writings", or who "issues or promulgates analyses or reports concerning securities".
- Exclusion (D) covers "the publisher of any bona fide newspaper, news magazine or business or financial publication of general and regular circulation".

**Lowe v. SEC, 472 U.S. 181 (1985).** [V]

- "Bona fide" means "genuine": "disinterested commentary and analysis as opposed to promotional material".
- The newsletters qualified because "there is no indication that they have been timed to specific market activity".
- The advice was impersonal: "they do not offer individualized advice attuned to any specific portfolio or to any client's particular needs".

**CFTC (forex and futures).** [V]

- 7 U.S.C. §1a(12) covers advice given "either directly or through publications, writings, or electronic media".
- The publisher exclusion covers "print or electronic data of general and regular dissemination". It applies only if the service "is solely incidental" to the person's business, which is an awkward fit for a dedicated analysis app.
- Safer fallback, 17 CFR 4.14(a)(9): exempt if you are not directing accounts and not giving advice "based on, or tailored to, the commodity interest or cash market positions or other circumstances or characteristics of particular clients".
- Design implication: no forward-looking AI comment on a user's own futures or forex positions.

**Unverified:**

- **[P]** The SEC withdrew its predictive-data-analytics proposal on 2025-06-12 (secondary sources).
- **[U]** State adviser laws.
- **[U]** The internet-adviser exemption.

### Malaysia (CMSA)

**Definition.** [V] SC Guidance Note SC-GN/1-2020 (R2-2024, 2024-07-18), §2.1, says a licence is needed for either:

- (a) carrying on a business of advising others concerning securities or derivatives; or
- (b) **as part of a business, issuing or promulgating analyses or reports** concerning them.

Limb (b) is broader than US law. AI-generated reports on specific Bursa stocks can qualify even without a recommendation.

**SC tests.** [V]

- **Advice:** content likely to induce a buy, sell or hold.
- **"Business":** indicated by:
  - pay-for-advice;
  - fee-based channels or groups;
  - expected benefits, including referral rewards and affiliate income (§§3.7, 3.9).
- **Disclaimers** do not by themselves remove the need for a licence (§2.2).
- **Education:** general trading-technique training generally needs no licence unless it recommends particular instruments (§3.2). Sharing factual or educational information generally needs none either (§3.7).
- **Penalty:** up to RM10m and 10 years in prison.

**Exemption: CMSA Schedule 3 para 6 ("information service").** [V] It applies where:

- (a) when distributed to the public, the service goes only to subscribers or purchasers "for value";
- (b) advice is given only through that service;
- (c) there is no commission or other consideration for the analyses;
- (d) a further condition whose middle wording did not extract cleanly. **[P]**

**Implications.**

- Free-tier per-security reports may fail condition (a).
- Broker referral fees would fail condition (c).
- Section 82 also sets a securities-register duty for people who prepare analyses for an information service.
- **[P]** Crypto: digital currencies and tokens were prescribed as "securities" in 2019 (P.U.(A) 12/2019), so the same analysis may apply.

### Hong Kong (SFO)

**SFC guidance.** [V] SFC "Do you need a licence":

- Advice or analyses given through "a newspaper, magazine, book or other publication which is made generally available to the public", or through a public broadcast, need no Type 4, 5 or 6 licence.
- "Internet publications may rely on this licensing exemption if they are able to satisfy the requirements of the provisions."
- **Tools:** a tool recommending choices based on a user's risk aversion, age or cash flow counts as advising. "The mere provision of analytical tools which solely filter publicly available data" does not. A P/E screen is the SFC's example.
- **Training:** sharing general knowledge needs no licence. Recommending specific stocks may.
- **Marketing:** s.115 covers overseas firms actively marketing regulated services to the HK public.

**[P]** A separate licensing regime for virtual-asset advisers was consulted on, with conclusions in May 2026. A bill under AMLO was targeted for 2026, and its enactment status is **[U]**.

### Japan (FIEA)

**Registration.** Investment advisory business under FIEA Art. 2(8)(xi) means giving paid advice on investment judgments. It requires registration. **[P]**

**FSA Supervisory Guidelines VII-3-1(2)②イ.** [V] Activities that do *not* count:

- Advice to an unspecified public by a method through which "不特定多数の者が随時に購入可能" (the unspecified public can buy at any time). Examples are books on open shelves, and software sold in stores or by download that anyone can buy freely.

**Caveats in the same guideline:**

- Registration may be needed if the software requires the vendor's continuing investment-information data or support.
- Registration is needed for highly individualised information delivered over the internet.
- Registration is needed for services that cannot be bought or used without membership registration, with no one-off purchase ("会員登録等を行わないと…利用できない").

Powerhouse Pro (a subscription with continuous data and hosted AI) is exposed if it gives investment judgments, rather than data and education.

**Crypto.** [P] The FIEA amendment moving crypto under FIEA, including advice, passed on 2026-07-15. Its start date is **[U]**. FX derivatives advice is already covered. **[P]**

### What pushes a tool over the line, and what keeps it outside (all four markets)

**Over the line:**

- Buy/sell/hold or allocation calls on named instruments.
- Entry, exit, target or stop calls.
- "AI picks" or signal pushes timed to market moves.
- Advice tailored to the user's portfolio, positions, risk profile or age.
- Paid signal channels, including Telegram.
- Broker or affiliate commissions.
- Membership-only per-security reports (JP, and MY limb (b)).

**Outside:**

- The same impersonal content for everyone, on a regular schedule.
- Screens and alerts the user defines, filtering public data.
- Backtests of the user's own rules.
- Descriptive statistics ("historically, when X, Y followed n% of the time").
- Teaching concepts.
- Journal coaching on process ("did you follow your rules?"), not trade calls.
- Refusing "should I buy X".
- AI-use and no-advice notices. These are necessary but not enough on their own (SC GN §2.2).
- No referral income.
- Per-market feature gating for MY, JP and HK until counsel signs off.

---

## 5. Privacy for opt-in shared-model training on journals

### GDPR

Applies when offering services to people in the EU. Article 3(2) was **not re-fetched**. **[U]**

- **Withdrawal (Art. 7(3)):** "The data subject shall have the right to withdraw his or her consent at any time." Withdrawal must be as easy as giving consent. [V]
- **Special categories (Art. 9(2)(a)):** "explicit consent … for one or more specified purposes" [V]. Journals often reveal "data concerning health" (stress, sleep, medication). [V]
- **Erasure (Art. 17(1)(b)):** required when consent is withdrawn. Art. 17(2) requires informing other controllers. [V]
- **Model anonymity:** EDPB Opinion 28/2024 (press release 2024-12-18) says a model is anonymous only if it is "very unlikely" to identify the people whose data trained it, assessed case by case. Legitimate interest requires the processing to be strictly necessary. [V]
- **Not re-fetched [U]:**
  - pseudonymised data is still personal data (Art. 4(5), Recital 26);
  - a DPIA is likely (Art. 35);
  - consent must not be bundled with Pro (Art. 7(4)).

**Design:**

- A separate opt-in, off by default.
- A purpose-specific explicit consent screen.
- A record of each user's contributions.
- Retraining or unlearning on withdrawal, or training only on aggregated, de-identified features.
- E2EE sync means training data needs its own consented upload path.

### Malaysia PDPA (as amended in 2024)

**[P]** In force in stages through 2025:

- From 2025-06-01: a DPO, breach notification and data portability.
- Processors are directly bound by the security principle.
- Cross-border transfer rules were revised.
- Biometrics were added to sensitive data.

**[P]** Sections:

- s.40: explicit consent for sensitive data, which includes health.
- s.38: consent can be withdrawn by written notice, after which processing must stop.

**[U]** The current consolidated text was not fetched from pdp.gov.my.

### Japan APPI

[V] Current English translation, last amended by Act No. 37 of 2021:

- Art. 18(1): prior consent to use data beyond the stated purpose.
- Art. 20(2): prior consent to acquire sensitive ("special care-required") information such as medical history.
- Art. 27(1): consent for third-party provision.
- Art. 28(1): consent for transfers abroad.
- Art. 43(1): anonymised information must meet the Personal Information Protection Commission's (PPC) standards so it "cannot be restored".

[P] Act No. 56 of 2026 (promulgated 2026-07-17; main reforms in force by 2028-07-17 at the latest):

- adds an exception for statistics and AI development, subject to PPC rules;
- requires parental consent or notice for under-16s;
- adds surcharges.

**It is not in force yet, so rely on consent today.**

### Hong Kong PDPO

**[P]**

- DPP3: using data for a new purpose needs "prescribed consent": express, voluntary, and not withdrawn in writing (s.2(3)).
- DPP1 (notice) and DPP2 (retention no longer than necessary) also apply.

**[P]** The PCPD's AI Model Personal Data Protection Framework (2024-06-11) is not binding. It recommends data minimisation and telling individuals when their data is used to train or customise AI.

**[U]** That anonymised data falls outside the PDPO is my interpretation.

---

## Open items to confirm

1. **FMP:** how to become an "Official FMP Integration", and the price of a Display and Redistribution licence.
2. **Finnhub:** written approval for BYOK in a commercial app, and enterprise terms.
3. **Alpaca:** Connect app approval for commercial use with the `data` scope only.
4. **Coinbase and Kraken:** permission for public-feed use in a commercial app, and Coinbase's current terms text.
5. **Anthropic:**
   - whether individual BYOK users fit under the Commercial Terms;
   - confirmation that hosted Pro on the Agent SDK is outside the Claude Code "no intermediating" rule;
   - the treatment of HK users.
6. **Malaysia counsel:** whether Schedule 3 para 6 fits a freemium app, and the full text of condition (d).
7. **Japan counsel:** whether Pro is 投資助言業 (investment advisory business), and the start date of the crypto change.
8. **Hong Kong:** the status of the virtual-asset advisory bill.

## Sources

- FMP Terms, ADUP, AI Use Policy and Market Data Terms: https://site.financialmodelingprep.com/terms-of-service
- FMP commercial pricing: https://site.financialmodelingprep.com/pricing-plans?planType=commercial
- Finnhub terms: https://finnhub.io/terms-of-service
- Finnhub enterprise pricing: https://finnhub.io/pricing-startups-and-enterprise
- Alpaca Connect: https://docs.alpaca.markets/docs/about-connect-api
- Alpaca OAuth guide: https://docs.alpaca.markets/us/docs/using-oauth2-and-trading-api.md
- Alpaca redistribution FAQ: https://alpaca.markets/support/redistribute-alpaca-api
- CoinGecko API terms: https://www.coingecko.com/en/api_terms
- CoinGecko pricing: https://www.coingecko.com/en/api/pricing
- FRED terms of use: https://fred.stlouisfed.org/docs/api/terms_of_use.html
- SEC, accessing EDGAR data: https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data
- SEC privacy and security policy: https://www.sec.gov/about/privacy-information
- SEC developer resources: https://www.sec.gov/about/developer-resources
- Coinbase Market Data Terms (could not fetch): https://www.coinbase.com/legal/market_data
- Coinbase Exchange docs: https://docs.cdp.coinbase.com/exchange/docs/intro
- Secondary source on exchange API terms: https://cryptomarkets.tools/guides/exchange-api-terms
- Kraken legacy API guide: https://docs-legacy.kraken.com/api/docs/guides/global-intro/
- Anthropic Commercial Terms: https://www.anthropic.com/legal/commercial-terms
- Anthropic Usage Policy: https://www.anthropic.com/legal/aup
- Anthropic supported countries: https://www.anthropic.com/supported-countries
- Claude Code legal and compliance: https://code.claude.com/docs/en/legal-and-compliance
- Anthropic, model training: https://privacy.claude.com/en/articles/7996868-is-my-data-used-for-model-training
- Anthropic, data retention: https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data
- Anthropic, covered models: https://support.claude.com/en/articles/15425996-data-retention-practices-for-covered-models
- 15 U.S.C. §80b-2: https://www.law.cornell.edu/uscode/text/15/80b-2
- Lowe v. SEC: https://www.law.cornell.edu/supremecourt/text/472/181
- 7 U.S.C. §1a: https://www.law.cornell.edu/uscode/text/7/1a
- 17 CFR 4.14: https://www.law.cornell.edu/cfr/text/17/4.14
- SEC withdrawal of proposals (secondary): https://www.paulhastings.com/thought-leadership/sec-withdraws-14-pending-rule-proposals
- SC Malaysia guidance note: https://www.sc.com.my/api/documentms/download.ashx?id=d22c8909-06e8-40bf-a8da-4fc31b4606c0
- SC Malaysia guidance note release: https://www.sc.com.my/resources/media/media-release/sc-issues-guidance-note-on-provision-of-investment-advice
- CMSA consolidated text: https://www.sc.com.my/api/documentms/download.ashx?id=ff8ed6d5-2071-4eda-a636-95a8efcabef9
- Malaysia digital assets as securities (secondary): https://www.skrine.com/insights/alerts/january-2019/digital-currency-and-digital-tokens-prescribed-as
- SFC, do you need a licence: https://www.sfc.hk/en/Regulatory-functions/Intermediaries/Licensing/Do-you-need-a-licence-or-registration
- HK virtual-asset consultation: https://www.news.gov.hk/eng/2025/12/20251224/20251224_145129_171.html
- HK virtual-asset regime (secondary): https://www.sidley.com/en/insights/newsupdates/2026/01/hong-kong-to-further-enhance-licensing-regime-for-virtual-assets-to-cover-advisors-and-managers
- FSA supervisory guidelines: https://www.fsa.go.jp/common/law/guide/kinyushohin/07.html
- Japan crypto bill (secondary): https://www.theblock.co/news/regulation/2026-07-15-japan-passes-key-bill-408361
- GDPR Art. 7: https://www.legislation.gov.uk/eur/2016/679/article/7/2018-05-25
- GDPR Art. 9: https://www.legislation.gov.uk/eur/2016/679/article/9/2018-05-25
- GDPR Art. 17: https://www.legislation.gov.uk/eur/2016/679/article/17/2018-05-25
- EDPB Opinion 28/2024 release: https://www.edpb.europa.eu/news/news/2024/edpb-opinion-ai-models-gdpr-principles-support-responsible-ai_en
- APPI English translation: https://www.japaneselawtranslation.go.jp/en/laws/view/4241/en
- APPI 2026 amendment (A&O Shearman): https://www.aoshearman.com/en/insights/ao-shearman-on-data/amendments-to-the-act-on-the-protection-of-personal-information-promulgated
- Malaysia PDPA amendments (Baker McKenzie): https://insightplus.bakermckenzie.com/bm/data-technology/malaysia-personal-data-protection-amendment-act-2024-to-come-into-force
- Malaysia PDPA withdrawal of consent (Mondaq): https://www.mondaq.com/data-protection/1383220/withdrawal-of-consent-under-personal-data-protection-act-pdpa-2010-protecting-data-subject-rights
- PCPD AI framework: https://www.pcpd.org.hk/english/resources_centre/publications/files/ai_protection_framework.pdf
- PDPO prescribed consent (Linklaters): https://www.linklaters.com/insights/data-protected/data-protected---hong-kong

Method note: no sign-ups. Temporary text extracts of the FMP, Anthropic, SC Malaysia and CMSA pages were written only to the session scratchpad (`<local temp path>`). No project files were written.