"""
research.py - the pre-declared experiments E1-E3 (see BACKTEST_FINDINGS.md). No parameter tuning, same pass/fail rule.

  python research.py                 run everything on data_cache/*.csv and write backtest_results/research.md

R-multiples (profit / initial risk) are measured per trade, one trade at a time per pair, no portfolio limits, so strategies are
comparable on equal footing. Every experiment is compared with random entries using the SAME exits and costs.
"""
import sys
import numpy as np
import pandas as pd

import config
import data as datamod
import strategies as S
from trade import make_position

config.UNIT_STEP = 0                      # no lot rounding: R must be exact
OUT = []
ECN = {"EURUSD": .3, "GBPUSD": .5, "USDJPY": .4, "AUDUSD": .5, "USDCAD": .6, "USDCHF": .6, "NZDUSD": .7, "EURJPY": .7, "GBPJPY": 1.0, "EURGBP": .6}


def load():
    prov = datamod.CsvProvider()
    return {p: prov.history(p, "1h", 100000) for p in config.PAIRS}


def resample(h1, rule):
    return h1.resample(rule).agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()


def set_costs(kind):
    if kind == "ecn":
        for p, v in ECN.items():
            config.PAIRS[p]["spread_pips"] = v
        config.SLIPPAGE_PIPS = 0.2
    else:
        orig = {"EURUSD": 1.0, "GBPUSD": 1.2, "USDJPY": 1.1, "AUDUSD": 1.2, "USDCAD": 1.5, "USDCHF": 1.5, "NZDUSD": 1.5, "EURJPY": 1.8, "GBPJPY": 2.5, "EURGBP": 1.5}
        for p, v in orig.items():
            config.PAIRS[p]["spread_pips"] = v
        config.SLIPPAGE_PIPS = 0.3


def sim_signals(bars: pd.DataFrame, sig: pd.Series, atr: pd.Series, pair: str, strat: str, bar_hours: float, max_hours: float):
    """Independent trades: signal at the close of bar i -> entry at the open of bar i+1. One open trade per pair."""
    params = dict(config.STRAT_PARAMS[strat]); params["max_bars"] = max_hours
    config.STRAT_PARAMS[strat] = params
    o, h, l, c = (bars[k].values for k in ("open", "high", "low", "close"))
    idx, sv, av = bars.index, sig.values, atr.values
    pos, out = None, []
    for i in range(1, len(bars)):
        if pos is None and sv[i - 1] != 0 and np.isfinite(av[i - 1]) and idx[i] - idx[i - 1] <= pd.Timedelta(hours=bar_hours * 2.5):
            pos = make_position("r", pair, int(sv[i - 1]), strat, 70, str(idx[i]), o[i], av[i - 1], 1.0, 10_000, 1.0)
        if pos is not None:
            t = idx[i]
            f = pos.close_now("FRIDAY", o[i], 1.0, str(t)) if (t.dayofweek == 4 and t.hour >= config.FRIDAY_FLAT_HOUR) else pos.on_bar(str(t), o[i], h[i], l[i], c[i], 1.0, bar_hours)
            if pos.status == "CLOSED":
                out.append((pos.opened_at, pos.result_r(), pair)); pos = None
    return out


def stats(trades, label, split=None):
    if not trades:
        return {"set": label, "n": 0}
    d = pd.DataFrame(trades, columns=["t", "R", "pair"]); d["t"] = pd.to_datetime(d["t"], utc=True, format="mixed")
    def one(x):
        r = x.R.values
        if len(r) < 5:
            return (len(r), np.nan, np.nan, np.nan, np.nan, np.nan)
        rng = np.random.default_rng(1)
        boot = rng.choice(r, (4000, len(r))).mean(axis=1)
        gp, gl = r[r > 0].sum(), -r[r <= 0].sum()
        return (len(r), r.mean(), np.percentile(boot, 2.5), np.percentile(boot, 97.5), gp / gl if gl else np.inf, (r > 0).mean() * 100)
    res = {}
    for name, sub in (("IS", d[d.t < split]), ("OOS", d[d.t >= split]), ("ALL", d)):
        n, m, lo, hi, pf, w = one(sub)
        res[name] = f"{n} | {m:+.3f} [{lo:+.2f},{hi:+.2f}] | {pf:.2f} | {w:.0f}%"
    return {"set": label, **res}


def table(rows):
    cols = ["set", "IS", "OOS", "ALL"]
    t = ["| experiment | IN-SAMPLE: n \\| avgR [95% CI] \\| PF \\| win | OUT-OF-SAMPLE | ALL |", "|---|---|---|---|"]
    for r in rows:
        t.append("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |")
    return "\n".join(t) + "\n"


def rand_sig(n, seed, every):
    rng = np.random.default_rng(seed)
    return pd.Series(np.where(rng.random(n) < 1 / every, rng.choice([-1, 1], n), 0))


