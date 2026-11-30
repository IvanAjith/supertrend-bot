# Forex Paper-Trading Lab (EUR/USD, GBP/USD)

> **Status (30 Nov 2026):** this repository replaced the old Supertrend bot. After testing nine strategy families, ~190 chart indicators/patterns and a machine-learning model on 6.8 years of data,
> **no rule showed a reliable, repeatable edge on EUR/USD or GBP/USD** (see `RESEARCH_SURVEY.md` and `BACKTEST_FINDINGS.md`).
> The live bot therefore runs the least-bad idea (London-open breakout) as a clearly labelled **EXPERIMENTAL paper forward test**. Do not risk real money on its signals.

| Where | What |
|---|---|
| `TELEGRAM_MOCKUPS.md` | Every message the bots send (signals with ₹/$ money lines, pulse, daily journal, weekly meeting, basket) |
| `RESEARCH_SURVEY.md` | What the research and our tests say about every kind of FX signal (chart tools, carry, momentum, COT, news, ML...) and what can honestly be built |
| `BACKTEST_FINDINGS.md` | Every backtest round with numbers, and the pass/fail rule |
| `SUPERTREND_BOT_REVIEW.md` | Why the old Supertrend bot lost (live record + backtest) |
| `BASKET.md` | The carry + momentum basket: rules, lots for Rs 50,000 and other capitals, 18-year results, legal note |
| `basket.py`, `basket_bot.py`, `basket_study.py` | Basket engine (shared by backtest and bot), the daily/monthly paper bot, the test |
| `data_daily/`, `data_rates/` | Daily candles (7 USD pairs, 2008+) and short-term interest rates, refreshed by the **Fetch basket data** workflow |
| `data_cache/` | Hourly candles: EURUSD and GBPUSD from 2020-01, the other 8 pairs from 2024-08 |
| `results/`, `backtest_results/` | Raw outputs of the tests |
| `legacy_supertrend_bot/` | The old bot, its settings and its live paper-trade history (19 closed trades, -4.55R) - kept for reference, its workflow is disabled |
| `.github/workflows/forex-bot.yml` | Runs the bot every 15 minutes on GitHub Actions (state and journal on the `forex-data` branch) |

Secrets used: `TELEGRAM_TOKEN`, `CHAT_ID`, `TWELVE_DATA_KEY` (unchanged from the old bot). Telegram commands: `/status /trades /pnl /summary /basket /close PAIR /help`.

**What you receive:** 🟩/🟥 BUY/SELL SIGNAL (ladder with entry, targets, stop, ₹ and $ amounts, margin) - 🔭 MARKET PULSE at 06/09/12/15 UTC - ⚡ APPROACHING A CALL when price nears the London trigger - target/stop messages - 🔚 daily summary and 📓 DAILY JOURNAL (21:00 UTC) - 📊 weekly meeting (Friday) - 📊 monthly basket update. Pulse hours: `PULSE_HOURS_UTC` in `config.py`.

---

# Forex Paper-Trading Signal Bot

A rules-based bot that watches 10 liquid forex pairs, sends a **Telegram alert** when a high-quality setup lines up (entry, two
targets, stoploss, paper position size, reasons), **paper-trades** every alert on a virtual $300 account (set `START_EQUITY` in config.py; size is rounded down to 0.01-lot steps), and **journals every
trade with a lesson**. It is the forex counterpart of the Indian NSE options bot and keeps the same flow:

