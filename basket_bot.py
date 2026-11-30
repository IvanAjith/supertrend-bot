"""
basket_bot.py - the live carry + momentum basket (paper). Runs once a day from GitHub Actions (first run after 01:00 UTC on weekdays).

Every weekday: download daily candles of the 7 USD pairs, check the disaster stops with each day's high/low, add the day's swap (interest).
First weekday of a new month: rank the 7 currencies by carry and momentum, close the legs that dropped out, open the new ones, and send ONE
Telegram message with the whole plan in lots. Same sizing and accounting as the backtest (basket.py).
"""
import json
import os
import sys
import numpy as np
import pandas as pd

import basket as B
import config
import telegram_notifier as T

LAST = {}


def _read(path):
    return json.load(open(path)) if os.path.exists(path) else {}


def _inr(usd): return usd * config.INR_PER_USD


def money(usd): return f"₹{_inr(usd):+,.0f}"


def lots(units): return units / 100_000


def fmt_leg(L, now_px=None, held=False):
    side = "BUY" if L["s_pair"] > 0 else "SELL"
    s = f"{side} {L['pair']} {lots(L['units']):.2f} lot"
    return s + (f" (it is {'long' if L['role'] > 0 else 'short'} {L['ccy']})" if held else "")


def rs(usd): return f"₹{abs(usd) * config.INR_PER_USD:,.0f}"


def leg_money(L, price, rr, vol_ann):
    """One line of money facts for a leg (whole position)."""
    notional = L["units"] * B.unit_usd(L["pair"], price)
    parts = [f"value {rs(notional)}", f"margin ≈ {rs(notional / config.MARGIN_LEVERAGE)} at 1:{config.MARGIN_LEVERAGE}"]
    if L["stop"]:
        loss = -B._pnl_usd(L["pair"], L["s_pair"], L["units"], L["entry"], L["stop"])
        parts.append(f"loss if the stop hits ≈ {rs(loss)}")
    gap = (rr[L["ccy"]] - rr["USD"]) / 100.0
    swap_m = notional * (L["role"] * gap - config.BASKET_SWAP_MARKUP_PCT / 100.0) / 12
    parts.append(f"interest ≈ {'+' if swap_m >= 0 else '-'}{rs(swap_m)}/month")
    parts.append(f"normal monthly swing ±{rs(notional * vol_ann / np.sqrt(12))}")
    return "      " + " | ".join(parts)


def px(pair, x): return f"{x:.3f}" if pair.endswith("JPY") else f"{x:.5f}"


def fetch_daily(provider, now, days=420):
    out = {}
    for ccy, (pair, _) in B.PAIR.items():
        out[pair] = provider.history(pair, "1d", days, now=now)
    return out


def equity_now(st, daily):
    eq = st["equity"]
    for L in st["legs"]:
        c = float(daily[L["pair"]]["close"].iloc[-1])
        eq += B._pnl_usd(L["pair"], L["s_pair"], L["units"], L["entry"], c)
    return eq


