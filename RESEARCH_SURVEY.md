# What drives the forex market, and what can a bot actually trade? (survey + tests, 30 Nov 2026)

Question: is there a pattern, rule, piece of news or information that a bot can use to give accurate entries and exits on EUR/USD and GBP/USD?
Method: a web survey of the research and market evidence, plus our own tests on 6.8 years of EUR/USD and GBP/USD hourly candles
(development 2020-01..2023-06, untouched test 2023-07..2026-11), costs included, compared with random signals.

## 1. What the evidence says, family by family

| Family | What it is | Evidence in the research | Our test | Tradable by a free-data retail bot? |
|---|---|---|---|---|
| **Chart rules** (trend, breakout, mean reversion, oscillators, candles, levels, sessions) | The whole "chart tool" toolbox | Mixed. Large studies report profitable rules in some currencies/periods; studies that correct for data snooping and costs mostly find the profits shrink or disappear. Results are very sensitive to moderate transaction costs | **0 of 382 tests** (~190 distinct signals) were real winners; best development results reversed on untouched data | **No edge found** |
| **Carry** | Hold high-interest-rate currencies, short low-rate ones | Best-documented FX premium, present for a century; large crashes (e.g. 2008) | Not testable on price data alone (needs interest rates); needs a basket of many pairs | **Possible, but a monthly basket strategy, not entry/exit calls** |
| **Momentum** (cross-section / time-series) | Buy recent winners, sell losers, across currencies | Positive in many studies, but cost-sensitive and weaker recently | Monthly 6-month momentum on 2 pairs: +0.31R in 2020-22, then -0.44R in 2023-26 | **Weak, needs a wide basket** |
| **Value** (PPP) | Buy cheap currencies, sell expensive | Least consistent of the three; very slow (years) | Not testable | No |
| **Positioning (CFTC COT)** | Where speculators are positioned | Helps explain past moves, weak at forecasting at weekly horizon; publication lag | Not yet tested (free weekly data) | Unlikely |
| **News / economic releases** | Price jumps on data surprises | The reaction happens in seconds; retail cannot get in at the old price; spreads blow out | Our bot blocks these windows | No (speed game) |
| **Intraday flows** (daily fixings, month-end rebalancing) | Dealers' and funds' scheduled flows move price around 16:00 London and month-ends | Documented in microstructure research; mostly short-lived and tied to fixing windows | Time-of-day tests (every hour, every weekday) in the zoo: nothing survived | Marginal, costs eat it |
| **Machine learning** | Models on many indicators | Mixed: a few preprints claim directional gains; the most rigorous comparisons (Federal Reserve paper, Holm-corrected tests) find random-walk-like results or unstable, drawdown-prone gains | Gradient boosting on ~190 indicators, walk-forward 2022-26: **50.2-50.9% accuracy** (coin flip) | **No** |
| **Order flow, market making, HFT** | Speed, order book, client flow | This is where institutional FX edges really are | Needs data and infrastructure retail does not have | **No** |
| **Retail "signal" services / EAs** | Packaged strategies | Broker disclosures: roughly 54-89% of retail CFD accounts lose money (average around 75%) | - | Survivorship and over-fitting are the norm |

## 2. Our own tests on your data

* **Indicator zoo** (`indicator_zoo.py`, `results/indicator_zoo.md`): every standard signal (EMA/SMA crosses, MACD, Supertrend in 4 settings, ADX/DI, Donchian, Bollinger, Keltner,
  Ichimoku, Aroon, RSI in 4 settings, Stochastic, CCI, Williams %R, z-scores, momentum and fade over 6 lookbacks, engulfing/hammer/inside-bar/3-candle/big-candle patterns, prior-day high/low,
  round numbers, pivots, Asian-range breakout, long/short at every hour and every weekday), on H1 and H4, two holding periods each.
  * 382 tests. Mean net result per trade: **-0.049 ATR in development, -0.067 ATR in the untouched half** with ECN-level costs (the cost of trading with no edge).
  * Share of tests with positive net result: 25% / 23%. **Real winners (t > 2): 0.** The random-signal null produced 4 'winners' out of 598 (1%), so these signals do slightly *worse* than chance.
  * The 12 best in development all faded in the untouched half (e.g. "short every Friday open" went from +0.40 ATR to -0.12 ATR). That is what finding patterns in noise looks like.
  * A few positive-in-both-halves rules exist (stochastic cross in oversold/overbought zone, fading the prior-day high/low, fading big candles on H4) but each has t ~ 1 and is one of 382 tests: exactly what chance produces.
