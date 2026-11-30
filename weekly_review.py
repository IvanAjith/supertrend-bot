"""
weekly_review.py - reads journal/trades.jsonl and reports what really works, like the Indian bot's Friday review.

  python weekly_review.py                     review the last 7 days (real trades) + the whole history
  python weekly_review.py --telegram          also send the short digest

It RECOMMENDS; a person approves. A group needs >= MIN_N trades and a clear gap before it is called a finding.
"""
import argparse
import json
import os
import datetime as dt
import pandas as pd

import config
import journal as J

MIN_N, MIN_GAP = 8, 15.0       # trades needed in a group, and win-rate gap (points) vs the rest


def load(journal_dir: str) -> pd.DataFrame:
    path = os.path.join(journal_dir, "trades.jsonl")
    if not os.path.exists(path):
        return pd.DataFrame()
    rows = [json.loads(l) for l in open(path) if l.strip()]
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["closed_ts"] = pd.to_datetime(df["closed"], utc=True, errors="coerce")
    df["band"] = pd.cut(df["score"], [0, 65, 70, 75, 80, 90, 101], right=False,
                        labels=["60-64", "65-69", "70-74", "75-79", "80-89", "90+"]).astype(str)
    df["hour"] = df["ctx"].apply(lambda c: (c or {}).get("hour"))
    df["session"] = df["hour"].apply(lambda h: "n/a" if h is None else "overlap 12-15" if 12 <= h <= 15 else "London 07-11" if 7 <= h <= 11 else "edge 06/16-17")
    return df


def stat(d: pd.DataFrame) -> dict:
    if d.empty:
        return {"n": 0, "win%": 0, "avgR": 0, "sumR": 0, "pnl": 0}
    return {"n": len(d), "win%": round(100 * (d.R > 0).mean(), 1), "avgR": round(d.R.mean(), 3), "sumR": round(d.R.sum(), 1), "pnl": round(d.pnl.sum(), 2)}


def table(d: pd.DataFrame, col: str) -> str:
    if d.empty:
        return "_no trades_\n"
    rows = [(k, stat(g)) for k, g in d.groupby(col)]
    out = [f"| {col} | trades | win% | avg R | sum R | P&L $ |", "|---|---|---|---|---|---|"]
    for k, s in rows:
        out.append(f"| {k} | {s['n']} | {s['win%']} | {s['avgR']} | {s['sumR']} | {s['pnl']} |")
    return "\n".join(out) + "\n"


def factor_findings(d: pd.DataFrame) -> list:
    out = []
    for key, (label, lesson) in J.WARN.items():
        has = d[d["warn"].apply(lambda w: key in (w or []))]
        no = d[~d["warn"].apply(lambda w: key in (w or []))]
        if key in ("quick_stop", "never_worked", "gave_back"):
            continue        # outcome-defined, would be circular
        if len(has) >= MIN_N and len(no) >= MIN_N:
            gap = 100 * ((no.R > 0).mean() - (has.R > 0).mean())
            if gap >= MIN_GAP:
                out.append(f"**{label}**: win rate {100 * (has.R > 0).mean():.0f}% with it vs {100 * (no.R > 0).mean():.0f}% without "
                           f"({len(has)} vs {len(no)} trades). Suggestion: {lesson}")
    for key, label in J.GOOD.items():
        has = d[d["good"].apply(lambda w: key in (w or []))]
        no = d[~d["good"].apply(lambda w: key in (w or []))]
        if len(has) >= MIN_N and len(no) >= MIN_N:
            gap = 100 * ((has.R > 0).mean() - (no.R > 0).mean())
            if gap >= MIN_GAP:
                out.append(f"Good factor **{label}**: win rate {100 * (has.R > 0).mean():.0f}% with it vs {100 * (no.R > 0).mean():.0f}% without. "
                           "Consider making it a requirement or a bigger score weight.")
    return out


def threshold_check(real: pd.DataFrame, shadow: pd.DataFrame) -> str:
    if len(real) < MIN_N or len(shadow) < MIN_N:
        return "Not enough alerted vs silent trades yet to judge the alert threshold."
    a, s = stat(real), stat(shadow)
    msg = f"Alerted (score >= {config.ALERT_SCORE:g}): {a['n']} trades, avg {a['avgR']}R, win {a['win%']}%.  Silent ({config.SHADOW_SCORE:g}-{config.ALERT_SCORE:g} or blocked): {s['n']} trades, avg {s['avgR']}R, win {s['win%']}%.  "
    if s["avgR"] >= a["avgR"] - 0.03:
        return msg + "The silent group does as well: the alert score could come DOWN (or the blocking rules are costing trades)."
    if s["avgR"] < a["avgR"] - 0.15:
        return msg + "The silent group is clearly worse: keep the threshold."
    return msg + "No clear difference yet."