def manage(st, daily, rates, now, notify, journal_dir):
    """Stops and swap for every closed daily bar since each leg's last processed day."""
    keep = []
    for L in st["legs"]:
        d = daily[L["pair"]]
        bars = d[d.index > pd.Timestamp(L["last_bar"], tz="UTC")]
        stopped = False
        prev = pd.Timestamp(L["last_bar"], tz="UTC")
        for t, b in bars.iterrows():
            rr = B.rate_row(rates, t)
            nd = (t - prev).days
            diff = (rr[L["ccy"]] - rr["USD"]) / 100.0
            notional = L["units"] * B.unit_usd(L["pair"], float(d["close"].get(prev, L["entry"])))
            amt = notional * (L["role"] * diff - config.BASKET_SWAP_MARKUP_PCT / 100.0) * nd / 365.0
            st["equity"] += amt; L["swap"] += amt
            adverse = b["low"] if L["s_pair"] > 0 else b["high"]
            if L["stop"] is not None and L["s_pair"] * (adverse - L["stop"]) <= 0:
                p = b["open"] if L["s_pair"] * (b["open"] - L["stop"]) <= 0 else L["stop"]
                hs = B.CONS[L["pair"]] * B.pip(L["pair"]) / 2
                exit_px = p - L["s_pair"] * (hs + 0.3 * B.pip(L["pair"]))
                pnl = B._pnl_usd(L["pair"], L["s_pair"], L["units"], L["entry"], exit_px)
                st["equity"] += pnl
                total = pnl + L["swap"] + L["cost_in"]
                record(st, L, t, exit_px, total, "STOP", journal_dir)
                notify(f"🛑 <b>Basket stop hit</b> - {fmt_leg(L)} closed at {px(L['pair'], exit_px)}\n"
                       f"This leg: {money(total)}. It stays out until the next monthly update.\nAccount now ≈ ₹{_inr(equity_now(st, daily)):,.0f}")
                stopped = True
                break
            L["last_bar"] = str(t.date()); prev = t
        if not stopped:
            keep.append(L)
    st["legs"] = keep


def record(st, L, t, exit_px, total_usd, why, journal_dir):
    row = {"ccy": L["ccy"], "role": "LONG" if L["role"] > 0 else "SHORT", "pair": L["pair"], "units": L["units"], "open": L["opened"],
           "close": str(pd.Timestamp(t).date()), "entry": L["entry"], "exit": exit_px, "pnl_usd": round(total_usd, 2), "pnl_inr": round(_inr(total_usd), 0),
           "swap_usd": round(L["swap"], 2), "why": why, "rank_info": L.get("info", {})}
    st["closed"].append(row); st["closed"] = st["closed"][-120:]
    st["month_pnl"] = st.get("month_pnl", 0.0) + total_usd
    os.makedirs(journal_dir, exist_ok=True)
    with open(os.path.join(journal_dir, "basket_trades.jsonl"), "a") as fh:
        fh.write(json.dumps(row, default=str) + "\n")


