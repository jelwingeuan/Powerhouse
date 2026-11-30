> Research run on 2026-11-29 for Powerhouse. Facts were checked on official sites that day; recheck before relying on prices or terms.

## Asian market data for Powerhouse (Bursa, HKEX, TSE), checked 29 Nov 2026

Verification labels: **[V]** means I read it on an official or primary page in this session. **[S]** means it comes only from a search-engine copy of an official page, because bursamalaysia.com, jpx.co.jp and some hkex.com.hk pages block automated fetches and I did not get around those blocks. **[U]** means unverified.

### Bottom line
- **Japan is the only one of the three markets with a clean BYOK path.** J-Quants, the official JPX retail API, explicitly allows "apps that each user subscribes to (BYOK)". The same page bans storing or relaying the data through the app maker's servers [V].
- **Hong Kong:** the cleanest retail path is a broker API logged in with the user's own account: Futu/moomoo OpenAPI (HK LV1 quotes free for global users) or Interactive Brokers. I found no dependable end-of-day bulk vendor.
- **Bursa:** this is the weakest market. Futu/moomoo OpenAPI does not support Malaysian stocks, Twelve Data lists Bursa as unsupported, and Alpha Vantage does not cover it. EODHD lists KLSE, but its prices are its own aggregate, not the exchange feed. IBKR sells Bursa L1/L2 data at USD 0.75/month for non-professionals.
- **No source may be fetched centrally and passed on to users without a redistribution licence.** That covers HKEX vendor licensing (needed even for 15-minute-delayed data), Bursa information-vendor licensing and JPX vendor fees. "Built-in free data" for these markets has to mean data fetched on the user's own device with the user's own free key or login.

---

### 1. Trading sessions (all times local)

| | Bursa (MYT, UTC+8) [S] | HKEX securities (HKT, UTC+8) [V] | TSE cash equities (JST, UTC+9) [S] |
|---|---|---|---|
| Pre-open | 08:30–09:00 | Pre-opening auction 09:00–09:30 | Orders accepted from 08:00; opening call at 09:00 |
| Morning | 09:00–12:30 continuous | 09:30–12:00 | 09:00–11:30 |
| Midday | **12:30–14:30**: break until 14:00, then pre-open 14:00–14:30 | 12:00–13:00. HKEX's table labels this an "Extended Morning Session" inside Continuous Trading. In practice it is the lunch break: brokers say orders queue until 13:00, and the 2026 proposal is to scrap it | 11:30–12:30 (orders accepted again from 12:05) |
| Afternoon | 14:30–16:45 | 13:00–16:00 | 12:30–15:25 continuous trading |
| Close | Pre-close 16:45–16:50, then Trading at Last 16:50–17:00 | Closing auction 16:00 to a random close at 16:08–16:10 | Closing auction 15:25–15:30 [V via JPX release] |
| Half days | Full-day trading on Chinese New Year and Hari Raya eves since 2024 [V, The Star] | Eves of Christmas, New Year and Lunar New Year: morning only, closing auction 12:00 to 12:08–12:10 [V] | None regular |
| Changes to watch | Islamic holidays depend on moon sighting; Bursa published alternative Hari Raya schedules in March 2026 [S] | HKEX is considering an open 30 minutes earlier and no lunch break. No consultation paper or timetable is published yet [S]. Since 23 Sep 2024 trading continues during Typhoon Signal 8 and Black Rainstorm warnings [S] | Random close in the 30 seconds from 15:29:30 to 15:30:00, starting **12 Oct 2027** [S] |

---

### 2. Bursa Malaysia (XKLS)