def render(week: pd.DataFrame, allt: pd.DataFrame, title: str) -> str:
    w_real, a_real = week[~week.shadow], allt[~allt.shadow]
    a_shadow = allt[allt.shadow]
    ws, as_ = stat(w_real), stat(a_real)
    L = [f"# Forex weekly review - {title}", "",
         f"**This week (real paper trades):** {ws['n']} trades, win {ws['win%']}%, avg {ws['avgR']}R, total {ws['sumR']}R = ${ws['pnl']:,.2f}",
         f"**Since the start:** {as_['n']} trades, win {as_['win%']}%, avg {as_['avgR']}R, total {as_['sumR']}R = ${as_['pnl']:,.2f}", ""]
    if as_["n"] < 30:
        L.append("> Fewer than 30 closed trades: this is noise, not evidence. Keep the rules frozen.\n")
    for name, col in (("Strategy", "strat"), ("Pair", "pair"), ("Direction", "side"), ("Score band", "band"), ("Session (entry)", "session"), ("Exit type", "exit")):
        L += [f"## By {name.lower()} (all real trades)", table(a_real, col)]
    L += ["## Alert threshold: alerted vs silent", threshold_check(a_real, a_shadow), ""]
    f = factor_findings(allt)
    L += ["## Findings (need >= %d trades per side and a >= %d-point win-rate gap)" % (MIN_N, MIN_GAP)]
    L += [f"- {x}" for x in f] or ["- None yet."]
    losers = allt[(~allt.shadow) & (allt.R < 0)]
    if len(losers):
        from collections import Counter
        cnt = Counter(k for w in losers["warn"] for k in (w or []))
        L += ["", "## Warning signs most common in losing trades"] + [f"- {J.WARN[k][0]}: {n} of {len(losers)} losers" for k, n in cnt.most_common(5)]
    L += ["", "## Rule: the bot recommends, a person approves", "Change at most ONE rule per week in `config.py`, then watch the next weeks before changing another."]
    return "\n".join(L)


def digest(week: pd.DataFrame, allt: pd.DataFrame, title: str) -> str:
    wr, ar = week[~week.shadow], allt[~allt.shadow]
    ws, as_ = stat(wr), stat(ar)
    lines = [f"📊 <b>Weekly review {title}</b>",
             f"Week: {ws['n']} trades, win {ws['win%']}%, {ws['sumR']}R, ${ws['pnl']:,.2f}",
             f"All time: {as_['n']} trades, win {as_['win%']}%, avg {as_['avgR']}R, ${as_['pnl']:,.2f}"]
    if as_["n"]:
        best = ar.groupby("strat").R.agg(["count", "mean"]).sort_values("mean", ascending=False)
        lines.append("By strategy (avg R): " + ", ".join(f"{k} {v['mean']:+.2f} ({int(v['count'])})" for k, v in best.iterrows()))
    f = factor_findings(allt)
    lines.append("Findings: " + (f[0].split(". Suggestion")[0].replace("**", "") if f else "none yet (needs more trades)"))
    lines.append("Full report is in the journal/weekly folder.")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--journal-dir", default=config.JOURNAL_DIR)
    ap.add_argument("--telegram", action="store_true")
    a = ap.parse_args(argv)
    allt = load(a.journal_dir)
    if allt.empty:
        print("No journal yet.")
        return
    now = pd.Timestamp.now(tz="UTC")
    week = allt[allt.closed_ts >= now - pd.Timedelta(days=7)]
    title = f"{(now - pd.Timedelta(days=7)):%d %b} - {now:%d %b %Y}"
    md = render(week, allt, title)
    os.makedirs(os.path.join(a.journal_dir, "weekly"), exist_ok=True)
    path = os.path.join(a.journal_dir, "weekly", f"{now:%Y-%m-%d}.md")
    open(path, "w").write(md)
    print(md, "\n\nsaved", path)
    if a.telegram:
        import telegram_notifier as T
        T.send(digest(week, allt, title))


if __name__ == "__main__":
    main()
