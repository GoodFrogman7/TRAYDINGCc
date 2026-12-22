# Paper bot runbook

**Paper trading only.** The bot reads public prices from Kraken Futures and simulates trades with pretend
money. It cannot place a real order, it holds no login for any exchange, and the code refuses any setting
other than `mode: paper`. Design and file formats: `docs/BOT_SPEC.md`; where the code has moved on since
that document was written, the list at the top of `desk/bot/paper.py` says how.

## The short version
| I want to | Do this |
|---|---|
| See how it is doing | Open `report.md` on the `bot-state` branch (rewritten every hour). That branch exists only once the hourly GitHub job runs; until then: `python -m desk.bot.report --state paper_state` |
| Know if it is alive | `python -m desk.bot.paper status --state paper_state` prints HEALTHY or NOT HEALTHY, why, and what is trading (until the hourly job runs the books are in `paper_state/`; without `--state paper_state` the command reads the empty `state/` folder and prints NOT HEALTHY) |
| Stop everything | Put a file named `KILL` next to the bot's files (see "Pausing the bot") |
| Start again | Delete `KILL` (and make sure `kill: false` in `config/bot.yaml`) |
| Choose or change the strategy | Edit `champion:` in `config/bot.yaml` and commit |
| Try a strategy on the side | Add it under `challengers:` (at most two) |
| Understand a red (failed) run | Find its code in "Alerts and what to do" |

## Where it stands (2026-12-22)
- **Paper record** as of the tick of 2026-12-22T12:12Z: five weekend signals, 12 trades, 3 winners, 4
  stop-outs, equity $9,768.01 from $10,000. Rule A is not due (12 of 20 ledger lines; the earliest first
  check is the weekly review of 2027-01-17, and 2027-01-24 is about as likely). Rule B is not breached
  (lowest hourly row $9,753.09 on 2026-12-21T18:00Z against the $9,513 floor). The Guardian's count of
  losing trades in a row stands at 2: if a coin is stopped out on the weekend of 2026-12-27, the Guardian
  closes the other open coins at the next hour's open and pauses the book until midnight UTC, after which
  the count restarts at zero (the backtests ran with the same rule). The book has not yet traded XRP, the coin that made 31 of the 94
  like-for-like backtest trades and $702 of their $749 net profit (XRP is fourth in December's list; the book
  trades the first three after BTC and ETH).
- **No champion.** Nothing earned it: see `research/results/leaderboard.md`. The champion book is empty.
- **One watch-list strategy** trades on paper in a shadow book (`challenger_1`, `cross_weekend_follow_alts`).
  It passed the audit's gates but could not be told apart from luck, so it is being watched, not trusted.
- `trend_quiet_grind` ran in `challenger_2` from 2026-11-18 to 2026-12-06 and made no paper trade. The weekly
  review of 2026-12-06 took it off the watch list: the warning sign on its card was already on when the
  backtest ended, and it is long only. Its book is in `paper_state/archive/`. It may come back only through a
  new audit. The second slot is empty.
- The remaining book has written exit rules: see "Exit rules for the watch-list book" below. Paper trading can
  take this strategy off the list; it cannot make it champion (same section).
- The daily tick did not run on 2026-12-07 to 2026-12-10 (the session that runs it could not start). The tick of
  2026-12-11 replayed the 120 missed hours; the trade of 2026-12-06 was therefore written to the ledger four
  days after it closed. An independent re-run of those hours as one tick, five daily ticks and 120 hourly
  ticks gave identical books.
- Until the hourly GitHub job is switched on, the books live in `paper_state/` on the working branch and are
  brought up to date once a day (`python -m desk.bot.paper tick --state paper_state`). The bot replays every
  hour it missed, so the result is the same as hourly runs. The first hourly GitHub run copies `paper_state/`
  into the `bot-state` branch and carries on from there.