| Source | Timing | Price | Limits | Your-own-key use in a third-party app | AI / training terms |
|---|---|---|---|---|---|
| bursamalaysia.com quotes | 15-min delayed [S] | Free | Site blocks automated fetches | No, not built for programs. Bursa's guidelines say public websites may show only delayed or end-of-day data [S, 2019 PDF] | [U] |
| Bursa official data | Real-time, delayed, EOD, historical, sold through about 20 authorised vendors (Bloomberg, LSEG, FactSet, ICE, Morningstar, SIX, Excel Force, N2N…) [S] | Retail recipient fee RM2/month (5 price levels) or RM5 (10 levels), charged to the licensee (2019 guidelines; current rates [U]). Historical packages are for "personal or internal business use"; redistribution needs a royalty [S] | — | Vendor or broker licence route only | [U] |
| EODHD (code KLSE) [V] | EOD. Delayed "live" API on paid plans (delay for KLSE [U]) | Free: 20 calls/day, 1 year EOD. Historian $19.99/mo; intraday plan $29.99/mo | Paid: 100,000 calls/day, 1,000/min | Personal plans only: "store, manipulate, and analyze… private, non-commercial". Bans "redistributing, displaying, or granting access". No BYOK clause, so the app-tool case is [U]; ask EODHD | No AI clause. Note: "We are not using exchanges data feeds for the pricing data" (VWAP over 100+ sources) |
| Twelve Data | Its exchange list puts XKLS on the Pro plan ($99/mo) [V], but its EOD support article (updated 2026-11-25) lists XKLS as "require a license or are not supported" [V] | — | — | Individual plans: personal or internal use only [V] | No AI clause; bans building competing products [V] |
| Alpha Vantage | Not covered (documented sample exchanges are LON, TRT, TRV, DEX, BSE, SHH, SHZ) [V, inferred] | — | — | — | — |
| IBKR | Real-time L1/L2 [V]. No delayed Bursa feed in IBKR's delayed list [V, inferred] | **USD 0.75/mo non-pro**, USD 21.50/mo pro [V] | 60 historical requests per 10 min (bars of 30 seconds or less); 50 simultaneous historical requests [V] | TWS API supports third-party platforms [V]. IBKR's Bursa *trading* is "not available to residents of Malaysia" [S]; whether Malaysian residents can subscribe to the data is [U]. Needs a funded account (USD 200 minimum equity for subscriptions) [S] | [U] |
| Futu/moomoo OpenAPI | Malaysian securities "Unsupported" [V] | — | — | — | — |
| Yahoo (.KL) | Covered | — | — | Yahoo ToS (updated 1 Nov 2026) bans collecting data "using any automated means… for any purpose without our express, prior permission" [V] | Same clause |

---

### 3. HKEX (XHKG)

| Source | Timing | Price | Limits | Your-own-key use in a third-party app | AI / training terms |
|---|---|---|---|---|---|
| hkex.com.hk quotes and daily quotations | 15-min delayed | Free | Website terms ban "programmatic, scripted or other mechanical means" and building databases by systematic retrieval [S] | No | — |
| HKEX official fees (charged to vendors and brokers) [V] | Real-time | Level 1 HK$120 per subscriber per month; Level 2 HK$200; per-quote HK$0.05 to HK$0.14. Level 1 on mobile HK$10/month, made **permanent from 1 Jan 2026** [S]. **Regional Enterprise Data Package**: the Level 1 subscriber fee is waived for subscribers accessing from 9 regions, **including Malaysia and Japan**, until 30 Sep 2028, passed through by broker-vendors [V] | — | Redistributing even delayed data (15-minute minimum) needs an HKEX vendor licence (Forms A1–A3) [V] | [U]. I could not read the end-user licence PDF |
| **Futu/moomoo OpenAPI** [V] | Real-time | **HK LV1 free for "global users"**; LV2 and full-tick paid | Below HK$10k assets (registered users included): 100 subscriptions and 100 symbols of historical candles per 7 days. Snapshots: 60 requests per 30 seconds | Runs OpenD locally (Windows, macOS, CentOS, Ubuntu) under the user's own Futu or moomoo ID. moomoo ToS: personal, non-commercial, no redistribution [S]. The OpenAPI agreement shown at first login: [U] | [U] |
| IBKR [V] | 15-min delayed free; real-time | SEHK L1 "Fee Waived" (I could not read the footnote); L2 HKD 225/mo | As in section 2 | As in section 2 | [U] |
| Tiger OpenAPI | HK L1 / L2 | API data is bought separately from app data [S]; L1 "free" [U] | get_quote_permission: 10/min [S] | [U] | [U] |
| Longbridge OpenAPI | HK LV1 free ("promo"), LV2 paid [V] | — | Rate limits scale with account tier | API quotes bought separately from app quotes [V] | [U] |
| EODHD | HK is in its LLM-facing docs (0700.HK) but missing from its public exchange list [V]: **unclear, check the exchange-list endpoint** | — | — | As in section 2 | — |
| Twelve Data | Same as Bursa: listed under the Pro plan, but "require a license or not supported" for EOD [V] | — | — | — | — |
| Alpha Vantage | Not covered: a Tencent search returns only Frankfurt, US OTC and London listings [V] | — | — | — | — |
| Finnhub | International coverage and prices [U] (the pricing page is rendered by JavaScript) | — | — | ToS: personal use only; no sharing of "data or derived results"; delete data when the subscription ends [V] | No AI clause [V] |

