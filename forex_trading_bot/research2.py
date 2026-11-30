"""
research2.py - pre-declared test of 8 candidate ideas on EURUSD + GBPUSD, 2020-2026 (about 6.8 years of H1 candles).
Development half: up to 2023-06-30. Untouched test half: from 2023-07-01. Pass rule (fixed before looking at any result):
  avg R > 0 in BOTH halves, profit factor > 1.2 in the test half, 100+ test trades (or 60+ for slow daily/monthly systems),
  and clearly above random entries with the same exits and costs. Eight ideas were tried, so one lucky pass is expected by chance:
  only a candidate that is positive in both halves, and in most years, counts.
Results are R-multiples (profit / initial risk), after costs, one trade at a time per pair.
"""
import os
import numpy as np
import pandas as pd

import config
import data as datamod
import strategies as S
import research as R
from indicators import ema, rsi, atr as atr_f

SPLIT = pd.Timestamp("2023-07-01", tz="UTC")
PAIRS = config.TRADE_PAIRS
R.set_costs  # (imported for the cost sets)


def load():
    prov = datamod.CsvProvider()
    return {p: prov.history(p, "1h", 100000) for p in PAIRS}


def costs(p):
    cfg = config.PAIRS[p]
    return cfg["spread_pips"] * cfg["pip"] / 2, config.SLIPPAGE_PIPS * cfg["pip"]


def run_trail(bars, pair, side_sig, stop_atr, atr_n=14, rand=None, label=""):
    """Enter next open on a signal (+1/-1), initial stop stop_atr x ATR, chandelier trail at the same distance, no profit target."""
    a = atr_f(bars.high, bars.low, bars.close, atr_n).values
    o, h, l, c = (bars[k].values for k in ("open", "high", "low", "close"))
    hs, slip = costs(pair)
    sv, idx = side_sig, bars.index
    out, side, pend = [], 0, 0
    for i in range(1, len(bars)):
        if side == 0 and pend != 0:
            side, pend = pend, 0
            ent = o[i] + side * (hs + slip); rp = stop_atr * a[i - 1]; stop = o[i] - side * rp; best = o[i]; t0 = idx[i]; atr0 = a[i - 1]
        if side != 0:
            adv, fav = (l[i], h[i]) if side > 0 else (h[i], l[i])
            if side * (adv - stop) <= 0:
                px = (o[i] if side * (o[i] - stop) <= 0 else stop) - side * (hs + slip)
                out.append((str(t0), (px - ent) * side / rp, pair)); side = 0
            else:
                best = max(best, fav) if side > 0 else min(best, fav)
                nstop = best - side * stop_atr * atr0
                if side * (nstop - stop) > 0:
                    stop = nstop
            if side != 0:
                continue
        if side == 0 and np.isfinite(a[i]) and sv[i] != 0 and i + 1 < len(bars):
            pend = int(sv[i])
    return out


def run_rsi2_d1(d, pair, rand_rng=None):
    """Connors-style: D1 RSI(2) extreme with the 200-day trend; exit when close crosses the 5-day mean; stop 3 ATR; max 10 days."""
    r2, sma200, sma5 = rsi(d.close, 2).values, d.close.rolling(200).mean().values, d.close.rolling(5).mean().values
    a = atr_f(d.high, d.low, d.close, 14).values
    o, h, l, c = (d[k].values for k in ("open", "high", "low", "close"))
    hs, slip = costs(pair)
    out, side, pend, held = [], 0, 0, 0
    for i in range(201, len(d)):
        if side == 0 and pend != 0:
            side, pend, held = pend, 0, 0
            ent = o[i] + side * (hs + slip); rp = 3 * a[i - 1]; stop = o[i] - side * rp; t0 = d.index[i]
        if side != 0:
            held += 1
            adv = l[i] if side > 0 else h[i]
            px = None
            if side * (adv - stop) <= 0:
                px = (o[i] if side * (o[i] - stop) <= 0 else stop) - side * (hs + slip)
            elif (side > 0 and c[i] > sma5[i]) or (side < 0 and c[i] < sma5[i]) or held >= 10:
                px = c[i] - side * hs
            if px is not None:
                out.append((str(t0), (px - ent) * side / rp, pair)); side = 0
                continue
        if side == 0:
            if rand_rng is not None:
                if rand_rng.random() < 1 / 12:
                    pend = int(rand_rng.choice([-1, 1]))
            elif r2[i] < 10 and c[i] > sma200[i]:
                pend = 1
            elif r2[i] > 90 and c[i] < sma200[i]:
                pend = -1
    return out


