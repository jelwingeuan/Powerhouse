"""What Today showed, saved once a minute (shown.py), and its nightly zip."""

import asyncio
import gzip
import itertools
import json
import threading
from datetime import UTC, date, datetime, timedelta

import aiohttp
import pytest
import test_analysis
import test_render

from powerhouse import __main__ as core
from powerhouse import __version__, analysis, api, render, shown
from powerhouse.journal import Journal

NOW = datetime(2026, 12, 1, 14, 42, 7, tzinfo=UTC)  # Tuesday 09:42 in New York
DAY = "2026-12-01"
LEFT_OUT = {"setup", "flyout", "tray", "disclaimer"}


class Clock(datetime):
    at = NOW

    @classmethod
    def now(cls, tz=None):
        return cls.at.astimezone(tz)


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    """The API's own clock, moved by hand, and its once-a-second loop run 100 times faster."""
    monkeypatch.setattr(Clock, "at", NOW)
    monkeypatch.setattr(api, "datetime", Clock)
    monkeypatch.setattr(api, "PUSH_S", 0.01)


def folder(data):
    return data / "state" / "shown"


def lines(data, day=DAY) -> list[dict]:
    path = folder(data) / f"{day}.jsonl"
    raw = path.read_bytes() if path.exists() else b""
    return [json.loads(x) for x in raw[:raw.rfind(b"\n") + 1].splitlines()]  # whole ones


def played(raw: bytes) -> list[dict]:
    """A day read back on its own, as a player would: the charts are the last ones at or above
    the line, and a line cut short is skipped."""
    charts, out = None, []
    for x in raw.splitlines():
        try:
            line = json.loads(x)
        except ValueError:
            continue
        if "posture" in line:
            charts = line["posture"].setdefault("charts", charts)
        out.append(line)
    return out


async def until(cond, timeout=5):
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.005)


def serve(data, go):
    """Runs go(s, url, token) against a started API."""
    async def main():
        runner = await api.start(data, port=0)
        try:
            url = f"http://127.0.0.1:{runner.addresses[0][1]}"
            async with aiohttp.ClientSession() as s:
                return await go(s, url, (data / "state" / "app.token").read_text())
        finally:
            await runner.cleanup()

    return asyncio.run(main())


def counted(monkeypatch, extra=()):
    """render.today, counted: each model it returns has its own number in "render"."""
    real, n = render.today, itertools.count(1)
    made = []

    def today(*args):
        model = real(*args) | {"render": next(n)} | dict(extra)
        made.append(model["render"])
        return model

    monkeypatch.setattr(render, "today", today)
    return made


def model(**more) -> dict:
    return {"as_of": NOW.isoformat(), "mode": {"label": "RUN"}, "setup": {}, "flyout": {},
            "tray": {}, "disclaimer": render.NOT_ADVICE, **more}


def answer(*charts, **more) -> dict:
    return {"view": "posture", "as_of": NOW.isoformat(), "charts": list(charts), **more}


# --- the line ---------------------------------------------------------------------------------


def test_with_no_app_open_each_minute_gives_one_line_and_costs_one_render(tmp_path, monkeypatch):
    made = counted(monkeypatch)

    async def go(s, url, token):
        for k in range(3):
            await until(lambda k=k: len(lines(tmp_path)) == k + 1)
            for _ in range(4):  # more seconds of the same minute add nothing
                Clock.at += timedelta(seconds=10)
                await asyncio.sleep(0.05)
            assert len(lines(tmp_path)) == k + 1 == len(made)
            Clock.at = Clock.at.replace(second=7) + timedelta(minutes=1)

    serve(tmp_path, go)
    got = lines(tmp_path)
    assert [x["today"]["as_of"][11:16] for x in got] == ["14:42", "14:43", "14:44"]
    assert [x["open"] for x in got] == [False] * 3 and {x["v"] for x in got} == {__version__}
    assert set(got[0]) == {"v", "open", "today", "posture"}
    assert LEFT_OUT & set(got[0]["today"]) == set()