def run_tf(h1s, rule, bar_hours, names, split, label, every=40, max_hours=400, seeds=3):
    rows, per = [], {}
    feats = {}
    for p, h1 in h1s.items():
        b = resample(h1, rule) if rule else h1
        feats[p] = (b, S.build_features(b))
    for nm in names:
        tr = []
        for p, (b, f) in feats.items():
            sig = S.raw_signals(f)[nm]
            tr += sim_signals(b, sig, f["atr"], p, nm, bar_hours, max_hours)
        rows.append(stats(tr, f"{label} {nm}", split))
    base = []
    for sd in range(seeds):
        for p, (b, f) in feats.items():
            rs = rand_sig(len(b), sd * 100 + hash(p) % 97, every); rs.index = b.index
            base += sim_signals(b, rs, f["atr"], p, "trend_pullback", bar_hours, max_hours)
    st = stats(base, f"{label} RANDOM entries (same exits, {seeds} seeds pooled)", split)
    rows.append(st)
    return rows


def donchian(h1s, n_in, n_out, split, label, stop_atr=2.0, random_entry=False, seeds=3):
    from indicators import atr as atr_f
    tr = []
    for p, h1 in h1s.items():
        d = resample(h1, "1D"); d = d[d.index.dayofweek < 5]
        a = atr_f(d.high, d.low, d.close, 20).values
        hi_in, lo_in = d.high.rolling(n_in).max().shift(1).values, d.low.rolling(n_in).min().shift(1).values
        lo_out, hi_out = d.low.rolling(n_out).min().shift(1).values, d.high.rolling(n_out).max().shift(1).values
        o, h, l, c = (d[k].values for k in ("open", "high", "low", "close"))
        cfg = config.PAIRS[p]; hs = cfg["spread_pips"] * cfg["pip"] / 2; slip = config.SLIPPAGE_PIPS * cfg["pip"]
        runs = range(seeds) if random_entry else [None]
        for sd in runs:
            rng = np.random.default_rng(sd if sd is not None else 0)
            side, ent, stop, rp, t0, pend = 0, 0.0, 0.0, 1.0, None, 0
            for i in range(n_in + 2, len(d)):
                if side == 0 and pend != 0:                       # enter at this open
                    side = pend; pend = 0
                    mid = o[i]; ent = mid + side * (hs + slip); stop = mid - side * stop_atr * a[i - 1]; rp = stop_atr * a[i - 1]; t0 = d.index[i]
                if side != 0:
                    adv, fav_ok = (l[i], 1) if side > 0 else (h[i], 1)
                    px = None
                    if side * (adv - stop) <= 0:
                        px = o[i] if side * (o[i] - stop) <= 0 else stop; px = px - side * (hs + slip)
                    elif (side > 0 and c[i] < lo_out[i]) or (side < 0 and c[i] > hi_out[i]):
                        px = c[i] - side * hs                  # channel exit, filled at the close (conservative: next open would be similar)
                    if px is not None:
                        tr.append((str(t0), (px - ent) * side / rp, p)); side = 0
                        continue
                if side == 0:
                    if random_entry:
                        if rng.random() < 1 / 25:
                            pend = int(rng.choice([-1, 1]))
                    else:
                        if c[i] > hi_in[i]:
                            pend = 1
                        elif c[i] < lo_in[i]:
                            pend = -1
    return stats(tr, label, split)


def main():
    h1s = load()
    idx = sorted(set().union(*[set(d.index) for d in h1s.values()]))
    split = idx[int(len(idx) * 0.6)]
    L = [f"# Research experiments E1-E3 - data {idx[0]:%Y-%m-%d} to {idx[-1]:%Y-%m-%d}, IS/OOS split {split:%Y-%m-%d}\n",
         "R-multiples, independent trades, one per pair at a time. avgR with a 95% bootstrap interval: if the interval includes 0 the result is not distinguishable from luck.\n"]
    set_costs("conservative")
    L.append("## Reference: H1 with the conservative costs (as in the first backtest, no session gates)\n")
    L.append(table(run_tf(h1s, None, 1, ["trend_pullback", "breakout", "london_breakout"], split, "H1", max_hours=72)))
    L.append("## E1: the same strategies on H4 candles (conservative costs)\n")
    L.append(table(run_tf(h1s, "4h", 4, ["trend_pullback", "breakout"], split, "H4", every=20)))
    L.append("## E2: daily Donchian trend following (2 ATR stop, exit on the opposite channel), conservative costs\n")
    L.append(table([donchian(h1s, 55, 20, split, "D1 Donchian 55/20"), donchian(h1s, 20, 10, split, "D1 Donchian 20/10"),
                    donchian(h1s, 55, 20, split, "D1 RANDOM entries, 55/20 exits", random_entry=True),
                    donchian(h1s, 20, 10, split, "D1 RANDOM entries, 20/10 exits", random_entry=True)]))
    set_costs("ecn")
    L.append("## E3: realistic ECN costs (0.3-1.0 pip spread + 0.2 slippage)\n")
    L.append(table(run_tf(h1s, None, 1, ["trend_pullback", "breakout", "london_breakout"], split, "H1 ECN", max_hours=72)
                   + run_tf(h1s, "4h", 4, ["trend_pullback", "breakout"], split, "H4 ECN", every=20)[:2]
                   + [donchian(h1s, 55, 20, split, "D1 Donchian 55/20 ECN"), donchian(h1s, 20, 10, split, "D1 Donchian 20/10 ECN")]))
    import os
    os.makedirs(config.BACKTEST_DIR, exist_ok=True)
    open(os.path.join(config.BACKTEST_DIR, "research.md"), "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
