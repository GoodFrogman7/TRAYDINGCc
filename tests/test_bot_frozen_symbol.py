"""A contract that stopped trading but whose candles the venue still serves.

Seen on 2026-12-04: Kraken Futures answers for the delisted PF_TONUSD with one candle per hour, all four
prices 1.596 and volume 0, since its last trade on 2026-06-29T12:00Z (seven delisted contracts checked that
day all look like this). Those candles must never reach the books as live prices: a position would be
marked at a dead price and its stop could never trigger.

They do not, because `download.build_symbol` ends every frame at the last bar that TRADED, so a silent tail
arrives as a gap whether the venue sends nothing or sends flat candles. These tests pin that through the
real source class (`feed.KrakenSource` -> `KrakenFutures` -> HTTP), and pin that the `delisted` close lands
on the same bar however late the bot ticks.

Not covered here, and written down in docs/BOT_SPEC.md under "Known limits of the silent-symbol rules": an
hour without a trade INSIDE a live contract's history is an ordinary bar (the research-data convention).
"""
from __future__ import annotations

import pandas as pd
import pytest

from desk.bot import feed as F
from desk.bot import paper
from desk.data import store
from test_bot_fakes import (ALTS, BTC, ETH, HOUR, PARAMS, SYMBOLS, FakeSource, FakeVenue, World,  # noqa: F401
                            make_frames, no_network, read_jsonl, world)

pytestmark = pytest.mark.usefixtures("no_network")
MODEL = {"pooled_a": 0.0, "pooled_k": 1.0 / 24.0, "per_symbol": {}}
PRICES = ["open", "high", "low", "close", "mark_close", "spot_close"]
K0 = 2000


def frozen(frame: pd.DataFrame, last_trade: pd.Timestamp) -> pd.DataFrame:
    """`frame` as the venue serves it once trading stopped after `last_trade`: a candle every hour, every
    price equal to the last traded close, volume 0."""
    f = frame.copy()
    dead = f.index > last_trade
    f.loc[dead, PRICES] = float(f.loc[last_trade, "close"])
    f.loc[dead, "volume"] = 0.0
    return f


def quiet_hours(frame: pd.DataFrame, rows: tuple[int, ...]) -> pd.DataFrame:
    """A live contract in which nobody traded during a few hours: the same flat, zero-volume candle."""
    f = frame.copy()
    for j in rows:
        f.iloc[j, f.columns.get_indexer(PRICES)] = float(f["close"].iloc[j - 1])
        f.iloc[j, f.columns.get_loc("volume")] = 0.0
    return f


# ------------------------------------------------------------------ the feed
def test_the_flat_candles_after_the_last_trade_never_reach_the_books_as_bars(world, monkeypatch):
    frames = make_frames(n=220)
    i = frames[BTC].index
    dead = ALTS[0]
    served = {BTC: frames[BTC], dead: frozen(frames[dead], i[100])}
    FakeVenue(served).install(monkeypatch)
    assert (served[dead].loc[i[101]:, "volume"] == 0).all() and len(served[dead]) == len(i)   # the venue answers
    last = served[dead].loc[i[100], "close"]
    for gap in (1, 5, 71, 72, 73, 110):
        t_last = i[100 + gap]
        got = F.fetch(F.KrakenSource(), [BTC, dead], i[10], t_last + HOUR, workers=1)
        assert not got.errors
        assert got.frames[dead].index[-1] == i[100], "a candle nobody traded reached the bot as a bar"
        assert (got.frames[dead]["volume"].iloc[-1] > 0) and got.frames[BTC].index[-1] == t_last
        data, gaps, bad = F.prepare(got.frames, t_last, 72, MODEL)
        assert gaps == {dead: gap} and bad == {}
        d, a = data[dead], F.build_base(data, t_last).arrays[dead]
        carried = min(gap, 71)                  # silent hours 1..71 are missing bars at the last traded close
        assert d.index[-1] == i[100 + carried] and d["bar_missing"].iloc[-carried:].all()
        assert not d["bar_missing"].iloc[:-carried].any() and (d["close"].iloc[-carried:] == last).all()
        assert not a["tradable"][-gap:].any()                    # no entry on any hour after the last trade
        assert a["valid"][-gap:][:carried].all()                 # position kept while the bar is only missing ...
        assert not a["valid"][-gap:][carried:].any()             # ... and closed by the engine from silent hour 72


