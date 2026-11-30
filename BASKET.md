# Carry + momentum basket (paper) - how it works, sizing for Rs 50,000, and how it did

## The idea
Each month rank the 7 currencies against USD (EUR, GBP, AUD, NZD, JPY, CAD, CHF):
* **Carry** = the currency's short-term interest rate minus the US rate (you earn the gap every day on a long, pay it on a short).
* **Momentum** = the currency's move against USD over the last ~6 months.
* Score = half carry + half momentum (each standardised). **Go long the strongest, short the weakest**, hold for the month, re-rank on the first weekday of the next month.
* A disaster stop (6 x daily ATR) protects against crashes. Long a currency = BUY XXXUSD or SELL USDXXX.

Money = price change + daily interest (swap) - spread - the broker's swap markup (0.75%/yr assumed). Code: `basket.py` (shared by the backtest and the bot), `basket_bot.py` (daily run in GitHub Actions, monthly Telegram update), `basket_study.py` (the test), data from the **Fetch basket data** workflow.

## Lots for your capital (Rs 50,000 = about $568 at 88 INR/USD; edit `INR_PER_USD` / `BASKET_CAPITAL_INR` in `config.py`)
One **0.01 lot = 1,000 units** (= one NSE currency-futures lot of 1,000 units, if you ever trade the NSE EUR/USD, GBP/USD, USD/JPY contracts).

| Capital | Legs | Lots per leg | Total leverage | Comment |
|---|---|---|---|---|
| Rs 25,000 | 0 | - | - | too small for even one long + one short inside the 5x leverage cap |
| **Rs 50,000** | **1 long + 1 short** | **0.01 each** | **~3.3-4x** | the 0.01-lot minimum is bigger than the volatility target (about 0.005): you run hotter than the plan intends |
| Rs 1,00,000 | 2 + 2 | 0.01 each | ~3.3x | full 4-leg basket |
| Rs 2,00,000 | 2 + 2 | 0.02 each | ~3.3x | |
| Rs 5,00,000 | 2 + 2 | 0.05 each | ~3.3x | |
| Rs 10,00,000 | 2 + 2 | 0.10 each | ~3.3x | |

At Rs 50,000, one 6-ATR stop costs about 5% of the account per leg; a 10% bad month is possible.

## How it did (18 years of daily data, 2008-2026, full tables in `results/basket_study.md`)
* **No reliable edge.** At Rs 5 lakh (sizing undistorted): carry+momentum Sharpe -0.19 in 2008-2019 and +0.24 in 2020-2026; carry alone +0.03 / -0.18 with the stop; momentum alone negative in 2008-2019. Against random currency picks the strategy ranked at the 39th-57th percentile in the development period and the 84th-88th in the test period: better than random in the test half, but inside the noise.
* **Where the money goes:** carry earned +$536 of interest over the period on $5,700 but lost -$897 on price moves (the classic carry crash); momentum lost on both.
* **Your Rs 50,000:** with the stop, combo ended -35% (2008-19, then the account was too small to keep trading) and +40% (2020-26); carry-only +37% in both halves (about 3-5% a year, max drawdown 17-29%). One path, mostly luck.

## Before any real money
This is a paper strategy. As I understand it, Indian residents are generally limited to currency derivatives on Indian exchanges (the NSE lists INR pairs plus EUR/USD, GBP/USD and USD/JPY; AUD, NZD, CAD and CHF pairs are not among them) and offshore forex brokers are generally not permitted. Check the rules, margins and tax with your broker or an adviser first.
