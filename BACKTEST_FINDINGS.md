# Real-data backtest results (Twelve Data, 10 pairs, 2024-08 to 2026-11, H1) - run 30 Nov 2026

Setup: $300, 1% risk, spread 1.0-2.5 pips + 0.3 pip slippage (deliberately conservative), in-sample = first 60%, out-of-sample (OOS) = last 40%.
Decision rule written in advance: OOS avg R > 0, profit factor > 1.2, 100+ trades, clearly better than the random-entry baseline.

## Verdict: none of the strategies passes. Do not trade these signals.

| Strategy (OOS) | trades | win% | avg R | PF | vs random (PF 0.89) |
|---|---|---|---|---|---|
| trend_pullback | 287 | 49 | -0.11 | 0.74 | **worse** |
| breakout | 118 | 47 | -0.10 | 0.85 | same |
| london_breakout | 152 | 53 | -0.01 | 1.03 | slightly better, still ~zero |
| rsi2_reversion | 89 | 46 | -0.20 | 0.62 | worse |
| combo | 369 | 49 | -0.09 | 0.80 | worse |
| OLD Supertrend (GBPUSD+EURUSD) | 129 | 39 | -0.09 | 0.81 | same (see caveat) |
| RANDOM entries | 132 | 51 | -0.05 | 0.89 | - |

## What the numbers really say
1. **No directional edge.** The share of trades that reached +1R before the stop was 47.6% in-sample and 50.2% out-of-sample for all signals together.
   A coin flip is 50% before costs. The random baseline reached 47-50%. The signals are not better than chance at picking direction on H1.
2. **The score is decoration.** Correlation of score with result: -0.06 in-sample, -0.04 out-of-sample. The 90+ band was among the worst. ADX does not help either (-0.04/-0.06).
   The score weights were my judgement, and the data does not support them.
3. **Costs are heavy at this horizon.** Random entries lose about 0.10R per trade: spread plus slippage is roughly 10% of a 1.5 ATR stop on H1.
   Any H1 strategy needs about +0.10R of real edge just to break even. With a tighter-spread broker (0.2-0.5 pip) this gets 2-3x smaller, but the signals still showed no edge before costs.
4. **Wider stops hurt less:** at 2.0 ATR every combo variant was close to break-even (avg R ~0.00, PF 0.91-0.93) against -0.10R at 1.5 ATR. That is the cost effect, not an edge.
5. **Slice mining finds nothing.** 24 slices (strategy, pair, direction, hour) were checked; 1 was positive in both halves (hour 06 UTC: +0.01R in-sample, +0.07R OOS). By chance about a quarter of slices (6) would be. That is noise.
6. **Your old Supertrend** is also about zero: in-sample PF 1.13, out-of-sample 0.81. Consistent with your live result (-4.5R over 19 trades). The old-bot rows in this run applied a Friday close that the old bot never had (fixed afterwards in `backtest.py`), so treat their exact numbers as approximate; the conclusion does not depend on them.
7. **What works:** the trade-management machinery. Break-even and trailing exits produced +0.4R, +0.7R and +1.7R per winner while stops cost -1.0R, and the 1% risk rule plus circuit breakers capped losses (the drawdowns of -30% to -50% were reached only because 700+ trades with -0.1R each compound against you; the breakers tripped 7-10 times).

## What this means
Technical entries on H1 candles for liquid FX pairs, after realistic costs, behave like random entries in this 2-year sample.
That is also what the academic and broker-statistics literature suggests for retail FX. The honest conclusion is not "tune the parameters".

## Next experiments (decided in advance, so we do not data-mine)
| # | Experiment | Why it might differ |
|---|---|---|
| E1 | Same strategies on **H4** candles | stops 2-3x wider, costs fall from ~10% to ~3% of R; fewer trades |
| E2 | **Daily Donchian / time-series trend** (20 and 55 day breakouts), weekly management | the best-documented FX effect; costs are negligible at this horizon |
| E3 | Re-run with **realistic broker costs** (0.3 pip + 0.2 slippage) | shows whether any H1 edge is just hidden by my conservative costs |
| E4 | Longer history (5-10 years) if you can export it | 2 years is too short to separate a small edge from luck |

