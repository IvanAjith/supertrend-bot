"""
basket.py - monthly currency basket: long the strongest currencies, short the weakest, ranked by CARRY (interest-rate gap to USD) and MOMENTUM.

All 7 currencies are traded against USD through the USD pairs (EURUSD, GBPUSD, AUDUSD, NZDUSD, USDJPY, USDCAD, USDCHF):
  long currency X  = buy XXXUSD  or sell USDXXX;   short currency X = the opposite.
Money made = price change + SWAP (the interest-rate gap, paid or received every day you hold) - spread - the broker's swap markup.
Same code runs the backtest and the live basket bot, so what is tested is what is traded.
"""
import os
import numpy as np
import pandas as pd

import config

CCY = ["EUR", "GBP", "AUD", "NZD", "JPY", "CAD", "CHF"]
PAIR = {"EUR": ("EURUSD", 1), "GBP": ("GBPUSD", 1), "AUD": ("AUDUSD", 1), "NZD": ("NZDUSD", 1),
        "JPY": ("USDJPY", -1), "CAD": ("USDCAD", -1), "CHF": ("USDCHF", -1)}     # (pair, +1 if the currency is the BASE)
PIP = {"USDJPY": 0.01}
ECN = {"EURUSD": 0.3, "GBPUSD": 0.5, "AUDUSD": 0.5, "NZDUSD": 0.7, "USDJPY": 0.4, "USDCAD": 0.6, "USDCHF": 0.6}      # spread, pips
CONS = {"EURUSD": 1.0, "GBPUSD": 1.2, "AUDUSD": 1.2, "NZDUSD": 1.5, "USDJPY": 1.1, "USDCAD": 1.5, "USDCHF": 1.5}


def pip(pair): return PIP.get(pair, 0.0001)


# ------------------------------------------------------------------------------------------ data
def load_daily(folder="data_daily") -> dict:
    out = {}
    for ccy, (pair, _) in PAIR.items():
        df = pd.read_csv(os.path.join(folder, f"{pair}_D1.csv"), parse_dates=["time"], index_col="time")
        df.index = pd.to_datetime(df.index, utc=True)
        out[pair] = df[["open", "high", "low", "close"]].astype(float).sort_index()
    return out


def load_rates(path="data_rates/rates_monthly.csv") -> pd.DataFrame:
    r = pd.read_csv(path, parse_dates=["month"], index_col="month")
    return r.sort_index().ffill()


def rate_row(rates: pd.DataFrame, date: pd.Timestamp, lag_months: int = 1) -> pd.Series:
    """Interest rates (percent) known at `date`: the last monthly value at least `lag_months` months old."""
    m = pd.Timestamp(date.year, date.month, 1) - pd.DateOffset(months=lag_months)
    sub = rates.loc[:m]
    return sub.iloc[-1] if len(sub) else rates.iloc[0]


def ccy_values(daily: dict) -> pd.DataFrame:
    """USD value of one unit of each currency, daily close."""
    cols = {}
    for ccy, (pair, sign) in PAIR.items():
        c = daily[pair]["close"]
        cols[ccy] = c if sign > 0 else 1.0 / c
    return pd.DataFrame(cols).dropna()


def zs(s: pd.Series) -> pd.Series:
    sd = s.std(ddof=0)
    return (s - s.mean()) / sd if sd > 0 else s * 0


# ------------------------------------------------------------------------------------------ signal
def scores(vals: pd.DataFrame, rates: pd.DataFrame, t: pd.Timestamp, mode: str = None, mom_days: int = None):
    """Score per currency using ONLY data before day t. Returns DataFrame [carry, mom, score] indexed by currency."""
    mode = mode or config.BASKET_MODE
    mom_days = mom_days or config.BASKET_MOMENTUM_DAYS
    hist = vals[vals.index < t]
    if len(hist) <= mom_days + 1:
        return None
    mom = np.log(hist.iloc[-1] / hist.iloc[-1 - mom_days])
    r = rate_row(rates, t)
    carry = pd.Series({c: float(r[c] - r["USD"]) for c in CCY})
    d = pd.DataFrame({"carry": carry, "mom": mom})
    zc, zm = zs(d["carry"]), zs(d["mom"])
    d["score"] = {"combo": 0.5 * zc + 0.5 * zm, "carry": zc, "momentum": zm}[mode]
    return d


