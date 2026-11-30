"""
backtest.py - portfolio backtest on H1 candles with the SAME risk rules and trade manager as the live bot.

  python backtest.py --provider yahoo --days 700 --compare        # download (cached), compare strategies, IS vs OOS
  python backtest.py --provider csv   --compare                   # your own longer history in data_cache/
  python backtest.py --provider mock  --compare                   # code test only: synthetic data, meaningless results

What the engine does (and does NOT) assume - read before trusting any number:
  * signal = candle close, entry = NEXT candle open, plus half-spread and slippage; stops slip too
  * a candle touching both stop and target counts as a STOP
  * Yahoo data is MID price with no volume; real spreads widen at rollover and around news
  * swap/rollover interest is ignored (trades are closed before the weekend)
  * 'random' is a baseline: same exits, same costs, random direction. A strategy that cannot beat it has no edge.
"""
import argparse
import os
import sys
import numpy as np
import pandas as pd

import config
import data as datamod
import strategies as S
from account import Account, quote_to_usd
from trade import make_position


# -------------------------------------------------------------------------------------------------
def load_all(provider, pairs, days, refresh=False, cache=True):
    out = {}
    for p in pairs:
        path = os.path.join(config.CACHE_DIR, f"{p}_H1.csv")
        if cache and not refresh and isinstance(provider, (datamod.YahooProvider, datamod.TwelveDataProvider)) and os.path.exists(path):
            df = datamod.CsvProvider().history(p, "1h", days)
        else:
            df = provider.history(p, "1h", days)
            if cache and isinstance(provider, (datamod.YahooProvider, datamod.TwelveDataProvider)) and len(df):
                os.makedirs(config.CACHE_DIR, exist_ok=True)
                df.rename_axis("time").to_csv(path)
        out[p] = df
        print(f"  {p}: {len(df):6d} H1 candles  {df.index[0]:%Y-%m-%d} -> {df.index[-1]:%Y-%m-%d}" if len(df) else f"  {p}: no data")
    return out


def prepare(h1s: dict, strategies):
    """pair -> dict(features, signal frame)"""
    prep = {}
    for p, h1 in h1s.items():
        if len(h1) < 600:
            continue
        f = S.build_features(h1)
        prep[p] = {"f": f, "sig": S.signals_frame(f, strategies)}
    return prep


def random_signals(f: pd.DataFrame, seed: int, every: int = 40) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n = len(f)
    fire = rng.random(n) < 1.0 / every
    d = np.where(fire, rng.choice([-1, 1], n), 0)
    return pd.DataFrame({"dir": d, "strat": "trend_pullback", "score": np.where(fire, 75.0, 0.0), "n_agree": fire.astype(int)}, index=f.index)


# -------------------------------------------------------------------------------------------------
def run_backtest(prep: dict, start=None, end=None, min_score=None, mode="portfolio", news=None, sig_override=None,
                 params_override=None, equity0=None, raw=False):
    """mode 'portfolio': real risk rules, trades at >= min_score are real, SHADOW..min_score are shadow.
       mode 'study'    : every signal >= SHADOW_SCORE is an independent shadow trade (no portfolio limits) - for score/hour studies."""
    min_score = config.ALERT_SCORE if min_score is None else min_score
    news = news or []
    saved = {k: dict(v) for k, v in config.STRAT_PARAMS.items()}
    saved_over = config.MAX_OVERRISK_AT_MIN_LOT
    if raw:
        config.MAX_OVERRISK_AT_MIN_LOT = 1e9          # the old bot always traded 0.01 lot, whatever the stop
    if params_override:
        for k, v in params_override.items():
            config.STRAT_PARAMS[k].update(v)
    try:
        return _run(prep, start, end, min_score, mode, news, sig_override, equity0, raw)
    finally:
        config.STRAT_PARAMS.clear(); config.STRAT_PARAMS.update(saved)
        config.MAX_OVERRISK_AT_MIN_LOT = saved_over


