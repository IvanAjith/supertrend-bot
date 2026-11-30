"""mockups.py - prints every Telegram message the bot can send, built with the bot's real formatting code and made-up numbers (MOCK DATA)."""
import re
import numpy as np
import pandas as pd
import config
import strategies as S
import telegram_notifier as T
import journal as J
import weekly_review as W
from account import Account
from trade import make_position

config.UNIT_STEP = 1000
clean = lambda m: re.sub(r"</?[bi]>", "", m)
OUT = []


def show(title, msg):
    OUT.append((title, clean(msg)))


def row(h4, d1, adx=27, hour=8, ar=1.1, rsi=58, rsi2=60):
    return pd.Series({"h4dir": h4, "d1dir": d1, "adx": adx, "hour": hour, "atr_ratio": ar, "rsi14": rsi, "rsi2": rsi2})


now = pd.Timestamp("2026-12-02 08:00", tz="UTC")
acct = Account()
show("Morning (first run each trading day)", f"🟢 <b>Forex paper bot online</b> - watching 2 pairs | equity ${acct.equity:,.2f} | open 0 | risk 1% per trade")

E, G = 1.09060, 1.30660                     # real latest prices (30 Nov 2026)
def px(p, pips): return p.entry_mid + p.side * pips * config.PAIRS[p.pair]["pip"]
def bar(p, o, h, l, c): return (px(p, o), px(p, h), px(p, l), px(p, c))      # all in pips from entry, in the trade's direction
def mk(pid, pair, side, score, at, mid, atr): return make_position(pid, pair, side, "london_breakout", score, str(at), mid, atr, 1.0, 300, 1.0)
def adv(p, bars):
    out = []
    for i, (o, h, l, c) in enumerate(bars):
        o_, h_, l_, c_ = bar(p, o, h, l, c)
        if p.side < 0:
            h_, l_ = l_, h_
        out += p.on_bar(f"t{i}", o_, h_, l_, c_, 1.0, 0.25)
    return out

now2 = pd.Timestamp("2026-12-03 08:00", tz="UTC")
p1 = mk("F1", "EURUSD", 1, 78, now, E, 0.00110)
show("ENTRY - BUY (London breakout above the Asian range)", T.fmt_entry(p1, now, S.explain(row(1, 1), "london_breakout", 1)))
p2 = mk("F2", "GBPUSD", -1, 74, now2, G, 0.00140)
show("ENTRY - SELL", T.fmt_entry(p2, now2, S.explain(row(-1, 0, adx=23), "london_breakout", -1)))
show("Heads-up (setup forming, not an entry yet)", T.fmt_watch("EURUSD", 1, 67, "london_breakout", S.explain(row(1, 1), "london_breakout", 1)))

pa = mk("F1", "EURUSD", 1, 78, now, E, 0.00110)
f = adv(pa, [(0, 18, -2, 17)])
show("TARGET 1 reached (on a 0.01 lot: move your stop to break-even, nothing to sell)", T.fmt_fill(pa, f[-1]))
f = adv(pa, [(17, 45, 15, 43)])
show("TARGET 2 hit (trade complete)", T.fmt_fill(pa, f[-1]))
pb = mk("F3", "EURUSD", 1, 76, now, E, 0.00110)
adv(pb, [(0, 18, -2, 17), (17, 36, 15, 34)])
f = adv(pb, [(34, 35, 12, 14)])
show("TRAILING STOP hit (profit locked)", T.fmt_fill(pb, f[-1]))
pc = mk("F4", "GBPUSD", 1, 72, now, G, 0.00140)
adv(pc, [(0, 23, -2, 22)])
f = adv(pc, [(22, 24, -3, -1)])
show("BACK AT BREAK-EVEN (after Target 1)", T.fmt_fill(pc, f[-1]))
pd_ = mk("F5", "GBPUSD", -1, 74, now2, G, 0.00140)
f = adv(pd_, [(0, 8, -25, -23)])
show("STOPLOSS hit", T.fmt_fill(pd_, f[-1]))
pe = mk("F6", "EURUSD", 1, 71, now, E, 0.00110)
f = pe.close_now("FRIDAY", px(pe, 11), 1.0, "t")
show("FRIDAY 20:00 UTC close (nothing is held over the weekend)", T.fmt_fill(pe, f[-1]))

# --- /trades, /pnl
o1, o2 = mk("F7", "EURUSD", 1, 78, now, E, 0.00110), mk("F8", "GBPUSD", -1, 74, now2, G, 0.00140)
adv(o2, [(0, 23, -2, 22)])
acct.open = [o1, o2]
show("/trades - open trades", T.fmt_trades(acct, {"EURUSD": px(o1, 9), "GBPUSD": px(o2, 19)}, {}))
acct.equity, acct.peak = 311.40, 314.20
closed = [pa, pd_]
show("/pnl", T.fmt_pnl(acct, closed))
# --- daily summary
acct.day_start = 306.0
show("DAILY SUMMARY (21:00 UTC = 02:30 IST)", T.fmt_summary(acct, "2026-12-03", [pa, pd_, pc], [], {"gate: outside London/New York hours": 4, "already in this pair": 1}, 7))
show("NIGHTLY LEARNING (only after a losing trade)", "🧪 <b>Nightly learning</b>\nMost common warning factors in today's losers: against the daily trend ×1, weak trend (ADX under 22) ×1, entered at the edge of the session (06-07 or 16-17 UTC) ×1\nHints from a few trades - the weekly review checks them over many trades before any rule changes.")
# --- weekly digest (mock journal)
rng = np.random.default_rng(3)
rows = []
for i in range(14):
    r = float(rng.choice([-1.0, 0.4, 0.7, 1.7], p=[.45, .2, .2, .15]))
    rows.append({"shadow": False, "R": r, "pnl": r * 3, "strat": "london_breakout", "pair": "EURUSD", "side": "LONG", "score": 75, "band": "75-79",
                 "exit": "SL" if r < 0 else "TP2", "warn": [], "good": [], "closed_ts": pd.Timestamp.now(tz="UTC")})