def test_with_an_app_connected_the_line_is_the_very_model_it_was_sent(tmp_path, monkeypatch):
    test_render.regular(tmp_path)
    made = counted(monkeypatch)
    sent = {}

    async def go(s, url, token):
        async with s.ws_connect(f"{url}/ws", protocols=(token,)) as ws:
            async def listen():
                async for msg in ws:
                    got = json.loads(msg.data)
                    sent[got["render"]] = got

            listening = asyncio.create_task(listen())
            await until(lambda: sent and lines(tmp_path))  # the first minute is saved, so it isn't counted below
            for _ in range(3):
                n = len(lines(tmp_path))
                Clock.at += timedelta(minutes=1)
                await until(lambda n=n: len(lines(tmp_path)) > n)
                Clock.at += timedelta(seconds=1)
                await asyncio.sleep(0.05)
            listening.cancel()

    serve(tmp_path, go)
    got = [x for x in lines(tmp_path) if x["open"]]
    minutes = [x["today"]["as_of"][:16] for x in got]
    assert len(minutes) >= 3 and len(set(minutes)) == len(minutes) < len(made)
    for x in got:
        # The same render, by its number: none was made for the record alone.
        assert x["today"] == {k: v for k, v in sent[x["today"]["render"]].items()
                              if k not in LEFT_OUT}
        assert set(sent[x["today"]["render"]]) - set(x["today"]) == LEFT_OUT


def test_the_market_chart_at_any_minute_can_be_put_back_together_from_the_file(
        tmp_path, monkeypatch):
    test_analysis.regular(tmp_path)
    answers, computed = [], []
    real = analysis.VIEWS["posture"]
    monkeypatch.setitem(analysis.VIEWS, "posture",
                        lambda *a: computed.append(1) or real(*a))

    async def minutes(s, url, token, n, change=None):
        for k in range(n):
            if k == change:  # a second call this session: other charts
                Journal(tmp_path, now=lambda: Clock.at).record_call(
                    "posture", "SPY", "cash priority", "5 of 5 inputs · by your posture rule"
                    " · ceiling 20% · band 20", [], [], feed_flags={})
            have = len(lines(tmp_path))
            Clock.at += timedelta(minutes=1)
            await until(lambda have=have: len(lines(tmp_path)) > have)
            async with s.get(f"{url}/analysis/posture",
                             headers={"Authorization": f"Bearer {token}"}) as r:
                answers.append(await r.json())

    async def first(s, url, token):
        await until(lambda: lines(tmp_path))
        await minutes(s, url, token, 4, change=2)

    async def again(s, url, token):
        await until(lambda: len(lines(tmp_path)) > before)
        await minutes(s, url, token, 2)

    serve(tmp_path, first)
    Clock.at += timedelta(seconds=20)  # stopped and started: the file goes on
    before = len(lines(tmp_path))
    serve(tmp_path, again)
    got = lines(tmp_path)
    full = played((folder(tmp_path) / f"{DAY}.jsonl").read_bytes())
    by_minute = {x["posture"]["as_of"]: x["posture"] for x in full}
    assert len(answers) == 6 and all(by_minute[a["as_of"]] == a for a in answers)
    # The charts are written when they change, on the file's first line and after a start.
    with_charts = [k for k, x in enumerate(got) if "charts" in x["posture"]]
    assert with_charts == [0, 3, before]
    assert got[1]["posture"]["sources"] and got[1]["posture"]["as_of"] != got[2]["posture"][
        "as_of"]  # the rest is in every line


def test_a_posture_that_cannot_be_answered_costs_only_itself(tmp_path, monkeypatch, caplog):
    test_analysis.quiet(tmp_path)
    real = analysis.VIEWS["posture"]
    monkeypatch.setitem(analysis.VIEWS, "posture", lambda *a: 1 / 0)

    async def go(s, url, token):
        await until(lambda: len(lines(tmp_path)) == 1)
        monkeypatch.setitem(analysis.VIEWS, "posture", real)
        Clock.at += timedelta(minutes=1)
        await until(lambda: len(lines(tmp_path)) == 2)

    serve(tmp_path, go)
    a, b = lines(tmp_path)
    assert "posture" not in a and a["today"]["mode"]["label"] == "RUN"
    assert b["posture"]["charts"]  # the first ones in this file
    assert "ZeroDivisionError" in caplog.text


# --- trouble ----------------------------------------------------------------------------------


