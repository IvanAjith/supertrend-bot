"""
indicator_zoo.py - "A to Z" test of the standard chart toolbox on EURUSD + GBPUSD (H1 and H4), 2020-2026.

Every common signal is turned into the same event study: when the signal fires, enter at the NEXT open, hold h bars, exit; result in ATR units
after costs (ECN-level costs by default). Several hundred (signal, timeframe, holding period) tests are run, so some will look great by luck.
That is the point of the test: it measures how many "winners" appear in the development half (2020-01..2023-06) and how many of those survive
in the untouched half (2023-07..2026-11), and compares with a RANDOM-signal null built the same way.
"""
import os
import sys
import numpy as np
import pandas as pd

import config
import data as datamod
from indicators import ema, rsi, atr, adx

SPLIT = pd.Timestamp("2023-07-01", tz="UTC")
ECN = {"EURUSD": (0.3, 0.2), "GBPUSD": (0.5, 0.2)}      # spread pips, slippage pips per side
CONS = {"EURUSD": (1.0, 0.3), "GBPUSD": (1.2, 0.3)}


def sma(s, n): return s.rolling(n).mean()


def cross(a, b):
    up = (a > b) & (a.shift(1) <= b.shift(1))
    dn = (a < b) & (a.shift(1) >= b.shift(1))
    return up.astype(int) - dn.astype(int)


def level(cond_up, cond_dn):
    return cond_up.astype(int) - cond_dn.astype(int)


def supertrend(df, n, f):
    h, l, c = df.high.values, df.low.values, df.close.values
    a = atr(df.high, df.low, df.close, n).values
    hl2 = (h + l) / 2
    up, lo = hl2 + f * a, hl2 - f * a
    fu, fl, d = up.copy(), lo.copy(), np.ones(len(c), dtype=int)
    for i in range(1, len(c)):
        fu[i] = up[i] if (up[i] < fu[i - 1] or c[i - 1] > fu[i - 1]) else fu[i - 1]
        fl[i] = lo[i] if (lo[i] > fl[i - 1] or c[i - 1] < fl[i - 1]) else fl[i - 1]
        d[i] = 1 if (d[i - 1] == -1 and c[i] > fu[i - 1]) else (-1 if (d[i - 1] == 1 and c[i] < fl[i - 1]) else d[i - 1])
    return pd.Series(d, index=df.index)