df = pd.DataFrame(rows)
show("WEEKLY REVIEW (Friday)", W.digest(df, df, "30 Nov - 04 Dec 2026"))
show("Problem messages", "⚠️ <b>Data feed down</b> - candles could not be downloaded for EURUSD, GBPUSD. Open trades are NOT being managed until it recovers.\n\n✅ Data feed recovered.\n\n❌ Forex bot run FAILED. <link to the GitHub run>")

# --- BASKET (real-data replay of the live basket bot on 2024-25 prices; the amounts are paper results of that replay)
import basket as B, basket_bot as BB, tempfile, os
class _D:
    def __init__(s): s.d = B.load_daily()
    def history(s, pair, interval, days, now=None):
        df = s.d[pair]; df = df[df.index + pd.Timedelta(days=1) <= now]
        return df[df.index >= now - pd.Timedelta(days=days)]
_msgs = []
_tmp = tempfile.mkdtemp()
_r = B.load_rates()
for _d in pd.bdate_range("2024-12-02", "2025-04-30", tz="UTC"):
    BB.run_once(_D(), now=_d + pd.Timedelta(hours=1, minutes=5), state_path=os.path.join(_tmp, "basket.json"), notify=lambda t, silent=False: _msgs.append(t), rates=_r, journal_dir=os.path.join(_tmp, "j"))
_upd = [x for x in _msgs if "MONTHLY" in x]
_stop = [x for x in _msgs if "stop hit" in x]
if len(_upd) > 2: show("BASKET - monthly update with KEEP / CLOSE / OPEN (replay on real prices, Rs 50,000 account)", _upd[3] if len(_upd) > 3 else _upd[2])
if _stop: show("BASKET - disaster stop hit (replay on real prices)", _stop[0])
show("/basket command", BB.status_text(_tmp))

# --- REAL-WEEK MESSAGES: pulse, approaching alert, daily journal, weekly meeting built from the real candles of 23-27 Nov 2026
import data as _data, pulse as _PU, daily_journal as _DJ, weekly_review as _W, strategies as _S
_prov = _data.CsvProvider()
_h1 = {p: _prov.history(p, "1h", 100000) for p in config.TRADE_PAIRS}
_cut = lambda now: {p: d[d.index + pd.Timedelta(hours=1) <= now] for p, d in _h1.items()}
_n = pd.Timestamp("2026-11-27 09:05", tz="UTC")
show("MARKET PULSE (4 times a day, on real candles)", _PU.fmt_pulse([_PU.pair_pulse(p, d, _n) for p, d in _cut(_n).items()], _n, "Next pulse 12:00 UTC."))
for _day in pd.bdate_range("2026-11-23", "2026-11-27", tz="UTC"):
    for _hr in range(8, 11):
        _t = _day + pd.Timedelta(hours=_hr)
        for _p, _d in _cut(_t).items():
            _f = _S.build_features(_d); _nr = _PU.near_trigger(_p, _f, _t)
            if _nr and not any("APPROACHING" in t for t, _ in OUT):
                show("APPROACHING A CALL (heads-up before a signal)", _PU.fmt_near(_p, _nr[0], _nr[1], _nr[2], _f.iloc[-1], _t))
_tmpj = tempfile.mkdtemp() if "tempfile" in dir() else __import__("tempfile").mkdtemp()
for _day in pd.bdate_range("2026-11-23", "2026-11-27", tz="UTC"):
    _t = _day + pd.Timedelta(hours=21, minutes=5)
    _tg = _DJ.run(_cut(_t), _t, _tmpj, "3 signals seen, 1 entry, 1 trade closed today (+1.38 USD)")
    if _day.day == 26: show("DAILY JOURNAL (every evening, 21:00 UTC)", _tg)
_md, _tgw = _W.study_section(_tmpj, pd.Timestamp("2026-11-28 12:00", tz="UTC"))
show("WEEKLY MEETING - market study part (Friday night; the trade review comes first)", "\n".join(_tgw))

# --- LATE AND MISSED
_late = make_position("L1", "EURUSD", 1, "london_breakout", 78, "2026-12-02 08:40", 1.09100, 0.0011, 1.0, config.START_EQUITY, 1.0,
                      context={"late_min": 40, "signal_time": "2026-12-02 08:00:00+00:00", "signal_close": 1.0906})
show("LATE ALERT (the run was 40 minutes late but price had not run: still sent, and says so)", T.fmt_entry(_late, pd.Timestamp("2026-12-02 08:40", tz="UTC"), ["H4 trend up, daily trend up; first close beyond the Asian-session range high; ADX 27"]))
show("MISSED CALL (too late or price already ran: not entered, tracked silently)", T.fmt_missed("EURUSD", 1, "london_breakout", 78, pd.Timestamp("2026-12-02 08:00", tz="UTC"), 1.0906, 1.0990, "price has already moved 0.8 ATR", pd.Timestamp("2026-12-02 10:15", tz="UTC")))

body = ["# Telegram message mock-ups (MOCK DATA - the formats are real, the numbers are invented)\n",
        "Generated by `mockups.py` with the bot's own formatting code. Times show UTC and IST. Lot sizes follow the $300 account at 1% risk, rounded down to 0.01 lot.\n"]
for t, m in OUT:
    body.append(f"## {t}\n\n```\n{m}\n```\n")
open("TELEGRAM_MOCKUPS.md", "w").write("\n".join(body))
for t, m in OUT:
    print(f"\n=== {t} ===\n{m}")
