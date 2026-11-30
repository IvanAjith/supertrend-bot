# Indicator zoo: the whole chart toolbox on EURUSD + GBPUSD, 2020-2026

Development 2020-01..2023-06, untouched test 2023-07..2026-11. Results in ATR units per trade after costs.

## ECN-level costs (0.3-0.5 pip spread + 0.2 slippage per side)

* Tests run: **382** (signal x timeframe x holding period; EURUSD+GBPUSD pooled, net of costs, non-overlapping trades).
* Mean net result per trade over ALL tests: development **-0.049 ATR**, untouched half **-0.067 ATR** (negative = costs; a market with no edge sits slightly below zero).
* Share of tests with positive net result: development 25%, untouched half 23%.
* Development 'winners' (t > 2, net positive): **0**. Of those, positive in the untouched half: **0** (0%), mean untouched result +nan ATR.
* Random-signal null (598 random strategies): development 'winners' (t>2): 4 (1% of random strategies), positive in the untouched half: 25%, mean untouched result -0.078 ATR. Real signals: 0% winners. Edge over chance = the gap between these two rates.
* Passing the strict bar (net positive in BOTH halves and untouched-half t > 3, roughly a 1-in-382 luck bar): **0**.

**The 12 best in development, and what happened to them in the untouched half** (winner's curse check):

| signal | tf | hold | n_is | R_is | t_is | n_oos | R_oos | t_oos |
|---|---|---|---|---|---|---|---|---|
| time:short every Fri open | H1 | 24 | 355 | 0.403 | 1.856 | 356 | -0.118 | -0.654 |
| time:short every Fri open | H4 | 3 | 357 | 0.157 | 1.800 | 356 | -0.121 | -1.526 |
| time:short every Thu open | H4 | 12 | 355 | 0.187 | 1.326 | 352 | 0.130 | 0.976 |
| revert:250-bar return fade | H1 | 6 | 64 | 0.298 | 1.247 | 37 | -0.216 | -0.575 |
| revert:Stochastic(14,3) cross in zone | H1 | 24 | 1305 | 0.125 | 1.238 | 1359 | 0.121 | 1.179 |
| revert:10-bar return fade | H1 | 6 | 320 | 0.140 | 1.197 | 305 | -0.027 | -0.242 |
| time:long every Mon open | H1 | 24 | 356 | 0.203 | 1.196 | 352 | 0.162 | 0.863 |
| levels:prior-day high/low fade | H1 | 24 | 1169 | 0.118 | 1.141 | 1167 | 0.117 | 0.922 |
| pattern:inside bar breakout | H4 | 12 | 513 | 0.118 | 1.093 | 520 | -0.146 | -1.298 |
| pattern:three same-colour candles follow | H4 | 12 | 638 | 0.099 | 1.066 | 685 | -0.055 | -0.585 |
| session:Asian-range breakout at London open | H1 | 6 | 1341 | 0.072 | 1.054 | 1235 | 0.018 | 0.238 |
| time:short every day at 09h | H1 | 6 | 1782 | 0.064 | 1.039 | 1956 | -0.013 | -0.213 |

**The 10 most consistent (positive in both halves, ranked by the weaker half's t-stat):**

| signal | tf | hold | n_is | R_is | t_is | n_oos | R_oos | t_oos |
|---|---|---|---|---|---|---|---|---|
| revert:Stochastic(14,3) cross in zone | H1 | 24 | 1305 | 0.125 | 1.238 | 1359 | 0.121 | 1.179 |
| time:short every Thu open | H4 | 12 | 355 | 0.187 | 1.326 | 352 | 0.130 | 0.976 |
| levels:prior-day high/low fade | H1 | 24 | 1169 | 0.118 | 1.141 | 1167 | 0.117 | 0.922 |
| time:long every Mon open | H1 | 24 | 356 | 0.203 | 1.196 | 352 | 0.162 | 0.863 |
| pattern:big candle (2 ATR) fade | H4 | 3 | 212 | 0.054 | 0.753 | 246 | 0.101 | 1.307 |
| pattern:big candle (2 ATR) fade | H4 | 12 | 187 | 0.109 | 0.647 | 213 | 0.188 | 1.027 |
| revert:RSI(14) <20/>80 | H1 | 6 | 163 | 0.105 | 0.725 | 231 | 0.077 | 0.500 |
| revert:z-score(50) beyond 2 fade | H4 | 12 | 273 | 0.074 | 0.498 | 294 | 0.104 | 0.776 |
| time:short every Thu open | H1 | 24 | 355 | 0.095 | 0.449 | 352 | 0.317 | 1.558 |
| time:short every Tue open | H4 | 12 | 356 | 0.086 | 0.626 | 355 | 0.064 | 0.410 |

**By family (mean net result per trade, ATR units):**

| family | tests | R_is | R_oos | share_pos_oos |
|---|---|---|---|---|
| breakout | 20 | -0.050 | -0.140 | 0.000 |
| candles | 28 | -0.038 | -0.056 | 28.571 |
| levels | 16 | -0.055 | -0.047 | 25.000 |
| mean-reversion | 59 | -0.019 | 0.035 | 49.153 |
| momentum | 43 | -0.056 | -0.152 | 20.930 |
| session | 4 | -0.051 | -0.065 | 50.000 |
| time-of-day | 136 | -0.045 | -0.062 | 16.912 |
| trend | 76 | -0.078 | -0.097 | 14.474 |

## Conservative costs (1.0-1.2 pip spread + 0.3 slippage per side)

* Tests run: **382** (signal x timeframe x holding period; EURUSD+GBPUSD pooled, net of costs, non-overlapping trades).
* Mean net result per trade over ALL tests: development **-0.095 ATR**, untouched half **-0.129 ATR** (negative = costs; a market with no edge sits slightly below zero).
* Share of tests with positive net result: development 11%, untouched half 13%.
* Development 'winners' (t > 2, net positive): **0**. Of those, positive in the untouched half: **0** (0%), mean untouched result +nan ATR.
* Random-signal null (598 random strategies): development 'winners' (t>2): 3 (1% of random strategies), positive in the untouched half: 0%, mean untouched result -0.141 ATR. Real signals: 0% winners. Edge over chance = the gap between these two rates.
* Passing the strict bar (net positive in BOTH halves and untouched-half t > 3, roughly a 1-in-382 luck bar): **0**.

**The 12 best in development, and what happened to them in the untouched half** (winner's curse check):

| signal | tf | hold | n_is | R_is | t_is | n_oos | R_oos | t_oos |
|---|---|---|---|---|---|---|---|---|
| time:short every Fri open | H1 | 24 | 355 | 0.347 | 1.594 | 356 | -0.187 | -1.036 |
| time:short every Fri open | H4 | 3 | 357 | 0.130 | 1.483 | 356 | -0.155 | -1.951 |
| time:short every Thu open | H4 | 12 | 355 | 0.159 | 1.129 | 352 | 0.096 | 0.718 |
| revert:250-bar return fade | H1 | 6 | 64 | 0.237 | 0.993 | 37 | -0.284 | -0.754 |
| time:long every Mon open | H1 | 24 | 356 | 0.146 | 0.859 | 352 | 0.090 | 0.481 |
| revert:5-bar return fade | H4 | 12 | 49 | 0.282 | 0.848 | 44 | -0.118 | -0.294 |
| pattern:inside bar breakout | H4 | 12 | 513 | 0.090 | 0.837 | 520 | -0.182 | -1.613 |
| pattern:three same-colour candles follow | H4 | 12 | 638 | 0.072 | 0.772 | 685 | -0.091 | -0.958 |
| momentum:20-bar return sign | H1 | 24 | 177 | 0.201 | 0.759 | 138 | -0.662 | -1.621 |
| revert:Stochastic(14,3) cross in zone | H1 | 24 | 1305 | 0.069 | 0.690 | 1359 | 0.048 | 0.463 |
| trend:CCI(20) +-100 breakout | H4 | 12 | 584 | 0.067 | 0.684 | 623 | -0.282 | -2.619 |
| revert:10-bar return fade | H1 | 6 | 320 | 0.074 | 0.636 | 305 | -0.124 | -1.126 |

**The 10 most consistent (positive in both halves, ranked by the weaker half's t-stat):**

| signal | tf | hold | n_is | R_is | t_is | n_oos | R_oos | t_oos |
|---|---|---|---|---|---|---|---|---|
| time:short every Thu open | H4 | 12 | 355 | 0.159 | 1.129 | 352 | 0.096 | 0.718 |
| pattern:big candle (2 ATR) fade | H4 | 12 | 187 | 0.084 | 0.498 | 213 | 0.155 | 0.843 |
| time:long every Mon open | H1 | 24 | 356 | 0.146 | 0.859 | 352 | 0.090 | 0.481 |
| revert:Stochastic(14,3) cross in zone | H1 | 24 | 1305 | 0.069 | 0.690 | 1359 | 0.048 | 0.463 |
| pattern:big candle (2 ATR) fade | H4 | 3 | 212 | 0.029 | 0.404 | 246 | 0.067 | 0.874 |
| revert:z-score(50) beyond 2 fade | H4 | 12 | 273 | 0.048 | 0.322 | 294 | 0.070 | 0.522 |
| levels:prior-day high/low fade | H1 | 24 | 1169 | 0.063 | 0.606 | 1167 | 0.041 | 0.321 |
| time:short every Thu open | H1 | 24 | 355 | 0.039 | 0.183 | 352 | 0.248 | 1.218 |
| time:short every Tue open | H4 | 12 | 356 | 0.057 | 0.415 | 355 | 0.027 | 0.173 |
| revert:RSI(14) <20/>80 | H4 | 3 | 45 | 0.020 | 0.111 | 67 | 0.317 | 2.299 |

**By family (mean net result per trade, ATR units):**

| family | tests | R_is | R_oos | share_pos_oos |
|---|---|---|---|---|
| breakout | 20 | -0.091 | -0.194 | 0.000 |
| candles | 28 | -0.079 | -0.111 | 21.429 |
| levels | 16 | -0.096 | -0.102 | 12.500 |
| mean-reversion | 59 | -0.064 | -0.025 | 38.983 |
| momentum | 43 | -0.102 | -0.215 | 6.977 |
| session | 4 | -0.110 | -0.138 | 0.000 |
| time-of-day | 136 | -0.097 | -0.132 | 8.088 |
| trend | 76 | -0.118 | -0.152 | 5.263 |