def rebalance(st, daily, rates, now, notify, journal_dir, provider=None):
    vals = B.ccy_values(daily)
    t = now.floor("D")
    sc = B.scores(vals, rates, t)
    if sc is None:
        return
    prices, vols = {}, {}
    for ccy, (pair, _) in B.PAIR.items():
        p = None
        if provider is not None and hasattr(provider, "price"):
            try: p = float(provider.price(pair))
            except Exception: p = None
        prices[pair] = p if p else float(daily[pair]["close"].iloc[-1])
        vols[pair] = float(np.log(daily[pair]["close"]).diff().tail(60).std() * np.sqrt(252))
    eq = equity_now(st, daily)
    n_side, _, notes = B.size_legs(eq, prices, vols, config.BASKET_K)
    longs, shorts = B.pick_legs(sc, n_side) if n_side else ([], [])
    want = {c: 1 for c in longs}; want.update({c: -1 for c in shorts})
    lines_keep, lines_close, lines_open = [], [], []
    rr_now = B.rate_row(rates, t)
    pnl_month = eq - st.get("month_start_marked", eq)          # result since the previous monthly update (all legs, stops included)
    keep = []
    for L in st["legs"]:
        if want.get(L["ccy"]) == L["role"]:
            keep.append(L); want.pop(L["ccy"])
            cur = float(daily[L["pair"]]["close"].iloc[-1])
            lines_keep.append(f"✅ KEEP  {fmt_leg(L, held=True)} (since {L['opened']}, {B._pnl_usd(L['pair'], L['s_pair'], L['units'], L['entry'], cur) / eq * 100:+.1f}% of account) - stop {px(L['pair'], L['stop'])}" if L["stop"] else f"✅ KEEP  {fmt_leg(L)}")
        else:
            hs = B.CONS[L["pair"]] * B.pip(L["pair"]) / 2
            xp = prices[L["pair"]] - L["s_pair"] * hs
            pnl = B._pnl_usd(L["pair"], L["s_pair"], L["units"], L["entry"], xp)
            st["equity"] += pnl
            total = pnl + L["swap"] + L["cost_in"]
            pnl_month += 0
            record(st, L, now, xp, total, "REBALANCE", journal_dir)
            lines_close.append(f"🔴 CLOSE {fmt_leg(L, held=True)} at {px(L['pair'], xp)}  → this leg {money(total)}")
    st["legs"] = keep
    n_legs = len(want) + len(keep)
    for c, role in want.items():
        pair, base_sign = B.PAIR[c]
        s_pair = role * base_sign
        p = prices[pair]; hs = B.CONS[pair] * B.pip(pair) / 2
        units, ideal = B.units_for(pair, eq, p, vols[pair], n_legs)
        entry = p + s_pair * hs
        a = float(B_atr(daily[pair]))
        stop = (p - s_pair * config.BASKET_STOP_ATR * a) if (config.BASKET_STOP_ATR and np.isfinite(a)) else None
        cost_in = B._pnl_usd(pair, s_pair, units, entry, p)
        st["equity"] += cost_in
        info = {"carry_gap_pct": round(float(sc.loc[c, "carry"]), 2), "mom_6m_pct": round(float(sc.loc[c, "mom"]) * 100, 2), "score": round(float(sc.loc[c, "score"]), 2)}
        leg = {"ccy": c, "role": role, "pair": pair, "s_pair": s_pair, "units": units, "entry": entry, "stop": stop, "opened": str(now.date()),
               "swap": 0.0, "cost_in": cost_in, "last_bar": str(daily[pair].index[-1].date()), "info": info}
        st["legs"].append(leg)
        lines_open.append(f"🟢 OPEN  {fmt_leg(leg)} at {px(pair, p)}  ({'long' if role > 0 else 'short'} {c}) - stop {px(pair, stop)}" if stop else f"🟢 OPEN  {fmt_leg(leg)} at {px(pair, p)}")
        lines_open.append(leg_money(leg, p, rr_now, vols[pair]))
    st["last_rebalance"] = now.strftime("%Y-%m")
    acct_inr = _inr(equity_now(st, daily))
    start_inr = config.BASKET_CAPITAL_INR
    rank = sc.sort_values("score", ascending=False)
    rank_lines = []
    for i, (c, r) in enumerate(rank.iterrows(), 1):
        tag = "LONG" if c in longs else ("SHORT" if c in shorts else "-")
        rank_lines.append(f"{i}. {c}  carry {r['carry']:+.1f}%  |  6-month move {r['mom'] * 100:+.1f}%  → {tag}")
    notional = sum(L["units"] * B.unit_usd(L["pair"], prices[L["pair"]]) for L in st["legs"])
    msg = [f"📊 <b>MONTHLY BASKET UPDATE - {now:%b %Y}</b>",
           f"Last month: {money(pnl_month)} | account ≈ ₹{acct_inr:,.0f} ({(acct_inr / start_inr - 1) * 100:+.1f}% since start of ₹{start_inr:,.0f})", "",
           "Ranking (interest-rate gap to USD / 6-month move vs USD):"] + rank_lines + ["", "<b>WHAT TO DO</b>"] + (lines_close + lines_open + lines_keep or ["(no legs: the account is too small for the basket)"]) + [""]
    if st["legs"]:
        msg.append(f"Size: {len(st['legs'])} leg(s) at the sizes above | notional ≈ ₹{_inr(notional):,.0f} = {notional / eq:.1f}x your account | each leg is 1,000 units "
                   "(0.01 lot, also one NSE currency-futures lot)")
    if st["legs"]:
        tot_loss = sum(-B._pnl_usd(L["pair"], L["s_pair"], L["units"], L["entry"], L["stop"]) for L in st["legs"] if L["stop"])
        if tot_loss:
            msg.append(f"💰 If every stop is hit: ≈ -₹{tot_loss * config.INR_PER_USD:,.0f} = {tot_loss / eq * 100:.1f}% of your account. "
                       "There is no fixed profit target: the legs are held until the next monthly update (or their stop); profit or loss is whatever the prices did, plus interest.")
    msg += [f"ℹ️ {n}" for n in notes]
    msg += ["", "Money comes from the interest-rate gap (paid/received daily) plus price moves. Long a currency = BUY XXXUSD or SELL USDXXX.",
            "🧪 <b>EXPERIMENTAL</b> - in the 18-year backtest this basket was about break-even (see results/basket_study.md). Paper only: do not risk real money on it."]
    st["month_start_marked"] = round(equity_now(st, daily), 4)
    st["month_pnl"] = 0.0
    notify("\n".join(msg))