| Indian bot | Forex bot |
|---|---|
| Score 0-100 (momentum, volume, OI, IV), alert at 70 | Score 0-100 (trend alignment, ADX, setup quality, volatility regime, session, room to run), alert at 70 |
| 👀 heads-up at 65-69, silent shadow trades at 60-69 | same (65 heads-up, 60-69 tracked silently) |
| Session scan 09:20-14:45 IST, square-off 15:10 | London + New York hours only (06-18 UTC), everything flat at 20:00 UTC Friday |
| 3 targets, stop to cost after T1 | T1 = 1R closes 50% and moves the stop to break-even, rest trails 2-2.5 ATR to T2 = 2.5-3R |
| Paper trader with 1% slippage | Paper trader with real spread + slippage per pair |
| Trade journal + weekly review, "bot recommends, you approve" | same (`journal/`, `weekly_review.py`) |
| GitHub Actions session | GitHub Actions run every 15 min (FX is 24/5, so no 6-hour session), state kept on a `forex-data` branch |
| Telegram commands `/status /trades /pnl ...` | same, answered at the next 15-minute run |

**Paper only. No broker connection, no orders.** Nothing here is financial advice.

---

## READ THIS FIRST: what is proven and what is not

* The code, the risk rules and the live flow are tested (`python -m pytest tests`): trade-manager logic, no look-ahead in the
  signals, idempotent runs, a late run replays stops correctly, an end-to-end replay of the live bot.
* **The strategies have NOT been validated on real market data yet.** The build environment could not download FX history, so the
  only backtest run so far used *synthetic* data (which contains trends by construction, so its profits mean nothing). The
  engine is ready: run the one command below on your own machine and judge the strategies on real candles **before** trusting
  the defaults in `config.py`.
* Retail forex is hard. Broker disclosures typically show roughly 70-80% of retail CFD accounts losing money. Win rates of
  strategies like these are 40-60%; the edge, if any, is small and shows up only after many (100+) trades. No score or rule
  can promise profit. What this bot CAN do is keep each loss small, stop trading when it is wrong, and show you the evidence.

## Step 1 - run the real backtest (10 minutes, free, no key)

```bash
pip install -r requirements.txt
# with your Twelve Data key (about 2.5 years, takes ~5 min because of the free plan's 8 requests/minute):
TWELVE_DATA_KEY=your_key python backtest.py --provider twelvedata --days 900 --compare
# or without any key:
python backtest.py --provider yahoo --days 700 --compare
```

It downloads hourly candles for all pairs (cached in `data_cache/`), then writes `backtest_results/report.md`:

1. each strategy alone and combined, **in-sample (first 60%) vs out-of-sample (last 40%)**, with costs charged;
2. a **random-entry baseline** with the same exits and costs - a strategy that cannot beat it has no edge;
3. a signal study by **score band, strategy, pair, entry hour, exit type** (is a higher score really better?);
4. a **sensitivity grid** (stop width x alert threshold): look for a plateau, not one lucky cell.

Decision rule: keep a strategy only if, **out of sample**, it has avg R > 0, profit factor > ~1.2, 100+ trades, and clearly beats
the random baseline. Then set `ACTIVE_STRATEGIES` and `ALERT_SCORE` in `config.py` from the report. Longer history (5-10 years,
from Dukascopy or MT5 exports) can be dropped in as `data_cache/<PAIR>_H1.csv` (`time,open,high,low,close`, UTC) and used with
`--provider csv`; that is the better test, Yahoo's 2 years is a minimum.

## The strategies (all on H1 candles, signal at the close, entry on the next candle)

Chosen because they are the best-documented families in FX and need no volume or order-book data. Priors, not promises:

| Strategy | Idea | Prior |
|---|---|---|
| `trend_pullback` | H4 trend (EMA50 vs EMA200, completed candles only) + daily trend; buy the dip to the H1 EMA20 zone when a candle closes back with the trend (RSI 40-65, ADX > 18) | Time-series trend/momentum has the longest evidence in FX; entering on pullbacks improves the stop distance. Low win rate in ranges. |
| `breakout` | Close beyond the previous 24 h extreme with a strong candle, H4 trend agreeing, ADX rising, volatility expanding | Classic Donchian/turtle logic on a shorter horizon; costs matter more here. |
| `london_breakout` | First close beyond the Asian-session range (00-07 UTC) during 07-11 UTC, trend not against it | Popular, structural (liquidity arrives at the London open), but the edge is thin and decays. |
| `rsi2_reversion` | Fade an RSI(2) extreme against the H4 trend in a calm market (research only, not active) | Works in ranges, fails in trends with fat tails. Off by default. |