A strategy must pass the same rule (OOS avg R > 0, PF > 1.2, 100+ trades, beats random) to go live. If none does, paper-trade only for learning.

---
# Follow-up: experiments E1-E3 on the real data (run 30 Nov 2026, `research.py`)

Same 10 pairs and 2024-08 to 2026-11 candles, no parameter tuning, one trade per pair at a time, results in R with a 95% bootstrap interval
(if the interval includes 0, the result cannot be told from luck). Each experiment is compared with random entries using the same exits and costs.
Sanity check: the daily-Donchian code makes +1.6R per trade on synthetic data that contains trends (random entries +0.4R), so it is not broken.

## Result: nothing beats random entries on any timeframe, with conservative or realistic costs

| Experiment (all pairs, all dates) | trades | avg R [95% CI] | PF | random entries, same exits |
|---|---|---|---|---|
| H1 trend_pullback | 4159 | -0.19 [-0.21,-0.16] | 0.65 | -0.13 |
| H1 breakout | 1181 | -0.11 [-0.17,-0.05] | 0.78 | -0.13 |
| H1 london_breakout | 2054 | -0.08 [-0.13,-0.04] | 0.84 | -0.13 |
| H4 trend_pullback | 1340 | -0.12 [-0.16,-0.06] | 0.76 | -0.07 |
| H4 breakout | 403 | -0.05 [-0.14,+0.05] | 0.89 | -0.07 |
| Daily Donchian 55/20 | 92 | -0.56 [-0.76,-0.32] | 0.28 | -0.31 |
| Daily Donchian 20/10 | 172 | -0.25 [-0.41,-0.07] | 0.57 | -0.13 |
| ECN costs: H1 london_breakout | 2054 | -0.03 [-0.08,+0.01] | 0.94 | -0.08 |
| ECN costs: H4 breakout | 403 | -0.02 [-0.11,+0.07] | 0.95 | -0.07 (conservative) |

## What it means
* **E1 (H4):** wider stops cut the cost drag (random entries: -0.13R on H1 vs -0.07R on H4) but the signals still do not beat random. H4 breakout is the closest to zero (-0.05R, interval includes 0).
* **E2 (daily trend following):** losing, and worse than random out of sample (0 winners in 32 trades). 2025-26 was a year of failed breakouts: only 12-22 daily 55-day-breakout days a year on EUR/USD and GBP/USD.
  Only 92-172 trades: weak power, and two years cannot judge a trend-following system that needs long trends. A 10-year test would be the fair one.
* **E3 (ECN costs):** realistic spreads roughly halve the cost drag for everyone. London breakout and H4 breakout reach about -0.03R and -0.02R: break-even, not profit.
  A strategy that is break-even before brokerage commissions, swaps and real-world slippage does not make money.
* **Conclusion:** on 2.2 years of data, simple technical entry rules on liquid FX pairs are statistically indistinguishable from random entries minus costs.
  That does not prove no edge exists anywhere, only that none of these (and not the old Supertrend either) shows one that you could act on.

## Recommendation
1. Do not send trade "calls" from any of these strategies, and do not merge `forex-bot` into `main` for live alerts.
2. Keep the bot as a **paper-trading lab** only if you want to keep learning: the infrastructure (data, risk rules, journal, review) works and is reusable.
3. If you want to keep looking for an FX edge, the remaining honest options need different information, not different indicators: 5-10 years of history (Dukascopy export),
   interest-rate carry plus cross-sectional momentum on daily data, or event/news-driven models. Each is a larger project with a real chance of finding nothing.
4. Apply the same test (random-entry baseline, out-of-sample, confidence interval) to the Indian options bot's journal before trusting its alerts.

---
# Round 2: EUR/USD + GBP/USD on 6.8 years (2020-01 to 2026-11), `research2.py` - run 30 Nov 2026

