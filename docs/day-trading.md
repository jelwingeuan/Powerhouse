# Day trading desk

The desk track adds intraday analysis tools on top of your own tape. Like the rest of
Powerhouse it analyses and explains; it never places orders and holds no broker
credentials.

**Analysis and education, not financial advice.**

## Tools

| Tool | What it does | Limits | Status |
| --- | --- | --- | --- |
| Intraday bars | 1-minute and 5-minute OHLCV bars per symbol from your tape (`core/src/powerhouse/intraday.py`). US names: Finnhub trade prints in the New York regular session, 09:30 to 16:00 ET, 13:00 on a half day. Crypto: Coinbase ticks, else Kraken's, on UTC days. | No backfill: history starts when collection started. A gap in collection is a gap in the bars. Every Finnhub print counts: trade conditions are not filtered, so a late or average-price print can set a bar's high or low. Crypto bars come from ticker snapshots, not trade prints, so their volume is empty and `n` counts ticks. | built |
| Sessions and opening range | Groups bars into sessions, says which are complete (78 five-minute bars on a full day, 42 on a half day) and gives a session's opening range. | Only sessions that had ended by the time asked for. A gappy session is marked, not repaired. | built |
| Exit helper | Works out a stop, a target, R and the units for an entry you are planning (`core/src/powerhouse/exits.py`, `python -m powerhouse.desk exit`). You copy the numbers into `plans.yaml`; it writes nothing. | A calculator: an ATR stop needs the session's bars on your tape. | built |
| Size calculator | Units from your desk rules: the floor of the smallest of max loss / risk a unit, the position cap, the max order and the cash after the buffer. | Whole units for stocks, 8 decimals for crypto. | built |
| Risk checks | With a `desk:` block in `rules.yaml`, the rule check adds max loss, daily loss, entries a day, reward:risk, units, cash and pdt rows to the gates. | Daily loss and entries a day count your other plans' Took It entries, so they know only what you journalled. The entry window is judged by the trigger, at its bar's close. | built |
| Triggers | Your plan's own setup (opening-range breakout or a level) watched on the intraday bars: waiting, fired or expired. The first fire is a P1 alert and a journal call, and the plan view shows a plain ticket you can copy (`core/src/powerhouse/triggers.py`). | Today's session only (the UTC day for crypto). A bar that closed before the trigger block was written does not count. The trigger and flat-by alerts skip the router's 2-hour cooldown per name, so they still reach you after "near your entry"; quiet hours, pauses and the hourly cap still apply. | built |
| Entry window | A close before `no_entries_before` (09:45) or after `no_entries_after` (15:30) is not a trigger; past the cutoff with none, the setup expires. | Moves up with a 1 p.m. half day. Not for crypto. | built |
| Flat by | A P1 alert at your `flat_by` time on a day you marked Took It. | Moves up 3 hours on a 1 p.m. half day. US names only. | built |
| Time Machine | Replays your plan 10,000 times on sessions built from your own recorded bars of the symbol, plus your trigger's rule on each of those past sessions (`core/src/powerhouse/timemachine.py`). A simulation, not a prediction. | Needs 20 full sessions of your own recorded bars before the plan's day (it uses the last 60); half days and gappy days are left out. 5-minute bars only. | built |
| Calibration | Checks the Time Machine's stated odds against what your tape did next, by 10-point bucket, with a Brier score (Me tab, beside the posture calls). | A bucket shows a rate from n 30, the Brier score from 30 scored forecasts. A forecast that hit neither side, one stated after a side was hit, or one with a gap on your tape is counted, not scored; one still pending is never estimated. | built |
| Setup scorecard | Win rate and mean R by setup, with a 95% bootstrap interval on mean R and an edge flag (Me tab, By setup). | An edge is shown only from 30 closed positions in a setup with the whole interval above 0. It describes your own past results, not what comes next. | built |
| Practice | Paper practice on a replay of a past session from your own recorded bars: you step the replay clock forward and journal practice entries and exits, priced at the replay bar's close (`core/src/powerhouse/practice.py`). Practice only. | Past days your tape holds in full, never today. Its positions show only on the Me tab's Practice line, never in your record, the scorecard, calibration, the risk checks, alerts or Telegram. | built |
| Scanner | Finds watchlist names that match your setup. | | planned |
| Filings | Intraday SEC filings for your names. | | planned |

