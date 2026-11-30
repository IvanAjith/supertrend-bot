"""
pulse.py - what the bot sees on the chart right now, in plain words. Used for the scheduled MARKET PULSE messages and the
"approaching the trigger" alert. No trade is placed here; it only describes the market and the London-breakout watch.
"""
import numpy as np
import pandas as pd

import config
import strategies as S
from indicators import ema, rsi

ARROW = {1: "up", -1: "down", 0: "flat"}


def _pips(pair, x): return x / config.PAIRS[pair]["pip"]


def _px(pair, x): return f"{x:.3f}" if config.PAIRS[pair]["pip"] == 0.01 else f"{x:.5f}"


def london_levels(pair, f: pd.DataFrame, now: pd.Timestamp):
    """Asian range (00-07 UTC) of today and the London-breakout trigger levels. None until the first Asian bar exists."""
    today = f[f.index.date == now.date()]
    asia = today[today["hour"] < 7]
    if asia.empty:
        return None
    hi, lo = float(asia["high"].max()), float(asia["low"].min())
    a = float(f["atr"].iloc[-1])
    return {"hi": hi, "lo": lo, "width": hi - lo, "atr": a, "up": hi + 0.1 * a, "dn": lo - 0.1 * a,
            "final": now.hour >= 7, "valid": 1.5 <= (hi - lo) / a <= 6.0 if a > 0 else False}


def london_event(pair, f: pd.DataFrame, now: pd.Timestamp):
    """First close beyond the Asian range today during 07-10 UTC: (direction, hour) or None."""
    lv = london_levels(pair, f, now)
    if not lv or not lv["final"]:
        return None
    t = f[(f.index.date == now.date()) & f["hour"].between(7, 10)]
    for ts, r in t.iterrows():
        if r["close"] > lv["hi"] + 0.1 * r["atr"]:
            return 1, int(r["hour"])
        if r["close"] < lv["lo"] - 0.1 * r["atr"]:
            return -1, int(r["hour"])
    return None


def pair_pulse(pair: str, h1: pd.DataFrame, now: pd.Timestamp) -> dict:
    f = S.build_features(h1)
    r = f.iloc[-1]
    c = h1["close"]
    e200 = ema(c, 200).iloc[-1]
    today = h1[h1.index.date == now.date()]
    day_open = float(today["open"].iloc[0]) if len(today) else float(r["open"])
    price = float(r["close"])
    d = h1.resample("1D").agg({"high": "max", "low": "min"}).dropna()
    d = d[d.index.dayofweek < 5]
    avg_rng = float((d["high"] - d["low"]).iloc[-15:-1].mean())
    rng_today = float(today["high"].max() - today["low"].min()) if len(today) else 0.0
    above = sum(price > x for x in (r["ema20"], r["ema50"], e200))
    out = {"pair": pair, "price": price, "chg_pips": _pips(pair, price - day_open), "rng_pips": _pips(pair, rng_today),
           "rng_pct": 100 * rng_today / avg_rng if avg_rng else 0.0, "rsi": float(r["rsi14"]), "adx": float(r["adx"]),
           "h4": int(r["h4dir"]), "d1": int(r["d1dir"]), "above": above, "atr_pips": _pips(pair, float(r["atr"])),
           "levels": london_levels(pair, f, now), "event": london_event(pair, f, now), "chg_pct": 100 * (price / day_open - 1)}
    return out


def _bias(h4, d1):
    if h4 == 1 and d1 == 1: return "bullish bias (H4 and daily up)"
    if h4 == -1 and d1 == -1: return "bearish bias (H4 and daily down)"
    if h4 == 1: return "mild bullish bias (H4 up, daily not confirming)"
    if h4 == -1: return "mild bearish bias (H4 down, daily not confirming)"
    return "no clear bias (H4 trend flat)"


