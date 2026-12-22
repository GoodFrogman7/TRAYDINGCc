"""Read-only check of the watch-list book's two written exit rules (docs/RUNBOOK.md, "Exit rules for the
watch-list book"), the BTC-leg diagnosis, and a mark-price cross-check of every stop-out.

    python research/builder/check_exit_rules.py [--state paper_state] [--book challenger_1] [--offline]

It writes nothing. Rule A and Rule B come from the book's own ledger and equity file. The BTC leg and the
cross-check fetch public Kraken Futures hourly candles (trade and mark); --offline skips both.
The cross-check asks, for each ledger line closed by a stop: did Kraken's MARK price cross the stop in the
exit bar as well? It compares hourly lows and highs, so it cannot say whether mark had crossed at the moment
the last-trade price triggered the stop (on 2026-12-21 mark followed 35 minutes later): use one-minute candles
for that. A stop that only the last-trade price reached is flagged (docs/PROTOCOL.md, open item
"What triggers a stop"); it still counts in Rule A as booked.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

RULE_A_LINES, RULE_A_MIN_BPS, RULE_B_FLOOR = 20, 30.0, 9513.00
HOUR = pd.Timedelta(hours=1)


def _bars(kf, symbol: str, kind: str, first: pd.Timestamp, last: pd.Timestamp) -> pd.DataFrame:
    """Hourly candles whose OPEN time lies in [first, last]."""
    df = kf.candles(symbol, kind, "1h", int(first.timestamp()), int((last + HOUR).timestamp()))
    return df.loc[(df.index >= first) & (df.index <= last)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--state", default="paper_state")
    ap.add_argument("--book", default="challenger_1")
    ap.add_argument("--offline", action="store_true", help="skip the BTC leg and the mark cross-check")
    a = ap.parse_args()
    sd = Path(a.state)
    if not sd.is_absolute():
        sd = ROOT / sd

    ledger_file, equity_file = sd / f"ledger_{a.book}.jsonl", sd / f"equity_{a.book}.csv"
    lines = [json.loads(x) for x in ledger_file.read_text().splitlines() if x.strip()] if ledger_file.exists() else []
    led = pd.DataFrame(lines)
    print(f"Book {a.book} in {sd}")

    # ---------------------------------------------------------------- Rule A
    print(f"\nRule A (mean of the last {RULE_A_LINES} ledger lines, 10,000 x pnl_gross / (qty x entry_price))")
    if led.empty:
        print("  no ledger lines")
    else:
        led["entry_time"] = pd.to_datetime(led["entry_time"], utc=True)
        led["exit_time"] = pd.to_datetime(led["exit_time"], utc=True)
        led["bps"] = 1e4 * led["pnl_gross"] / (led["qty"] * led["entry_price"])
        for i, r in led.iterrows():
            print(f"  {i + 1:>3}  {r.entry_time:%Y-%m-%d %H:%M}  {r.symbol:<12} {'long ' if r.side > 0 else 'short'} "
                  f"{r.reason:<6} gross {r.bps:>8.1f} bps   net ${r.pnl:>8.2f}")
        last = led.tail(RULE_A_LINES)
        mean = last["bps"].mean()
        print(f"  lines: {len(led)}   sum of the last {len(last)}: {last['bps'].sum():.1f} bps   mean: {mean:.2f} bps")
        if len(led) < RULE_A_LINES:
            print(f"  NOT DUE: {len(led)} of {RULE_A_LINES} lines. The mean above is not a rule result.")
        else:
            verdict = "DROP" if mean < RULE_A_MIN_BPS else "keep"
            print(f"  DUE at a weekly review: mean {mean:.2f} against +{RULE_A_MIN_BPS:.1f} -> {verdict}")

    # ---------------------------------------------------------------- Rule B
    print(f"\nRule B (any hourly equity row under {RULE_B_FLOOR:,.2f})")
    if not equity_file.exists():
        print("  no equity file")
    else:
        eq = pd.read_csv(equity_file)
        low = eq.loc[eq["equity"].idxmin()]
        under = int((eq["equity"] < RULE_B_FLOOR).sum())
        print(f"  rows: {len(eq)}   last: {eq['equity'].iloc[-1]:,.2f} at {eq['time'].iloc[-1]}")
        print(f"  lowest: {low['equity']:,.2f} at {low['time']}   room above the floor: {low['equity'] - RULE_B_FLOOR:,.2f}")
        print(f"  rows under the floor: {under} -> {'DROP' if under else 'keep'}")
    archived = sorted((sd / "archive").glob(f"{a.book}.*")) if (sd / "archive").exists() else []
    if archived:
        print(f"  NOTE: {len(archived)} archived copy(ies) of this book exist; their lines and rows count too "
              f"and are NOT read here: {[p.name for p in archived]}")

    if a.offline or led.empty:
        return 0
    from desk.data.kraken import KrakenFutures
    kf = KrakenFutures()

    # ---------------------------------------------------------------- BTC leg
    print("\nBTC leg (w = Sunday 21:00 close / Friday 21:00 close - 1; m = Monday 22:00 open / Sunday 22:00 open - 1)")
    legs = []
    for entry in sorted(led.tail(RULE_A_LINES)["entry_time"].unique()):
        entry = pd.Timestamp(entry)
        sig = entry - HOUR                                   # the Sunday 21:00 bar
        b = _bars(kf, "PF_XBTUSD", "trade", sig - 48 * HOUR, entry + 24 * HOUR)
        need = [sig - 48 * HOUR, sig, entry, entry + 24 * HOUR]
        if any(t not in b.index for t in need):
            print(f"  {entry:%Y-%m-%d}: bars not available yet ({[str(t) for t in need if t not in b.index]})")
            continue
        w = b.at[sig, "close"] / b.at[sig - 48 * HOUR, "close"] - 1
        m = b.at[entry + 24 * HOUR, "open"] / b.at[entry, "open"] - 1
        leg = (1 if w > 0 else -1 if w < 0 else 0) * m
        legs.append(leg)
        print(f"  {entry:%Y-%m-%d}: w {1e4 * w:>8.1f} bps   m {1e4 * m:>8.1f} bps   sign(w) x m {1e4 * leg:>8.1f} bps")
    if legs:
        mean = 1e4 * sum(legs) / len(legs)
        why = "the alts stopped following BTC" if mean > 0 else "BTC itself did not follow its weekend move"
        print(f"  mean over {len(legs)} Sundays: {mean:.2f} bps -> if Rule A drops the book: \"{why}\"")

    # ---------------------------------------------------------------- the signal on mark closes
    # The feed lets a close up to 25% off market through, and with thr 0.0 a small error in one close can
    # flip the weekend sign. Same 48-bar move, once from trade closes and once from mark closes. Only BTC
    # and the coins that were traded are checked, not coins the signal skipped.
    print("\nSignal on mark closes (48-bar move to the Sunday 21:00 close: trade candles against mark candles)")
    for entry in sorted(led.tail(RULE_A_LINES)["entry_time"].unique()):
        entry = pd.Timestamp(entry)
        sig = entry - HOUR
        for sym in ["PF_XBTUSD"] + sorted(led.loc[led["entry_time"] == entry, "symbol"].unique()):
            mv = []
            for kind in ("trade", "mark"):
                b = _bars(kf, sym, kind, sig - 48 * HOUR, sig)
                ok = sig in b.index and (sig - 48 * HOUR) in b.index
                mv.append(b.at[sig, "close"] / b.at[sig - 48 * HOUR, "close"] - 1 if ok else float("nan"))
            if mv[0] != mv[0] or mv[1] != mv[1]:
                print(f"  {entry:%Y-%m-%d} {sym:<12} candles not available")
                continue
            same = (mv[0] > 0) == (mv[1] > 0) and (mv[0] < 0) == (mv[1] < 0)
            print(f"  {entry:%Y-%m-%d} {sym:<12} trade {1e4 * mv[0]:>8.1f} bps   mark {1e4 * mv[1]:>8.1f} bps   "
                  f"-> {'same sign' if same else 'FLAG: the sign differs on mark closes'}")

    # ---------------------------------------------------------------- mark cross-check of stop-outs
    print("\nStop-outs against Kraken's mark price, hourly (exit bar = the bar that opens at the ledger's exit_time)")
    stops = led[led["reason"] == "stop"]
    if stops.empty:
        print("  no stop-outs")
    for _, r in stops.iterrows():
        bar = r.exit_time
        tr, mk = _bars(kf, r.symbol, "trade", bar, bar), _bars(kf, r.symbol, "mark", bar, bar)
        if tr.empty or mk.empty:
            print(f"  {r.symbol} {bar}: candle not available")
            continue
        long = r.side > 0
        t_ext, m_ext = (tr["low"].iloc[0], mk["low"].iloc[0]) if long else (tr["high"].iloc[0], mk["high"].iloc[0])
        crossed_t = t_ext <= r.stop0 if long else t_ext >= r.stop0
        crossed_m = m_ext <= r.stop0 if long else m_ext >= r.stop0
        note = "mark crossed it in the same hour" if crossed_m else "FLAG: last trade only, mark did not reach the stop"
        if not crossed_t:
            note = "CHECK: the trade candle does not reach the stop (the candle may have been revised)"
        print(f"  {r.symbol:<12} {'long ' if long else 'short'} bar {bar:%Y-%m-%d %H:%M}  stop {r.stop0:.6g}  "
              f"trade {'low' if long else 'high'} {t_ext:.6g}  mark {'low' if long else 'high'} {m_ext:.6g}  -> {note}")
    print("\nSource: Kraken Futures public charts API, fetched", pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
