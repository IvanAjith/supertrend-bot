"""
strategies.py - features, entry signals, hard gates and the 0-100 score.

ONE code path serves the backtest AND the live bot: signals are computed vectorised over the whole
H1 history; the live bot simply reads the last CLOSED bar. Every higher-timeframe value is shifted so
that only COMPLETED H4/D1 candles are visible (no look-ahead).

Strategies (all long/short, all on H1 candles, signal = bar CLOSE, entry = next bar):
  trend_pullback   H4 + D1 trend up, price dips to the H1 EMA20 zone and closes back in trend direction (buy the dip)
  breakout         H1 closes beyond the previous 24-hour extreme, H4 trend agrees, ADX rising, volatility expanding
  london_breakout  first close beyond the Asian-session range (00-07 UTC) during 07-11 UTC, trend not against it
  supertrend_flip  (benchmark only) the OLD supertrend-bot: Supertrend(ATR 13, factor 4.5) flips, stop at the line (~4.5 ATR), fixed 1.5R
  rsi2_reversion   (research only, not active) RSI(2) extreme against the H4 trend, ADX low: fade the stretch
"""
import numpy as np
import pandas as pd

import config
from indicators import ema, rsi, atr, adx

STRATS = ["trend_pullback", "breakout", "london_breakout", "rsi2_reversion", "supertrend_flip"]
SETUP_BASE = {"trend_pullback": 20, "breakout": 17, "london_breakout": 17, "rsi2_reversion": 11, "supertrend_flip": 12}


def _htf(h1: pd.DataFrame, rule: str, fast: int, slow: int) -> pd.Series:
    """Trend direction (+1/-1/0) of a higher timeframe, using ONLY completed candles, aligned to H1 index."""
    b = h1.resample(rule).agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    ef, es = ema(b["close"], fast), ema(b["close"], slow)
    d = pd.Series(0, index=b.index)
    d[(b["close"] > ef) & (ef > es)] = 1
    d[(b["close"] < ef) & (ef < es)] = -1
    d = d.shift(1).fillna(0)                      # a candle's value is usable only after it has closed
    return d.reindex(h1.index, method="ffill").fillna(0).astype(int)


def build_features(h1: pd.DataFrame) -> pd.DataFrame:
    f = h1[["open", "high", "low", "close"]].copy()
    c, h, l = f["close"], f["high"], f["low"]
    f["ema20"], f["ema50"] = ema(c, 20), ema(c, 50)
    f["rsi14"], f["rsi2"] = rsi(c, 14), rsi(c, 2)
    f["atr"] = atr(h, l, c, 14)
    f["atr_ratio"] = f["atr"] / f["atr"].rolling(100, min_periods=30).mean()
    f["adx"] = adx(h, l, c, 14)
    f["adx_prev"] = f["adx"].shift(3)
    f["hh24"], f["ll24"] = h.rolling(24).max().shift(1), l.rolling(24).min().shift(1)
    f["hh480"], f["ll480"] = h.rolling(480, min_periods=120).max().shift(1), l.rolling(480, min_periods=120).min().shift(1)
    f["st_dir"] = supertrend_dir(h1)
    f["h4dir"] = _htf(h1, "4h", 50, 200)
    f["d1dir"] = _htf(h1, "1D", 20, 50)
    idx = f.index
    f["hour"], f["dow"], f["date"] = idx.hour, idx.dayofweek, idx.date
    # Asian range (00:00-06:59 UTC) of the same UTC day, known only after 07:00
    asia = f["hour"] < 7
    f["asia_hi"] = h.where(asia).groupby(f["date"]).transform("max").where(~asia)
    f["asia_lo"] = l.where(asia).groupby(f["date"]).transform("min").where(~asia)
    return f


