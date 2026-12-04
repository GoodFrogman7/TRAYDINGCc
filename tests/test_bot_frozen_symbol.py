"""A contract that stopped trading but whose candles the venue still serves.

Seen on 2026-12-04: Kraken Futures answers for the delisted PF_TONUSD with one candle per hour, all four
prices 1.596 and volume 0, since its last trade on 2026-06-29T12:00Z. Those candles must never reach the
books as real bars: a position would be marked at a dead price and its stop could never trigger.

They do not, because `download.build_symbol` ends every frame at the last bar that TRADED. These tests pin
that through the real source class (`feed.KrakenSource` -> `KrakenFutures` -> HTTP), so a change to the
download code cannot quietly open the hole.
"""
from __future__ import annotations

import pandas as pd
import pytest

from desk.bot import feed as F
from desk.bot import paper
from desk.data import store
from test_bot_fakes import (ALTS, BTC, ETH, HOUR, PARAMS, SYMBOLS, FakeVenue, World, make_frames,  # noqa: F401
                            no_network, read_jsonl, world)

pytestmark = pytest.mark.usefixtures("no_network")
MODEL = {"pooled_a": 0.0, "pooled_k": 1.0 / 24.0, "per_symbol": {}}
PRICES = ["open", "high", "low", "close", "mark_close", "spot_close"]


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


def test_flat_zero_volume_candles_never_reach_the_books_as_real_bars(world, monkeypatch):
    frames = make_frames(n=220)
    i = frames[BTC].index
    dead, quiet = ALTS[0], ALTS[1]
    served = {BTC: frames[BTC], dead: frozen(frames[dead], i[100]), quiet: quiet_hours(frames[quiet], (60, 90, 91))}
    FakeVenue(served).install(monkeypatch)
    assert (served[dead].loc[i[101]:, "volume"] == 0).all() and len(served[dead]) == len(i)   # the venue answers
    for gap, delisted in ((1, False), (5, False), (71, False), (72, True), (110, True)):
        t_last = i[100 + gap]
        got = F.fetch(F.KrakenSource(), [BTC, dead, quiet], i[10], t_last + HOUR, workers=1)
        assert not got.errors
        assert got.frames[dead].index[-1] == i[100], "a candle nobody traded reached the bot as a bar"
        assert (got.frames[dead]["volume"].iloc[-1] > 0) and got.frames[BTC].index[-1] == t_last
        data, gaps, bad = F.prepare(got.frames, t_last, 72, MODEL)
        assert gaps == {dead: gap} and bad == {}
        d, a = data[dead], F.build_base(data, t_last).arrays[dead]
        assert not a["tradable"][-gap:].any()                    # no entry on any hour after the last trade
        if delisted:                                             # 72 silent hours: the frame ends, the engine closes
            assert d.index[-1] == i[100] and not d["bar_missing"].any() and not a["valid"][-gap:].any()
        else:                                                    # before that: missing bars at the last traded close
            assert d.index[-1] == t_last and d["bar_missing"].iloc[-gap:].all() and not d["bar_missing"].iloc[:-gap].any()
            assert (d["close"].iloc[-gap:] == served[dead].loc[i[100], "close"]).all() and a["valid"][-gap:].all()
        # hours without a trade INSIDE a live contract's history stay ordinary bars, as in the research data
        q = data[quiet]
        assert q.index[-1] == t_last and not q["bar_missing"].any() and int((q["volume"] == 0).sum()) == 3
        assert F.build_base(data, t_last).arrays[quiet]["tradable"][-1]


def test_a_held_symbol_whose_candles_go_flat_is_kept_then_closed_as_delisted(tmp_path, monkeypatch):
    """The whole tick with the real source: the flat-candle shape ends exactly like the no-candle shape in
    test_bot_tick.test_a_held_symbol_that_stops_printing_bars_is_kept_then_closed_as_delisted."""
    monkeypatch.setattr(store, "DATA", tmp_path / "data")
    try:
        w = World(tmp_path, window=60)
        w.write_universe(["2026-07"], members=list(SYMBOLS))
        w.write_config(champion={"strategy": "desk.strategies.ref_donchian", "params": PARAMS},
                       feed={"delist_after_bars": 3})
        venue = FakeVenue(make_frames(n=400))
        venue.install(monkeypatch)

        def tick(k: int) -> dict:
            now = w.bar(k) + HOUR + pd.Timedelta(minutes=7)
            venue.server_time = now.strftime("%Y-%m-%dT%H:%M:%S.000Z")
            return paper.tick(w.config, w.state, now=now)            # no source given: the real one

        k = 100
        while True:
            assert tick(k)["ok"] and k < 330, "the fake strategy never held an alt"
            held = [s for s in w.book()["engine"]["positions"] if s in ALTS]
            if held:
                break
            k += 1
        sym = held[0]
        last = float(venue.frames[sym].loc[w.bar(k), "close"])
        venue.frames[sym] = frozen(venue.frames[sym], w.bar(k))      # from now on: flat candles, volume 0

        hb = tick(k + 1)                                             # the first silent hour is waited for
        assert hb["ok"] and hb["feed"]["usable"] and not hb["feed"]["frozen"]
        assert hb["books"]["champion"]["status"] == "idle" and hb["books"]["champion"]["lag_bars"] == 1
        assert [a["symbol"] for a in w.alerts("feed_late")] == [sym] and not w.alerts("bar_missing")
        hb = tick(k + 2)                                             # still silent: two missing bars, position kept
        assert hb["books"]["champion"]["lag_bars"] == 0
        pos = w.book()["engine"]["positions"]
        assert sym in pos and pos[sym]["last_price"] == pytest.approx(last)
        gaps = [a for a in w.alerts("bar_missing") if a["symbol"] == sym]
        assert [a["detail"]["hours"] for a in gaps] == [2] and gaps[0]["level"] == "warn"
        tick(k + 3)                                                  # delist_after_bars silent hours: closed
        assert sym not in w.book()["engine"]["positions"]
        trade = [t for t in read_jsonl(w.state / "ledger_champion.jsonl") if t["symbol"] == sym][-1]
        assert trade["reason"] == "delisted" and trade["exit_time"] == w.bar(k + 3).isoformat()
        assert [a["symbol"] for a in w.alerts("symbol_delisted")] == [sym]
        hb = tick(k + 4)                                             # the dead symbol does not stop later ticks
        assert hb["feed"]["usable"] and hb["books"]["champion"]["lag_bars"] == 0
        assert sym not in w.book()["engine"]["positions"] and sym not in w.book()["engine"]["orders"]
    finally:
        store.universe.cache_clear()
