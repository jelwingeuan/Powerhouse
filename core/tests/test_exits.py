"""Exit levels, ATR and units in exact cents, and the desk CLI. Synthetic numbers and tape."""

from decimal import Decimal

import pytest

from powerhouse import desk, exits
from powerhouse.render import BANNED
from powerhouse.tape import Tape

OR = {"or_high": 362.18, "or_low": 354.47}


def lv(entry, stop, target="2R", side="LONG", **kw):
    return exits.levels(entry, side, stop, target, **({**OR, **kw}))


def cents(*xs):
    return tuple(Decimal(str(x)) for x in xs)


def test_the_reel_or_mid_stop_and_1r_target():
    p = lv(364.18, "or-mid", "1R")
    assert (p["stop"], p["target"], p["risk"], p["reward_risk"]) == cents(358.32, 370.04, 5.86, "1.00")
    assert p["stop_detail"] == "($362.18 + $354.47) / 2 = $358.325, rounded down"
    assert (p["stop_label"], p["target_label"]) == ("opening-range midpoint", "1R (one times the risk)")
    assert lv(364.18, "or-mid")["target"] == Decimal("375.90")  # 2R


@pytest.mark.parametrize("stop, target, want", [
    ("or-low", "2R", (354.47, 383.60, 9.71)),
    ("price:358.329", "2R", (358.32, 375.90, 5.86)),  # rounds away from the entry
    ("pct:1", "2R", (360.53, 371.48, 3.65)),
    ("or-mid", "price:372", (358.32, 372.00, 5.86)),
])
def test_long_stops_round_down_and_targets_half_up(stop, target, want):
    p = lv(364.18, stop, target)
    assert (p["stop"], p["target"], p["risk"]) == cents(*want)


def test_atr_stop_and_half_up_targets():
    p = lv(364.18, "atr:1.5", atr=3.2181, atr_bars=9)
    assert p["stop"] == Decimal("359.35")  # 364.18 - 4.82715
    assert p["stop_label"] == "1.5 x ATR(9) under the entry"
    assert "fewer than 14 so far" in p["stop_detail"]
    p = exits.levels(100, "LONG", "price:99.01", "1.5R")
    assert p["target"] == Decimal("101.49")  # 100 + 1.485
    assert p["target_label"] == "1.5R (1.5 times the risk)"
    p = lv(364.18, "or-mid", "price:372")
    assert (p["reward_risk"], p["target_label"]) == (Decimal("1.33"), "your price (1.33R)")


@pytest.mark.parametrize("entry, stop, target, side, why", [
    (364.18, "price:364.18", "2R", "LONG", "at or above the entry"),
    (364.18, "price:365", "2R", "LONG", "at or above the entry"),
    (364.18, "or-mid", "price:364", "LONG", "at or below the entry"),
    (364.18, "price:364.01", "2R", "LONG", "too tight to survive the spread"),
    (364.18, "pct:0.04", "2R", "LONG", "too tight to survive the spread"),
    (364.18, "price:364.00", "2R", "LONG", "too tight"),  # 0.18 < 0.05% of 364.18
    (358.00, "or-mid", "2R", "LONG", "a long's stop goes under the entry"),
    (350.00, "price:349", "2R", "SHORT", "a short's stop goes over the entry"),
    (350.00, "or-high", "price:351", "SHORT", "a short's target goes below it"),
    (350.00, "price:350.10", "2R", "SHORT", "too tight"),
    (364.18, "mid-ish", "2R", "LONG", "the stop is or-mid"),
    (364.18, "pct:100", "2R", "LONG", "X under 100"),
    (364.18, "price:0", "2R", "LONG", "above 0"),
    (364.18, "or-mid", "0R", "LONG", "above 0"),
    (364.18, "or-mid", "lots", "LONG", "the target is"),
    (364.18, "atr:1", "2R", "LONG", "needs the session's bars"),
])
def test_refusals_say_why(entry, stop, target, side, why):
    with pytest.raises(ValueError, match=why):
        lv(entry, stop, target, side)