def block(p: dict, now: pd.Timestamp) -> str:
    pr, pair = p["price"], p["pair"]
    arrow = "▲" if p["chg_pips"] >= 0 else "▼"
    adx_txt = "trending" if p["adx"] >= 25 else "moderate" if p["adx"] >= 20 else "weak trend"
    ma = {3: "above all three averages (20/50/200)", 0: "below all three averages (20/50/200)"}.get(p["above"], f"above {p['above']} of 3 averages (20/50/200)")
    lines = [f"<b>{pair}</b>  {_px(pair, pr)}  {arrow} {p['chg_pips']:+.0f} pips today ({p['chg_pct']:+.2f}%)",
             f"• Today's range {p['rng_pips']:.0f} pips = {p['rng_pct']:.0f}% of a normal day | RSI {p['rsi']:.0f} | ADX {p['adx']:.0f} ({adx_txt})",
             f"• Trend: H4 {ARROW[p['h4']]}, daily {ARROW[p['d1']]} | price {ma}"]
    lv, ev = p["levels"], p["event"]
    if lv is None:
        lines.append("• London watch: waiting for the Asian session to build a range")
    elif not lv["final"]:
        lines.append(f"• Asian range so far {_px(pair, lv['lo'])} - {_px(pair, lv['hi'])} ({_pips(pair, lv['width']):.0f} pips). London watch starts 07:00 UTC; "
                     f"a close above {_px(pair, lv['up'])} would be a BUY idea, below {_px(pair, lv['dn'])} a SELL idea")
    elif ev:
        side = "UP" if ev[0] > 0 else "DOWN"
        lines.append(f"• London broke {side} at {ev[1]:02d}:00 UTC out of the {_px(pair, lv['lo'])}-{_px(pair, lv['hi'])} range" +
                     (" (signal rules decide if it is a trade)" if now.hour <= 11 else ""))
    elif now.hour <= 10:
        up_d, dn_d = _pips(pair, lv["up"] - pr), _pips(pair, pr - lv["dn"])
        near = " ⚠️ close" if min(up_d, dn_d) <= config.NEAR_TRIGGER_ATR * p["atr_pips"] else ""
        valid = "" if lv["valid"] else " (range too narrow/wide: breakouts are ignored today)"
        lines.append(f"• Inside the Asian range {_px(pair, lv['lo'])}-{_px(pair, lv['hi'])}: {up_d:.0f} pips to the BUY trigger {_px(pair, lv['up'])}, "
                     f"{dn_d:.0f} pips to the SELL trigger {_px(pair, lv['dn'])}{near}{valid}")
    else:
        lines.append("• London window is over: no breakout today, no London call")
    lines.append(f"• Outlook: {_bias(p['h4'], p['d1'])}")
    return "\n".join(lines)


def fmt_pulse(blocks: list, now: pd.Timestamp, nxt: str = "") -> str:
    ist = (now + pd.Timedelta(hours=5, minutes=30)).strftime("%I:%M %p").lstrip("0")
    chg = [b["chg_pct"] for b in blocks]
    tone = "USD firmer today" if np.mean(chg) < -0.05 else "USD softer today" if np.mean(chg) > 0.05 else "USD roughly flat today"
    head = f"🔭 <b>MARKET PULSE</b> - {now:%a %d %b}, {now:%H:%M} UTC ({ist} IST)"
    tail = f"\n🌐 Dollar tone: {tone} (" + ", ".join(f"{b['pair']} {b['chg_pct']:+.2f}%" for b in blocks) + ")"
    return head + "\n\n" + "\n\n".join(block(b, now) for b in blocks) + tail + (f"\n{nxt}" if nxt else "") + \
        "\n<i>This is a description of the chart, not a trade call. Calls arrive as 🟩 BUY / 🟥 SELL SIGNAL messages.</i>"


def near_trigger(pair: str, f: pd.DataFrame, now: pd.Timestamp):
    """('up'|'down', level, pips_away, atr_pips) when the last close is within NEAR_TRIGGER_ATR of a London trigger, else None."""
    r = f.iloc[-1]
    if not (7 <= int(r["hour"]) <= 10):
        return None
    lv = london_levels(pair, f, now)
    if not lv or not lv["valid"] or london_event(pair, f, now):
        return None
    price, a = float(r["close"]), lv["atr"]
    if 0 < lv["up"] - price <= config.NEAR_TRIGGER_ATR * a and int(r["h4dir"]) >= 0:
        return "up", lv["up"], _pips(pair, lv["up"] - price), _pips(pair, a)
    if 0 < price - lv["dn"] <= config.NEAR_TRIGGER_ATR * a and int(r["h4dir"]) <= 0:
        return "down", lv["dn"], _pips(pair, price - lv["dn"]), _pips(pair, a)
    return None


def fmt_near(pair, side, level, pips_away, f_row, now) -> str:
    word, rel, act = ("BUY", "below", "above") if side == "up" else ("SELL", "above", "below")
    return (f"⚡ <b>APPROACHING A CALL - {pair}</b>\n"
            f"Price is {pips_away:.1f} pips {rel} the London-breakout trigger {_px(pair, level)} (H4 trend {ARROW[int(f_row['h4dir'])]}).\n"
            f"If an hourly candle CLOSES {act} {_px(pair, level)}, a <b>{word} SIGNAL</b> can follow. Nothing to do yet.")
