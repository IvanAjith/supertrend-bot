"""
daily_journal.py - "what I learned from the chart today". Every trading day (after the New York close) the bot studies the day's candles
for each pair, writes journal/daily/YYYY-MM-DD.md, appends one row per pair to journal/daily_studies.jsonl (the memory the weekly meeting reads)
and sends a short Telegram note.
"""
import json
import os
import numpy as np
import pandas as pd

import config
import strategies as S
import pulse as P


def _session(h): return "Asia" if h < 7 else ("London" if h < 12 else "New York")


def study_pair(pair: str, h1: pd.DataFrame, day: pd.Timestamp):
    f = S.build_features(h1)
    d = f[f.index.date == day.date()]
    if len(d) < 12:
        return None
    pip = config.PAIRS[pair]["pip"]
    o, c = float(d["open"].iloc[0]), float(d["close"].iloc[-1])
    hi, lo = float(d["high"].max()), float(d["low"].min())
    dd = h1.resample("1D").agg({"high": "max", "low": "min"}).dropna()
    dd = dd[(dd.index.dayofweek < 5) & (dd.index < pd.Timestamp(day.date(), tz="UTC"))]
    avg = float((dd["high"] - dd["low"]).iloc[-14:].mean())
    rng = hi - lo
    atrv = float(d["atr"].iloc[7]) if len(d) > 7 else float(d["atr"].iloc[-1])
    asia = d[d["hour"] < 7]
    ah, al = float(asia["high"].max()), float(asia["low"].min())
    width = ah - al
    row = {"date": str(day.date()), "pair": pair, "open": o, "close": c, "high": hi, "low": lo, "chg_pips": round((c - o) / pip, 1),
           "range_pips": round(rng / pip, 1), "range_vs_avg": round(rng / avg, 2) if avg else None,
           "asia_width_pips": round(width / pip, 1), "asia_width_atr": round(width / atrv, 2) if atrv else None,
           "high_hour": int(d["high"].idxmax().hour), "low_hour": int(d["low"].idxmin().hour),
           "h4dir": int(d["h4dir"].iloc[7]) if len(d) > 7 else 0, "d1dir": int(d["d1dir"].iloc[7]) if len(d) > 7 else 0,
           "adx_7": round(float(d["adx"].iloc[7]), 1) if len(d) > 7 else None}
    body = abs(c - o)
    row["day_type"] = ("trend day" if body > 0.6 * rng and rng >= 0.8 * avg else "range day" if body < 0.25 * rng else "mixed day")
    ev = P.london_event(pair, f[f.index <= d.index[-1]], d.index[-1])
    row["london"] = None
    if ev and 1.5 <= width / atrv <= 6.0:
        side, hour = ev
        after = d[d["hour"] >= hour + 1]                                      # entry at the open of the next hour
        if len(after):
            entry = float(after["open"].iloc[0]); R = 1.5 * atrv
            fav = (after["high"] - entry) / R if side > 0 else (entry - after["low"]) / R
            adv = (entry - after["low"]) / R if side > 0 else (after["high"] - entry) / R
            res = "open at the end of the day"
            for fv, av in zip(fav.values, adv.values):
                if av >= 1.0: res = "failed (stop first)"; break
                if fv >= 1.0: res = "followed through (+1R first)"; break
            row["london"] = {"side": side, "hour": hour, "with_h4": bool(row["h4dir"] in (0, side)), "outcome": res,
                             "mfe_R": round(float(fav.max()), 2), "mae_R": round(float(adv.max()), 2),
                             "close_R": round(float((after["close"].iloc[-1] - entry) * side / R), 2)}
    return row