Rules fixed before looking: develop on 2020-01..2023-06, untouched test 2023-07..2026-11. Pass = avg R > 0 in BOTH halves, test PF > 1.2, enough trades,
clearly above random entries with the same exits and costs. Nine ideas tried (the earlier five plus H4 EMA cross with trailing stop, daily RSI(2) with the 200-day trend, monthly momentum).
Caveat: EUR/USD and GBP/USD move together, so the trades are not independent and every confidence interval here is narrower than it should be.

| Idea (ECN costs, avg R per trade) | development | test | verdict |
|---|---|---|---|
| H1 London-open breakout | -0.02 (706) | **+0.07** (647) [-0.01,+0.15], PF 1.16 | sign flips between halves; interval includes 0; closest to something |
| H1 breakout | -0.05 | -0.01 | zero |
| H1 trend pullback | -0.06 | -0.11 | negative, below random |
| H4 breakout / pullback | -0.02 / -0.06 | -0.03 / -0.03 | zero |
| H4 EMA20/50 cross, 3 ATR trailing stop (C7) | -0.02 | +0.03 [-0.11,+0.18] | zero (win rate 33%, big winners offset small losers) |
| Daily RSI(2) + 200-day trend (C4) | +0.03 | +0.00 | zero, **with a 62-69% win rate** |
| Daily Donchian 20/10 and 55/20 | -0.19 / -0.14 | -0.36 / -0.68 | clearly negative |
| Monthly 6-month momentum (C1) | +0.31 | **-0.44** [-0.74,-0.13] | worked 2020-22, then flipped and lost |
| Random entries, same exits | -0.01 | -0.06 | the benchmark |

**Result: no idea passes.** Nothing is positive in both halves with a margin; the best (London breakout) is break-even-to-slightly-positive and the interval includes zero.
Lessons worth keeping:
* **Win rate is not edge.** Daily RSI(2) wins 62-69% of trades and earns exactly zero. A strategy can be "accurate" and not profitable.
* **Regimes flip.** Momentum made +0.31R a month in 2020-22 and lost -0.44R in 2023-26. What looked like an edge in one period reversed in the next, which is exactly what out-of-sample testing is for.
* **Costs decide the marginal cases.** ECN-level costs lifted London breakout from +0.02R to +0.07R in the test half. Your broker's real spread matters as much as the strategy.
* On EUR/USD and GBP/USD alone, with 6.8 years of data, simple technical entry and exit rules do not show a reliable, repeatable edge.

## What the live bot does now
It runs the London-open breakout as a clearly labelled **forward test** (paper only). It is the least-bad candidate, not a validated one: the labelled alerts stay until a strategy passes this test.

---
# Round 3: the whole chart toolbox and machine learning (30 Nov 2026)
See `RESEARCH_SURVEY.md` for the full survey. Headline: **0 of 382 signal tests (about 190 distinct indicators/patterns/time rules, H1 and H4) are real winners**; mean net result -0.05 ATR per trade in development and -0.07 in the untouched half with ECN costs; the development leaders all faded out of sample.
Gradient boosting on ~190 indicators (walk-forward 2022-26): 50.2-50.9% accuracy, confident-call slice +0.02 ATR per trade, not significant. Details in `results/indicator_zoo.md` and `results/ml_test.md`.


---
# Round 4: carry + momentum basket, 18 years of daily data (30 Nov 2026) - see `BASKET.md` and `results/basket_study.md`
* Variants (mode x K x stop) at Rs 5 lakh: Sharpe between -0.60 and +0.30 in the development half (2008-2019) and between -0.21 and +0.24 in the test half. Nothing is positive in both halves with a margin.
* Versus random currency picks (80 seeds): percentile 39-57 development, 84-88 test.
* Attribution: carry's interest income (+$536) is cancelled by its price losses (-$897); momentum lost on both.
* At Rs 50,000 the 0.01-lot minimum forces ~3.3-4x leverage with one long and one short leg; the account can be knocked out of the strategy by a ~30% drawdown.