def pick_legs(d: pd.DataFrame, k: int):
    """(longs, shorts): top-k and bottom-k currencies by score."""
    s = d["score"].sort_values()
    return list(s.index[-k:][::-1]), list(s.index[:k])


# ------------------------------------------------------------------------------------------ sizing
def unit_usd(pair: str, price: float) -> float:
    """USD value of ONE unit of the pair's base currency."""
    return price if pair.endswith("USD") else 1.0


def size_legs(equity_usd: float, prices: dict, vols: dict, k_wanted: int, target_vol=None, lev_total=None, unit_step=None):
    """How many legs and how many units each. Returns (n_per_side, {pair: units}, notes).
    Target volatility sets the ideal size; the lot step forces a minimum (0.01 lot); total leverage caps the number of legs."""
    target_vol = target_vol or config.BASKET_TARGET_VOL
    lev_total = lev_total or config.BASKET_MAX_TOTAL_LEVERAGE
    step = unit_step or config.BASKET_UNIT_STEP
    notes = []
    min_notional = {p: step * unit_usd(p, prices[p]) for p in prices}
    avg_min = float(np.mean(list(min_notional.values())))
    max_legs = int((lev_total * equity_usd) // avg_min)
    n_side = min(k_wanted, max_legs // 2)
    if n_side < 1:
        return 0, {}, ["account too small for even one long and one short leg at 0.01 lot within the leverage cap"]
    if n_side < k_wanted:
        notes.append(f"account size allows only {n_side} leg(s) per side instead of {k_wanted} (leverage cap {lev_total:g}x)")
    return n_side, None, notes


def units_for(pair: str, equity_usd: float, price: float, vol_ann: float, n_legs: int, target_vol=None, unit_step=None):
    target_vol = target_vol or config.BASKET_TARGET_VOL
    step = unit_step or config.BASKET_UNIT_STEP
    ideal_notional = equity_usd * (target_vol / np.sqrt(max(n_legs, 1))) / max(vol_ann, 1e-6)
    ideal_units = ideal_notional / unit_usd(pair, price)
    units = max(step, int(ideal_units // step) * step)
    return units, ideal_units


# ------------------------------------------------------------------------------------------ backtest
def _pnl_usd(pair: str, s_pair: int, units: float, p0: float, p1: float) -> float:
    d = s_pair * units * (p1 - p0)
    return d if pair.endswith("USD") else d / p1


def backtest(daily: dict, rates: pd.DataFrame, start=None, end=None, mode=None, k=None, equity0=None, stop_atr="cfg", spreads=None,
             swap=True, target_vol=None, lev_total=None, rng=None, mom_days=None):
    """Daily simulation. Rebalance on the first trading day of each month at the OPEN, signals from data before that day."""
    mode = mode or config.BASKET_MODE
    k = k or config.BASKET_K
    stop_atr = config.BASKET_STOP_ATR if stop_atr == "cfg" else stop_atr
    spreads = spreads or ECN
    equity0 = equity0 or config.BASKET_CAPITAL_INR / config.INR_PER_USD
    vals = ccy_values(daily)
    idx = vals.index
    sel = np.ones(len(idx), bool)
    if start is not None: sel &= idx >= start
    if end is not None: sel &= idx < end
    days = idx[sel]
    atr = {}
    vol = {}
    for ccy, (pair, sign) in PAIR.items():
        d = daily[pair]
        tr = pd.concat([d.high - d.low, (d.high - d.close.shift()).abs(), (d.low - d.close.shift()).abs()], axis=1).max(axis=1)
        atr[pair] = tr.rolling(20).mean().shift(1)
        vol[pair] = np.log(d.close).diff().rolling(60).std().shift(1) * np.sqrt(252)
    equity, cash_pnl = equity0, 0.0
    legs, curve, trades, comp = [], [], [], {"spot": 0.0, "swap": 0.0, "cost": 0.0}
    prev_day, prev_month = None, None
    for t in days:
        month_change = prev_month is not None and t.month != prev_month
        first = prev_month is None
        rr = rate_row(rates, t)
        # ---- swap since the previous bar
        if swap and prev_day is not None and legs:
            nd = (t - prev_day).days
            for L in legs:
                diff = (rr[L["ccy"]] - rr["USD"]) / 100.0
                notional = L["units"] * unit_usd(L["pair"], daily[L["pair"]].close.get(prev_day, L["entry"]))
                s = L["role"] * diff - config.BASKET_SWAP_MARKUP_PCT / 100.0         # long earns the gap, short pays it; the markup always costs
                amt = notional * s * nd / 365.0
                equity += amt; comp["swap"] += amt; L["swap"] += amt
        # ---- rebalance at the open
        if (month_change or first) and t in vals.index:
            d_sc = scores(vals, rates, t, mode, mom_days)
            if d_sc is not None:
                if rng is not None:                                        # random baseline: random currencies, same machinery
                    perm = list(rng.permutation(CCY)); d_sc = d_sc.copy(); d_sc["score"] = pd.Series({c: perm.index(c) for c in CCY}, dtype=float)
                prices = {p: float(daily[p].open.get(t, np.nan)) for p, _ in PAIR.values()}
                volx = {p: float(vol[p].get(t, np.nan)) for p, _ in PAIR.values()}
                if not any(np.isnan(list(prices.values()))) and not any(np.isnan(list(volx.values()))):
                    n_side, _, notes = size_legs(equity, prices, volx, k, target_vol, lev_total)
                    longs, shorts = pick_legs(d_sc, n_side) if n_side else ([], [])
                    want = {}
                    for c in longs: want[c] = 1
                    for c in shorts: want[c] = -1
                    keep = []
                    for L in legs:
                        if want.get(L["ccy"]) == L["role"]:
                            keep.append(L); want.pop(L["ccy"])
                        else:
                            px = float(daily[L["pair"]].open[t]); hs = spreads[L["pair"]] * pip(L["pair"]) / 2
                            exit_px = px - L["s_pair"] * hs
                            pnl = _pnl_usd(L["pair"], L["s_pair"], L["units"], L["entry"], exit_px)
                            spot_only = _pnl_usd(L["pair"], L["s_pair"], L["units"], L["entry"], px)
                            equity += pnl; comp["spot"] += spot_only; comp["cost"] += pnl - spot_only
                            trades.append({"ccy": L["ccy"], "role": L["role"], "open": L["open"], "close": str(t.date()), "pnl": pnl + L["swap"] + L["cost_in"], "why": "rebalance"})
                    legs = keep
                    n_legs = len(want) + len(legs)
                    for c, role in want.items():
                        pair, base_sign = PAIR[c]
                        s_pair = role * base_sign
                        px = prices[pair]; hs = spreads[pair] * pip(pair) / 2
                        units, _ = units_for(pair, equity, px, volx[pair], n_legs, target_vol)
                        entry = px + s_pair * hs
                        a = float(atr[pair].get(t, np.nan))
                        stop = (px - s_pair * stop_atr * a) if (stop_atr and np.isfinite(a)) else None
                        cost_in = _pnl_usd(pair, s_pair, units, entry, px)         # value of the fair price vs the filled one: negative = the half spread paid
                        equity += cost_in; comp["cost"] += cost_in
                        legs.append({"ccy": c, "role": role, "pair": pair, "s_pair": s_pair, "units": units, "entry": entry, "stop": stop,
                                     "open": str(t.date()), "swap": 0.0, "cost_in": cost_in})
        # ---- stops, then mark to market
        still = []
        for L in legs:
            bar = daily[L["pair"]].loc[t] if t in daily[L["pair"]].index else None
            adverse = None if bar is None else (bar.low if L["s_pair"] > 0 else bar.high)
            if bar is not None and L["stop"] is not None and L["s_pair"] * (adverse - L["stop"]) <= 0:
                px = L["stop"]
                if L["s_pair"] * (bar.open - L["stop"]) <= 0: px = bar.open
                hs = spreads[L["pair"]] * pip(L["pair"]) / 2
                exit_px = px - L["s_pair"] * (hs + 0.3 * pip(L["pair"]))
                pnl = _pnl_usd(L["pair"], L["s_pair"], L["units"], L["entry"], exit_px)
                spot_only = _pnl_usd(L["pair"], L["s_pair"], L["units"], L["entry"], px)
                equity += pnl; comp["spot"] += spot_only; comp["cost"] += pnl - spot_only
                trades.append({"ccy": L["ccy"], "role": L["role"], "open": L["open"], "close": str(t.date()), "pnl": pnl + L["swap"] + L["cost_in"], "why": "STOP"})
            else:
                still.append(L)
        legs = still
        mtm = equity
        for L in legs:
            c = float(daily[L["pair"]].close.get(t, L["entry"]))
            mtm += _pnl_usd(L["pair"], L["s_pair"], L["units"], L["entry"], c)
        curve.append((t, mtm))
        prev_day, prev_month = t, t.month
    # close what is left
    if legs and len(days):
        t = days[-1]
        for L in legs:
            c = float(daily[L["pair"]].close[t]); hs = spreads[L["pair"]] * pip(L["pair"]) / 2
            pnl = _pnl_usd(L["pair"], L["s_pair"], L["units"], L["entry"], c - L["s_pair"] * hs)
            equity += pnl
            trades.append({"ccy": L["ccy"], "role": L["role"], "open": L["open"], "close": str(t.date()), "pnl": pnl + L["swap"] + L["cost_in"], "why": "END"})
        curve[-1] = (t, equity)
    eq = pd.Series([v for _, v in curve], index=[t for t, _ in curve])
    return {"equity": eq, "trades": pd.DataFrame(trades), "components": comp, "equity0": equity0}


def metrics(res: dict) -> dict:
    eq = res["equity"]
    if len(eq) < 30:
        return {}
    m = eq.resample("MS").last().dropna()
    m = pd.concat([pd.Series([res["equity0"]]), m.reset_index(drop=True)]).reset_index(drop=True)
    r = m.pct_change().dropna()
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    total = eq.iloc[-1] / res["equity0"] - 1
    dd = ((eq / eq.cummax()) - 1).min()
    t = res["trades"]
    return {"years": round(years, 1), "total%": round(100 * total, 1), "CAGR%": round(100 * ((1 + total) ** (1 / years) - 1), 2) if years > 0 and total > -1 else float("nan"),
            "vol%": round(100 * r.std() * np.sqrt(12), 1), "sharpe": round(r.mean() / r.std() * np.sqrt(12), 2) if r.std() > 0 else 0.0,
            "maxDD%": round(100 * dd, 1), "months+%": round(100 * (r > 0).mean(), 0), "t-stat": round(r.mean() / (r.std() / np.sqrt(len(r))), 2) if r.std() > 0 else 0.0,
            "trades": int(len(t)), "stops": int((t.why == "STOP").sum()) if len(t) else 0,
            "spot$": round(res["components"]["spot"], 1), "swap$": round(res["components"]["swap"], 1), "cost$": round(res["components"]["cost"], 1),
            "end$": round(eq.iloc[-1], 1)}