def supertrend_dir(h1: pd.DataFrame, period: int = 13, factor: float = 4.5) -> pd.Series:
    """Supertrend direction (+1 up / -1 down), TradingView formula (RMA ATR, final bands)."""
    h, l, c = h1["high"].values, h1["low"].values, h1["close"].values
    a = atr(h1["high"], h1["low"], h1["close"], period).values
    hl2 = (h + l) / 2
    up, lo = hl2 + factor * a, hl2 - factor * a
    n = len(c)
    fu, fl, d = up.copy(), lo.copy(), np.ones(n, dtype=int)
    for i in range(1, n):
        fu[i] = up[i] if (up[i] < fu[i - 1] or c[i - 1] > fu[i - 1]) else fu[i - 1]
        fl[i] = lo[i] if (lo[i] > fl[i - 1] or c[i - 1] < fl[i - 1]) else fl[i - 1]
        if d[i - 1] == -1 and c[i] > fu[i - 1]:
            d[i] = 1
        elif d[i - 1] == 1 and c[i] < fl[i - 1]:
            d[i] = -1
        else:
            d[i] = d[i - 1]
    return pd.Series(d, index=h1.index)


def _first(cond: pd.Series, f: pd.DataFrame) -> pd.Series:
    """Only the first True of each UTC day."""
    return cond & (cond.groupby(f["date"]).cumsum() == 1)


def raw_signals(f: pd.DataFrame) -> dict:
    """{strategy: Series of +1 / -1 / 0} for every bar (signal is generated at the bar's close)."""
    c, o, h, l, a = f["close"], f["open"], f["high"], f["low"], f["atr"]
    out = {}
    # 1. trend pullback ----------------------------------------------------------------------------
    near_l = (l <= f["ema20"] + 0.25 * a) & (c > f["ema20"]) & (c > o) & f["rsi14"].between(40, 65)
    near_s = (h >= f["ema20"] - 0.25 * a) & (c < f["ema20"]) & (c < o) & f["rsi14"].between(35, 60)
    ok = f["adx"] > 18
    d = pd.Series(0, index=f.index)
    d[(f["h4dir"] == 1) & near_l & ok] = 1
    d[(f["h4dir"] == -1) & near_s & ok] = -1
    out["trend_pullback"] = d
    # 2. breakout ----------------------------------------------------------------------------------
    rng = (h - l).replace(0, np.nan)
    strong_up = (c - l) / rng >= 0.7
    strong_dn = (h - c) / rng >= 0.7
    base = (f["adx"] > 20) & (f["adx"] >= f["adx_prev"]) & (f["atr_ratio"] > 0.9)
    d = pd.Series(0, index=f.index)
    d[(c > f["hh24"]) & (f["h4dir"] == 1) & strong_up & base] = 1
    d[(c < f["ll24"]) & (f["h4dir"] == -1) & strong_dn & base] = -1
    out["breakout"] = d
    # 3. London breakout of the Asian range --------------------------------------------------------
    width = (f["asia_hi"] - f["asia_lo"]) / a
    win = f["hour"].between(7, 10) & width.between(1.5, 6.0)
    up = _first(win & (c > f["asia_hi"] + 0.1 * a), f)
    dn = _first(win & (c < f["asia_lo"] - 0.1 * a), f)
    d = pd.Series(0, index=f.index)
    d[up & (f["h4dir"] >= 0)] = 1
    d[dn & (f["h4dir"] <= 0)] = -1
    out["london_breakout"] = d
    # 4. RSI(2) mean reversion (research) ---------------------------------------------------------
    d = pd.Series(0, index=f.index)
    calm = f["adx"] < 28
    d[(f["h4dir"] == 1) & (f["rsi2"] < 8) & calm] = 1
    d[(f["h4dir"] == -1) & (f["rsi2"] > 92) & calm] = -1
    out["rsi2_reversion"] = d
    # 5. the old Supertrend flip (benchmark): +1 on the candle where direction flips to up, -1 to down
    d = pd.Series(0, index=f.index)
    flip = f["st_dir"].diff()
    d[flip == 2] = 1
    d[flip == -2] = -1
    out["supertrend_flip"] = d
    return out


