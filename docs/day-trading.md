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
| Risk checks | With a `desk:` block in `rules.yaml`, the rule check adds max loss, daily loss, entries a day, reward:risk, units, cash and pdt rows to the gates. | Daily loss and entries a day count your other plans' Took It entries, so they know only what you journalled. No entry window yet: it needs the time of an entry, which comes with triggers. | built |
| Triggers | Alerts when a level in your plan is crossed on the intraday bars. | | planned |
| Time Machine | Replays a past session bar by bar, as it was known then. | | planned |
| Calibration | Checks stated probabilities against what happened. | | planned |
| Practice | Paper practice on replayed sessions. | | planned |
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
that must go red on the same rules.
