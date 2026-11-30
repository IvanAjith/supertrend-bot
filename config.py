"""
config.py - every tunable number of the forex paper-trading bot lives here.

Design rules (they come from what is known to work, and to fail, in retail FX):
  * risk a small, fixed fraction per trade; the edge is small, survival is the strategy
  * stops are volatility-based (ATR), never a fixed pip count
  * trade only liquid hours, never over the weekend, never into the big scheduled news
  * costs (spread + slippage) are charged in EVERY backtest and paper trade
  * the bot recommends rule changes, a person approves them (same as the Indian bot)
"""

# ---------------------------------------------------------------------------
# UNIVERSE: majors + liquid crosses. pip = price size of one pip; spread_pips = typical
# retail spread plus a safety margin (Yahoo data is mid price, so costs are added by us).
# ---------------------------------------------------------------------------
PAIRS = {
    "EURUSD": {"yahoo": "EURUSD=X", "pip": 0.0001, "spread_pips": 1.0},
    "GBPUSD": {"yahoo": "GBPUSD=X", "pip": 0.0001, "spread_pips": 1.2},
    "USDJPY": {"yahoo": "USDJPY=X", "pip": 0.01,   "spread_pips": 1.1},
    "AUDUSD": {"yahoo": "AUDUSD=X", "pip": 0.0001, "spread_pips": 1.2},
    "USDCAD": {"yahoo": "USDCAD=X", "pip": 0.0001, "spread_pips": 1.5},
    "USDCHF": {"yahoo": "USDCHF=X", "pip": 0.0001, "spread_pips": 1.5},
    "NZDUSD": {"yahoo": "NZDUSD=X", "pip": 0.0001, "spread_pips": 1.5},
    "EURJPY": {"yahoo": "EURJPY=X", "pip": 0.01,   "spread_pips": 1.8},
    "GBPJPY": {"yahoo": "GBPJPY=X", "pip": 0.01,   "spread_pips": 2.5},
    "EURGBP": {"yahoo": "EURGBP=X", "pip": 0.0001, "spread_pips": 1.5},
}
SLIPPAGE_PIPS = 0.3          # extra adverse slip on entries and on stop-outs

# What the live bot actually watches and trades (the table above also holds conversion pairs and research pairs).
TRADE_PAIRS = ["EURUSD", "GBPUSD"]

# Honesty flag. While False, every entry alert carries an EXPERIMENTAL line: the strategy has NOT passed the out-of-sample test
# (see BACKTEST_FINDINGS.md), so the paper results are a forward test, not a promise. Set True only after a strategy passes.
VALIDATED = False

# ---------------------------------------------------------------------------
# ACCOUNT AND RISK (the part that "minimises the loss")
# ---------------------------------------------------------------------------
START_EQUITY = 300.0         # paper account, USD (same $300 as the supertrend-bot; use 10_000 to test bigger)
UNIT_STEP = 1000             # position size is rounded DOWN to micro lots (0.01 lot = 1,000 units), minimum one step
MAX_OVERRISK_AT_MIN_LOT = 2.0  # if even 0.01 lot risks more than this x the risk budget, the trade is skipped
RISK_PER_TRADE_PCT = 1.0     # % of equity risked at the stop on every trade
RISK_SCALE_IN_DRAWDOWN = 0.5 # risk is multiplied by this while equity is DD_SOFT_PCT below its peak
DD_SOFT_PCT = 5.0
DD_HARD_PCT = 12.0           # circuit breaker: at this drawdown new trades stop for DD_PAUSE_HOURS, the drawdown base is reset
DD_PAUSE_HOURS = 72          # (use the pause to read the weekly review; risk stays halved until equity recovers)
MAX_OPEN_TRADES = 4
MAX_OPEN_RISK_PCT = 3.0      # sum of the open risk (positions already at break-even count 0)
MAX_SAME_CCY_DIRECTION = 2   # at most N open trades leaning the same way on one currency (e.g. 2 short USD)
DAILY_LOSS_LIMIT_PCT = 3.0   # no new trades for the rest of the UTC day after this realised loss
WEEKLY_LOSS_LIMIT_PCT = 6.0
LOSS_STREAK_PAUSE = 4        # after this many losses in a row, pause new trades for LOSS_STREAK_PAUSE_HOURS
LOSS_STREAK_PAUSE_HOURS = 24
MAX_COST_TO_STOP_RATIO = 0.12  # skip if (spread + slippage) is more than this share of the stop distance

# ---------------------------------------------------------------------------
# SESSIONS (UTC). Signals are only taken when London and/or New York are open.
# ---------------------------------------------------------------------------
ENTRY_HOURS_UTC = (6, 17)     # a signal bar that CLOSES between 06:00 and 18:00 UTC may be traded
NO_NEW_TRADES_FRIDAY_AFTER = 15   # UTC hour: no new trades on Friday from this hour
FRIDAY_FLAT_HOUR = 20         # UTC: every position is closed at this hour on Friday (no weekend gaps)
NEWS_BLACKOUT_MINUTES = (60, 30)  # no new trades from 60 min before to 30 min after a high-impact event
NEWS_FILE = "news_events.csv"     # your own list: utc_datetime,currency,title  (see README); NFP rule is built in