## Starting it the first time
1. Get `.github/workflows/paper-bot.yml` onto the default branch (`main`). Until then nothing runs.
2. On the Actions tab choose "paper-bot" and press "Run workflow" (or wait for minute 7 of the next hour).
   The first run creates the branch `bot-state` and puts `heartbeat.json` and `report.md` on it. It takes
   about two minutes and should be green.
3. As shipped, `config/bot.yaml` says `champion: null`: the bot wakes every hour, checks the price feed and
   trades nothing. `report.md` then reads `HEALTHY` and `Trading: nothing: no champion strategy is configured`.
   That is the expected state until a champion is chosen.
4. When the champion is chosen, follow "config/bot.yaml: champion and challengers" below. The run after the
   change shows the champion book with $10,000.00 and "new book" among its decisions. A first trade can take
   hours or days, depending on the strategy.

## What the bot does each hour
One run is called a **tick**. It handles the hour that has just closed. In order:
1. **Reads `config/bot.yaml`** and checks whether the kill switch is on.
2. **Loads each book** (the champion's account and up to two challengers' shadow accounts). If an earlier
   run died half way, its unfinished lines are removed so nothing is ever recorded twice.
3. **Checks its own clock against Kraken's.** If they disagree by more than 30 seconds, or Kraken's clock
   cannot be read, nothing is processed and no book is touched.
4. **Fetches its history window of hourly prices** (`feed.window_bars`: 5,200 hours, about 217 days, in the
   shipped config; 3,000 hours, 125 days, if the config does not say) for BTC, ETH, this month's ten tradable
   coins and anything a book holds. Only finished hours are used. If something needed is missing, the bot waits; the hour is
   processed later with exactly the result it would have had on time.
5. **Checks the prices.** Impossible bars (zero, negative, not a number, high below low) and bars whose
   opening or closing price is more than 25% away from both Kraken's mark price and its index price are
   treated as "no bar" and reported. Highs and lows are not compared with anything, so a short spike inside
   the hour passes this check (see "Known differences from live trading" at the end).