def library(df, tf):
    """{name: Series of -1/0/+1 signals} for one timeframe. tf in ('H1','H4') only changes the hour/day features."""
    o, h, l, c = df.open, df.high, df.low, df.close
    a14 = atr(h, l, c, 14)
    S, F = {}, {}
    # --- trend following -------------------------------------------------------------------------------
    for f_, s_ in ((5, 20), (10, 30), (20, 50), (12, 26), (50, 200)):
        S[f"trend:EMA {f_}/{s_} cross"] = cross(ema(c, f_), ema(c, s_)); F[f"trend:EMA {f_}/{s_} cross"] = "trend"
    for n in (20, 50, 100, 200):
        S[f"trend:price crosses SMA{n}"] = cross(c, sma(c, n)); F[f"trend:price crosses SMA{n}"] = "trend"
    m = ema(c, 12) - ema(c, 26); sg = ema(m, 9)
    S["trend:MACD signal cross"] = cross(m, sg); F["trend:MACD signal cross"] = "trend"
    S["trend:MACD zero cross"] = cross(m, 0 * m); F["trend:MACD zero cross"] = "trend"
    for n, f_ in ((10, 3), (13, 4.5), (10, 2), (20, 3)):
        st = supertrend(df, n, f_); k = f"trend:Supertrend({n},{f_})"
        S[k] = (st.diff() / 2).fillna(0).astype(int); F[k] = "trend"
    ad = adx(h, l, c, 14)
    pdm = (h.diff().clip(lower=0)).ewm(alpha=1 / 14, adjust=False).mean(); mdm = ((-l.diff()).clip(lower=0)).ewm(alpha=1 / 14, adjust=False).mean()
    S["trend:ADX>25 +DI/-DI cross"] = cross(pdm, mdm) * (ad > 25); F["trend:ADX>25 +DI/-DI cross"] = "trend"
    for n in (10, 20, 55):
        S[f"trend:Donchian {n} breakout"] = level(c > h.rolling(n).max().shift(1), c < l.rolling(n).min().shift(1)); F[f"trend:Donchian {n} breakout"] = "breakout"
    for n, k_ in ((20, 2.0),):
        mid = sma(c, n); sd = c.rolling(n).std()
        S["breakout:Bollinger(20,2) close outside"] = level(c > mid + k_ * sd, c < mid - k_ * sd); F["breakout:Bollinger(20,2) close outside"] = "breakout"
        S["revert:Bollinger(20,2) fade outside"] = -S["breakout:Bollinger(20,2) close outside"]; F["revert:Bollinger(20,2) fade outside"] = "mean-reversion"
    kc_mid = ema(c, 20); S["breakout:Keltner(20,2ATR) outside"] = level(c > kc_mid + 2 * a14, c < kc_mid - 2 * a14); F["breakout:Keltner(20,2ATR) outside"] = "breakout"
    S["revert:Keltner fade outside"] = -S["breakout:Keltner(20,2ATR) outside"]; F["revert:Keltner fade outside"] = "mean-reversion"
    # Ichimoku
    t9, k26 = (h.rolling(9).max() + l.rolling(9).min()) / 2, (h.rolling(26).max() + l.rolling(26).min()) / 2
    sa, sb = ((t9 + k26) / 2).shift(26), ((h.rolling(52).max() + l.rolling(52).min()) / 2).shift(26)
    S["trend:Ichimoku tenkan/kijun cross"] = cross(t9, k26); F["trend:Ichimoku tenkan/kijun cross"] = "trend"
    top, bot = pd.concat([sa, sb], axis=1).max(axis=1), pd.concat([sa, sb], axis=1).min(axis=1)
    S["trend:Ichimoku price exits cloud"] = level((c > top) & (c.shift(1) <= top.shift(1)), (c < bot) & (c.shift(1) >= bot.shift(1))); F["trend:Ichimoku price exits cloud"] = "trend"
    # Aroon
    n = 25
    au = h.rolling(n + 1).apply(lambda x: 100 * (n - (n - np.argmax(x))) / n, raw=True); ad_ = l.rolling(n + 1).apply(lambda x: 100 * (n - (n - np.argmin(x))) / n, raw=True)
    S["trend:Aroon(25) cross"] = cross(au, ad_); F["trend:Aroon(25) cross"] = "trend"
    # --- mean reversion --------------------------------------------------------------------------------
    for n, lo_, hi_ in ((2, 10, 90), (5, 20, 80), (14, 30, 70), (14, 20, 80)):
        r = rsi(c, n); k = f"revert:RSI({n}) <{lo_}/>{hi_}"
        S[k] = level((r < lo_) & (r.shift(1) >= lo_), (r > hi_) & (r.shift(1) <= hi_)); F[k] = "mean-reversion"
        k2 = f"trend:RSI({n}) {lo_}/{hi_} momentum"; S[k2] = -S[k]; F[k2] = "momentum"
    ll, hh = l.rolling(14).min(), h.rolling(14).max(); K = 100 * (c - ll) / (hh - ll); D = sma(K, 3)
    S["revert:Stochastic(14,3) cross in zone"] = (cross(K, D) * (K < 25)).where(cross(K, D) > 0, 0) - (-cross(K, D) * (K > 75)).where(cross(K, D) < 0, 0).abs() * 0
    S["revert:Stochastic(14,3) cross in zone"] = level((cross(K, D) > 0) & (K < 25), (cross(K, D) < 0) & (K > 75)); F["revert:Stochastic(14,3) cross in zone"] = "mean-reversion"
    tp = (h + l + c) / 3; cci = (tp - sma(tp, 20)) / (0.015 * tp.rolling(20).apply(lambda x: np.abs(x - x.mean()).mean(), raw=True))
    S["revert:CCI(20) +-100 re-entry"] = level((cci > -100) & (cci.shift(1) <= -100), (cci < 100) & (cci.shift(1) >= 100)); F["revert:CCI(20) +-100 re-entry"] = "mean-reversion"
    S["trend:CCI(20) +-100 breakout"] = level((cci > 100) & (cci.shift(1) <= 100), (cci < -100) & (cci.shift(1) >= -100)); F["trend:CCI(20) +-100 breakout"] = "momentum"
    wr = -100 * (hh - c) / (hh - ll)
    S["revert:Williams %R(14) -80/-20"] = level((wr > -80) & (wr.shift(1) <= -80), (wr < -20) & (wr.shift(1) >= -20)); F["revert:Williams %R(14) -80/-20"] = "mean-reversion"
    for n in (20, 50):
        z = (c - sma(c, n)) / c.rolling(n).std()
        S[f"revert:z-score({n}) beyond 2 fade"] = level(z < -2, z > 2); F[f"revert:z-score({n}) beyond 2 fade"] = "mean-reversion"
        S[f"trend:z-score({n}) beyond 2 follow"] = -S[f"revert:z-score({n}) beyond 2 fade"]; F[f"trend:z-score({n}) beyond 2 follow"] = "momentum"
    # --- momentum / rate of change -----------------------------------------------------------------------
    for n in (5, 10, 20, 50, 100, 250):
        r_ = c.pct_change(n); S[f"momentum:{n}-bar return sign"] = np.sign(r_).fillna(0).astype(int); F[f"momentum:{n}-bar return sign"] = "momentum"
        S[f"revert:{n}-bar return fade"] = -S[f"momentum:{n}-bar return sign"]; F[f"revert:{n}-bar return fade"] = "mean-reversion"
    # --- candlestick patterns ------------------------------------------------------------------------------
    body, rng_ = (c - o).abs(), (h - l).replace(0, np.nan)
    bull_e = (c > o) & (c.shift(1) < o.shift(1)) & (c >= o.shift(1)) & (o <= c.shift(1))
    bear_e = (c < o) & (c.shift(1) > o.shift(1)) & (c <= o.shift(1)) & (o >= c.shift(1))
    S["pattern:engulfing"] = level(bull_e, bear_e); F["pattern:engulfing"] = "candles"
    low_w, up_w = (pd.concat([o, c], axis=1).min(axis=1) - l), (h - pd.concat([o, c], axis=1).max(axis=1))
    S["pattern:hammer / shooting star"] = level((low_w > 2 * body) & (up_w < 0.3 * body + 1e-12) & (body / rng_ < 0.4), (up_w > 2 * body) & (low_w < 0.3 * body + 1e-12) & (body / rng_ < 0.4)); F["pattern:hammer / shooting star"] = "candles"
    S["pattern:inside bar breakout"] = level((c > h.shift(1)) & (h.shift(1) < h.shift(2)) & (l.shift(1) > l.shift(2)), (c < l.shift(1)) & (h.shift(1) < h.shift(2)) & (l.shift(1) > l.shift(2))); F["pattern:inside bar breakout"] = "candles"
    S["pattern:three same-colour candles follow"] = level((c > o) & (c.shift(1) > o.shift(1)) & (c.shift(2) > o.shift(2)), (c < o) & (c.shift(1) < o.shift(1)) & (c.shift(2) < o.shift(2))); F["pattern:three same-colour candles follow"] = "candles"
    S["pattern:three same-colour candles fade"] = -S["pattern:three same-colour candles follow"]; F["pattern:three same-colour candles fade"] = "candles"
    S["pattern:big candle (2 ATR) follow"] = level((c - o) > 2 * a14.shift(1), (o - c) > 2 * a14.shift(1)); F["pattern:big candle (2 ATR) follow"] = "candles"
    S["pattern:big candle (2 ATR) fade"] = -S["pattern:big candle (2 ATR) follow"]; F["pattern:big candle (2 ATR) fade"] = "candles"
    # --- levels ----------------------------------------------------------------------------------------------
    d = pd.DataFrame({"h": h, "l": l, "c": c}); d["date"] = df.index.date
    day = d.groupby("date").agg(h=("h", "max"), l=("l", "min"), c=("c", "last"))
    ph, pl = day.h.shift(1), day.l.shift(1)
    phs, pls = pd.Series(df.index.date, index=df.index).map(ph), pd.Series(df.index.date, index=df.index).map(pl)
    S["levels:prior-day high/low breakout"] = level((c > phs) & (c.shift(1) <= phs), (c < pls) & (c.shift(1) >= pls)); F["levels:prior-day high/low breakout"] = "levels"
    S["levels:prior-day high/low fade"] = -S["levels:prior-day high/low breakout"]; F["levels:prior-day high/low fade"] = "levels"
    pip = 0.0001
    rn = (c / 0.005).round() * 0.005
    near = (c - rn).abs() < 0.3 * a14
    S["levels:round number (xx00/xx50) bounce"] = level(near & (c > rn) & (c > o), near & (c < rn) & (c < o)); F["levels:round number (xx00/xx50) bounce"] = "levels"
    pv = pd.Series(df.index.date, index=df.index).map(((day.h + day.l + day.c) / 3).shift(1))
    S["levels:daily pivot cross"] = cross(c, pv); F["levels:daily pivot cross"] = "levels"
    # --- session / time-of-day ------------------------------------------------------------------------------
    hr = pd.Series(df.index.hour, index=df.index); dw = pd.Series(df.index.dayofweek, index=df.index)
    if tf == "H1":
        asia = hr < 7
        ah = h.where(asia).groupby(df.index.date).transform("max").where(~asia); al = l.where(asia).groupby(df.index.date).transform("min").where(~asia)
        win = hr.between(7, 10)
        brk_u, brk_d = win & (c > ah + 0.1 * a14), win & (c < al - 0.1 * a14)
        first_u = brk_u & (brk_u.groupby(df.index.date).cumsum() == 1); first_d = brk_d & (brk_d.groupby(df.index.date).cumsum() == 1)
        S["session:Asian-range breakout at London open"] = level(first_u, first_d); F["session:Asian-range breakout at London open"] = "session"
        S["session:Asian-range FADE at London open"] = -S["session:Asian-range breakout at London open"]; F["session:Asian-range FADE at London open"] = "session"
        for k in range(24):
            S[f"time:long every day at {k:02d}h"] = (hr == k).astype(int); F[f"time:long every day at {k:02d}h"] = "time-of-day"
            S[f"time:short every day at {k:02d}h"] = -(hr == k).astype(int); F[f"time:short every day at {k:02d}h"] = "time-of-day"
    for k in range(5):
        S[f"time:long every {['Mon','Tue','Wed','Thu','Fri'][k]} open"] = ((dw == k) & (hr == 0)).astype(int); F[f"time:long every {['Mon','Tue','Wed','Thu','Fri'][k]} open"] = "time-of-day"
        S[f"time:short every {['Mon','Tue','Wed','Thu','Fri'][k]} open"] = -((dw == k) & (hr == 0)).astype(int); F[f"time:short every {['Mon','Tue','Wed','Thu','Fri'][k]} open"] = "time-of-day"
    return S, F, a14


