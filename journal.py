"""
journal.py - writes up every closed trade with MEASURED facts and a lesson, like the Indian bot's journal.
Hints are labelled "likely contributors", not proof: a handful of trades can teach the wrong lesson.
Outputs: journal/YYYY-MM-DD.md (to read), journal/trades.jsonl (for the weekly review).
"""
import json
import os
import pandas as pd

import config

WARN = {   # key: (what we measured, lesson)
    "quick_stop": ("stopped out within 3 hours", "Entry timing: the idea was wrong almost at once. Check whether entries right after a spike/news bar lose more; consider waiting for the next candle to hold."),
    "against_d1": ("traded against the daily trend", "Only the H4 trend agreed. Test requiring the daily trend to agree too."),
    "low_adx": ("ADX under 22 (weak trend)", "Weak trends give false breakouts and shallow pullbacks. Consider a higher ADX floor."),
    "chasing": ("entry far from the 20-EMA (over 1.5 ATR)", "Entered after the move had already run; stops are further from value. Consider a maximum stretch."),
    "rsi_extreme": ("RSI beyond 70 (long) or 30 (short) at entry", "Momentum was stretched; trend trades after stretched RSI often pause. Consider an RSI cap."),
    "thin_session": ("entered at the edge of the session (06-07 or 16-17 UTC)", "Liquidity is thinner at the edges. Consider the 07-16 window only."),
    "cost_heavy": ("spread+slippage over 8% of the stop distance", "Costs ate a large part of the edge on this pair/time. Consider skipping tight-ATR periods."),
    "barely_passed": ("score under 73", "The setup only just qualified. Compare score bands in the weekly review before changing the threshold."),
    "friday": ("opened on a Friday", "Friday trades have little time before the flat-by-20:00 rule. Consider an earlier Friday cutoff."),
    "never_worked": ("never got 0.3R in profit", "The trade never worked - a clean miss, not bad luck. Look at what the higher timeframe was doing."),
    "gave_back": ("reached 1R profit but finished under 0.2R", "A winner was given back. Consider a tighter trail or a larger first target share."),
}
GOOD = {
    "htf_aligned": "H4 and daily trend both agreed",
    "strong_adx": "ADX 28 or more",
    "overlap": "London/New York overlap entry (12-15 UTC)",
    "high_score": "score 80 or more",
    "multi_signal": "two or more strategies agreed",
}


def facts(pos) -> dict:
    c = pos.context or {}
    side = pos.side
    last = pos.fills[-1].reason if pos.fills else ""
    hours = pos.hours_held
    return {"id": pos.id, "pair": pos.pair, "side": "LONG" if side > 0 else "SHORT", "strat": pos.strat, "score": pos.score,
            "shadow": pos.shadow, "opened": pos.opened_at, "closed": pos.closed_at, "hours": round(hours, 2),
            "entry": pos.entry_mid, "sl": pos.sl_init, "tp1": pos.tp1, "tp2": pos.tp2, "exit": last,
            "pnl": round(pos.realized(), 2), "R": round(pos.result_r(), 3), "tp1_hit": pos.tp1_hit,
            "mfe_R": round(pos.mfe_r, 2), "mae_R": round(pos.mae_r, 2), "ctx": c, "reasons": pos.reasons,
            "rules": config.RISK_PER_TRADE_PCT, "blocked_by": c.get("blocked_by", "")}


def diagnose(f: dict) -> dict:
    c, side = f["ctx"], 1 if f["side"] == "LONG" else -1
    w, g = [], []
    if f["exit"] == "SL" and f["hours"] <= 3:
        w.append("quick_stop")
    if c.get("d1dir") is not None and c["d1dir"] != side:
        w.append("against_d1")
    if c.get("adx") is not None and c["adx"] < 22:
        w.append("low_adx")
    if c.get("stretch_atr", 0) > 1.5:
        w.append("chasing")
    if c.get("rsi14") is not None and ((side > 0 and c["rsi14"] > 70) or (side < 0 and c["rsi14"] < 30)):
        w.append("rsi_extreme")
    if c.get("hour") in (6, 16, 17):
        w.append("thin_session")
    if c.get("cost_to_stop", 0) > 0.08:
        w.append("cost_heavy")
    if f["score"] < 73:
        w.append("barely_passed")
    if c.get("dow") == 4:
        w.append("friday")
    if f["R"] < 0 and f["mfe_R"] < 0.3:
        w.append("never_worked")
    if f["mfe_R"] >= 1.0 and f["R"] < 0.2:
        w.append("gave_back")
    if c.get("h4dir") == side and c.get("d1dir") == side:
        g.append("htf_aligned")
    if c.get("adx", 0) >= 28:
        g.append("strong_adx")
    if c.get("hour") is not None and 12 <= c["hour"] <= 15:
        g.append("overlap")
    if f["score"] >= 80:
        g.append("high_score")
    if c.get("n_agree", 1) >= 2:
        g.append("multi_signal")
    return {"warn": w, "good": g}


def render(f: dict, d: dict) -> str:
    res = "WIN ✅" if f["R"] > 0 else "LOSS ❌"
    out = [f"### {f['pair']} {f['side']} - {f['strat'].replace('_', ' ')} - {res} {f['R']:+.2f}R (${f['pnl']:+,.2f})"
           + (" [SILENT]" if f["shadow"] else ""),
           f"- Opened {f['opened'][:16]} UTC, held {f['hours']:.1f} h, exit via **{f['exit']}**; best +{f['mfe_R']:.2f}R, worst -{f['mae_R']:.2f}R; "
           f"Target 1 {'reached' if f['tp1_hit'] else 'not reached'}",
           f"- Why taken (score {f['score']:.0f}): {'; '.join(f['reasons']) or 'n/a'}",
           f"- Context: ADX {f['ctx'].get('adx')}, RSI {f['ctx'].get('rsi14')}, ATR ratio {f['ctx'].get('atr_ratio')}, H4 {int(f['ctx'].get('h4dir') or 0):+d}, D1 {int(f['ctx'].get('d1dir') or 0):+d}, hour {f['ctx'].get('hour')} UTC"]
    if f["blocked_by"]:
        out.append(f"- Not taken for real because: {f['blocked_by']} (tracked silently)")
    if d["good"]:
        out.append("- Good factors: " + "; ".join(GOOD[k] for k in d["good"]))
    if d["warn"] and f["R"] <= 0:
        out.append("- Likely contributors (hints, not proof): " + "; ".join(WARN[k][0] for k in d["warn"]))
        out.append("- Lesson / how to improve: " + " ".join(WARN[k][1] for k in d["warn"][:2]))
    elif f["R"] <= 0:
        out.append("- No warning factor found: a normal loss. Losses are part of the plan; no rule change from one trade.")
    return "\n".join(out) + "\n"


def record_trade(pos, directory: str = None):
    directory = directory or config.JOURNAL_DIR
    os.makedirs(directory, exist_ok=True)
    f = facts(pos)
    d = diagnose(f)
    f["warn"], f["good"] = d["warn"], d["good"]
    day = (f["closed"] or f["opened"])[:10]
    with open(os.path.join(directory, "trades.jsonl"), "a") as fh:
        fh.write(json.dumps(f, default=str) + "\n")
    with open(os.path.join(directory, f"{day}.md"), "a") as fh:
        fh.write(render(f, d) + "\n")
    return f