def pushes(tmp_path, after=lambda: None):
    """The minutes an app was sent while the clock ran three of them."""
    got = []

    async def go(s, url, token):
        async with s.ws_connect(f"{url}/ws", protocols=(token,)) as ws:
            for _ in range(3):
                Clock.at += timedelta(minutes=1)
                want = Clock.at.isoformat(timespec="seconds")
                async with asyncio.timeout(2):
                    while (await ws.receive_json())["as_of"] != want:
                        pass
                got.append(want)
            after()

    serve(tmp_path, go)
    return got


def test_a_failing_write_is_logged_and_no_push_misses_it(tmp_path, caplog):
    (tmp_path / "state").mkdir()
    folder(tmp_path).write_text("a file where the folder should be")
    assert len(pushes(tmp_path)) == 3
    assert "Today not saved" in caplog.text


def test_a_write_that_hangs_holds_up_no_push_and_lets_nothing_later_in(tmp_path, monkeypatch):
    go_on, real = threading.Event(), shown.Shown.save

    def slow(self, *args):
        go_on.wait(10)
        real(self, *args)

    def later():  # a call made while the lines still wait for the disk
        Journal(tmp_path, now=lambda: Clock.at).record_call(
            "posture", "SPY", "cash priority", "5 of 5 inputs · by your posture rule"
            " · ceiling 20% · band 20", [], [], feed_flags={})
        go_on.set()

    monkeypatch.setattr(shown.Shown, "save", slow)

    # Every push comes first; the API's stop then waits until what is due is on disk, in order.
    sent = pushes(tmp_path, after=later)
    got = lines(tmp_path)[-3:]
    assert [x["today"]["as_of"] for x in got] == sent
    assert [x["posture"]["as_of"][:16] for x in got] == [at[:16] for at in sent]
    assert "cash priority" not in json.dumps(got[:2])  # the third was still being read


def test_an_app_that_stopped_reading_holds_up_no_minute(tmp_path, monkeypatch):
    made, sent = counted(monkeypatch), []

    class Hung:  # its socket is full: a send never comes back
        async def send_str(self, text):
            sent.append(text)
            await asyncio.Event().wait()

        async def close(self, **kw):
            pass

    async def main():
        runner = await api.start(tmp_path, port=0)
        try:
            runner.app[api.CLIENTS].add(Hung())
            for k in range(3):
                await until(lambda k=k: len(lines(tmp_path)) == k + 1)
                Clock.at += timedelta(minutes=1)
        finally:
            await runner.cleanup()

    asyncio.run(main())
    assert [x["open"] for x in lines(tmp_path)[:3]] == [True] * 3
    assert len(sent) == 1 and len(made) <= 4  # nothing piles up for it, and no render is wasted


def test_a_failed_render_is_tried_again_within_the_minute(tmp_path, monkeypatch, caplog):
    real, failed = render.today, []

    def today(*args):
        if len(failed) < 2:
            failed.append(1)
            raise OSError("feeds.json is being replaced")
        return real(*args)

    monkeypatch.setattr(render, "today", today)

    async def go(s, url, token):
        await until(lambda: len(lines(tmp_path)) == 1)

    serve(tmp_path, go)
    assert len(failed) == 2 and "render failed" in caplog.text


@pytest.mark.parametrize("tail", [b'{"v": "1.4.1", "open": fal', b'{"v": 1}', b"\x00\x00\x00"])
def test_the_line_after_half_a_line_starts_on_its_own(tmp_path, tail):
    s = shown.Shown(tmp_path)
    s.save(NOW, False, model(n=1), answer("a"))
    path = folder(tmp_path) / f"{DAY}.jsonl"
    whole = path.read_bytes()
    path.write_bytes(whole + tail)
    s = shown.Shown(tmp_path)  # the start after the crash
    s.save(NOW + timedelta(minutes=1), False, model(n=2), answer("a"))
    s.save(NOW + timedelta(minutes=2), False, model(n=3), answer("a"))
    raw = path.read_bytes()
    assert raw.startswith(whole + tail + b"\n{") and raw.endswith(b"}\n")
    got = [x for x in played(raw) if "today" in x]
    assert [x["today"]["n"] for x in got] == [1, 2, 3]
    assert [x["posture"]["charts"] for x in got] == [["a"]] * 3


def test_text_that_is_not_valid_unicode_costs_no_minute(tmp_path):
    shown.Shown(tmp_path).save(NOW, False, model(n="\ud800 · 香港"), answer("a"))
    assert lines(tmp_path)[0]["today"]["n"] == "\ud800 · 香港"


