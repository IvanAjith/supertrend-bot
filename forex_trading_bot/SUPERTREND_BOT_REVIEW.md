# Review of the supertrend-bot (live paper results, 6 Oct - 30 Nov 2026) and what changed

## What the live record says (19 closed trades + 1 open, `paper_trades.json`)

| | |
|---|---|
| Result | 6 wins, 13 losses = **32% winners**, **-4.55R**, -$28.08 on the $300 account (balance $271.92) |
| Needed to break even | at 1:1.5 with ~1.5 pip costs: about **42-43% winners** |
| Frequency | about 2-3 calls a week (two pairs, one flip each every few days) |
| Average stop | **57 pips** (range 29-96); risk $3-10 per trade on a $300 account = **1-3% each**, uncontrolled |
| Holding time | median **33 hours**; one trade held 190 hours |
| Losers | on average they had been **+0.49R in profit** before reversing; 7 of 13 reached +0.5R, 1 reached +1R |
| By session | London 9 trades -4.2R, Asia 6 trades -1.2R, New York 3 trades **+1.9R** |
| By direction | longs 11 trades **-6.3R**, shorts 8 trades +1.8R |
| By pair | GBP/USD 9 trades -4.3R, EUR/USD 10 trades -0.3R |

Small sample, so none of the splits is proof. The point is the overall level: 32% winners against ~43% needed.

## Why: the strategy has no measurable edge, and the README already says so

* The repo's own 2012-2022 backtest: **both pairs profit factor 1.04** (+16R in 10 years), **EUR/USD 0.90 (losing)**, 6 of 11 years losing.
  A profit factor of 1.04 disappears with a slightly wider real spread. Live results (-0.24R per trade) are consistent with that.
* The signal is a **Supertrend flip with factor 4.5**. The flip happens only after price has broken a band 4.5 ATR wide, so you enter *after*
  the move, with the stop at the far side of that band (57 pips) and a 1.5R target (about 85 pips). Trades take days and reverse often.
* **Nothing manages the trade.** No break-even stop, no partial profit: a trade that is +0.8R can still end -1R (it happened 7 times).
* **No quality filter:** any hour (Asia is thin), any weekday, with or without the larger trend, any volatility, any news.
* The learning loop only tunes factor 4-5 and RR 1.3-1.7 on a signal that has no edge. Tuning cannot create an edge that is not there,
  and with ~3 trades a month it cannot learn from live results either (it correctly refuses to).
* Two pairs, one signal type: a handful of calls a week, so few trades to learn from, and the account depends on a coin-flip-sized edge.

## What the new bot does differently

| Problem | Old bot | New bot |
|---|---|---|
| Entry timing | after a 4.5 ATR break (late) | buys pullbacks in an established H4+daily trend, or breakouts with trend agreement, or the London-open range break |
| Stop | 4.5 ATR (~57 pips) | 1.5 ATR (~15-25 pips), so the same $ risk buys a trade that resolves in hours |
| Risk | whatever 0.01 lot costs ($3-10, up to 3%) | 1% (halved in drawdown), position rounded down to 0.01 lot, trade skipped if 0.01 lot would risk over 2x budget |
| Trade management | none | 50% off at 1R, stop to break-even, rest trails; flat on Friday evening |
| Filters | none | London/New York hours only, news blackout, ADX/volatility regime, cost-to-stop ratio, currency-exposure cap, daily/weekly loss limits |
| Pairs | 2 | 10 liquid pairs (more opportunities WITHOUT lowering the quality bar) |
| Evidence | one in-sample backtest | in-sample vs out-of-sample, random-entry baseline, your old Supertrend as a benchmark, score-band study, sensitivity grid |
| Learning | monthly parameter tweak | journal with measured warning factors per trade, weekly review, one change per week |

**Honest limits.** These changes follow well-known good practice, but they are not proof of profit. The new strategies must beat
the old Supertrend **and** a random baseline on real data out of sample (`python backtest.py --compare`) before the defaults are trusted.
A better edge does not mean more calls: quality filters mean you will often see 0-2 calls on a quiet day. More calls with
the same quality only come from more pairs/timeframes, never from lowering the bar.

## Carried over from your repo
Telegram secret names (`TELEGRAM_TOKEN`, `CHAT_ID`), the Twelve Data feed and `TWELVE_DATA_KEY`, the $300 account, 0.01-lot sizing,
the GitHub Actions + committed-state design, IST times in alerts, commands `/status /trades /pnl /summary /close /help`, the guarded
"bot recommends, you approve" learning rule.
Not carried over (yet): the TradingView Pine scripts (they replicate the old Supertrend), rupee amounts, the `/approve` parameter-tuning flow.