Not included on purpose: **carry** (the best long-run FX premium, but it needs holding positions and swaps, not intraday signals),
martingale/grid/averaging-down (they hide risk until a blow-up), news-spike scalping (needs tick data and a real broker).

### The score (0-100, same spirit as the Indian bot: how many conditions line up, NOT a win probability)

| Component | Points |
|---|---|
| Trend alignment: H4 agrees 20, daily agrees +10 | 30 |
| Momentum: ADX above 15, 1 point each, max 20 | 20 |
| Setup quality: strategy base + 5 for a confirming candle | up to 25 |
| Volatility regime: ATR near normal = 10, dead or explosive = less | 10 |
| Session: London/NY overlap 10, London morning 8 | 10 |
| Room to run: distance to the 20-day extreme in R | 5 |
| Confluence: +3 per extra strategy pointing the same way | bonus |

The backtest's "by score band" table tells you whether the score deserves its role. If higher scores do not do better out of
sample, lower the weight of the components that do not help (or drop the threshold idea).

## How losses are minimised (the part that matters most)

| Rule | Value (config.py) |
|---|---|
| Risk per trade | 1% of equity at the stop; **halved** while 5% below the equity peak |
| Stop | 1.5-2 x ATR(14) on H1 (volatility-based, never fixed pips); the loss at the stop is the same dollar amount on every pair |
| Break-even | after Target 1 (1R) the stop moves to entry and about half is banked, in whole 0.01-lot steps. A single 0.01 lot cannot be split, so then nothing is sold and only the stop moves |
| Max open trades / total open risk | 4 / 3% of equity (trades already at break-even count 0) |
| Currency exposure | at most 2 trades leaning the same way on one currency (e.g. never 3 short-USD trades: that is one bet) |
| Daily / weekly loss limit | -3% / -6%: no new trades until the next day / week |
| Loss streak | 4 losses in a row -> 24 h pause |
| Drawdown circuit breaker | -12% from the peak -> 72 h pause, then back at half risk |
| Hours | only signals closing 06-18 UTC; none on Friday after 15 UTC; **all flat at 20:00 UTC Friday** (no weekend gap) |
| News | built-in NFP window; add FOMC/CPI/ECB etc. to `news_events.csv` (60 min before to 30 min after) |
| Costs | trade skipped if spread + slippage exceed 12% of the stop distance |
| Staleness | a signal older than 45 minutes, or with price already moved 0.5 ATR, is not traded |

## Telegram messages

Entry alert (🚨), 👀 heads-up, 🎯 target / 🛑 stop / 🔒 break-even / 📈 trailing exits (each with pips and dollars), 🟢 morning "bot online",
🔚 daily summary at 21:00 UTC (each trade, day total, silent-tracking and skipped-signal lines), 🧪 nightly learning note, 📊 Friday
weekly review, ⚠️ data feed down / ✅ recovered, ❌ run failed. Commands: `/status /trades /pnl /summary /close PAIR /help`.

Without Telegram credentials every message is printed to the console and appended to `outbox.log` - handy for testing.

## Journal and weekly review

Every closed trade (including silent ones) is written to `journal/YYYY-MM-DD.md` and `journal/trades.jsonl` with: why it was taken,
what happened (best/worst R, target reached, exit type), measured **warning factors** (stopped within 3 h, against the daily trend,
weak ADX, chasing, stretched RSI, thin session, heavy costs, barely-passing score, Friday, never worked, gave back a winner) and a
**lesson**. Warnings are hints, not proof. `weekly_review.py` (Friday) groups all trades by strategy, pair, direction, score band,
session and exit; checks alerted-vs-silent to test the threshold; and reports a factor as a finding only with 8+ trades each side
and a 15-point win-rate gap. **The bot never edits its own rules** - you approve at most one change per week, then watch.