# --- days -------------------------------------------------------------------------------------


@pytest.mark.parametrize("last, day", [
    ("2026-12-02T04:59:00+00:00", "2026-12-01"),
    ("2026-03-08T04:59:00+00:00", "2026-03-07"),  # the clocks go forward on 8 March: 23 hours
    ("2026-03-09T03:59:00+00:00", "2026-03-08"),
    ("2026-11-01T03:59:00+00:00", "2026-10-31"),  # and back on 1 November: 25 hours
    ("2026-11-02T04:59:00+00:00", "2026-11-01"),
])
def test_a_file_is_a_new_york_day_and_reads_on_its_own(tmp_path, last, day):
    s, last = shown.Shown(tmp_path), datetime.fromisoformat(last)
    for k in range(-1, 2):
        s.save(last + timedelta(minutes=k), False, model(n=k), answer("a"))
    after = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    assert [x["today"]["n"] for x in lines(tmp_path, day)] == [-1, 0]
    assert ["charts" in x["posture"] for x in lines(tmp_path, day)] == [True, False]
    assert [x["posture"].get("charts") for x in lines(tmp_path, after)] == [["a"]]


def test_the_hour_that_comes_twice_is_saved_twice(tmp_path):
    s = shown.Shown(tmp_path)
    for at in ("2026-11-01T05:30:00+00:00", "2026-11-01T06:30:00+00:00"):  # both 01:30
        s.save(datetime.fromisoformat(at), False, model(n=at), None)
    assert len(lines(tmp_path, "2026-11-01")) == 2


def test_a_file_the_owner_deleted_or_a_clock_set_back_still_reads_on_its_own(tmp_path):
    s, path = shown.Shown(tmp_path), folder(tmp_path) / f"{DAY}.jsonl"
    s.save(NOW, False, model(n=1), answer("a"))
    path.unlink()
    s.save(NOW + timedelta(minutes=1), False, model(n=2), None)
    s.save(NOW + timedelta(minutes=2), False, model(n=3), answer("a"))
    assert [x["posture"]["charts"] for x in lines(tmp_path) if "posture" in x] == [["a"]]
    s.save(NOW + timedelta(days=1), False, model(n=4), answer("b"))  # the clock ran ahead
    s.save(NOW + timedelta(minutes=3), False, model(n=5), answer("b"))  # and was set back
    assert played(path.read_bytes())[-1]["posture"]["charts"] == ["b"]


# --- the nightly zip --------------------------------------------------------------------------


def write(data, day, *names) -> bytes:
    raw = b"".join(json.dumps({"n": n}).encode() + b"\n" for n in names)
    folder(data).mkdir(parents=True, exist_ok=True)
    (folder(data) / f"{day}.jsonl").write_bytes(raw)
    return raw


def zipped(data, day) -> bytes:
    return gzip.decompress((folder(data) / f"{day}.jsonl.gz").read_bytes())


def test_closed_days_are_zipped_whole_and_today_is_left(tmp_path):
    a, b = write(tmp_path, "2026-11-29", 1, 2), write(tmp_path, "2026-11-30", 3)
    write(tmp_path, DAY, 4)
    shown.zip_days(tmp_path, date(2026, 12, 1))
    assert sorted(p.name for p in folder(tmp_path).iterdir()) == [
        "2026-11-29.jsonl.gz", "2026-11-30.jsonl.gz", "2026-12-01.jsonl"]
    assert (zipped(tmp_path, "2026-11-29"), zipped(tmp_path, "2026-11-30")) == (a, b)
    shown.zip_days(tmp_path, date(2026, 12, 1))  # again: nothing to do
    assert zipped(tmp_path, "2026-11-29") == a


def test_a_day_already_zipped_keeps_every_line_once(tmp_path, monkeypatch):
    raw = write(tmp_path, "2026-11-30", 1, 2)
    unlink = type(tmp_path).unlink
    monkeypatch.setattr(type(tmp_path), "unlink", lambda p, **kw: 1 / 0
                        if p.suffix == ".jsonl" else unlink(p, **kw))
    shown.zip_days(tmp_path, date(2026, 12, 1))  # stopped between the two steps
    monkeypatch.undo()
    assert zipped(tmp_path, "2026-11-30") == raw == (
        folder(tmp_path) / "2026-11-30.jsonl").read_bytes()
    shown.zip_days(tmp_path, date(2026, 12, 1))
    assert zipped(tmp_path, "2026-11-30") == raw
    more = write(tmp_path, "2026-11-30", 3, 4)  # the clock was set back: the day went on
    shown.zip_days(tmp_path, date(2026, 12, 1))
    assert zipped(tmp_path, "2026-11-30") == raw + more
    assert not (folder(tmp_path) / "2026-11-30.jsonl").exists()