6. **For each book:** the strategy decides, the Guardian checks every order (a stop must be attached, size
   and total exposure are capped, only this month's ten coins), and the same simulator the backtests use
   fills orders against the real bar, with fees, slippage and funding. Every decision is written down with
   its reason.
7. **Saves everything** and writes the heartbeat. If anything critical happened the run ends as "failed" so
   that GitHub notifies you.

If runs were missed (GitHub skipped an hour, the machine was off), the next run processes every missed hour
in order. The result is the same as if it had run every hour.

## Where to look
In the cloud the bot's files live on the branch **`bot-state`** (created by the first run), not on `main`.
On your own machine they are in the folder `state/`.

| File | What it is | When to open it |
|---|---|---|
| `report.md` | the last 24 hours in plain words: health, what is trading, each book's result, trades, alerts, the promotion check | daily |
| `heartbeat.json` | result of the last run: `ok`, the time, the price feed, one entry per book | "is it alive?" |
| `alerts.jsonl` | everything the Guardian flagged, one line each, with a code and a message | after a red run |
| `ledger_<book>.jsonl` | every closed trade with its profit or loss and why it was closed | to check trades |
| `decisions_<book>.jsonl` | every decision with its reason: signal, order, fill, exit, block, halt | "why did it do that?" |
| `equity_<book>.csv` | account value after every hour | for a chart |
| `champion.json`, `challenger_1.json`, `challenger_2.json` | each book's account right now: cash, positions, orders | rarely |
| `archive/` | books that were retired (strategy changed, damaged file) and old log files | rarely |

`<book>` is `champion`, `challenger_1` or `challenger_2`. Only the champion is "the bot's trades"; the
challengers are shadow accounts for comparison.

Commands (run from the repository folder):
```bash
python -m desk.bot.paper status --state paper_state        # HEALTHY / NOT HEALTHY, why, what is trading
python -m desk.bot.report --state paper_state --hours 24   # the daily report (168 = weekly)
```
`--state paper_state` is where the books live until the hourly job runs. Without it both commands read the
`state/` folder, which is empty on the working branch, and `status` prints NOT HEALTHY.
`status` says NOT HEALTHY when the last run raised something critical, when the last run is more than two
hours old, or when the bot has never yet received usable prices. HEALTHY does not mean "trading": read the
`Trading:` line under it (for example `nothing: no champion strategy is configured`, or
`champion ... is HALTED by the Guardian`).

## Pausing the bot (the kill switch)
- **On:** create a file named `KILL` next to the bot's files. In the cloud: open the `bot-state` branch on the
  GitHub website, "Add file" -> "Create new file", name it `KILL`, type any word in it, commit. On your own
  machine: create `state/KILL`. The name may be in any letter case and may end in `.txt`.
  Until the hourly job runs, the books are in `paper_state/` on the working branch: the file is
  `paper_state/KILL` there, and it acts at the next daily tick, not within the hour.
  The other way is `kill: true` in `config/bot.yaml`; the file is safer because a typo in the config stops
  the config from loading at all.
- **What happens on the next run:** every waiting order is cancelled, every position is sold at the opening
  price of the hour being processed, and nothing new is opened. Runs continue, so the report stays current.
  Each run writes the alert `killed` as a reminder.
- **Off:** delete the file and make sure the config says `kill: false`. Trading resumes on the next run.
- The switch acts on the next hourly run, not instantly. To act sooner press "Run workflow" on the Actions tab.
- If the config file is broken at the same time, nothing trades at all (the run fails with `config_invalid`);
  the kill takes effect on the first run after the config is fixed.
- Releasing the switch also clears any Guardian halt the book was under and restarts its loss count for
  the day (alert `resumed`). Do not use it as a routine way round a loss halt.

## config/bot.yaml: champion and challengers
```yaml
mode: paper                     # nothing else is accepted
kill: false
champion: {strategy: desk.strategies.s_name, params: {n: 96}}    # params are optional
challengers:
  - {strategy: desk.strategies.s_other}
  - {strategy: desk.strategies.s_third, params: {n: 48}}
```
- `champion: null` (as shipped) means the bot runs, checks the feed and trades nothing.
- **Before** naming a strategy, add it to the config locally and run
  `python -m pytest tests/test_bot_window.py -q` (needs the research data, `python -m desk.data.download`).
  It checks that the strategy decides the same on the bot's history window (`feed.window_bars`) as on the full
  history. If it
  fails, raise `feed.window_bars` until it passes, or do not use that strategy.
- **`trend_quiet_grind` needs a longer window.** Checked on 2026-11-18 for all 18 strategies in
  `desk/strategies` (`PYTHONPATH=.:tests python research/builder/probe_window_all.py 3000 5000`): 17 decide
  the same on the default 3000 hours as on the full history. `trend_quiet_grind` does not: it compares a
  value with its own last 4320 hours, so on 3000 hours it would **never signal, without any error**. If it is
  used in any book, the config must also say
  ```yaml
  feed: {window_bars: 5000}
  ```
  or more; the shipped `config/bot.yaml` uses 5200 (verified for 5000: same decisions as on the full history, and a live run then takes about 22 seconds instead of
  12). A strategy added later must be checked the same way. When a book starts and its strategy shows no
  signal anywhere in its history, the bot warns with `strategy_silent`; in a falling market this strategy
  can raise that warning even with the right window, because only its last two weeks can signal.
- Commit the change. The next run starts the book flat with $10,000 of paper money. It never trades hours
  from before it existed.
- **Changing a book's strategy, its params or `equity0` ends that book**: its positions are sold at the next
  bar's open, its files move to `archive/`, and a fresh book starts flat (alert `strategy_changed`). A
  book's files therefore always describe one strategy.
- **Challengers keep their place.** A challenger's record stays with it when you reorder the list, remove the
  other challenger or promote the other one. It may keep showing under its old name (`challenger_2`) even
  if it is now first in the list; that is harmless.
- **Promotion.** `report.md` ends with a promotion check: a challenger is READY after at least 7 winning
  days, a positive result since it started, and a better result than the champion over the same days.
  Nothing happens automatically. **A READY flag on a watch-list strategy is not a promotion.** The audit
  refuted it, and seven winning days of a strategy that trades once a week cannot overturn that: the desk
  reports the flag to the owner with its recommendation (a new audit first) and changes nothing until the
  owner answers. With no champion the comparison figure is 0, so any positive result passes that part of the
  check. To promote, move the challenger's entry to `champion:`. The old champion
  book is closed and archived, the promoted strategy starts a new champion book flat (its shadow record
  stays in `archive/`), and the other challenger carries on untouched.
- The limits under `guardian:`, `risk_per_trade`, `stale_feed_minutes` and `max_clock_skew_seconds` may be
  made stricter, never looser. Changing a limit does not restart a book.
- A typo, an unknown setting, an unknown strategy or parameter, `mode` other than `paper`, or any setting
  that looks like a login makes the run fail with `config_invalid`; nothing trades until it is fixed.

## What the Guardian does by itself
| Trigger | Action | When it lifts |
|---|---|---|
| A book is down 3% on the day (UTC) | cancel its orders, sell everything at the next bar, no entries | next UTC day |
| Three losing trades in a row | same | next UTC day |
| No usable prices for more than 90 minutes while the bot was running | same, on every book | the UTC day after prices return |
| Kill switch | same, on every book | when you release it |
| An order without a valid stop, too large, or outside this month's ten coins | that order is refused | - |
| A held coin stops trading or Kraken stops answering for it for 72 hours | that position is closed at its last price | - |

"While the bot was running" matters: one failed download is never a frozen feed by itself, however late
GitHub started that run and however long the bot had not been started before. A later run confirms it: if
a run at least 20 minutes after the first failure fails too and the prices are by then more than 90 minutes
old, the feed is frozen.

## Exit rules for the watch-list book
Set at the weekly review of 2026-12-06, written down and made exact on 2026-12-13. They apply to
`challenger_1` = `cross_weekend_follow_alts` {look: 48, thr: 0.0, stop_atr: 4.0, n_alt: 3}. The thresholds
(20 trades, +30 basis points, $9,513) are those of 2026-12-06. One thing was tightened on 2026-12-13 and is
marked below.

**Where to read them.** `ledger_challenger_1.jsonl` and `equity_challenger_1.csv` in `paper_state/` on the
working branch; once the hourly job runs, the same two files on the `bot-state` branch and nowhere else.
Counting starts at the book's first bar, 2026-11-18T18:00Z. If the book is restarted or archived for any
reason, its archived ledger lines and equity rows stay in the count: a restart resets neither rule.
The bot's own report does not show these rules. `python research/builder/check_exit_rules.py` prints both
from those two files and changes nothing (it does not read archived copies; it says so if any exist). It
also prints the BTC leg, the weekend signal recomputed on mark closes, and whether Kraken's mark price
crossed each stop that was hit. A stop that only the last-trade price reached still counts in Rule A as
booked; the review flags it.

**Rule A: twenty trades.**
- A trade is one ledger line (one coin, one entry, one exit, whatever closed it).
- First check: the first weekly review at which the ledger holds 20 or more lines. After that, every weekly
  review. Each check uses the last 20 lines of the ledger.
- For each line: 10,000 x `pnl_gross` / (`qty` x `entry_price`). `pnl_gross` is after the simulator's slippage
  and before fees and funding, which is what the strategy card calls gross. Take the plain mean, every trade
  weighted equally.
- **Drop the book if that mean is below +30.0 basis points.**
- Record the diagnosis with it. For each distinct entry Sunday among those lines, w = PF_XBTUSD close of the
  Sunday 21:00 UTC bar / close of the Friday 21:00 UTC bar - 1, and m = PF_XBTUSD open of the Monday 22:00 UTC
  bar / open of the Sunday 22:00 UTC bar - 1 (Kraken Futures hourly trade candles, bar open times). The BTC
  leg is the mean of sign(w) x m over those Sundays. BTC leg above zero: "the alts stopped following BTC".
  BTC leg zero or below: "BTC itself did not follow its weekend move".
- *Tightened on 2026-12-13.* The rule of 2026-12-06 dropped the book only "while BTC's own Monday move still
  follows its weekend sign". Read literally, a book whose alts lost AND whose premise failed (BTC not
  following) would have stayed for ever. Both cases now drop it; the BTC leg only names the reason.

