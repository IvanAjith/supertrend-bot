"""
ml_test.py - can a model that sees EVERY indicator at once find what single rules miss?
Gradient boosting on ~190 indicator signals + lagged returns + time features, predicting the direction of the next h H1 bars (h=6).
Walk-forward: train on all data before year Y (purged by 48 bars), test on year Y, for Y = 2022..2026. Trade only when the model is confident.
Result in ATR units per trade after ECN costs; compared with random-direction trades.
"""
import os
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

import data as datamod
import indicator_zoo as Z
from indicators import atr

H = 6


def build(pair):
    df = datamod.CsvProvider().history(pair, "1h", 100000)
    S, F, a14 = Z.library(df, "H1")
    X = pd.DataFrame({k: v.reindex(df.index).fillna(0) for k, v in S.items() if not k.startswith("time:")})
    # persistent state versions of a few signals (the zoo uses onset events only)
    c = df.close
    for n in (1, 2, 3, 6, 12, 24, 48):
        X[f"ret{n}"] = c.pct_change(n) / (a14 / c)
    X["hour"], X["dow"] = df.index.hour, df.index.dayofweek
    X["atr_pct"] = a14 / c
    fwd = (df.open.shift(-1 - H) - df.open.shift(-1))
    y = (fwd > 0).astype(int)
    ok = fwd.notna() & X.notna().all(axis=1)
    return df, X[ok], y[ok], fwd[ok], a14[ok]


def main():
    costs = Z.ECN
    parts = {p: build(p) for p in ("EURUSD", "GBPUSD")}
    rows, acc_rows = [], []
    for Y in range(2022, 2027):
        tr_X, tr_y, te = [], [], []
        for p, (df, X, y, fwd, a) in parts.items():
            tmask = X.index < pd.Timestamp(f"{Y}-01-01", tz="UTC") - pd.Timedelta(hours=48)
            tr_X.append(X[tmask]); tr_y.append(y[tmask])
            smask = (X.index >= pd.Timestamp(f"{Y}-01-01", tz="UTC")) & (X.index < pd.Timestamp(f"{Y + 1}-01-01", tz="UTC"))
            te.append((p, X[smask], y[smask], fwd[smask], a[smask]))
        model = HistGradientBoostingClassifier(max_iter=150, learning_rate=0.05, max_depth=4, min_samples_leaf=200, l2_regularization=1.0, random_state=0)
        model.fit(pd.concat(tr_X), pd.concat(tr_y))
        for p, X, y, fwd, a in te:
            pr = model.predict_proba(X)[:, 1]
            acc_all = ((pr > 0.5) == (y.values == 1)).mean()
            sp, sl = costs[p]; cp = (sp + 2 * sl) * 0.0001
            for thr in (0.0, 0.03, 0.06):
                sel = np.abs(pr - 0.5) > thr
                idx = np.where(sel)[0]
                # non-overlapping: take a trade every H bars at most
                take, last = [], -10
                for i in idx:
                    if i >= last + H:
                        take.append(i); last = i
                take = np.array(take, dtype=int)
                if len(take) < 20:
                    continue
                side = np.where(pr[take] > 0.5, 1, -1)
                r = (side * fwd.values[take] - cp) / a.values[take]
                rows.append({"year": Y, "pair": p, "min_conf": thr, "trades": len(take), "hit%": 100 * ((side * fwd.values[take]) > 0).mean(), "net_R": r.mean()})
            acc_rows.append({"year": Y, "pair": p, "accuracy%": 100 * acc_all})
    R = pd.DataFrame(rows)
    A = pd.DataFrame(acc_rows)
    g = R.groupby(["min_conf", "year"]).apply(lambda d: pd.Series({"trades": d.trades.sum(), "hit%": np.average(d["hit%"], weights=d.trades), "net_R": np.average(d.net_R, weights=d.trades)})).reset_index()
    out = ["# ML test: gradient boosting on ~190 indicators, walk-forward 2022-2026 (train on all earlier years, test on the next)\n",
           f"Target: direction of the next {H} H1 bars. ECN costs. Pooled EURUSD+GBPUSD. 50% accuracy = coin flip; costs need roughly 52-53% hit rate to break even.\n",
           "**Directional accuracy on every bar (no confidence filter):**\n", Z.md(A.groupby("year")["accuracy%"].mean().round(2).reset_index()),
           "**Trading only confident calls** (min_conf = distance of the model's probability from 50%):\n", Z.md(g.round(3))]
    avg = g.groupby("min_conf").apply(lambda d: pd.Series({"trades": d.trades.sum(), "hit%": np.average(d["hit%"], weights=d.trades), "net_R": np.average(d.net_R, weights=d.trades)})).round(3).reset_index()
    out += ["**All test years pooled:**\n", Z.md(avg)]
    os.makedirs("results", exist_ok=True)
    open("results/ml_test.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    main()