def _run(prep, start, end, min_score, mode, news, sig_override, equity0, raw=False):
    pairs = list(prep)
    arr = {}
    for p in pairs:
        f = prep[p]["f"]
        sig = (sig_override or {}).get(p, prep[p]["sig"])
        sel = np.ones(len(f), bool)
        if start is not None:
            sel &= f.index >= start
        if end is not None:
            sel &= f.index < end
        arr[p] = {"idx": f.index[sel], "o": f["open"].values[sel], "h": f["high"].values[sel], "l": f["low"].values[sel],
                  "c": f["close"].values[sel], "atr": f["atr"].values[sel], "dir": sig["dir"].values[sel],
                  "strat": sig["strat"].values[sel], "score": sig["score"].values[sel], "nag": sig["n_agree"].values[sel],
                  "f": f[sel], "pos": {t: i for i, t in enumerate(f.index[sel])}}
    times = sorted(set().union(*[set(a["idx"]) for a in arr.values()]))
    acct = Account(equity=equity0 or config.START_EQUITY, peak=equity0 or config.START_EQUITY,
                   start_equity=equity0 or config.START_EQUITY)
    rates, pending, curve, trades, skipped = {}, {}, [], [], {}
    uid = 0
    one = pd.Timedelta(hours=1)
    for t in times:
        acct.roll(t)
        for p in pairs:
            a = arr[p]
            i = a["pos"].get(t)
            if i is None:
                continue
            o, h, l, c = a["o"][i], a["h"][i], a["l"][i], a["c"][i]
            q = quote_to_usd(p, rates) or 0.0
            # 1) pending entry from the previous bar's signal -> fill at this open
            pd_ = pending.pop(p, None)
            if pd_ and q > 0 and t - pd_["t"] == one:
                shadow = mode == "study" or pd_["score"] < min_score
                if mode == "study":
                    ok, why = (not any(x.pair == p for x in acct.open)), "busy"
                else:
                    ok, why = acct.can_open(p, pd_["dir"], t, shadow=shadow)
                if ok:
                    uid += 1
                    risk_pct = config.RISK_PER_TRADE_PCT if mode == "study" else acct.risk_pct_now()
                    eq = config.START_EQUITY if mode == "study" else acct.equity
                    pos = make_position(f"B{uid}", p, pd_["dir"], pd_["strat"], pd_["score"], str(t), o, pd_["atr"], q, eq,
                                        risk_pct, shadow=shadow, context=pd_["ctx"])
                    if pos.units > 0:
                        acct.open.append(pos)
                else:
                    skipped[why] = skipped.get(why, 0) + 1
            # 2) manage open positions of this pair
            for pos in [x for x in acct.open if x.pair == p]:
                fills = []
                if t.dayofweek == 4 and t.hour >= config.FRIDAY_FLAT_HOUR and not raw:      # the old bot held over weekends
                    fills = pos.close_now("FRIDAY", o, q, str(t))
                else:
                    fills = pos.on_bar(str(t), o, h, l, c, q, 1.0)
                if fills:
                    acct.apply_fills(pos, fills, t)
                    if pos.status == "CLOSED":
                        trades.append(pos)
            rates[p] = c
            # 3) new signal at this bar's close
            d, sc = a["dir"][i], a["score"][i]
            if d != 0 and (raw or sc >= config.SHADOW_SCORE) and np.isfinite(a["atr"][i]):
                strat = a["strat"][i]
                row = a["f"].iloc[i]
                ok, why = (True, "") if raw else S.gate_ok(p, row, t + one, config.STRAT_PARAMS[strat], news)
                if ok:
                    pending[p] = {"t": t, "dir": int(d), "strat": strat, "score": float(sc), "atr": float(a["atr"][i]),
                                  "ctx": {**S.context_from_row(row, p, config.STRAT_PARAMS[strat]), "n_agree": int(a["nag"][i])}}
                else:
                    skipped["gate: " + why] = skipped.get("gate: " + why, 0) + 1
        if mode == "portfolio" and acct.open:
            curve.append((t, acct.mark_to_market({p: arr[p]["c"][arr[p]["pos"][t]] for p in pairs if t in arr[p]["pos"]}, rates)))
        else:
            curve.append((t, acct.equity))
    # close what is left at the last price
    for pos in list(acct.open):
        a = arr[pos.pair]
        fills = pos.close_now("END", a["c"][-1], quote_to_usd(pos.pair, rates), str(a["idx"][-1]))
        acct.apply_fills(pos, fills, a["idx"][-1])
        trades.append(pos)
    eq = pd.Series([v for _, v in curve], index=[t for t, _ in curve])
    return {"trades": trades, "equity": eq, "account": acct, "skipped": skipped}