def test_an_hour_without_a_trade_inside_a_live_history_stays_an_ordinary_bar(world, monkeypatch):
    """The research-data convention, pinned so that a change to it is deliberate (see the module docstring)."""
    frames = make_frames(n=220)
    i = frames[BTC].index
    quiet = ALTS[1]
    FakeVenue({BTC: frames[BTC], quiet: quiet_hours(frames[quiet], (60, 90, 91))}).install(monkeypatch)
    got = F.fetch(F.KrakenSource(), [BTC, quiet], i[10], i[200] + HOUR, workers=1)
    data, gaps, bad = F.prepare(got.frames, i[200], 72, MODEL)
    q = data[quiet]
    assert gaps == {} and bad == {} and q.index[-1] == i[200]
    assert not q["bar_missing"].any() and int((q["volume"] == 0).sum()) == 3
    a = F.build_base(data, i[200]).arrays[quiet]
    assert a["valid"].all() and a["tradable"][[50, 80, 81]].all()          # rows 60, 90, 91 of the history


# ------------------------------------------------------------------ whole ticks
def test_a_held_symbol_whose_candles_go_flat_is_kept_then_closed_as_delisted(tmp_path, monkeypatch):
    """The whole tick with the real source: the flat-candle shape ends exactly like the no-candle shape in
    test_bot_tick.test_a_held_symbol_that_stops_printing_bars_is_kept_then_closed_as_delisted, and one late
    catch-up tick books the same trade on the same bar as hourly ticks."""
    monkeypatch.setattr(store, "DATA", tmp_path / "hourly" / "data")
    try:
        worlds = {}
        for name in ("hourly", "late"):
            (tmp_path / name).mkdir()
            w = World(tmp_path / name, window=60)
            w.write_universe(["2026-07"], members=list(SYMBOLS))
            w.write_config(champion={"strategy": "desk.strategies.ref_donchian", "params": PARAMS},
                           feed={"delist_after_bars": 3})
            worlds[name] = w
        store.universe.cache_clear()
        venue = FakeVenue(make_frames(n=400))
        venue.install(monkeypatch)

        def tick(w: World, k: int) -> dict:
            now = w.bar(k) + HOUR + pd.Timedelta(minutes=7)
            venue.server_time = now.strftime("%Y-%m-%dT%H:%M:%S.000Z")
            return paper.tick(w.config, w.state, now=now)            # no source given: the real one

        w, k = worlds["hourly"], 100
        while True:
            assert tick(w, k)["ok"] and tick(worlds["late"], k)["ok"] and k < 330, "the fake strategy never held an alt"
            held = [s for s in w.book()["engine"]["positions"] if s in ALTS]
            if held:
                break
            k += 1
        sym = held[0]
        last = float(venue.frames[sym].loc[w.bar(k), "close"])
        venue.frames[sym] = frozen(venue.frames[sym], w.bar(k))      # from now on: flat candles, volume 0

        hb = tick(w, k + 1)                                          # the first silent hour is waited for
        assert hb["ok"] and hb["feed"]["usable"] and not hb["feed"]["frozen"]
        assert hb["books"]["champion"]["status"] == "idle" and hb["books"]["champion"]["lag_bars"] == 1
        assert [a["symbol"] for a in w.alerts("feed_late")] == [sym] and not w.alerts("bar_missing")
        hb = tick(w, k + 2)                                          # still silent: two missing bars, position kept
        assert hb["books"]["champion"]["lag_bars"] == 0
        pos = w.book()["engine"]["positions"]
        assert sym in pos and pos[sym]["last_price"] == pytest.approx(last)
        gaps = [a for a in w.alerts("bar_missing") if a["symbol"] == sym]
        assert [a["detail"]["hours"] for a in gaps] == [2] and gaps[0]["level"] == "warn"
        tick(w, k + 3)                                               # delist_after_bars silent hours: closed
        assert sym not in w.book()["engine"]["positions"]
        trade = [t for t in read_jsonl(w.state / "ledger_champion.jsonl") if t["symbol"] == sym][-1]
        assert trade["reason"] == "delisted" and trade["exit_time"] == w.bar(k + 3).isoformat()
        assert [a["symbol"] for a in w.alerts("symbol_delisted")] == [sym]
        for kk in (k + 4, k + 5, k + 6):                             # the dead symbol does not stop later ticks
            hb = tick(w, kk)
            assert hb["feed"]["usable"] and hb["books"]["champion"]["lag_bars"] == 0
        assert sym not in w.book()["engine"]["positions"] and sym not in w.book()["engine"]["orders"]

        late = worlds["late"]                                        # the same market, ticked once, six hours late
        hb = tick(late, k + 6)
        assert hb["ok"] and hb["books"]["champion"]["lag_bars"] == 0
        assert [a["symbol"] for a in late.alerts("symbol_delisted")] == [sym]
        # the dead symbol's trades and decisions are the same to the bar and the cent. (Whole books are compared in
        # the next test: with this 60-bar window a later tick gives ref_donchian a slightly different ATR.)
        got, want = books(late), books(w)
        assert [t for t in got["ledger"] if t["symbol"] == sym] == [t for t in want["ledger"] if t["symbol"] == sym]
        assert [d for d in got["decisions"] if d[1] == sym] == [d for d in want["decisions"] if d[1] == sym]
        assert got["state"]["positions"] == want["state"]["positions"]
    finally:
        store.universe.cache_clear()