def B_atr(d, n=20):
    tr = pd.concat([d["high"] - d["low"], (d["high"] - d["close"].shift()).abs(), (d["low"] - d["close"].shift()).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean().iloc[-1]


def status_text(state_dir=None):
    st = _read(os.path.join(state_dir or config.STATE_DIR, "basket.json"))
    if not st:
        return "🧺 Basket bot has not run yet."
    lines = [f"🧺 <b>Basket (paper)</b> - realised equity ≈ ₹{_inr(st['equity']):,.0f} (start ₹{config.BASKET_CAPITAL_INR:,})"]
    for L in st.get("legs", []):
        lines.append(f"{fmt_leg(L)} since {L['opened']}, entry {px(L['pair'], L['entry'])}, stop {px(L['pair'], L['stop']) if L['stop'] else '-'}")
    if not st.get("legs"):
        lines.append("No open legs.")
    lines.append(f"Last monthly update: {st.get('last_rebalance', 'never')}")
    return "\n".join(lines)


def run_once(provider, now=None, state_path=None, notify=T.send, rates=None, journal_dir=None, force_month=False):
    now = (now or pd.Timestamp.now(tz="UTC")).floor("s")
    state_path = state_path or os.path.join(config.STATE_DIR, "basket.json")
    journal_dir = journal_dir or config.JOURNAL_DIR
    if now.dayofweek >= 5 or now.hour < 1:
        return {"skipped": "weekend or before 01:00 UTC"}
    st = _read(state_path)
    st.setdefault("equity", config.BASKET_CAPITAL_INR / config.INR_PER_USD)
    st.setdefault("legs", []); st.setdefault("closed", []); st.setdefault("month_pnl", 0.0)
    st.setdefault("month_start_marked", st["equity"])
    today = now.strftime("%Y-%m-%d")
    if st.get("day_done") == today and not force_month:
        return {"skipped": "already ran today"}
    rates = rates if rates is not None else B.load_rates()
    daily = fetch_daily(provider, now)
    manage(st, daily, rates, now, notify, journal_dir)
    if st.get("last_rebalance") != now.strftime("%Y-%m"):
        rebalance(st, daily, rates, now, notify, journal_dir, provider)
    st["day_done"] = today
    st["marked_equity_usd"] = round(equity_now(st, daily), 2)
    os.makedirs(os.path.dirname(state_path) or ".", exist_ok=True)
    tmp = state_path + ".tmp"
    json.dump(st, open(tmp, "w"), indent=1, default=str)
    os.replace(tmp, state_path)
    return st


def main():
    import data as datamod
    try:
        prov = datamod.get_provider("auto")
        st = run_once(prov)
        print({k: v for k, v in st.items() if k in ("skipped", "last_rebalance", "marked_equity_usd")})
    except Exception as e:                                   # never fail the whole workflow because of the basket
        print("basket bot error:", e)
        T.send(f"⚠️ Basket bot error today: {str(e)[:300]}")


if __name__ == "__main__":
    main()