---

### 4. Tokyo Stock Exchange (XTKS / JPX)

**J-Quants API (official, run by JPX Market Innovation & Research) [V]**

| Plan (tax included, per month) | Data | History | Rate limit |
|---|---|---|---|
| Free ¥0. **12 weeks delayed**; API only; auto-cancels after 1 year | Listed issues, daily OHLC, summary financials, earnings dates | 2 yrs | 5/min |
| Light ¥1,650 | Adds TOPIX and investor-type data | 5 yrs | 60/min |
| Standard ¥3,300 | Adds indices, margin, short selling, EDINET | 10 yrs | 120/min |
| Premium ¥16,500 | Adds morning-session prices, futures and options, full financial statements, dividends | 20 yrs | 500/min |
| Add-on: minute bars and ticks, ¥5,500 (Light or higher) | Daily batch around 16:30 JST, **not real-time**; no derivatives | 2 yrs | 60/min |
| Add-on: TDnet disclosures, ¥11,000 | — | 5 yrs | 100/min |

Daily OHLC is updated around 16:30 JST [V]. Limits count per account, so extra keys do not raise them [V].

**What the J-Quants usage page allows [V]:**
- **BYOK is allowed, including for a company's paid or open-source app**, with these conditions:
  - Data and analysis results stay visible only to the subscriber.
  - Retrieval, storage and analysis stay in the user's own environment: "stored on or relayed through the provider's server are not permitted."
  - The app says on its intro page and in its terms that each user subscribes with their own key.
  - No J-Quants logo and no "official", "partner" or "Powered by" wording.
  - The app ships a data-deletion function for when a user cancels or downgrades.
- **AI rules:**
  - Personal ML training and backtesting: allowed.
  - Entering data into generative AI: allowed under four rules, which must also go into the app's terms: own analysis only; training on inputs switched off; no third party can view the inputs; outputs never published. These rules also apply to local AI.
  - "Using insights or models from the data in products": **not allowed**.

**Other Japanese sources:**

| Source | Timing | Price | Limits | Your-own-key use in a third-party app | AI / training terms |
|---|---|---|---|---|---|
| TSE official fees | Real-time, through vendors and brokers | Personal-use terminal fee up to ¥135 per unit depending on volume tier [S]; 10% discount Jan–Dec 2027 [S] | — | Vendor route only | No AI-specific rule found [S] |
| IBKR [V] | 20-min delayed free; real-time | TSE L1 ¥300/mo non-pro (¥3,000 pro); L2 ¥380 | As in section 2 | As in section 2 | [U] |
| kabu Station API (Mitsubishi UFJ eSmart Securities) [V] | Real-time | Free with account; plan conditions [S] | [U] | **Bans "programs created by third parties" and any reuse**, so Powerhouse cannot integrate it | — |
| Futu/moomoo OpenAPI | Japanese securities "Unsupported" [V] | — | — | — | — |
| Twelve Data | XJPX "require a license or not supported" for EOD [V] | — | — | — | — |
| EODHD | Not in its exchange lists [V] | — | — | — | — |
| Rakuten / SBI | No public retail stock API found [U] | — | — | — | — |