def _session_pts(hour: pd.Series) -> pd.Series:
    pts = pd.Series(0.0, index=hour.index)
    pts[hour.between(6, 6)] = 3
    pts[hour.between(7, 11)] = 8
    pts[hour.between(12, 15)] = 10       # London / New York overlap: deepest liquidity
    pts[hour.between(16, 17)] = 5
    return pts


def score_for(f: pd.DataFrame, d: pd.Series, strat: str) -> pd.Series:
    """0-100 quality score of a signal with direction series d (+1/-1/0)."""
    sl_atr = config.STRAT_PARAMS[strat]["sl_atr"]
    trend = 20 * (f["h4dir"] == d) + 10 * (f["d1dir"] == d)
    mom = (f["adx"] - 15).clip(0, 20)
    confirm = ((f["close"] - f["open"]) * d) > 0.4 * (f["high"] - f["low"])
    setup = SETUP_BASE[strat] + 5 * confirm
    ar = f["atr_ratio"]
    vol = pd.Series(1.0, index=f.index)
    vol[ar < 0.8] = 4
    vol[(ar >= 0.8) & (ar <= 1.6)] = 10
    vol[(ar > 1.6) & (ar <= 2.2)] = 5
    risk = (sl_atr * f["atr"]).replace(0, np.nan)
    room = np.where(d > 0, (f["hh480"] - f["close"]) / risk, (f["close"] - f["ll480"]) / risk)
    room = pd.Series(room, index=f.index)
    room_pts = pd.Series(2.0, index=f.index)         # unknown -> neutral
    room_pts[room >= 1.5] = 3
    room_pts[room >= 2.0] = 5
    room_pts[room < 1.0] = 0
    total = trend + mom + setup + vol + _session_pts(f["hour"]) + room_pts
    return total.where(d != 0, 0).clip(0, 100)


def signals_frame(f: pd.DataFrame, strategies=None) -> pd.DataFrame:
    """Best signal per bar: columns dir, strat, score, n_agree (how many strategies point the same way)."""
    strategies = strategies or config.ACTIVE_STRATEGIES
    raw = raw_signals(f)
    scores, dirs = {}, {}
    for s in strategies:
        dirs[s] = raw[s]
        scores[s] = score_for(f, raw[s], s)
    S = pd.DataFrame(scores)
    D = pd.DataFrame(dirs)
    best = S.idxmax(axis=1)
    best_score = S.max(axis=1)
    best_dir = pd.Series([D.at[i, b] for i, b in zip(D.index, best)], index=D.index) if len(D) else pd.Series(dtype=int)
    n_agree = (D.eq(best_dir, axis=0) & D.ne(0)).sum(axis=1)
    out = pd.DataFrame({"dir": best_dir.fillna(0).astype(int), "strat": best, "score": best_score,
                        "n_agree": n_agree})
    out["score"] = (out["score"] + 3 * (out["n_agree"] - 1).clip(lower=0)).clip(upper=100)   # small confluence bonus
    out.loc[out["dir"] == 0, ["score", "n_agree"]] = 0
    return out


# -------------------------------------------------------------------------------------------------
# hard gates: conditions under which NO trade is taken, whatever the score
# -------------------------------------------------------------------------------------------------
def nfp_window(ts: pd.Timestamp) -> bool:
    """US Non-Farm Payrolls: first Friday of the month, 12:30 or 13:30 UTC (DST). Block 11:30-15:00 UTC."""
    return ts.dayofweek == 4 and ts.day <= 7 and (11 * 60 + 30) <= ts.hour * 60 + ts.minute <= 15 * 60


def load_news(path: str = None) -> list:
    """User-maintained high-impact events: csv with utc_datetime,currency,title. Returns [(Timestamp, ccy)]."""
    import os
    path = path or config.NEWS_FILE
    if not os.path.exists(path):
        return []
    df = pd.read_csv(path, comment="#")
    if df.empty:
        return []
    ts = pd.to_datetime(df["utc_datetime"], utc=True)
    return list(zip(ts, df.get("currency", pd.Series([""] * len(df))).fillna("").astype(str)))


