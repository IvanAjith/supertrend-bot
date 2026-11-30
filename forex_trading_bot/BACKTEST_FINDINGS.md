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