# -------------------------------------------------------------------------------------------------
def trades_frame(trades) -> pd.DataFrame:
    rows = []
    for p in trades:
        rows.append({"id": p.id, "pair": p.pair, "side": "LONG" if p.side > 0 else "SHORT", "strat": p.strat, "score": p.score,
                     "opened": p.opened_at, "closed": p.closed_at, "hours": p.hours_held, "pnl": round(p.realized(), 2),
                     "R": round(p.result_r(), 3), "mfe_R": round(p.mfe_r, 2), "mae_R": round(p.mae_r, 2),
                     "exit": p.fills[-1].reason if p.fills else "", "tp1": p.tp1_hit, "shadow": p.shadow,
                     "hour": p.context.get("hour"), "adx": p.context.get("adx")})
    return pd.DataFrame(rows)


def metrics(tdf: pd.DataFrame, eq: pd.Series, equity0: float) -> dict:
    if tdf.empty:
        return {"trades": 0, "win%": 0, "avgR": 0, "PF": 0, "net%": 0, "maxDD%": 0, "sharpe": 0, "avgW": 0, "avgL": 0, "TP1%": 0}
    w, l = tdf[tdf.R > 0], tdf[tdf.R <= 0]
    gp, gl = w.pnl.sum(), -l.pnl.sum()
    peak = eq.cummax()
    dd = ((eq / peak) - 1).min() * 100 if len(eq) else 0
    daily = eq.resample("1D").last().dropna().pct_change().dropna()
    sharpe = (daily.mean() / daily.std() * np.sqrt(252)) if len(daily) > 5 and daily.std() > 0 else 0.0
    return {"trades": int(len(tdf)), "win%": round(100 * len(w) / len(tdf), 1), "avgR": round(tdf.R.mean(), 3),
            "PF": round(gp / gl, 2) if gl > 0 else float("inf"), "net%": round((eq.iloc[-1] / equity0 - 1) * 100, 1) if len(eq) else 0,
            "maxDD%": round(dd, 1), "sharpe": round(sharpe, 2), "avgW": round(w.R.mean(), 2) if len(w) else 0,
            "avgL": round(l.R.mean(), 2) if len(l) else 0, "TP1%": round(100 * tdf.tp1.mean(), 1)}


def breakdown(tdf: pd.DataFrame, col) -> pd.DataFrame:
    if tdf.empty:
        return tdf
    g = tdf.groupby(col)
    out = pd.DataFrame({"n": g.size(), "win%": g.R.apply(lambda s: round(100 * (s > 0).mean(), 1)), "avgR": g.R.mean().round(3),
                        "sumR": g.R.sum().round(1)})
    return out


def score_band(s):
    return pd.cut(s, [0, 65, 70, 75, 80, 90, 101], right=False, labels=["60-64", "65-69", "70-74", "75-79", "80-89", "90+"])


def md_table(df: pd.DataFrame) -> str:
    if df is None or len(df) == 0:
        return "_none_\n"
    if not isinstance(df.index, pd.RangeIndex):
        df = df.reset_index()
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(str(v) for v in r.values) + " |")
    return "\n".join(lines) + "\n"