def lessons(row: dict) -> list:
    L, pair = [], row["pair"]
    lo = row["london"]
    if lo:
        word = "UP" if lo["side"] > 0 else "DOWN"
        trend = "with" if lo["with_h4"] else "AGAINST"
        L.append(f"London broke {word} at {lo['hour']:02d}:00 {trend} the H4 trend and {lo['outcome']} (best {lo['mfe_R']:+.1f}R, worst -{lo['mae_R']:.1f}R).")
        if lo["outcome"].startswith("failed") and not lo["with_h4"]:
            L.append("A breakout against the H4 trend failed: supports keeping the trend-agreement rule.")
        if lo["outcome"].startswith("followed") and lo["with_h4"]:
            L.append("A breakout with the trend worked: the rule did what it is meant to.")
    else:
        if row["asia_width_atr"] is not None and row["asia_width_atr"] < 1.5:
            L.append(f"No valid London breakout: the Asian range was only {row['asia_width_atr']:.1f} ATR (too narrow, rule ignores it).")
        elif row["asia_width_atr"] is not None and row["asia_width_atr"] > 6:
            L.append(f"No valid London breakout: the Asian range was {row['asia_width_atr']:.1f} ATR wide (too wide).")
        else:
            L.append("Price never closed outside the Asian range during 07-10 UTC: no London breakout today.")
    if row["range_vs_avg"] is not None and row["range_vs_avg"] < 0.6:
        L.append(f"Quiet day: range only {row['range_vs_avg'] * 100:.0f}% of normal; breakouts rarely run on days like this.")
    if row["range_vs_avg"] is not None and row["range_vs_avg"] > 1.4:
        L.append(f"Very active day: range {row['range_vs_avg'] * 100:.0f}% of normal.")
    if _session(row["high_hour"]) == "Asia" and _session(row["low_hour"]) == "Asia":
        L.append("Both the high and the low of the day came in the Asian session: London and New York only ranged inside it.")
    L.append(f"{row['day_type'].capitalize()}: moved {row['chg_pips']:+.0f} pips inside a {row['range_pips']:.0f}-pip range; "
             f"high set in {_session(row['high_hour'])}, low in {_session(row['low_hour'])}.")
    return L


def load_rows(journal_dir: str) -> list:
    p = os.path.join(journal_dir, "daily_studies.jsonl")
    return [json.loads(x) for x in open(p) if x.strip()] if os.path.exists(p) else []


def save_rows(journal_dir: str, rows: list):
    os.makedirs(journal_dir, exist_ok=True)
    have = {(r["date"], r["pair"]) for r in load_rows(journal_dir)}
    with open(os.path.join(journal_dir, "daily_studies.jsonl"), "a") as fh:
        for r in rows:
            if (r["date"], r["pair"]) not in have:
                fh.write(json.dumps(r) + "\n")


def evidence(rows: list, last_days: int = None) -> dict:
    """Follow-through statistics of London breakouts over the stored studies."""
    rs = [r for r in rows if r.get("london")]
    if last_days:
        cut = (pd.Timestamp(max(r["date"] for r in rows)) - pd.Timedelta(days=last_days)).strftime("%Y-%m-%d") if rows else ""
        rs = [r for r in rs if r["date"] >= cut]
    def rate(sub):
        n = len(sub); ok = sum(r["london"]["outcome"].startswith("followed") for r in sub)
        bad = sum(r["london"]["outcome"].startswith("failed") for r in sub)
        return {"n": n, "followed": ok, "failed": bad, "pct": round(100 * ok / (ok + bad), 0) if ok + bad else None}
    return {"all": rate(rs), "with": rate([r for r in rs if r["london"]["with_h4"]]), "against": rate([r for r in rs if not r["london"]["with_h4"]]),
            "days": len({r["date"] for r in (rows if not last_days else [x for x in rows if x["date"] >= cut])}) if rows else 0}


def render(rows_today: list, stats: dict, activity: str, day: pd.Timestamp) -> tuple:
    md = [f"# Daily journal {day:%a %d %b %Y}\n"]
    tg = [f"📓 <b>DAILY JOURNAL</b> - {day:%a %d %b %Y}"]
    for r in rows_today:
        L = lessons(r)
        md.append(f"## {r['pair']}\n" + "\n".join(f"- {x}" for x in L) + "\n")
        tg.append(f"<b>{r['pair']}</b>: " + L[0])
        tg += [f"  • {x}" for x in L[1:4]]
    if stats["all"]["n"]:
        s = stats
        line = (f"Last 20 days: London breakouts {s['all']['n']} ({s['all']['followed']} followed through, {s['all']['failed']} failed); "
                f"with the H4 trend {s['with']['followed']}/{s['with']['n']}, against it {s['against']['followed']}/{s['against']['n']}.")
        md.append(f"## Running evidence\n{line}\n"); tg.append("📈 " + line)
    md.append(f"## Bot activity\n{activity}\n"); tg.append("🤖 " + activity)
    tg.append("<i>Studies are saved every day; the Friday review looks for patterns across them before suggesting any rule change.</i>")
    return "\n".join(md), "\n".join(tg)


def run(h1s: dict, now: pd.Timestamp, journal_dir: str, activity: str = "") -> str:
    day = pd.Timestamp(now.date(), tz="UTC")
    rows = [r for r in (study_pair(p, h1, day) for p, h1 in h1s.items()) if r]
    if not rows:
        return ""
    save_rows(journal_dir, rows)
    md, tg = render(rows, evidence(load_rows(journal_dir), 20), activity, day)
    os.makedirs(os.path.join(journal_dir, "daily"), exist_ok=True)
    open(os.path.join(journal_dir, "daily", f"{day:%Y-%m-%d}.md"), "w").write(md)
    return tg