def test_a_bad_opening_range_is_refused():
    with pytest.raises(ValueError, match="opening range"):
        exits.levels(364.18, "LONG", "or-mid", "1R")
    with pytest.raises(ValueError, match="must be above its low"):
        exits.levels(364.18, "LONG", "or-mid", "1R", 354.47, 362.18)
    assert lv(364.18, "price:363.99")["risk"] == Decimal("0.19")  # 0.19 is allowed


def test_a_short_mirrors_the_long_around_the_entry():
    p = lv(350.00, "or-mid", "1R", "SHORT")  # midpoint 358.325 rounds UP, away from the entry
    assert (p["stop"], p["target"], p["risk"]) == cents(358.33, 341.67, 8.33)
    assert lv(350.00, "or-high", "2R", "SHORT")["stop"] == Decimal("362.18")
    assert lv(350.00, "pct:1", "2R", "SHORT")["stop_label"] == "1% over the entry"
    e = Decimal("364.18")
    for stop, target, kw in (("pct:1", "2R", {}), ("pct:0.37", "1.5R", {}),
                             ("atr:1.5", "2R", {"atr": 3.2181, "atr_bars": 9}),
                             ("atr:2", "1.25R", {"atr": 0.77777, "atr_bars": 14})):
        long, short = lv(e, stop, target, **kw), lv(e, stop, target, "SHORT", **kw)
        assert short["stop"] == 2 * e - long["stop"]
        assert short["target"] == 2 * e - long["target"]
        assert (short["risk"], short["reward_risk"]) == (long["risk"], long["reward_risk"])


def bar(h, l, c):
    return {"h": h, "l": l, "c": c}


def test_atr_averages_true_ranges_the_first_bar_without_a_gap():
    bars = [bar(102, 100, 101), bar(101.5, 101, 101.2), bar(106, 104, 105)]
    # 2, then max(0.5, 0.5, 0) = 0.5, then max(2, |106 - 101.2|, |104 - 101.2|) = 4.8
    assert exits.atr(bars) == (pytest.approx((2 + 0.5 + 4.8) / 3), 3)
    many = [bar(101, 100, 100.5)] * 20
    assert exits.atr(many) == (1.0, 14)
    with pytest.raises(ValueError, match="no closed bar"):
        exits.atr([])


RULES = {"budget": 10000, "max_loss_usd": 50, "max_position_pct": 75, "max_order_usd": 4000,
         "cash_buffer_pct": 10}


def test_units_reel_8_units_and_46_88_at_the_stop():
    u = exits.units(364.18, 358.32, RULES)
    assert (u["units"], u["loss_at_stop"], u["limit"], u["reason"]) == (8, Decimal("46.88"),
                                                                       "max loss", None)
    assert [(c["name"], c["units"]) for c in u["caps"]] == [
        ("max loss", 8), ("position cap", 20), ("max order", 10), ("cash", 24)]


@pytest.mark.parametrize("rules, units, limit", [
    ({"max_loss_usd": 500, "budget": 10000, "max_position_pct": 20}, 5, "position cap"),
    ({"max_loss_usd": 500, "max_order_usd": 1000}, 2, "max order"),
    ({"budget": 1000, "cash_buffer_pct": 50}, 1, "cash"),
    ({"budget": 1000}, 2, "cash"),  # no buffer: the whole budget
])
def test_units_the_smallest_cap_binds_and_unset_caps_are_skipped(rules, units, limit):
    u = exits.units(364.18, 358.32, rules)
    assert (u["units"], u["limit"]) == (units, limit)


def test_zero_units_is_a_plain_reason_not_an_exception():
    u = exits.units(364.18, 358.32, {"max_loss_usd": 5})
    assert (u["units"], u["loss_at_stop"]) == (0, 0)
    assert u["reason"] == "one unit risks $5.86 (entry $364.18, stop $358.32), more than your $5.00 max loss"
    u = exits.units(364.18, 358.32, {"budget": 300})
    assert u["reason"] == "one unit costs $364.18, more than your cash limit of $300.00"
    assert "nothing to size against" in exits.units(364.18, 358.32, {})["reason"]
    assert "no risk" in exits.units(100, 100, RULES)["reason"]