---

### 5. Exchange-calendar library
- **pandas_market_calendars** (MIT, v5.7.0 released 2026-11-26, last commit 2026-11-28, 3 open issues): **actively maintained** [V].
  - Native JPX calendar: 15:30 close from 2024-11-05 and the 11:30–12:30 break are modelled.
  - Native HKEX calendar: 09:30–16:00 with the 12:00–13:00 break.
  - NYSE, plus per-product CME calendars (CME_Equity, CME_Bond, CMEGlobex_* for equities, FX, energy and metals, grains and more).
  - Mirrors exchange_calendars for XKLS.
- **exchange_calendars** (Apache-2.0, v4.13.3 released 2026-11-14, last commit 2026-11-29): **maintained** [V]. Codes XKLS, XHKG, XTKS, XNYS, CMES. Caveats found in its source:
  - XKLS ignores Bursa's 12:30–14:30 break (a TODO in the code) and treats 09:00–17:00 as one session.
  - XKLS still applies a 12:30 early close on every Chinese New Year eve and Hari Raya eve. Bursa returned to full-day trading on those eves in 2024, so this is a **likely bug** [V code + V news].
  - XHKG closes at 16:00, so the closing auction is not modelled.
  - CMES is one generic 17:00–16:00 Chicago calendar, not per product.
- **Suggestion:** use pandas_market_calendars for the five markets, plus the manual override file the build prompt already plans: XKLS lunch break, Malaysian moon-sighting holidays and the TSE random close in 2027. Both libraries are Python, so the SwiftUI app should read exported session tables rather than call them directly.

---

### 6. Rules this sets for Powerhouse's tiers
- **Fetch only on the user's device with the user's own key.** No central fetching or caching for any of these markets.
- **Pro-tier constraints for J-Quants data:**
  - The hosted cloud runner, E2E sync storage and a server-proxied hosted Claude all count as "stored on or relayed through the provider's server", which J-Quants bans. Keep J-Quants data and its analysis out of all three. Treating encrypted sync as covered is my cautious reading, and J-Quants says it does not give individual rulings.
  - J-Quants-backed AI features should only run with the user's own Claude key or a local model, with the four AI rules in the app's terms.
- **Phase 2 model:** a model the user trains on J-Quants data for their own use is allowed. Shipping it, or anything derived from it such as track-record stats or thresholds, is not.
- **Other vendors** (EODHD, Finnhub, IBKR, moomoo) are personal-use only with no redistribution. Whether data stored on Powerhouse's runner counts as "granting access" is [U]. The safe default is on-device only.

---

### 7. Recommended defaults
"Free" here means $0 sources the user signs up for or logs into themselves, in line with the build prompt's FMP-free and Finnhub-free defaults.

| Market | Free | BYOK |
|---|---|---|
| **Bursa** | Calendar only, plus broker CSV import. Optional EODHD free key (20 calls/day, 1 year EOD) for a few symbols, labelled "aggregated, not the exchange feed". No good free live source | **EODHD Historian $19.99/mo** for EOD history and screening (ask EODHD to confirm the app-tool case). Live: **IBKR Bursa L1 USD 0.75/mo** through the user's own TWS or IB Gateway; Malaysian-resident eligibility [U] |
| **HKEX** | **Futu/moomoo OpenAPI HK LV1** (free, real-time) through the user's own OpenD; respect the 100-subscription and 100-candle-symbol quotas. Fallback: IBKR 15-min delayed for users who already have IBKR | **IBKR SEHK L1** (fee waived per IBKR's table; L2 HKD 225) with IBKR history, or a moomoo LV2 purchase. No dependable EOD bulk vendor verified |
| **TSE** | **J-Quants Free** for history and education, labelled "12 weeks old"; renew yearly. No current prices on Free | **J-Quants Light ¥1,650/mo** (EOD around 16:30 JST, 5 yrs). Standard ¥3,300 adds margin and index data; the ¥5,500 add-on gives minute bars as a next-day batch. Live: **IBKR TSE L1 ¥300/mo** |
| Calendars (all markets) | pandas_market_calendars + override file | Same |