# -------------------------------------------------------------------------------------------------
def compare(h1s: dict, outdir: str, news=None, seeds=5):
    os.makedirs(outdir, exist_ok=True)
    allidx = sorted(set().union(*[set(d.index) for d in h1s.values()]))
    split = allidx[int(len(allidx) * 0.6)]
    start, end = allidx[0], allidx[-1]
    periods = {"IN-SAMPLE (first 60%)": (None, split), "OUT-OF-SAMPLE (last 40%)": (split, None), "FULL": (None, None)}
    configs = {s: [s] for s in S.STRATS if s != "supertrend_flip"}
    configs["combo(pullback+breakout+london)"] = ["trend_pullback", "breakout", "london_breakout"]
    rows, lines = [], []
    lines.append(f"# Forex backtest - {pd.Timestamp.now(tz='UTC'):%Y-%m-%d %H:%M} UTC\n")
    lines.append(f"Data: {len(h1s)} pairs, {start:%Y-%m-%d} -> {end:%Y-%m-%d}; in-sample/out-of-sample split at {split:%Y-%m-%d}.  "
                 f"Account ${config.START_EQUITY:,.0f}, risk {config.RISK_PER_TRADE_PCT}% per trade, alert score >= {config.ALERT_SCORE:g}. "
                 f"Costs: spread {', '.join(f'{k} {v['spread_pips']}' for k, v in list(config.PAIRS.items())[:3])}... pips + {config.SLIPPAGE_PIPS} slippage.\n")
    best = None
    for name, strats in configs.items():
        prep = prepare(h1s, strats)
        for pname, (a, b) in periods.items():
            r = run_backtest(prep, a, b, news=news)
            tdf = trades_frame(r["trades"])
            real = tdf[~tdf.shadow] if len(tdf) else tdf
            m = metrics(real, r["equity"], config.START_EQUITY)
            m["breakers"] = r["account"].breakers
            rows.append({"strategy": name, "period": pname, **m})
            if pname.startswith("OUT") and name.startswith(("trend", "break", "london", "combo")) and m["trades"] >= 30:
                if best is None or m["avgR"] > best[1]:
                    best = (name, m["avgR"], m)
    # the OLD supertrend-bot as it ran live: any hour, no score filter, fixed 1.5R, with the same costs and 1% risk
    OLD = ["GBPUSD", "EURUSD"]
    prep_all = prepare(h1s, ["supertrend_flip"])
    for label, sub in (("OLD supertrend-bot (GBPUSD+EURUSD)", {k: v for k, v in prep_all.items() if k in OLD}),
                       ("OLD supertrend logic, all pairs", prep_all)):
        if not sub:
            continue
        for pname, (a, b) in periods.items():
            r = run_backtest(sub, a, b, news=news, raw=True, min_score=0, mode="study")
            tdf = trades_frame(r["trades"])
            # independent trades, every signal taken (as the old bot did): judge in R; money = 1% of $300 per R, not compounded
            curve = pd.Series((tdf.sort_values("closed").R.cumsum() * 0.01 + 1).values * config.START_EQUITY,
                              index=pd.to_datetime(tdf.sort_values("closed").closed, utc=True, format="mixed")) if len(tdf) else pd.Series(dtype=float)
            m = metrics(tdf, curve, config.START_EQUITY); m["breakers"] = ""
            rows.append({"strategy": label, "period": pname, **m})
    # random baseline (same exits/costs/risk rules) - averaged over seeds
    prep = prepare(h1s, ["trend_pullback"])
    for pname, (a, b) in periods.items():
        ms = []
        for sd in range(seeds):
            ov = {p: random_signals(v["f"], sd) for p, v in prep.items()}
            r = run_backtest(prep, a, b, sig_override=ov, news=news)
            tdf = trades_frame(r["trades"]); real = tdf[~tdf.shadow] if len(tdf) else tdf
            ms.append(metrics(real, r["equity"], config.START_EQUITY))
        avg = {k: round(float(np.mean([m[k] for m in ms])), 3) for k in ms[0]}
        avg["trades"] = int(round(avg["trades"]))
        avg["breakers"] = ""
        rows.append({"strategy": f"RANDOM baseline (mean of {seeds})", "period": pname, **avg})
    res = pd.DataFrame(rows)
    res.to_csv(os.path.join(outdir, "strategy_comparison.csv"), index=False)
    lines.append("## Strategy comparison (real-risk trades only)\n")
    for pname in periods:
        lines.append(f"### {pname}\n")
        lines.append(md_table(res[res.period == pname].drop(columns="period").set_index("strategy")))
    # study on the combo: score bands / hours / pairs / exits, all signals as independent trades
    prep = prepare(h1s, configs["combo(pullback+breakout+london)"])
    for pname, (a, b) in [("IN-SAMPLE", (None, split)), ("OUT-OF-SAMPLE", (split, None))]:
        r = run_backtest(prep, a, b, mode="study", news=news)
        tdf = trades_frame(r["trades"])
        if tdf.empty:
            continue
        tdf["band"] = score_band(tdf.score)
        lines.append(f"## Signal study ({pname}) - every signal as an independent 1R-risk trade, no portfolio limits\n")
        lines.append("**By score band** (does a higher score really mean better trades? if not, the score is decoration)\n")
        lines.append(md_table(breakdown(tdf, "band")))
        lines.append("**By strategy**\n"); lines.append(md_table(breakdown(tdf, "strat")))
        lines.append("**By pair**\n"); lines.append(md_table(breakdown(tdf, "pair")))
        lines.append("**By entry hour (UTC)**\n"); lines.append(md_table(breakdown(tdf, "hour")))
        lines.append("**By exit type**\n"); lines.append(md_table(breakdown(tdf, "exit")))
        tdf.to_csv(os.path.join(outdir, f"study_{pname.lower()}.csv"), index=False)
    # sensitivity of the combo to the stop width and the alert threshold, out of sample
    prep_c = prepare(h1s, configs["combo(pullback+breakout+london)"])
    srows = []
    for sl in (1.2, 1.5, 2.0):
        for ms_ in (65, 70, 75, 80):
            ov = {k: {"sl_atr": sl} for k in ("trend_pullback", "breakout", "london_breakout")}
            r = run_backtest(prep_c, split, None, min_score=ms_, params_override=ov, news=news)
            tdf = trades_frame(r["trades"]); real = tdf[~tdf.shadow] if len(tdf) else tdf
            m = metrics(real, r["equity"], config.START_EQUITY)
            srows.append({"sl_atr": sl, "min_score": ms_, **{k: m[k] for k in ("trades", "win%", "avgR", "PF", "net%", "maxDD%")}})
    lines.append("## Sensitivity (combo, out-of-sample): stop width x alert threshold\n")
    lines.append("A strategy worth trading shows a broad plateau here, not one lucky cell.\n")
    lines.append(md_table(pd.DataFrame(srows)))
    lines.append("## How to read this\n"
                 "* Trust OUT-OF-SAMPLE, not in-sample. A strategy needs positive avgR out of sample, a profit factor above ~1.2, "
                 "more than ~100 trades, and must clearly beat the RANDOM baseline.\n"
                 "* Compare the max drawdown with what you could live with; the 1% risk rule is what keeps it bounded.\n"
                 "* If nothing beats random out of sample, the honest conclusion is: do not trade it, change the idea.\n")
    path = os.path.join(outdir, "report.md")
    open(path, "w").write("\n".join(lines))
    print("\n".join(lines))
    print(f"\nSaved: {path}")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="auto", choices=["auto", "twelvedata", "yahoo", "csv", "mock"])
    ap.add_argument("--days", type=int, default=700)
    ap.add_argument("--pairs", default="", help="comma list; default all in config.PAIRS")
    ap.add_argument("--compare", action="store_true")
    ap.add_argument("--refresh", action="store_true", help="re-download even if cached")
    ap.add_argument("--out", default=config.BACKTEST_DIR)
    ap.add_argument("--download-only", action="store_true")
    a = ap.parse_args(argv)
    pairs = [x.strip().upper() for x in a.pairs.split(",") if x.strip()] or list(config.TRADE_PAIRS)
    prov = datamod.get_provider(a.provider)
    print("Loading data...")
    h1s = load_all(prov, pairs, a.days, refresh=a.refresh)
    if a.download_only:
        return
    news = S.load_news()
    if a.compare or True:
        compare(h1s, a.out, news=news, seeds=3 if a.provider == "mock" else 5)


if __name__ == "__main__":
    main()