* **Machine learning** (`ml_test.py`, `results/ml_test.md`): accuracy 50.2-50.9% per year; the most confident 2,450 trades earned +0.023 ATR per trade (hit rate 51.7%), well inside the noise and negative in 2025. It selected the confidence threshold from three, so even that is optimistic.
* **Earlier rounds** (`BACKTEST_FINDINGS.md`): pullback, breakout, London breakout, daily Donchian, RSI(2), monthly momentum, H4 EMA-cross and the old Supertrend: none positive in both halves with a margin.

## 3. Verdict
1. **There is no free-data, price-only pattern on EUR/USD or GBP/USD that this bot (or the toolbox of standard chart tools) can turn into reliably accurate entries and exits.** That is what the survey says about the wider evidence too: raw FX is close to a random walk at the horizons retail can trade, with costs larger than any simple edge.
2. **Where real FX returns come from** (carry and momentum, tiny edges, harvested across many currencies over years) **is a portfolio, not a signal.** It would mean monthly rebalancing across ~10 pairs, a handful of position changes a month, long losing stretches, and an expected return in the low single digits per year before the risk of a carry crash.
3. **Institutional algos succeed through speed, information, scale and low costs**, not through better chart indicators. Those are not available through Telegram signals on two pairs.

## 4. What we can honestly build
| Option | What you get | Honest expectation |
|---|---|---|
| A. **Carry + momentum basket bot** (BUILT, see `BASKET.md`) | Monthly Telegram "portfolio update": which currencies to be long/short, lots for your capital, paper-logged, with journal | Tested on 18 years: about break-even, not distinguishable from random picks (percentile 39-88); carry earns interest but loses it back on price |
| B. **Journal / learning bot for your own trades** | You log trades you take (like the Indian bot's `/add`); it tracks, measures R, finds your own mistakes nightly and weekly | Real, immediate value; it improves discipline, not the market |
| C. **Forward test of London breakout** (running now) | Experimental labelled alerts, paper only | About break-even; the live record is the evidence |

## Sources (surveyed 30 Nov 2026)
* Carry, momentum and value in FX, transaction costs: [BIS Working Paper 366 (Menkhoff, Sarno, Schmeling, Schrimpf)](https://www.bis.org/publ/work366.pdf), [Jorda & Taylor, CMV (J. Business, 2011)](https://www.journals.uchicago.edu/doi/10.1086/658309), [CEPR DP9852 (carry & momentum back to the 1920s)](https://repec.cepr.org/repec/cpr/ceprdp/DP9852.pdf)
* Technical rules and data snooping: [Essex (technical trading rules, 22 currencies)](https://repository.essex.ac.uk/18805/1/1-s2.0-S1057521916301958-main.pdf), [Cardiff - "Illusory profitability"](https://orca.cardiff.ac.uk/66242/1/WangQ%20-%20IllusoryProfitability.pdf), [Springer 2023 (sensitivity to transaction costs)](https://link.springer.com/content/pdf/10.1007/s11408-023-00433-2.pdf)
* Retail trader losses: [Babypips - almost 80% of retail traders unprofitable](https://www.babypips.com/news/almost-80-percent-of-retail-traders-are-unprofitable), [Finance Magnates - ESMA CFD findings](https://www.financemagnates.com/forex/regulation/cfds-account-for-35-of-eu-retail-complex-product-trades-esma-finds/)
* Positioning data: [RBNZ analytical note 2018/03 on COT data](https://www.rbnz.govt.nz/research-and-publications/research/our-research-and-analysis/analytical-notes/2018/an2018-03)
* Machine learning: [US Federal Reserve FEDS 2025-089](https://www.federalreserve.gov/econres/feds/files/2025089pap.pdf), [EXFormer preprint](https://arxiv.org/html/2512.12727v2), [Research Square strict-benchmark study](https://www.researchsquare.com/article/rs-11409815/v1)
* Fixings and month-end flows: [CME Group - month-end FX flows](https://www.cmegroup.com/news/2026/month-end-fx-flows-how-to-prepare.html), [Krohn, Mueller, Whelan - FX fixings and returns around the clock](https://www.wu.ac.at/fileadmin/wu/d/ri/isk/VSFX_2022/Paper/Session_III_1a_Krohn__foreign_Exchange_Fixings_Returns_Around_The_Clock_0712.pdf)

Caveat: the survey came from search summaries, not full-text reading of every paper; the figures should be checked against the originals before relying on them.