## Deploy (free, GitHub Actions)

1. Make this folder the root of a **new GitHub repository** (public repos get unlimited Actions minutes; the bot contains no secrets).
2. Settings -> Secrets -> Actions: `TELEGRAM_TOKEN`, `CHAT_ID`, `TWELVE_DATA_KEY` (the same names as the supertrend-bot). Use a NEW Telegram bot token, or disable the old workflow first: two bots polling one token steal each other's commands.
3. Actions -> **Forex paper bot** -> Run workflow once; you should get "Forex paper bot online". It then runs every 15 minutes
   (Sunday evening to Friday). State and journal are committed to the `forex-data` branch.
4. Friday 21:30 UTC the weekly review is sent. Read it, change at most one rule.

Run locally: `python main.py --once` (Yahoo data) or `python main.py --replay 10 --mock` (end-to-end test with fake data).

## Known limitations (be honest when reading results)

* Live data comes from Twelve Data when `TWELVE_DATA_KEY` is set (free plan: 800 requests/day; the bot uses about 250-400: H1 candles once an hour,
  15-minute candles only for pairs with an open trade), otherwise from Yahoo (unofficial, may rate-limit cloud IPs; the bot reports "data feed down").
  Both are mid prices. `data.py` has a provider interface for swapping in a broker API.
* Costs are assumed (`PAIRS[...]["spread_pips"]`), not measured. Real spreads widen at rollover and during news. Swap is ignored.
* 15-minute polling: a stop can be exceeded by a fast move (the paper fill assumes the stop price plus slippage; a gap fills at the open).
* Several strategies are correlated by design (all trend-based). In a choppy year all of them lose together.
* A few weeks of paper trades is a small sample; judge on 100+ trades, and only then think about real money (a regulated broker,
  tiny size, and your country's rules on leveraged FX).

## Files

`config.py` all settings - `strategies.py` features, signals, score, gates - `trade.py` the trade manager (shared by backtest and live)
- `account.py` paper account and risk rules - `backtest.py` portfolio backtest and comparison report - `live.py` one live cycle -
`main.py` CLI / replay - `telegram_notifier.py` - `journal.py` - `weekly_review.py` - `data.py` Yahoo / CSV / synthetic providers -
`indicators.py` - `SUPERTREND_BOT_REVIEW.md` (why the old bot lost and what changed) - `tests/` - `.github/workflows/` - `news_events.csv`


## Speed: how fast a call reaches you (read this)
* **GitHub's own 15-minute schedule is unreliable** - on 30 Nov 2026 it never fired once in 2 hours for this repo. The bot therefore needs an OUTSIDE TIMER that starts it every 5 minutes (the old Supertrend bot used one; it must be re-pointed).
* **cron-job.org setup:** open your existing job (or create one) -> URL `https://api.github.com/repos/IvanAjith/supertrend-bot/actions/workflows/forex-bot.yml/dispatches`, method POST, headers `Authorization: Bearer <your GitHub token>`, `Accept: application/vnd.github+json`, body `{"ref":"main"}`, schedule every 5 minutes. (If you used the old URL ending in `bot.yml`, just change it to `forex-bot.yml`; the same token works.)
* **What a run does now:** one run lasts up to ~4.5 minutes. Around each hourly candle close it waits for the candle and asks for it every 20 seconds, so a signal reaches Telegram about a minute after the candle closes. While a real trade is open it checks the live price against your stop and targets every ~2.5 minutes (messages are not 15 minutes late, and stops/targets are also checked against every 15-minute candle, so nothing between checks is missed).
* **Late signals:** if a run is late, the signal is still sent for up to 2 hours as long as price has not moved more than 0.5 ATR, and the alert says how late it is. Otherwise you get a "MISSED CALL" message and the signal is tracked silently, so the journal shows what lateness costs.
* **Best protection against any delay:** put the stop and targets in as orders at your broker when you enter, so the broker, not Telegram, closes the trade.