**Not recommended for any tier:** Yahoo/yfinance (ToS bans automated collection; yfinance 1.8.0 itself says "personal use only"), kabu Station API (bans third-party programs), Twelve Data and Alpha Vantage for these three markets.

### 8. Still unverified
- Bursa's current fee schedule and the official trading-phase page (direct fetch blocked).
- EODHD's delay for KLSE, whether EODHD covers HK, and EODHD's position on BYOK.
- Finnhub's Asian coverage and prices.
- IBKR footnote 13 (HK L1 waiver) and whether Malaysian residents can get Bursa data at IBKR.
- The moomoo/Futu OpenAPI agreement text, and whether HK LV1 needs an opened brokerage account.
- Tiger's HK L1 price.
- Which Asian exchanges FMP's Ultimate plan covers.

### Sources
- J-Quants: [usage and licence](https://jpx-jquants.com/en/help/usage), [plans and prices](https://jpx-jquants.com/en), [plan FAQ](https://jpx-jquants.com/en/help/plan), [data by plan](https://jpx-jquants.com/en/spec/data-spec), [rate limits](https://jpx-jquants.com/en/spec/rate-limits), [update times](https://jpx-jquants.com/en/spec/data-update), [minute and tick add-on release](https://www.jpx.co.jp/english/corporate/news/news-releases/6020/20260119.html)
- JPX and TSE: [trading-hours transition PDF](https://www.jpx.co.jp/english/equities/trading/domestic/tvdivq0000006blj-att/tradinghours_eg.pdf), [Nov 2024 extension](https://www.jpx.co.jp/english/corporate/news/news-releases/1030/20241105-01.html), [strengthening the cash market (random close)](https://www.jpx.co.jp/english/equities/trading/strengthening/index.html), [TSE fees](https://www.jpx.co.jp/english/markets/paid-info-equities/realtime/01.html), [promotional program PDF](https://www.jpx.co.jp/english/markets/paid-info-equities/realtime/tvdivq00000020a9-att/b5b4pj000003d1ax.pdf)
- HKEX: [securities trading hours](https://www.hkex.com.hk/Services/Trading-Hours-and-Severe-Weather-Arrangements/Trading-Hours/Securities-Market), [end-user fees](https://www.hkex.com.hk/services/rules-and-forms-and-fees/fees/securities-(hong-kong)/market-data/end_users?sc_lang=en), [Regional Enterprise Data Package](https://www.hkex.com.hk/Services/Market-Data-Services/Real-Time-Data-Services/Market-Data-Promotions/HKEX-IS/Regional-Enterprise-Data-Package?sc_lang=en), [Nov 2023 retail fee changes](https://www.hkex.com.hk/News/Market-Communications/2023/231122news?sc_lang=en), [Dec 2025 notice making them permanent](https://www.hkex.com.hk/eng/prod/dataprod/Documents/25-12%20IS%20IV%20Notice%20on%20EDP%20and%20L1%20Mobile_Eng.pdf), [delayed-data vendor requirements](https://www.hkex.com.hk/Services/Market-Data-Services/Real-Time-Data-Services/Data-Licensing/HKEX-IS/Market-Data-Vendor-Licence/Delayed-Data-and_or-IIS/Requirements?sc_lang=en), [website terms of use](https://www.hkex.com.hk/Global/Exchange/Terms-of-Use?sc_lang=en), [severe weather trading](https://www.hkex.com.hk/Services/Trading-hours-and-Severe-Weather-Arrangements/Severe-Weather-Arrangements/Trading?sc_lang=en)
- HKEX lunch-break proposal: [The Star, Jul 2026](https://www.thestar.com.my/business/business-news/2026/07/23/hk-stock-brokers-resist-planned-lunch-break-scrap), [Finance Magnates](https://www.financemagnates.com/institutional-forex/exchanges/hkex-may-scrap-lunch-break-and-open-stock-trading-earlier/), [SCMP](https://www.scmp.com/business/banking-finance/article/3363719/hkex-pushes-ahead-extended-trading-hours-discussions-it-prepares-paper-sources)
- Bursa: [trading sessions](https://www.bursamalaysia.com/trade/trading_resources/equities/trading_sessions), [information vendors](https://www.bursamalaysia.com/market_information/market_data/information_vendors), [equities prices](https://bursamalaysia.com/market/securities/equities/prices), [Information Services guidelines PDF (2019)](https://www.bursamalaysia.com/sites/5d809dcf39fba22790cad230/assets/5dc0e9fd39fba246b7c87516/ISLA_Guidelines_V1.1_29102019.pdf), [full-day trading on CNY and Raya eves](https://www.thestar.com.my/business/business-news/2024/01/26/bursa-malaysia-resumes-full-day-trading-on-eve-of-cny-hari-raya-aidilfitri), [2026 Hari Raya schedule scenarios](https://www.businesstoday.com.my/2026/03/13/bursa-announces-hari-raya-break-trading-schedule-scenarios/)
- Interactive Brokers: [market data pricing](https://www.interactivebrokers.com/en/pricing/market-data-pricing.php), [Bursa access press release](https://www.businesswire.com/news/home/20240827374147/en/Interactive-Brokers-Introduces-Access-to-Stocks-on-Bursa-Malaysia), [Bursa trading FAQ](https://www.interactivebrokers.com/support/faq/content/682685860), [minimum equity for subscriptions](https://www.interactivebrokers.com/docs/general/market-data-subscriptions/market-data-subscription-minimum-equity-balance-requirements), [historical pacing](https://www.interactivebrokers.com/docs/tws-api/doc/market-data-historical/historical-data-limitations/pacing-violations-for-small-bars-30-secs-or-less), [third-party platforms](https://interactivebrokers.github.io/tws-api/third_party.html)
- Broker APIs: [Futu OpenAPI authorities and quota](https://openapi.futunn.com/futu-api-doc/en/intro/authority.html), [Futu OpenAPI intro](https://openapi.futunn.com/futu-api-doc/en/intro/intro.html), [moomoo terms of use](https://help.moomoo.com/?tid=41), [Tiger OpenAPI fees](https://docs-en.itigerup.com/docs/fee), [Longbridge OpenAPI pricing](https://open.longbridge.com/pricing), [kabu Station API portal](https://kabucom.github.io/kabusapi/ptal/index.html), [kabu Station API guidelines](https://kabucom.github.io/kabusapi/ptal/guide.html), [kabu Station free-plan release](https://kabu.com/company/pressrelease/20240430_4.html)
- Data vendors: [EODHD pricing](https://eodhd.com/pricing), [EODHD exchange list](https://eodhd.com/list-of-stock-markets), [EODHD llms-full.txt](https://eodhd.com/llms-full.txt), [EODHD terms](https://eodhd.com/financial-apis/terms-conditions), [Twelve Data pricing](https://twelvedata.com/pricing), [Twelve Data exchanges API](https://api.twelvedata.com/exchanges), [Twelve Data EOD support article](https://support.twelvedata.com/en/articles/12682324-end-of-day-eod-pricing-market-data), [Twelve Data terms](https://twelvedata.com/terms), [Finnhub terms](https://finnhub.io/terms-of-service), [Alpha Vantage docs](https://www.alphavantage.co/documentation/), [FMP pricing](https://site.financialmodelingprep.com/api/pricing-md)
- Yahoo: [Yahoo terms of service](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html), [yfinance README](https://github.com/ranaroussi/yfinance)
- Calendars: [exchange_calendars](https://github.com/gerrymanoim/exchange_calendars), [pandas_market_calendars](https://github.com/rsheftel/pandas_market_calendars), [exchange-calendars on PyPI](https://pypi.org/project/exchange-calendars/), [pandas-market-calendars on PyPI](https://pypi.org/project/pandas-market-calendars/)