def events(sig: np.ndarray, o: np.ndarray, atr_: np.ndarray, idx: pd.DatetimeIndex, h: int, cost_price: float):
    """Non-overlapping events: onset of a non-zero signal, entry next open, exit at the open h bars later. Returns (times, net R in ATR units)."""
    n = len(sig)
    out_t, out_r = [], []
    i, last_ok = 1, 0
    while i < n - h - 2:
        if sig[i] != 0 and sig[i - 1] == 0 and np.isfinite(atr_[i]) and atr_[i] > 0 and i >= last_ok:
            e, x = o[i + 1], o[i + 1 + h]
            out_t.append(idx[i + 1]); out_r.append((sig[i] * (x - e) - cost_price) / atr_[i])
            last_ok = i + h
        i += 1
    return out_t, out_r


def tstat(r):
    r = np.asarray(r)
    return (r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))) if len(r) > 5 and r.std() > 0 else 0.0


def run(costs, tfs=(("H1", None, (6, 24)), ("H4", "4h", (3, 12)))):
    prov = datamod.CsvProvider()
    h1 = {p: prov.history(p, "1h", 100000) for p in ("EURUSD", "GBPUSD")}
    rows = []
    rng = np.random.default_rng(0)
    null_rows = []
    for tf, rule, hs in tfs:
        bars = {p: (d if rule is None else d.resample(rule).agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()) for p, d in h1.items()}
        libs = {}
        for p, b in bars.items():
            libs[p] = library(b, tf)
        names = list(libs["EURUSD"][0].keys())
        for nm in names:
            fam = libs["EURUSD"][1][nm]
            for hz in hs:
                T, Rr = [], []
                for p, b in bars.items():
                    sp, sl = costs[p]; pip = 0.0001
                    cp = (sp + 2 * sl) * pip
                    sig = libs[p][0][nm].reindex(b.index).fillna(0).values.astype(int)
                    t_, r_ = events(sig, b.open.values, libs[p][2].values, b.index, hz, cp)
                    T += t_; Rr += r_
                T = pd.DatetimeIndex(T); Rr = np.array(Rr)
                if len(Rr) < 80:
                    continue
                m = T < SPLIT
                rows.append({"signal": nm, "family": fam, "tf": tf, "hold": hz, "n_is": int(m.sum()), "R_is": Rr[m].mean() if m.sum() else np.nan, "t_is": tstat(Rr[m]),
                             "n_oos": int((~m).sum()), "R_oos": Rr[~m].mean() if (~m).sum() else np.nan, "t_oos": tstat(Rr[~m])})
        # random null: same event machinery, random-sign signals with matched frequency
        for k in range(150):
            for hz in hs:
                T, Rr = [], []
                for p, b in bars.items():
                    sp, sl = costs[p]; cp = (sp + 2 * sl) * 0.0001
                    freq = rng.choice([1 / 15, 1 / 40, 1 / 120])
                    sig = np.where(rng.random(len(b)) < freq, rng.choice([-1, 1], len(b)), 0)
                    t_, r_ = events(sig, b.open.values, libs[p][2].values, b.index, hz, cp)
                    T += t_; Rr += r_
                T = pd.DatetimeIndex(T); Rr = np.array(Rr)
                m = T < SPLIT
                if m.sum() > 80 and (~m).sum() > 30:
                    null_rows.append({"tf": tf, "hold": hz, "R_is": Rr[m].mean(), "t_is": tstat(Rr[m]), "R_oos": Rr[~m].mean(), "t_oos": tstat(Rr[~m])})
    return pd.DataFrame(rows), pd.DataFrame(null_rows)