**Rule B: the floor.** Drop the book at the first daily tick or review that finds any row of the equity file
with equity below 9,513.00. The file is marked to market at each hourly close, so open positions count.
$9,513 is $10,000 less 4.87%, the worst drawdown of the walk-forward backtest. It is a fixed floor measured
from the start, not a drawdown from the book's own peak (the report's "worst drawdown" figure is peak-based
and can pass 4.87% before this rule fires).

**Drop means:** at that review, remove the entry from `challengers` in `config/bot.yaml`, let the bot close and
archive the book, and re-admit the strategy only through a new audit.

**What these rules are not.** They are tripwires, not tests. Measured on the stored backtest trades
(2026-12-13): one trade's gross result has a standard deviation of about 471 basis points around a mean of
+37, so a 20-trade mean falls under +30 about 47% of the time even if the backtest's edge is real (estimate,
normal approximation; this is the figure for twenty fresh trades, before any paper trade). As of the tick of
2026-12-20T12:13Z the first ten lines sum to -1,092.7 basis points. Resampling whole Sundays from the 94
like-for-like backtest trades, the first check passes about 1 time in 4 if that backtest repeats and about 1
time in 6 with no edge at all (estimates). After the two losses of 2026-12-21 (12 lines, sum -1,715.4
basis points; the next eight lines would have to average about +290) the same resampling gives about 1 time
in 7 and 1 time in 11 (estimates). The first check will therefore say little either way; a drop
still means drop. And one signal a week would need roughly 85 to 160 weekends (1.6 to 3 years) before
its profit could be told from zero at the 5% level (estimate from $12 to $16 a weekend with a standard
deviation of $92). So paper trading can only remove this strategy from the list. Nothing it does on paper
makes it champion: that takes a new audit under `docs/PROTOCOL.md`, open items first.