def books(w: World, name: str = "champion") -> dict:
    """What a book did, without the columns that say WHEN the bot ran: for comparing two tick schedules."""
    def rnd(v):
        return round(v, 6) if isinstance(v, float) else v
    ledger = [{k: rnd(v) for k, v in t.items() if k != "tick_utc"} for t in read_jsonl(w.state / f"ledger_{name}.jsonl")]
    decisions = [(d["time"], d["symbol"], d["event"]) for d in read_jsonl(w.state / f"decisions_{name}.jsonl")]
    st = w.book(name)["engine"]
    state = {k: rnd(st[k]) for k in ("equity", "cash", "consec_losses", "halted", "halt_day", "day_start_equity",
                                     "last_time")}
    state["positions"], state["orders"] = sorted(st["positions"]), sorted(st["orders"])
    eq = pd.read_csv(w.state / f"equity_{name}.csv")
    return {"ledger": ledger, "decisions": decisions, "state": state,
            "equity": [(t, round(float(e), 6)) for t, e in zip(eq["time"], eq["equity"])]}


@pytest.mark.parametrize("silent", [5, 80, 200])
def test_a_freeze_gives_the_same_books_hourly_daily_and_in_one_catch_up_tick(tmp_path, monkeypatch, silent):
    """`delist_after_bars` is 72 as shipped. Before 2026-12-04 the close was booked on the first silent bar
    whenever the tick came 72 or more hours late, and a day early on the once-a-day schedule: Guardian
    halts, later trades and final equity then differed from hourly ticks (6 of 14 fake markets)."""
    monkeypatch.setattr(store, "DATA", tmp_path / "hourly" / "data")
    try:
        worlds = {}
        for name in ("hourly", "daily", "once"):
            (tmp_path / name).mkdir()
            worlds[name] = World(tmp_path / name)
        store.universe.cache_clear()
        k = K0
        while True:
            for w in worlds.values():
                assert w.tick(w.bar(k))["ok"]
            held = [s for s in worlds["hourly"].book()["engine"]["positions"] if s in ALTS]
            if held:
                break
            k += 1
            assert k < K0 + 400, "the fake strategy never held an alt"
        sym, end = held[0], k + silent
        for w in worlds.values():
            w.source.last_bar[sym] = w.bar(k)                        # the venue serves nothing newer for it
        for kk in range(k + 1, end + 1):
            worlds["hourly"].tick(worlds["hourly"].bar(kk))
        for kk in list(range(k + 24, end, 24)) + [end]:
            worlds["daily"].tick(worlds["daily"].bar(kk))
        worlds["once"].tick(worlds["once"].bar(end))
        want = books(worlds["hourly"])
        mine = [t for t in want["ledger"] if t["symbol"] == sym]
        if silent >= 72:                 # closed by then: as delisted on the 72nd silent bar, or earlier by its own exit
            assert sym not in want["state"]["positions"]
            assert pd.Timestamp(mine[-1]["exit_time"]) <= worlds["hourly"].bar(k + 72)
            if mine[-1]["reason"] == "delisted":
                assert mine[-1]["exit_time"] == worlds["hourly"].bar(k + 72).isoformat()
        for name in ("daily", "once"):
            got = books(worlds[name])
            for part in ("ledger", "decisions", "state", "equity"):
                assert got[part] == want[part], f"{name} ticks differ from hourly ticks in the {part}"
    finally:
        store.universe.cache_clear()
