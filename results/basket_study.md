# Carry + momentum basket study (7 USD pairs, monthly, 2008-2026)

Development 2008-09 to 2019-12, untouched test 2020-01 to 2026-11. Rates: FRED short-term rates (see data_rates/coverage.txt). Costs: ECN-level spreads + the broker's 0.75%/yr swap markup. Money = price change + daily swap (interest-rate gap) - spreads - markup.

## 1. All variants at Rs 5 lakh (sizing rules not distorted by the 0.01-lot minimum)

| mode | K | stop | IS CAGR% | IS sharpe | IS maxDD% | OOS CAGR% | OOS sharpe | OOS maxDD% |
|---|---|---|---|---|---|---|---|---|
| combo | 1 | 6ATR | -1.32 | -0.19 | -28.00 | 1.32 | 0.24 | -15.80 |
| combo | 1 | none | -1.29 | -0.20 | -28.20 | 0.02 | 0.04 | -18.90 |
| combo | 2 | 6ATR | -0.53 | -0.06 | -21.00 | 0.05 | 0.04 | -18.00 |
| combo | 2 | none | -0.69 | -0.07 | -19.70 | -0.95 | -0.12 | -23.90 |
| carry | 1 | 6ATR | 0.05 | 0.03 | -15.90 | -1.33 | -0.18 | -13.10 |
| carry | 1 | none | 1.47 | 0.30 | -14.00 | -1.13 | -0.11 | -17.70 |
| carry | 2 | 6ATR | 0.17 | 0.06 | -15.70 | -1.57 | -0.21 | -19.40 |
| carry | 2 | none | 0.86 | 0.28 | -9.20 | 0.75 | 0.12 | -19.80 |
| momentum | 1 | 6ATR | -2.46 | -0.24 | -29.30 | 0.05 | 0.04 | -26.10 |
| momentum | 1 | none | -2.56 | -0.24 | -28.70 | -0.05 | 0.02 | -24.90 |
| momentum | 2 | 6ATR | -3.96 | -0.53 | -39.00 | 0.18 | 0.06 | -23.70 |
| momentum | 2 | none | -4.58 | -0.60 | -43.30 | 0.12 | 0.05 | -20.00 |

## 2. Is it better than random currency picks? (combo, with stop; 80 random seeds)

| K | period | strategy total% | random median% | random 5-95% | strategy percentile |
|---|---|---|---|---|---|
| 1 | IS | -13.90 | -9.60 | -35 .. 27 | 39 |
| 1 | OOS | 9.50 | -13.90 | -33 .. 16 | 88 |
| 2 | IS | -5.80 | -8.70 | -41 .. 29 | 57 |
| 2 | OOS | 0.30 | -14.10 | -34 .. 10 | 84 |

## 3. Where the money comes from (combo K=2, Rs 5 lakh, whole period)

| mode | spot price P&L $ | swap (interest) $ | costs $ | end equity $ | start $ |
|---|---|---|---|---|---|
| combo | -920.20 | 252.90 | -41.00 | 5235.40 | 5682 |
| carry | -896.50 | 536.30 | -3.80 | 5992.10 | 5682 |
| momentum | -1149.20 | -1050.40 | -42.10 | 3598.20 | 5682 |

Carry earns interest every day but its price moves lose it back in crashes; momentum pays or receives the interest gap in the 'wrong' direction when it picks the cheap-funding currencies.

## 4. Your case: Rs 50,000 (about $568 at 88 INR/USD)

| mode | stop | period | years | end Rs | total% | CAGR% | maxDD% | worst month% | months up% | stops |
|---|---|---|---|---|---|---|---|---|---|---|
| combo | 6ATR | IS | 11.30 | 32622 | -34.80 | -3.70 | -46.70 | -13.20 | 4.00 | 4 |
| combo | 6ATR | OOS | 6.90 | 69942 | 39.90 | 4.98 | -37.40 | -12.60 | 57.00 | 8 |
| combo | 6ATR | ALL | 18.20 | 27711 | -44.60 | -3.18 | -53.20 | -14.20 | 3.00 | 6 |
| combo | none | IS | 11.30 | 32428 | -35.10 | -3.75 | -43.30 | -14.50 | 8.00 | 0 |
| combo | none | OOS | 6.90 | 30862 | -38.30 | -6.74 | -41.00 | -14.60 | 13.00 | 0 |
| combo | none | ALL | 18.20 | 30976 | -38.00 | -2.59 | -46.70 | -14.50 | 6.00 | 0 |
| carry | 6ATR | IS | 11.30 | 68649 | 37.30 | 2.84 | -29.00 | -12.60 | 56.00 | 9 |
| carry | 6ATR | OOS | 6.90 | 68842 | 37.70 | 4.73 | -17.20 | -9.90 | 61.00 | 7 |
| carry | 6ATR | ALL | 18.20 | 90587 | 81.20 | 3.31 | -29.00 | -12.60 | 58.00 | 14 |
| carry | none | IS | 11.30 | 64363 | 28.70 | 2.25 | -34.20 | -15.90 | 54.00 | 0 |
| carry | none | OOS | 6.90 | 64583 | 29.20 | 3.77 | -18.60 | -9.90 | 60.00 | 0 |
| carry | none | ALL | 18.20 | 78910 | 57.80 | 2.53 | -34.20 | -15.90 | 56.00 | 0 |

## 5. How many lots for your capital (one 0.01 lot = 1,000 units = one NSE currency-futures lot)

| capital Rs | capital $ | legs per side | lots per leg | ideal lots (vol target) | total leverage x |
|---|---|---|---|---|---|
| 25,000 | 284 | 0 | nan | nan | nan |
| 50,000 | 568 | 1 | 0.01 | 0.01 | 3.30 |
| 100,000 | 1136 | 2 | 0.01 | 0.01 | 3.30 |
| 200,000 | 2273 | 2 | 0.02 | 0.02 | 3.30 |
| 500,000 | 5682 | 2 | 0.05 | 0.05 | 3.30 |
| 1,000,000 | 11364 | 2 | 0.10 | 0.11 | 3.30 |

## Notes on section 4 (read before the Rs 50,000 numbers)
* The Rs 50,000 account can only hold one long and one short leg at the 0.01-lot minimum (about 3.3-4x leverage). After a drawdown of roughly 30% (equity under about Rs 33,000) it can no longer hold both legs inside the 5x leverage cap, so the bot stops trading: in the 2008-2019 development run about 88% of days show no equity change. Rows with 3-8% "months up" are that halted account, not a real return stream.
* Each 6-ATR disaster stop costs about 5% of a Rs 50,000 account per leg, so two stops in a month cost about 10%.
* One path of 18 years: the swings between development (-35%) and test (+40%) for the same strategy show how much luck is in a small account's result.