## Alerts and what to do
A run is marked failed (red) when it raised a `critical` alert. `warn` and `info` never fail a run.

| Code | Level | Meaning | What to do |
|---|---|---|---|
| `guardian_halt` | critical for the champion, warn for a challenger | the Guardian stopped a book for the day: -3% or three losses in a row. Its positions are sold at the next bar | nothing; it lifts at the next UTC midnight. The red run is the notification, not a malfunction. Read the trades in `report.md` |
| `feed_frozen` | critical | no usable prices for more than 90 minutes; every book is halted and sold at the next available bar | check status.kraken.com. The bot recovers by itself; entries return the UTC day after. If it happens on the very first runs, the bot has never reached Kraken: read the `feed_incomplete` line before it |
| `feed_incomplete` | warn | a needed coin, or Kraken's clock, could not be fetched this run; no book advanced | nothing unless it repeats; an hour later it becomes `feed_frozen` |
| `feed_late` | warn | the newest hour is not published yet, for BTC or for a coin the bot holds; the bot waits one run | nothing |
| `context_missing` | warn | a coin used only for history could not be fetched | nothing unless it repeats for days |
| `clock_skew` | critical | this machine's clock disagrees with Kraken's; nothing was processed, no book was touched | rare in the cloud; on your own machine switch on automatic time setting |
| `universe_stale` | critical | new month, `data/universe.json` not refreshed; the new month is not traded | do the monthly refresh below; the waiting hours are then processed |
| `killed` | warn | the kill switch is on | delete `KILL` to resume |
| `resumed` | info | the kill switch was released; the book may trade again and its halt, if any, was cleared | nothing |
| `missed_bars` | warn | several hours were processed in one run | nothing |
| `bar_missing` | warn | a coin's newest hour or hours had no trade (Kraken sends no candle, or a flat candle with zero volume; while no later trade exists the bot treats both as no bar); its position is kept at the last traded price, no new entries in it | nothing |
| `bad_bar` | warn | a bar with impossible prices, or with an opening or closing price more than 25% away from both Kraken's mark and index prices, was ignored (repeats while the bar is within the history window). Highs and lows are not checked, so a spike inside the hour raises nothing | nothing; if it names a coin you hold every hour, look at that coin on Kraken |
| `symbol_delisted` | warn | a coin had no trade (no candle, or only flat zero-volume candles), or could not be fetched, for 72 hours; positions in it were closed on the 72nd silent hour, its orders cancelled | nothing; if the coin is still trading on Kraken, tell a maintainer |
| `inputs_missing` | warn | a data column a strategy needs went empty | watch; while it lasts that strategy cannot signal on that coin |
| `log_rollback` | warn | an earlier run died midway; its half-written lines were removed and the hour redone | nothing |
| `lock_stale` | warn | an earlier run died and left its lock | nothing |
| `strategy_silent` | warn | raised once, when a book starts: its strategy has not one entry signal in all the history the bot holds. Either the market gave it no setup lately, or it needs more history than `feed.window_bars` and will never trade | make sure the window check (under "config/bot.yaml" above) passes for that strategy. If it passes, nothing: the book trades when a setup comes. If it fails, raise `feed.window_bars` |
| `strategy_changed` | info | a book was closed and archived after a config change | nothing |
| `book_error` | critical | a strategy crashed; that book skipped the hour (it is redone later), the others ran. With the kill switch on or a frozen feed the book is still flattened | send the alert's `detail` to whoever maintains the strategy; set that book to another strategy or `null` meanwhile |
| `state_unreadable` | critical | a book's file was damaged; it was archived and the book restarted flat | look in `archive/`; ask a maintainer how the file got damaged |
| `state_too_old` | critical | the bot was down longer than 2000 hours; the book was archived and restarted flat | nothing |
| `config_invalid` | critical | `config/bot.yaml` has an error; nothing ran | fix the config (the message says what is wrong) |
| `tick_error` | critical | anything else went wrong; the run is retried next hour | if it repeats, send `detail` to a maintainer |