def test_units_for_a_short_and_crypto_floor_to_8_decimals():
    u = exits.units(350.00, 358.33, {"max_loss_usd": 50})
    assert (u["units"], u["loss_at_stop"]) == (6, Decimal("49.98"))
    u = exits.units(61000, 58000, {"max_loss_usd": 10}, crypto=True)
    assert u["units"] == Decimal("0.00333333")  # 10 / 3000, floored
    assert u["loss_at_stop"] == Decimal("10.00")


# The CLI ---------------------------------------------------------------------------------

REEL = ["exit", "--symbol", "TSLA", "--entry", "364.18", "--or-high", "362.18", "--or-low",
        "354.47", "--stop", "or-mid", "--target", "1R"]


def run(capsys, argv):
    code = desk.main(argv)
    out = capsys.readouterr().out
    assert out.rstrip().endswith("Analysis and education, not financial advice.")
    assert not BANNED.search(out), out
    return code, out


def test_cli_prints_the_reel_in_plain_words_and_a_snippet(capsys, monkeypatch, tmp_path):
    (tmp_path / "rules.yaml").write_text("desk:\n  max_loss_usd: 50\n")
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    code, out = run(capsys, REEL)
    assert code == 0
    for line in ("Stop    $358.32  opening-range midpoint", "Target  $370.04  1R (one times the risk)",
                 "Risk    $5.86 a unit · reward:risk 1.00",
                 "Units   8 (bound by max loss) · $46.88 at the stop",
                 "- id:\n  symbol: TSLA\n  side: LONG\n  entry: 364.18\n  stop: 358.32\n  target: 370.04"):
        assert line in out
    code, out = run(capsys, REEL[:-4] + ["--stop", "price:365"])
    assert code == 1 and out.startswith("Refused: the stop $365.00 (your price) is at or above")
    for bad in (["--entry", "abc"], ["--entry", "nan"], ["--or-high", "x"]):
        code, out = run(capsys, REEL + bad)
        assert code == 1 and out.startswith("Refused: ") and "is not a number" in out


def tick(tape, ts, price):
    tape.append("finnhub", "trade", "NVDA", ts, {"p": price, "s": "NVDA", "v": 1}, ts)


def test_cli_atr_reads_the_tape_up_to_the_entry_bar_only(capsys, monkeypatch, tmp_path):
    tape = Tape(tmp_path)
    for minute in range(30, 75, 5):  # 09:30 to 10:10 ET: each bar 100 to 101, true range 1
        h, m = divmod(14 * 60 + minute, 60)
        tick(tape, f"2026-11-30T{h:02d}:{m:02d}:01+00:00", 100.0)
        tick(tape, f"2026-11-30T{h:02d}:{m:02d}:02+00:00", 101.0)
    tick(tape, "2026-11-30T15:15:01+00:00", 120.0)  # the 10:15 bar: after the entry
    tick(tape, "2026-11-30T15:15:02+00:00", 90.0)
    tape.close()
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    argv = ["exit", "--symbol", "NVDA", "--entry", "105", "--stop", "atr:1.5", "--at"]
    code, out = run(capsys, argv + ["2026-11-30 10:15"])
    assert code == 0
    assert "Stop    $103.50  1.5 x ATR(9) under the entry (ATR $1 over the 9 bars" in out
    code, out = run(capsys, argv + ["2026-11-30 10:20"])  # now the 10:15 bar has closed
    assert "Stop    $99.15  1.5 x ATR(10)" in out  # (9 x 1 + 30) / 10 = 3.9
    code, out = run(capsys, argv[:-1])
    assert code == 1 and "needs --at" in out
    monkeypatch.delenv("PH_DATA_DIR")
    code, out = run(capsys, argv + ["2026-11-30 10:15"])
    assert code == 1 and "set PH_DATA_DIR" in out