def in_news_blackout(pair: str, ts: pd.Timestamp, news: list) -> bool:
    if nfp_window(ts):
        return True
    before, after = config.NEWS_BLACKOUT_MINUTES
    for t, ccy in news:
        if ccy and ccy.upper() not in (pair[:3], pair[3:]):
            continue
        if t - pd.Timedelta(minutes=before) <= ts <= t + pd.Timedelta(minutes=after):
            return True
    return False


def gate_ok(pair: str, f_row: pd.Series, close_time: pd.Timestamp, params: dict, news: list):
    """(ok, reason). f_row = the feature row of the signal bar; close_time = when that bar closed."""
    lo, hi = config.ENTRY_HOURS_UTC
    if not (lo <= f_row["hour"] <= hi):
        return False, "outside London/New York hours"
    if f_row["dow"] == 4 and close_time.hour >= config.NO_NEW_TRADES_FRIDAY_AFTER:
        return False, "Friday afternoon (weekend gap risk)"
    if f_row["dow"] >= 5:
        return False, "weekend"
    if not np.isfinite(f_row["atr"]) or f_row["atr"] <= 0 or not np.isfinite(f_row["atr_ratio"]):
        return False, "not enough history"
    if f_row["atr_ratio"] < 0.6:
        return False, "dead market (volatility too low)"
    cfg = config.PAIRS[pair]
    cost = (cfg["spread_pips"] + 2 * config.SLIPPAGE_PIPS) * cfg["pip"]
    if cost / (params["sl_atr"] * f_row["atr"]) > config.MAX_COST_TO_STOP_RATIO:
        return False, "spread too large for this stop"
    if in_news_blackout(pair, close_time, news):
        return False, "high-impact news window"
    return True, ""


def explain(row: pd.Series, strat: str, d: int) -> list:
    """Plain-language reasons for an alert (what actually lined up on the signal candle)."""
    up = d > 0
    w = []
    names = {1: "up", -1: "down", 0: "flat"}
    w.append(f"H4 trend {names[int(row['h4dir'])]} (EMA50 vs EMA200), daily trend {names[int(row['d1dir'])]}")
    if strat == "trend_pullback":
        w.append(f"pullback to the 20-EMA zone and a {'bullish' if up else 'bearish'} candle closed back with the trend (RSI {row['rsi14']:.0f})")
    elif strat == "breakout":
        w.append(f"closed beyond the previous 24-hour {'high' if up else 'low'} with a strong candle; volatility expanding (ATR x{row['atr_ratio']:.2f})")
    elif strat == "london_breakout":
        w.append(f"first close beyond the Asian-session range {'high' if up else 'low'} during the London open")
    elif strat == "rsi2_reversion":
        w.append(f"RSI(2) {row['rsi2']:.0f}: stretched against the H4 trend in a calm market")
    w.append(f"ADX {row['adx']:.0f} ({'trending' if row['adx'] >= 25 else 'moderate' if row['adx'] >= 20 else 'weak'})")
    h = int(row["hour"])
    w.append("London/New York overlap" if 12 <= h <= 15 else "London session" if 7 <= h <= 11 else "New York session" if 16 <= h <= 17 else "early London")
    return w


def context_from_row(r, pair, params) -> dict:
    cfg = config.PAIRS[pair]
    cost = (cfg["spread_pips"] + 2 * config.SLIPPAGE_PIPS) * cfg["pip"]
    return {"adx": round(float(r["adx"]), 1), "rsi14": round(float(r["rsi14"]), 1), "atr_ratio": round(float(r["atr_ratio"]), 2),
            "h4dir": int(r["h4dir"]), "d1dir": int(r["d1dir"]), "hour": int(r["hour"]), "dow": int(r["dow"]),
            "cost_to_stop": round(cost / (params["sl_atr"] * float(r["atr"])), 3),
            "stretch_atr": round(abs(float(r["close"]) - float(r["ema20"])) / float(r["atr"]), 2)}