def md(df, floatfmt=3):
    cols = list(df.columns)
    L = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        L.append("| " + " | ".join(f"{v:.{floatfmt}f}" if isinstance(v, (float, np.floating)) else str(v) for v in r.values) + " |")
    return "\n".join(L) + "\n"


def report(res, null, label):
    L = [f"## {label}\n"]
    n = len(res)
    pos_is = res[res.t_is > 2]
    L.append(f"* Tests run: **{n}** (signal x timeframe x holding period; EURUSD+GBPUSD pooled, net of costs, non-overlapping trades).")
    L.append(f"* Mean net result per trade over ALL tests: development **{res.R_is.mean():+.3f} ATR**, untouched half **{res.R_oos.mean():+.3f} ATR** "
             f"(negative = costs; a market with no edge sits slightly below zero).")
    L.append(f"* Share of tests with positive net result: development {100 * (res.R_is > 0).mean():.0f}%, untouched half {100 * (res.R_oos > 0).mean():.0f}%.")
    L.append(f"* Development 'winners' (t > 2, net positive): **{len(pos_is)}**. Of those, positive in the untouched half: **{int((pos_is.R_oos > 0).sum())}** "
             f"({100 * (pos_is.R_oos > 0).mean() if len(pos_is) else 0:.0f}%), mean untouched result {pos_is.R_oos.mean() if len(pos_is) else float('nan'):+.3f} ATR.")
    if len(null):
        w = null[null.t_is > 2]
        L.append(f"* Random-signal null ({len(null)} random strategies): development 'winners' (t>2): {len(w)} ({100 * len(w) / len(null):.0f}% of random strategies), "
                 f"positive in the untouched half: {100 * (w.R_oos > 0).mean() if len(w) else 0:.0f}%, mean untouched result {w.R_oos.mean() if len(w) else float('nan'):+.3f} ATR. "
                 f"Real signals: {100 * len(pos_is) / n:.0f}% winners. Edge over chance = the gap between these two rates.")
    bonf = res[(res.t_oos > 3.0) & (res.R_oos > 0) & (res.R_is > 0)]
    L.append(f"* Passing the strict bar (net positive in BOTH halves and untouched-half t > 3, roughly a 1-in-{n} luck bar): **{len(bonf)}**.\n")
    top_is = res.sort_values("t_is", ascending=False).head(12)[["signal", "tf", "hold", "n_is", "R_is", "t_is", "n_oos", "R_oos", "t_oos"]]
    L.append("**The 12 best in development, and what happened to them in the untouched half** (winner's curse check):\n"); L.append(md(top_is))
    both = res[(res.R_is > 0) & (res.R_oos > 0)].assign(tmin=lambda d: d[["t_is", "t_oos"]].min(axis=1)).sort_values("tmin", ascending=False).head(10)[["signal", "tf", "hold", "n_is", "R_is", "t_is", "n_oos", "R_oos", "t_oos"]]
    L.append("**The 10 most consistent (positive in both halves, ranked by the weaker half's t-stat):**\n"); L.append(md(both))
    fam = res.groupby("family").agg(tests=("signal", "size"), R_is=("R_is", "mean"), R_oos=("R_oos", "mean"), share_pos_oos=("R_oos", lambda s: (s > 0).mean() * 100)).round(3).reset_index()
    L.append("**By family (mean net result per trade, ATR units):**\n"); L.append(md(fam))
    return "\n".join(L)


if __name__ == "__main__":
    out = ["# Indicator zoo: the whole chart toolbox on EURUSD + GBPUSD, 2020-2026\n",
           "Development 2020-01..2023-06, untouched test 2023-07..2026-11. Results in ATR units per trade after costs.\n"]
    for lab, cs in (("ECN-level costs (0.3-0.5 pip spread + 0.2 slippage per side)", ECN), ("Conservative costs (1.0-1.2 pip spread + 0.3 slippage per side)", CONS)):
        res, null = run(cs)
        out.append(report(res, null, lab))
        res.to_csv(f"zoo_{'ecn' if cs is ECN else 'conservative'}.csv", index=False)
        print(out[-1][:3000]); sys.stdout.flush()
    os.makedirs("results", exist_ok=True)
    open("results/indicator_zoo.md", "w").write("\n".join(out))