# ---------------------------------------------------------------------------
# SIGNAL SCORE (0-100), same idea as the Indian bot: how many conditions line up. NOT a win probability.
# ---------------------------------------------------------------------------
ALERT_SCORE = 70.0           # full entry alert + paper trade with real (account) risk
WATCH_SCORE = 65.0           # one heads-up per pair per day
SHADOW_SCORE = 60.0          # tracked silently (journal only) so the weekly review can test the threshold
MAX_ALERTS_PER_RUN = 2
ONE_TRADE_PER_PAIR = True
COOLDOWN_BARS_AFTER_CLOSE = 4  # H1 bars to wait on a pair after a trade closed

# Strategy modules available (see strategies.py) and which ones the live bot runs.
ACTIVE_STRATEGIES = ["london_breakout"]   # least-bad in the backtest (about break-even at realistic costs); the live paper results are its forward test

# Exit plan per strategy. R = the initial stop distance.
#   sl_atr:  stop = sl_atr x ATR(14) on H1      tp1_r / tp1_frac: first target and the share closed there
#   after TP1 the stop moves to break-even and trails trail_atr x ATR behind the best price
#   tp2_r: final target for the rest          max_bars: time stop in H1 bars
STRAT_PARAMS = {
    "trend_pullback":  {"sl_atr": 1.5, "tp1_r": 1.0, "tp1_frac": 0.5, "tp2_r": 3.0, "trail_atr": 2.0, "max_bars": 72},
    "breakout":        {"sl_atr": 1.5, "tp1_r": 1.0, "tp1_frac": 0.5, "tp2_r": 3.0, "trail_atr": 2.5, "max_bars": 72},
    "london_breakout": {"sl_atr": 1.5, "tp1_r": 1.0, "tp1_frac": 0.5, "tp2_r": 2.5, "trail_atr": 2.0, "max_bars": 36},
    "supertrend_flip": {"sl_atr": 4.5, "tp1_r": 1.5, "tp1_frac": 1.0, "tp2_r": 1.5, "trail_atr": 99.0, "max_bars": 600},  # the OLD bot: ATR 13, factor 4.5, RR 1.5, benchmark only
    "rsi2_reversion":  {"sl_atr": 2.0, "tp1_r": 0.75, "tp1_frac": 0.6, "tp2_r": 1.5, "trail_atr": 1.5, "max_bars": 24},
}

# ---------------------------------------------------------------------------
# DATA / RUNTIME
# ---------------------------------------------------------------------------
H1_HISTORY_DAYS = 150         # live run: enough for H4 EMA200 and D1 EMA50
M15_HISTORY_DAYS = 5          # live run: used to manage open trades between H1 bars
import os as _os
STATE_DIR = _os.environ.get("FX_STATE_DIR", "state")        # the workflows point these at the forex-data branch checkout
JOURNAL_DIR = _os.environ.get("FX_JOURNAL_DIR", "journal")
CACHE_DIR = "data_cache"
BACKTEST_DIR = "backtest_results"
DAILY_SUMMARY_HOUR_UTC = 21   # the day's summary is sent by the first run at/after this hour


# ---------------------------------------------------------------------------
# BASKET (carry + momentum) - monthly, 7 USD pairs, dollar-neutral legs
# ---------------------------------------------------------------------------
BASKET_CAPITAL_INR = 50_000          # your capital
INR_PER_USD = 88.0                   # rupee -> dollar conversion used for sizing and reports (edit when it moves)
BASKET_MODE = "combo"                # "combo" (carry + momentum), "carry", "momentum"
BASKET_K = 2                         # wanted legs per side (long K strongest, short K weakest currencies); the account size may force fewer
BASKET_MOMENTUM_DAYS = 126           # about 6 months
BASKET_TARGET_VOL = 0.10             # target annual volatility of the whole basket (used when the account is big enough)
BASKET_MAX_TOTAL_LEVERAGE = 5.0      # total notional of all legs / equity never above this
BASKET_STOP_ATR = 6.0                # disaster stop: 6 x daily ATR(20) from entry (tail protection, not a trading stop). None = no stop
BASKET_SWAP_MARKUP_PCT = 0.75        # broker's yearly markup taken off the interest you earn / added to what you pay, per leg
BASKET_UNIT_STEP = 1000              # 0.01 lot (also one NSE currency-futures lot of 1,000 units)

# ---------------------------------------------------------------------------
# Money display and market pulse
# ---------------------------------------------------------------------------
MARGIN_LEVERAGE = 30            # only for the "margin needed" line in alerts; your broker's leverage decides the real figure
PULSE_HOURS_UTC = (6, 9, 12, 15)    # market-pulse messages (first run at or after these UTC hours): 11:30, 14:30, 17:30, 20:30 IST
NEAR_TRIGGER_ATR = 0.3          # "approaching the London-breakout trigger" alert when the last close is this close (in ATR) to the range edge

# The intraday paper account is YOUR capital (it used to be the old bot's $300): 1% risk per trade is then 1% of Rs 50,000.
START_EQUITY = BASKET_CAPITAL_INR / INR_PER_USD

# ---------------------------------------------------------------------------
# Speed: how fast a call reaches you
# ---------------------------------------------------------------------------
MAX_SIGNAL_AGE_MIN = 120          # a signal found later than this after its candle closed is NOT traded (reported as missed instead)
MAX_DRIFT_ATR = 0.5               # ... nor when price has already moved this far (in ATR) from the signal candle's close
LATE_NOTE_MIN = 5                 # alerts that are later than this say so
WATCH_MAX_SECONDS = 360           # one workflow run keeps watching this long (an outside timer starts a run every 5 minutes)
TURN_POLL_SECONDS = 20            # around each hourly candle close: ask for the new candle this often until it is there
POSITION_POLL_SECONDS = 150       # while a real trade is open: check the live price against stop and targets this often