def test_half_a_last_line_in_a_zipped_day_swallows_nothing_added_later(tmp_path):
    write(tmp_path, "2026-11-30", 1)
    with open(folder(tmp_path) / "2026-11-30.jsonl", "ab") as f:
        f.write(b'{"n": ')
    shown.zip_days(tmp_path, date(2026, 12, 1))
    write(tmp_path, "2026-11-30", 2)
    shown.zip_days(tmp_path, date(2026, 12, 1))
    assert zipped(tmp_path, "2026-11-30").splitlines() == [b'{"n": 1}', b'{"n": ', b'{"n": 2}']


def test_a_line_saved_while_its_day_is_being_zipped_is_not_lost(tmp_path, monkeypatch):
    s, squeeze, late = shown.Shown(tmp_path), gzip.compress, []
    s.save(NOW, False, model(n=1), None)

    def compress(data):  # midnight: the last minute is saved now
        late.append(threading.Thread(target=s.save, args=(
            NOW + timedelta(minutes=1), False, model(n=2), None)))
        late[0].start()
        late[0].join(0.2)
        return squeeze(data)

    monkeypatch.setattr(gzip, "compress", compress)
    shown.zip_days(tmp_path, date(2026, 12, 2))
    late[0].join(5)
    monkeypatch.undo()
    shown.zip_days(tmp_path, date(2026, 12, 2))
    assert [x["today"]["n"] for x in played(zipped(tmp_path, DAY))] == [1, 2]


def test_one_day_that_cannot_be_zipped_is_kept_and_the_next_still_is(tmp_path, caplog):
    raw = write(tmp_path, "2026-11-29", 1)
    (folder(tmp_path) / "2026-11-29.jsonl.gz").write_bytes(b"not a zip")
    ok = write(tmp_path, "2026-11-30", 2)
    shown.zip_days(tmp_path, date(2026, 12, 1))
    assert (folder(tmp_path) / "2026-11-29.jsonl").read_bytes() == raw
    assert (folder(tmp_path) / "2026-11-29.jsonl.gz").read_bytes() == b"not a zip"
    assert zipped(tmp_path, "2026-11-30") == ok and "2026-11-29" in caplog.text
    assert not list(folder(tmp_path).glob("*.tmp"))


def test_the_nightly_job_closes_new_york_days_and_no_failure_stops_the_rest(
        tmp_path, monkeypatch):
    class Evening(datetime):  # 00:30 UTC on 2 December is still 1 December in New York
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 2, 0, 30, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(core, "datetime", Evening)
    done = []
    monkeypatch.setattr(core, "compact_closed_days", lambda *a: done.append("tape") or [])
    monkeypatch.setattr(core.skills, "prune_runs", lambda *a: done.append("runs") or 0)
    write(tmp_path, "2026-11-30", 1)
    write(tmp_path, DAY, 2)
    asyncio.run(core._compact(tmp_path, date(2026, 12, 2)))
    names = ["2026-11-30.jsonl.gz", "2026-12-01.jsonl"]
    assert sorted(p.name for p in folder(tmp_path).iterdir()) == names
    assert done == ["tape", "runs"]
    # A tape that can't be compacted doesn't stop the zip, and the other way round.
    monkeypatch.setattr(core, "compact_closed_days", lambda *a: 1 / 0)
    write(tmp_path, "2026-11-29", 3)
    asyncio.run(core._compact(tmp_path, date(2026, 12, 2)))
    assert zipped(tmp_path, "2026-11-29")
    monkeypatch.setattr(core, "compact_closed_days", lambda *a: done.append("tape") or [])
    monkeypatch.setattr(core.shown, "zip_days", lambda *a: 1 / 0)
    asyncio.run(core._compact(tmp_path, date(2026, 12, 2)))
    assert done == ["tape", "runs"] * 2