## Running in the cloud (GitHub Actions)
- `.github/workflows/paper-bot.yml` wakes the bot every hour at minute 7 and has a "Run workflow" button.
  **It only takes effect once that file is on the repository's default branch** (normally `main`); GitHub
  ignores schedules on other branches.
- It uses no passwords or keys of any kind. It needs permission to save the bot's files: if the first run
  fails with a "permission denied" message while pushing, set Settings -> Actions -> General -> Workflow
  permissions to "Read and write permissions".
- GitHub sometimes starts a few minutes late or skips an hour. The bot catches up on its next run.
- If a run fails, GitHub marks it red and emails the person who last edited the workflow file (check
  Settings -> Notifications -> Actions on your GitHub account). The run's log and `alerts.jsonl` say why.
- GitHub switches scheduled workflows off after 60 days without activity in the repository. If the runs
  stop, open the Actions tab and re-enable the workflow. `status` then says the last tick is hours old.

## Running on an always-on machine instead
Use this or GitHub for a given set of files, never both: two bots writing the same files would each treat
the other's work as a repeated run. Stop the GitHub schedule first (Actions tab -> paper-bot -> "Disable
workflow") and copy the files from the `bot-state` branch into `state/` if you want to keep the history.

```bash
pip install -r requirements.txt
python -m desk.bot.paper tick       # one run now; exit code 1 if something critical happened
python -m desk.bot.paper loop       # run now, then two and a half minutes after every full hour, forever
```
`loop` must be kept alive by a supervisor that restarts it if it ever stops. Nothing is lost by a restart:
the next run redoes the unfinished hour. On Linux, create `/etc/systemd/system/paper-bot.service`
(replace the two paths and the user name):
```ini
[Unit]
Description=Paper trading bot (paper only)
After=network-online.target
Wants=network-online.target

[Service]
User=desk
WorkingDirectory=/home/desk/TRAYDINGCc
ExecStart=/usr/bin/python3 -m desk.bot.paper loop
Restart=always
RestartSec=60

[Install]
WantedBy=multi-user.target
```
then `sudo systemctl enable --now paper-bot` (start, and start again after every reboot),
`systemctl status paper-bot` (is it running), `journalctl -u paper-bot -n 50` (its last lines). Without
systemd, this restart loop in a terminal that stays open does the same job:
```bash
while true; do python -m desk.bot.paper loop; sleep 60; done
```
On your own machine:
- The clock must be right (automatic time setting on); otherwise every run reports `clock_skew`.
- Nobody emails you. Check `python -m desk.bot.paper status` daily, or schedule it: it exits with code 1
  when the bot is not healthy or has not run for two hours.