def run_tsmom(d, pair, lookback=126, rand_rng=None):
    """Monthly time-series momentum: at each month start go long if the last `lookback` days rose, else short; hold the month.
    R = month's move / (2 x ATR(20) at entry), costs on every flip (and re-entry)."""
    a = atr_f(d.high, d.low, d.close, 20).values
    o, c = d.open.values, d.close.values
    hs, slip = costs(pair)
    months = d.index.to_period("M")
    starts = [i for i in range(1, len(d)) if months[i] != months[i - 1] and i > lookback]
    out = []
    for k, i in enumerate(starts):
        j = starts[k + 1] if k + 1 < len(starts) else len(d) - 1
        side = (1 if c[i - 1] > c[i - 1 - lookback] else -1) if rand_rng is None else int(rand_rng.choice([-1, 1]))
        ent = o[i] + side * (hs + slip); ex = o[j] - side * (hs + slip); rp = 2 * a[i - 1]
        out.append((str(d.index[i]), (ex - ent) * side / rp, pair))
    return out


def year_table(trades):
    d = pd.DataFrame(trades, columns=["t", "R", "pair"]); d["y"] = pd.to_datetime(d["t"], utc=True, format="mixed").dt.year
    g = d.groupby("y").R.agg(["count", "mean"])
    return " ".join(f"{y}:{int(r['count'])}/{r['mean']:+.2f}" for y, r in g.iterrows())


def main():
    h1s = load()
    L = [f"# Research round 2 - EURUSD+GBPUSD, {min(d.index[0] for d in h1s.values()):%Y-%m-%d} to {max(d.index[-1] for d in h1s.values()):%Y-%m-%d}; development to 2023-06-30, untouched test from 2023-07-01\n"]
    rows_all = {}
    for cost in ("conservative", "ecn"):
        R.set_costs(cost)
        rows, yrs = [], {}
        # --- A. the earlier strategies, re-tested on 6.8 years -----------------------------------------------
        for label, rule, bh, names, ev, mh in (("H1", None, 1, ["trend_pullback", "breakout", "london_breakout"], 40, 72),
                                                ("H4", "4h", 4, ["trend_pullback", "breakout"], 20, 400)):
            rr = R.run_tf(h1s, rule, bh, names, SPLIT, f"{label}", every=ev, max_hours=mh, seeds=3)
            rows += rr
        # --- B. donchian (daily)
        rows += [R.donchian(h1s, 55, 20, SPLIT, "D1 Donchian 55/20"), R.donchian(h1s, 20, 10, SPLIT, "D1 Donchian 20/10"),
                 R.donchian(h1s, 20, 10, SPLIT, "D1 RANDOM entries (20/10 exits)", random_entry=True)]
        # --- C. new ideas
        c7, c7r, c4, c4r, c1, c1r = [], [], [], [], [], []
        for p, h1 in h1s.items():
            h4 = R.resample(h1, "4h"); d1 = R.resample(h1, "1D"); d1 = d1[d1.index.dayofweek < 5]
            e20, e50 = ema(h4.close, 20), ema(h4.close, 50)
            cross = pd.Series(0, index=h4.index)
            cross[(e20 > e50) & (e20.shift(1) <= e50.shift(1))] = 1
            cross[(e20 < e50) & (e20.shift(1) >= e50.shift(1))] = -1
            c7 += run_trail(h4, p, cross.values, 3.0)
            for sd in range(3):
                rng = np.random.default_rng(sd + 11)
                rs = np.where(rng.random(len(h4)) < 1 / 60, rng.choice([-1, 1], len(h4)), 0)
                c7r += run_trail(h4, p, rs, 3.0)
                c4r += run_rsi2_d1(d1, p, np.random.default_rng(sd + 5))
                c1r += run_tsmom(d1, p, 126, np.random.default_rng(sd + 3))
            c4 += run_rsi2_d1(d1, p)
            c1 += run_tsmom(d1, p, 126)
        rows += [R.stats(c7, "C7 H4 EMA20/50 cross + 3 ATR trail", SPLIT), R.stats(c7r, "C7 RANDOM entries, same trail", SPLIT),
                 R.stats(c4, "C4 D1 RSI(2) with 200-day trend", SPLIT), R.stats(c4r, "C4 RANDOM entries, same exits", SPLIT),
                 R.stats(c1, "C1 monthly 6-month momentum", SPLIT), R.stats(c1r, "C1 RANDOM monthly side", SPLIT)]
        L.append(f"## Costs: {cost}\n")
        L.append(R.table(rows))
        yrs = {"C7": c7, "C4": c4, "C1": c1}
        L.append("Per year (n / avg R): " + " | ".join(f"{k}: {year_table(v)}" for k, v in yrs.items() if v) + "\n")
    os.makedirs(config.BACKTEST_DIR, exist_ok=True)
    open(os.path.join(config.BACKTEST_DIR, "research2.md"), "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