## Exit helper

    cd core
    uv run python -m powerhouse.desk exit --symbol TSLA --entry 364.18 \
        --or-high 362.18 --or-low 354.47 --stop or-mid --target 1R

prints stop 358.32 (the opening-range midpoint 358.325, rounded down), target 370.04, risk
5.86 a unit, 8 units and 46.88 at the stop with `max_loss_usd: 50`, then a `plans.yaml`
snippet with the id left for you. `--side SHORT` mirrors everything around the entry.

- Stops: `or-mid`, `or-low`, `or-high`, `price:X`, `pct:X`, `atr:K`. A stop rounds to the
  cent away from the entry. `atr:K` reads the session's bars from your tape (`PH_DATA_DIR`)
  up to `--at "2026-10-19 10:15"` (New York time): the entry bar and the bars before it,
  never a later one. With fewer than 14 bars it averages all of them and says so.
- Targets: `1R`, `1.5R`, `2R` ... or `price:X`, the distance rounded half up to the cent.
- Refused, with the reason: a stop or target on the wrong side of the entry, or a risk under
  0.05% of the price (too tight to survive the spread).

## Desk rules

The risk checks run only when `<data>/rules.yaml` has a `desk:` block. A rule you leave out
is not checked; the units and cash rows use whichever caps you set.

```yaml
desk:
  budget: 10000             # the money set aside for the desk
  max_loss_usd: 50          # at the stop, per entry
  max_daily_loss_usd: 150   # today's entries at their stops, this one included
  max_trades_per_day: 3     # Took It entries today
  min_reward_risk: 1.0
  max_position_pct: 75
  max_order_usd: 4000
  cash_buffer_pct: 10
  pdt_guard: false          # true: red at 3 same-day round trips in 5 business days
                            # (equities only: crypto skips it)
```

The checks size the plan at its worst entry edge (the top of a long's zone, the bottom of a
short's). A stop at or past the entry is one red row. The rule check runs at 08:30 New York
and when `plans.yaml` changes; daily loss, entries a day and pdt are as of that check, and
say its time. A re-check leaves out the plan's own entries, and a plan entered in several
fills counts as one entry.

## Triggers

You write the setup in `plans.yaml`; Powerhouse watches it and says when it fired. It
proposes no setup and sends nothing anywhere: the ticket is text you copy.

```yaml
- id: T-1
  symbol: TSLA
  entry: 364.18
  stop: 358.32
  target: 370.04
  flat_by: '15:55'          # quoted: unquoted, YAML reads 15:55 as a number
  trigger: {setup: orb, or_minutes: 15, interval: 5m, min_volume_x: 1.5}
# or: trigger: {setup: level, level: 371.20, interval: 5m}
```

- `orb`: the range is the high and low of the session's first `or_minutes` (15 by default:
  the 09:30, 09:35 and 09:40 five-minute bars). It fires on the first closed bar after the
  range that closes above the range high (below the low for a SHORT). A wick is not a trigger.
- `level`: the first closed bar that closes beyond your level.
- `min_volume_x`: the bar also needs that many times the range bars' average volume.
- `interval` is `1m` or `5m`; `or_minutes` is a whole number of bars. Crypto takes `level`
  only, without `min_volume_x` (its bars carry no volume) or `flat_by` (it has no close).
- A trigger's time is its bar's close (the 10:10 bar closes at 10:15) and its price is that
  close, to the cent. The bar still forming is never read.
- Entry window, in `rules.yaml` under `desk:`: `no_entries_before: '09:45'` and
  `no_entries_after: '15:30'` (the defaults), New York time, judged at the bar's close.
- The core checks once a minute, two seconds after a bar closes, and only when a live plan
  has a trigger or a `flat_by`. The first fire of a trigger block in a session is one P1 alert
  ("trigger fired at 364.18") and one journal call with the trigger bar and the range bars, their tape
  refs and licence tags; an expiry is journalled once a session, with no alert. Editing the
  trigger block re-arms it; an edit that leaves it alone (a new target) does not.
