# Research protocol (fixed before any strategy was tested)

## Windows
| Window | Dates (UTC) | Who may look |
|---|---|---|
| DESIGN | first bar .. 2024-12-31 | Hunter explores here; parameters are chosen here |
| VALIDATION | 2025-01-01 .. 2026-05-17 | never seen while designing; used to rank |
| HOLDOUT | 2026-05-18 .. last bar | sealed; only the finalists touch it, once |

## Costs in every run
Taker 0.05% / maker 0.02% (Kraken Futures tier 0), hourly funding (actual where published, estimated before),
slippage from the venue's own $10k order-book depth (doubled on stops), delisted coins in the universe.

## Walk-forward
Test quarters from 2023-10-01 to the end of VALIDATION. For each quarter, parameters are re-chosen from the
strategy's grid on the 18 months before it, then traded unseen for the quarter. Reported results are the
stitched test quarters. Ranking uses only the quarters inside VALIDATION.

## Gates (all must pass before anything may trade, even on paper as champion)
1. No look-ahead: intents computed on data truncated at T equal intents computed on full history at T,
   for every parameter combination, with truncation points placed right after rows that act; then every
   reported trade of a strategy that passes the other gates is replayed one by one.
2. At least 50 trades in VALIDATION.
3. VALIDATION net profit > 0 after all costs.
4. Still > 0 with fees doubled.
5. Nearby settings hold: at least 60% of the parameter grid is profitable in VALIDATION.
6. Still > 0 when every order is sent one bar late.
7. Beats buying and holding the same top-10 basket after costs (return per unit of drawdown), with the
   raw-return comparison shown next to it.

## Scores (1-5 each, thresholds fixed in `desk/audit/scoring.py`)
Out-of-sample profit after costs; max drawdown; trade count; worst losing streak; survival in bear and chop.

## Amendments after the independent review (2026-11-18, before any strategy was audited)
An independent review of the engine and harness ran before any strategy result existed. Changes made:
- **Look-ahead test rebuilt.** The first version sampled five truncation points and let a deliberately
  cheating strategy (it peeked one bar ahead) pass every gate with +1,260%. The test now probes every
  parameter combination, cuts right after acting rows, compares every row, uses a fresh strategy object
  and a capped data store per probe, and replays every trade of a gate-passing strategy.
- **Gate 6 added** (one bar late). On this venue's candles every bar opens at the previous close, so
  "market at the next open" fills at the signal bar's own close; an edge that needs that exact price is
  not real.
- **Luck test now resamples whole exit days and whole exit weeks**, not single trades, and reports the
  more cautious p-value. Trades on correlated coins win and lose together.
- **Funding estimate re-fitted without the sealed period.** The first fit used actual rates from inside
  the holdout.
- **Bear-and-chop score uses VALIDATION quarters only**; drawdown and losing-streak scores are 1 when a
  strategy has fewer than 50 validation trades.
- **Fill model tightened:** a take-profit fills at its price, never better; a pending entry is cancelled
  if its fill bar is outside the tradable set; a "target" on the wrong side of the fill is dropped.
- **Benchmark corrected** (it skipped the first hour of every month and hid the cost of getting in).
- **Slippage before order-book history exists** is a fixed estimate (2 bps BTC/ETH, 8 bps others), no
  longer a statistic of later data.
- Known and accepted: the account does not compound and so cannot go broke in a backtest; fold
  boundaries reset the Guardian's counters; resting limits fill with no queue penalty (strategies with
  a high share of maker entries deserve extra suspicion).

## Open items for the next research run
- **Hours without a trade (found 2026-12-04, not yet measured).** `download.build_symbol` ends each symbol at its
  last traded bar but keeps earlier zero-volume candles as ordinary, tradable bars. Whether a silent hour is
  tradable therefore depends on whether a trade came later, which is not knowable at the time: a small look-ahead
  in what the backtests may trade. The rule without hindsight is "a zero-volume candle is a missing bar". Before
  any new idea is audited: count such bars inside the monthly universes (expected to be rare; wind-downs such as
  EOS, WAVES, MKR and RNDR are where they cluster), apply the rule in the research data and in `desk/bot/feed.py`
  together, and re-run the five strategies that passed the gates to see whether any number moves. The holdout
  stays sealed for this.
- **What triggers a stop (found 2026-12-20, not yet measured).** The engine triggers a stop when the hour's
  last-trade high or low reaches it and fills at the stop price moved by slippage, or at the open on a gap
  (`desk/engine/core.py`, the `hit` test in the position loop). The ATR that sizes every stop is built from the
  same highs and lows. The feed's screen (`desk/bot/feed.py`, `_off_market`) compares only opens and closes
  with mark and index, at 25%, so a spike inside the hour passes, and so would a close up to 25% off market.
  Example: PF_XBTUSD, bar opening 2026-12-19T01:00Z, trade high 54,800 against a mark high of 47,260.58 and a
  Coinbase high of 47,240.18 (fetched 2026-12-20T12:15:59Z). The one-minute candle of 01:29Z carries 1,124 BTC,
  about half the hour's volume, and Coinbase rose about 1.4% inside the same minute, so this was probably a
  real sweep of the order book and not a data error (inferred from candles; individual trades not seen). It
  changed nothing in the paper book, which reads only BTC closes. No paper stop-out so far was caused by a
  spike: see the mark cross-check in the weekly review. That check compares hourly lows, so it says whether
  mark crossed the stop in the same hour, not at the moment of the trigger. First example of the difference,
  2026-12-21 (public trades and one-minute candles fetched 2026-12-22T12:15-12:31Z): the SOL stop at 57.13326
  was first reached at 17:21:06Z by about half a second of selling on Kraken's last-trade price (fills at 57.13
  and 57.12, "assignment" prints at 57.11) while mark (57.155), index (57.17) and Coinbase (57.14) stayed
  above it; all four went under the stop at 17:55-17:56Z and SOL traded 56.53 later that evening, so either
  trigger gives a stop-out at about the same price (booked 57.114). The same day HYPE's lowest trade was
  64.080 against a stop of 64.07525: half a cent decided between -$26.77 and a full loss of about $52. Stops
  this close to the tape are decided by the trigger convention and by tick size (the simulated stops are not
  valid ticks), which is one more reason to settle the convention before any re-run. Before any new idea is audited, decide the convention
  on venue grounds, before looking at how any backtest moves: which signal triggers a stop (last trade as now,
  or mark; Kraken's own description of its trigger signals has not been read, the host is not reachable from
  the research container), and what the fill is inside a spike. Then count such bars in the research data,
  apply the convention to engine, feed and ATR together, and re-run the five gate-passers. Expected direction
  (a prediction, not measured): all five enter at market and leave by stop, time or signal, so spikes can only
  add stop-outs and widen ATR; a false pass is unlikely, a false fail is possible. Until then the sentence
  "the engine never fills at a high or a low" in `_off_market` and in `tests/test_bot_ship.py` stays: it is
  true of fills and silent about triggers. The holdout stays sealed for this.

## Selection honesty
Testing 20+ ideas guarantees some look good by luck. Each survivor reports a bootstrap p-value for "average
trade > 0" and whether it survives a Holm correction across every idea tested. The HOLDOUT is opened only for
the top three, once; a finalist that loses money there is not crowned.
