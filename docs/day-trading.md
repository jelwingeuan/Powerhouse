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
| Exit, size and risk | Checks the exit and size you wrote against your rules. | | planned |
| Triggers | Alerts when a level in your plan is crossed on the intraday bars. | | planned |
| Time Machine | Replays a past session bar by bar, as it was known then. | | planned |
| Calibration | Checks stated probabilities against what happened. | | planned |
| Practice | Paper practice on replayed sessions. | | planned |
| Scanner | Finds watchlist names that match your setup. | | planned |
| Filings | Intraday SEC filings for your names. | | planned |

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
    PH_UPSTREAM_DIR=/path/to/upstream uv run pytest tests/test_intraday.py
