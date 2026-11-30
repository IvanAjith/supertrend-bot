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
import numpy as np
import pandas as pd

import config
import journal as J
import daily_journal as DJ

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


def study_section(journal_dir: str, now: pd.Timestamp):
    """Market-study part of the weekly meeting, built from the daily studies. Returns (markdown lines, telegram lines)."""
    rows = DJ.load_rows(journal_dir)
    if not rows:
        return [], []
    cut = (now - pd.Timedelta(days=7)).strftime("%Y-%m-%d")
    wk = [r for r in rows if r["date"] >= cut]
    ev_w, ev_a = DJ.evidence(wk), DJ.evidence(rows)
    types = pd.Series([r["day_type"] for r in wk]).value_counts().to_dict() if wk else {}
    rng = np.mean([r["range_vs_avg"] for r in wk if r["range_vs_avg"]]) if wk else 0
    md = ["## Market study of the week (from the daily journals)",
          f"* {len({r['date'] for r in wk})} days studied; day types: " + (", ".join(f"{v} {k}" for k, v in types.items()) or "none") + f"; average range {rng * 100:.0f}% of normal.",
          f"* London breakouts this week: {ev_w['all']['n']} ({ev_w['all']['followed']} followed through, {ev_w['all']['failed']} failed); "
          f"with the H4 trend {ev_w['with']['followed']}/{ev_w['with']['n']}, against it {ev_w['against']['followed']}/{ev_w['against']['n']}.",
          f"* Since the journal began ({len({r['date'] for r in rows})} days): {ev_a['all']['n']} breakouts, follow-through with the trend "
          f"{ev_a['with']['pct']}% (n={ev_a['with']['n']}) vs against {ev_a['against']['pct']}% (n={ev_a['against']['n']})."]
    good, better = [], []
    br = [r for r in rows if r.get("london")]
    def pct(sub):
        ok = sum(r["london"]["outcome"].startswith("followed") for r in sub); bad = sum(r["london"]["outcome"].startswith("failed") for r in sub)
        return (100 * ok / (ok + bad) if ok + bad else None), ok + bad
    w_, n_w = pct([r for r in br if r["london"]["with_h4"]]); a_, n_a = pct([r for r in br if not r["london"]["with_h4"]])
    if w_ is not None and a_ is not None and n_w >= MIN_N and n_a >= MIN_N:
        if w_ - a_ >= MIN_GAP:
            good.append(f"Trading only WITH the H4 trend is supported: {w_:.0f}% follow-through vs {a_:.0f}% against it.")
        elif a_ - w_ >= MIN_GAP:
            better.append(f"Breakouts AGAINST the H4 trend followed through more ({a_:.0f}% vs {w_:.0f}%): consider relaxing the trend requirement.")
    q, n_q = pct([r for r in br if r["range_vs_avg"] is not None and r["range_vs_avg"] < 0.7])
    nq, n_nq = pct([r for r in br if r["range_vs_avg"] is not None and r["range_vs_avg"] >= 0.7])
    if q is not None and nq is not None and n_q >= MIN_N and n_nq >= MIN_N and nq - q >= MIN_GAP:
        better.append(f"Breakouts on quiet days (range under 70% of normal) followed through only {q:.0f}% vs {nq:.0f}%: consider skipping quiet days.")
    wide, n_wd = pct([r for r in br if (r["asia_width_atr"] or 0) > 3.5]); nar, n_nr = pct([r for r in br if (r["asia_width_atr"] or 9) <= 3.5])
    if wide is not None and nar is not None and n_wd >= MIN_N and n_nr >= MIN_N and abs(wide - nar) >= MIN_GAP:
        (better if wide < nar else good).append(f"Wide Asian ranges (over 3.5 ATR) follow through {wide:.0f}% vs {nar:.0f}% for narrower ones.")
    md += ["", "### What worked"] + ([f"* {x}" for x in good] or ["* Nothing is proven yet (each group needs 8+ breakouts and a 15-point gap)."]) + \
          ["", "### What to do better / avoid"] + ([f"* {x}" for x in better] or ["* No avoidable pattern is proven yet."])
    tg = [f"🧠 Market study: {ev_w['all']['n']} London breakouts this week ({ev_w['all']['followed']} followed through, {ev_w['all']['failed']} failed); with H4 trend {ev_w['with']['followed']}/{ev_w['with']['n']}, against {ev_w['against']['followed']}/{ev_w['against']['n']}.",
          "✅ " + (good[0] if good else "Nothing proven yet (needs 8+ breakouts per group)."), "⚠️ " + (better[0] if better else "No avoidable pattern proven yet.")]
    # basket results of the week
    bp = os.path.join(journal_dir, "basket_trades.jsonl")
    if os.path.exists(bp):
        bt = [json.loads(x) for x in open(bp) if x.strip()]
        wb = [b for b in bt if b["close"] >= cut]
        if wb:
            md += ["", "## Basket legs closed this week"] + [f"* {b['role']} {b['ccy']} ({b['pair']}) {b['open']} -> {b['close']}: ₹{b['pnl_inr']:+,.0f} ({b['why']})" for b in wb]
            tg.append(f"🧺 Basket legs closed this week: {len(wb)}, total ₹{sum(b['pnl_inr'] for b in wb):+,.0f}")
    return md, tg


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
    now = pd.Timestamp.now(tz="UTC")
    title = f"{(now - pd.Timedelta(days=7)):%d %b} - {now:%d %b %Y}"
    s_md, s_tg = study_section(a.journal_dir, now)
    if allt.empty:
        if not s_md:
            print("No journal yet.")
            return
        md = f"# Forex weekly meeting - {title}\n\nNo closed paper trades yet this week; the market study below is built from the daily journals.\n"
        os.makedirs(os.path.join(a.journal_dir, "weekly"), exist_ok=True)
        open(os.path.join(a.journal_dir, "weekly", f"{now:%Y-%m-%d}.md"), "w").write(md + "\n" + "\n".join(s_md))
        print(md + "\n".join(s_md))
        if a.telegram:
            import telegram_notifier as T
            T.send(f"📊 <b>Weekly meeting {title}</b>\nNo closed paper trades this week.\n" + "\n".join(s_tg))
        return
    week = allt[allt.closed_ts >= now - pd.Timedelta(days=7)]
    md = render(week, allt, title)
    if s_md:
        md += "\n\n" + "\n".join(s_md)
    os.makedirs(os.path.join(a.journal_dir, "weekly"), exist_ok=True)
    path = os.path.join(a.journal_dir, "weekly", f"{now:%Y-%m-%d}.md")
    open(path, "w").write(md)
    print(md, "\n\nsaved", path)
    if a.telegram:
        import telegram_notifier as T
        T.send(digest(week, allt, title) + ("\n" + "\n".join(s_tg) if s_tg else ""))


if __name__ == "__main__":
    main()