- The report is not written by itself: `python -m desk.bot.report > state/report.md`.
- If the process is killed hard, it leaves `state/tick.lock`. Runs skip for up to 20 minutes ("another tick
  is running"), then the lock is removed with a `lock_stale` warning and the missed hour is processed.
- `git pull` on the 1st of the month brings the new `data/universe.json` (see below); `loop` picks it up
  without a restart.

## Monthly refresh (1st of each month, UTC)
The ten tradable coins are fixed per month in `data/universe.json`. The file must be extended on the 1st;
until then the bot processes nothing from the new month and raises `universe_stale` every hour. Nothing is
lost: once the file is committed the bot processes the hours it waited.
```bash
python -m desk.data.download        # about 5 minutes, public data
git add data/universe.json data/manifest.json data/symbols_seen.json
git commit -m "Universe for the new month" && git push
```

## If something looks wrong
- **NOT HEALTHY, last tick hours ago**: the runs stopped. Actions tab -> is the workflow enabled, are runs
  red? Open the newest run's log; the last lines name the problem. On your own machine:
  `systemctl status paper-bot`.
- **NOT HEALTHY, "never had usable market data"**: the bot has not yet managed one complete download. The
  `feed_incomplete` alert names what failed.
- **A book shows HALTED**: see the Guardian table for when it lifts. A loss halt lifts by itself at the next
  UTC midnight.
- **HEALTHY but `Trading: nothing`**: no champion is configured, or the kill switch is on.
- **Start a book from scratch**: change nothing in the config; move `<book>.json`,
  `decisions_<book>.jsonl`, `ledger_<book>.jsonl` and `equity_<book>.csv` into a folder under `archive/`.
- **Tests** (no network, about three minutes): `python -m pytest tests/test_engine.py tests/test_bot_*.py -q`

## Deliberately not built
- **Live trading.** `mode: live` is refused by the code, there is no broker connection in the repository
  and no place to put an API key. It will be written and tested with minimum size only after the owner says
  "go live", with a trade-only key that cannot withdraw, kept in a secret store.
- **The automatic monthly refresh** (manual steps above).
- **Notifications of its own.** The only push message is GitHub's email about a failed run.
- Known differences from live trading: a simulated market order fills at the bar's opening price although the
  run happens minutes later (the audit's "one bar late" test bounds the effect); the kill switch and the
  Guardian act once an hour, not within seconds; a simulated stop triggers when the hour's last-trade high or
  low reaches the stop price and fills at the stop price moved by slippage (at the open on a gap), so a brief
  spike in last-trade prices that the mark price never followed can stop a position out, and the same highs
  and lows feed the ATR that sizes each stop. Whether a live stop would trigger there depends on the trigger
  signal chosen for the order (open item in `docs/PROTOCOL.md`, found 2026-12-20). The weekly review checks
  every stop-out against the mark price by hand until that is decided.