- Once fired, the plan view's ticket reads `LONG 8 TSLA · stop 358.32 · target 370.04 · flat
  by 15:55`, its units from your desk rules at the trigger price (with no `budget` or
  `max_loss_usd` it leaves the count out and says so).

## Time Machine

A simulation from your own recorded bars of this symbol, not a prediction: earnings, news
and halts can do what those sessions never did. You write the plan; the Time Machine only
replays it. The app's plan view runs it (`POST /timemachine/<plan id>`) and journals each run
as a call, so its stated odds can be scored later.

- The entry is your plan's fired trigger (its price and bar close), else the entry and time
  you give. Stop and target are your plan's. Each replay ends at your `flat_by`, else the
  close (13:00 on a half day); for crypto, at the end of the UTC day.
- The pool: your last 60 full sessions before the plan's day, read up to the entry bar's
  close (no lookahead). US names: 78 five-minute bars, 09:30 to 16:00 New York. Crypto: UTC
  days of 288 bars. Fewer than 20 full sessions, or no entry bar on your tape, and it says so.
- 10,000 replays (up to 20,000), seed 19: each bar is drawn whole from the same time of day
  (within two bars) in those sessions, scaled to the price. The stop is checked before the
  target in every bar, so a bar touching both counts as the stop. Same plan, same tape, same
  seed: the same numbers.
- The verdict compares the target's share of the replays that hit a side with the share that
  breaks even at the target's R (50% at 1R): under 5 points "close to a coin flip", 5 to 15
  "leans", 15 or more "strongly".
- History: your opening-range trigger on each of those sessions, entering only inside the
  entry window and with its `min_volume_x`, its stop the opening-range midpoint, the range low
  (high for a SHORT) or the same percent as your plan's. A level is that day's price, so a
  level trigger (every crypto plan) has no history, and neither has a plan without a trigger.
- A trigger on 1-minute bars can't be the entry: give the entry and its 5-minute bar's close.
- Each run is journalled. Its odds (target before stop, of the replays that hit one) count as
  a forecast only for the first run of a plan version and entry, made before the replay's end.

## Calibration and the setup scorecard

Both live on the Me tab and describe your own record: analysis, not a forecast of what comes
next.

- Calibration: once a Time Machine forecast's replay end has passed, your own 5-minute bars
  after the entry bar, up to that end and as your tape held them then, say what happened:
  the target first, the stop first (a bar touching both counts as the stop, as in the
  replays) or neither. Neither is outside the forecast (it was about which side came first)
  and is counted, not scored. A forecast whose end has not passed is pending and never
  estimated. One with a bar missing before a side was hit, or a tape that stops short of the
  end, has a gap: counted, not scored, and final, since the tape as it stood at the end does
  not change. One journalled after the bar that hit a side had closed was stated in
  hindsight: counted, not scored, so running only plans that already worked can't flatter
  the score. Forecasts sit in 10-point buckets of their stated odds beside the posture
  calls; a bucket shows how often the target came first only from n 30. The Brier score is
  the mean of (stated odds - outcome) squared, with the outcome 1 for target first: 0 is
  perfect and 0.25 is what always saying 50% scores. It shows from 30 scored forecasts.
- Setup scorecard: for each setup with 30 or more closed positions, a 95% interval on its
  mean R from 10,000 bootstrap resamples (seed 19, so the same record gives the same
  interval). The edge rule: a setup shows an edge only with at least 30 closed positions and
  the whole interval above 0R. Fewer positions, or an interval that reaches 0, and no edge is
  shown. Practice positions never count toward an edge: they are tagged practice and kept
  out of the scorecard.

## Practice

A replay of a past session from your own recorded bars, practice only. Nothing is sent
anywhere: practice fills are journal rows about the replay.

- Days: `GET /replay/<symbol>` lists the past days your tape can replay: New York sessions
  with every 5-minute bar (a half day counts), or full UTC days for crypto. Today never
  replays, and neither does a day with a gap.
- The replay: `GET /replay/<symbol>/<day>?until=10:15&interval=5m` (`1m` or `5m`; `until`
  is New York time for US names, UTC for crypto, the open when left out) serves that day's
  bars closed by `until` and, once its 15 minutes have closed, the opening range. It reads
  through `bars_until` with `until` as the cut, so nothing after `until` leaves the core:
  not a later bar, not the day's high or low, not how many bars the day has. The core
  remembers how far each day has been watched: every replay of a day journals its `until`
  when it is further than before, in any session.
- Start a session (`POST /practice {symbol, day, interval?, setup?, note?}`), then journal
  fills on it (`POST /practice/<session>/fill {kind: entry|exit, side: LONG|SHORT, qty,
  at: "10:15", stop, target?}`). `at` is a bar close on the replay, and the price is that
  bar's close: you never type a price. An entry needs a stop below it (above for a SHORT);
  an exit can't be more than is open. The replay clock only moves forward: a fill's `at`
  is never earlier than how far its day has been watched (the furthest `until` served or
  `at` filled, in any session), so a day watched to the end can't be practised again from
  earlier. A fill's `at` counts as watched even when the fill is refused.
- A correction (`POST /practice/fill/<id>/correct {qty, at, stop?, target?}`) is a new row
  pointing at the first, on the same clock; the newest row counts. Rows are never updated or
  deleted.
- Positions and R are derived as for your real fills: 1R is the distance from the average
  entry to the first entry's stop. `GET /practice` lists sessions with their fills,
  positions and R, and how far each one's day has been watched (`seen`). The Me tab's
  Practice line shows n, and from n 30 the win rate and mean R.
- In the app, Practice (⌘9, Ctrl+9 on Windows; Health moves to ⌘0) lists your sessions and
  starts or resumes one; Resume, and a new session on a day already watched, open where
  that day was watched to. Next bar (→) and Next 5 bars (⇧→) move the replay clock forward;
  Practice entry and Practice exit go at the latest bar's close. It shows the open position
  with its R at that close, and the session's closed positions.

What it does not do: it touches no plan, real fill or position; the risk checks (daily loss,
entries a day, pdt), the scorecard, calibration, alerts and Telegram never see it. A replay
is your tape, not the market's full record, and a fill at a bar's close ignores spread and
slippage.

## Bar conventions

A bar is stamped with its start: the 10:10 five-minute bar holds prints from 10:10:00 up
to 10:15:00 and closes at 10:15. Each bar carries `start` (UTC and New York), `o h l c`,
`v` (summed print sizes, or empty when the feed has none), `n` (prints), `asof` (its
close time), `src` (the tape source) and `ref` (its last tape record).

## No lookahead

Every desk tool reads intraday bars through one function, `bars_until(data, symbol,
interval, until)` (or `sessions(...)`, which calls it). It returns only bars that had
closed by `until`, built only from ticks with `source_ts <= until` and
`received_ts <= until`. The bar still forming at `until` is left out, never returned
partial. A print stamped inside a closed bar but received later can still change that
bar at a later `until`: that is the tape as it was known at each moment.

`core/tests/test_intraday.py` proves it: it builds a synthetic tape with late prints,
cuts it at many points, and checks that ticks after the cut never change the result. It
also checks that the proof fails when the guard is removed.

## No Yahoo

No Yahoo data and no yfinance, anywhere: Yahoo's terms ban collection, and CI checks for
it (`core/tests/test_guards.py`). Bars come only from your own tape.

## The outside judge (local only)

Upstream's TSLA example (19 Oct 2026: opening range 354.47 to 362.18, the 10:10 bar
closing at 364.18) is reproduced by `test_upstream_tsla_opening_range_matches_to_the_cent`.
Its fixture is Yahoo-derived market data, so it is never copied into this repository:
the test reads it from a local checkout of upstream and skips everywhere else, CI included.

    git clone https://github.com/Jakeschincariol/day-trader-skill /path/to/upstream
    PH_UPSTREAM_DIR=/path/to/upstream uv run pytest tests/test_intraday.py tests/test_desk_parity.py

`tests/test_desk_parity.py` imports upstream's exit, size and risk scripts and compares:
the reel (stop 358.32, target 370.04, 8 units), the 1.5 x ATR stop at the 10:10 entry on
their TSLA day (359.35), a seeded grid of 3,000 long cases to the cent, and risk scenarios
that must go red on the same rules. It also runs upstream's entry timer on their TSLA day
against `triggers.evaluate`: the opening-range trigger at 10:15 at 364.18, `min_volume_x`
moving it to 10:35, levels, a 30-minute range and the configured window.
The Time Machine is compared the same way: their fixture through their own parse into
`timemachine.simulate` and `history_replay` gives their reel to the last digit (target first
29.38%, stop first 25.48%, neither 45.14%; history 59 sessions, 33 fired, 13 target, 15 stop,
5 neither, average R -0.062), and the same bars written into a scratch tape and read back
through `intraday` give the same pool.
