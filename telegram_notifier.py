"""
telegram_notifier.py - Telegram messages (Bot API over plain HTTPS, no extra library).

No credentials set -> every message is printed and appended to outbox.log (dry run), so the whole bot can be
tested without Telegram. Message style follows the Indian bot: action-first, emoji headers, everything per trade.
"""
import html
import os
import datetime as dt
import pandas as pd
import requests

import config

LEVEL_TXT = {"TP1": ("🎯", "Target 1 hit"), "TP2": ("🏁", "Target 2 hit - trade complete"), "SL": ("🛑", "Stoploss hit"),
             "BE": ("🔒", "Back at break-even"), "TRAIL": ("📈", "Trailing stop hit - profit locked"),
             "TIME": ("⏰", "Time exit"), "FRIDAY": ("🌙", "Friday close - flat before the weekend"),
             "MANUAL": ("✋", "Closed manually"), "END": ("🔚", "Closed at the end of the test")}


def creds():
    g = lambda *names: next((os.environ[k].strip() for k in names if os.environ.get(k, "").strip()), "")
    return g("TELEGRAM_TOKEN", "TB_TELEGRAM_TOKEN"), g("CHAT_ID", "TB_TELEGRAM_CHAT_ID")


def send(text: str, silent: bool = False) -> bool:
    token, chat = creds()
    try:
        with open("outbox.log", "a") as fh:
            fh.write(f"[{pd.Timestamp.now(tz='UTC'):%Y-%m-%d %H:%M}] {text}\n---\n")
    except OSError:
        pass
    if not token or not chat:
        print("[telegram dry-run]\n" + text + "\n")
        return False
    for chunk in [text[i:i + 3900] for i in range(0, len(text), 3900)] or [""]:
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                              data={"chat_id": chat, "text": chunk, "parse_mode": "HTML", "disable_web_page_preview": True,
                                    "disable_notification": silent}, timeout=20)
            if not r.ok:   # bad HTML etc.: resend as plain text so the alert is never lost
                requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                              data={"chat_id": chat, "text": html.unescape(chunk).replace("<b>", "").replace("</b>", "")}, timeout=20)
        except requests.RequestException as e:
            print("telegram send failed:", e)
            return False
    return True


def get_commands(offset: int):
    """(new_offset, [text, ...]) for messages sent by YOUR chat only."""
    token, chat = creds()
    if not token or not chat:
        return offset, []
    try:
        r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", params={"offset": offset, "timeout": 0}, timeout=20)
        res = r.json().get("result", [])
    except Exception:
        return offset, []
    texts = []
    for u in res:
        offset = max(offset, u["update_id"] + 1)
        m = u.get("message") or {}
        if str((m.get("chat") or {}).get("id")) == chat and m.get("text"):
            texts.append(m["text"].strip())
    return offset, texts


# --------------------------------------------------------------------------------------------------
def _px(pair, x):
    return f"{x:.3f}" if config.PAIRS[pair]["pip"] == 0.01 else f"{x:.5f}"


def _pips(pair, d):
    return d / config.PAIRS[pair]["pip"]


def _ist(ts: pd.Timestamp) -> str:
    return (ts + pd.Timedelta(hours=5, minutes=30)).strftime("%I:%M %p IST").lstrip("0")


def fm(usd: float) -> str:
    """Rupees first, dollars in brackets."""
    return f"₹{abs(usd) * config.INR_PER_USD:,.0f} (${abs(usd):,.2f})"


def money_block(pos) -> dict:
    """All the money figures of a trade for the whole position (0.01 lot = 1,000 units)."""
    from basket import unit_usd
    p = pos.pair
    pipv = pos.units * config.PAIRS[p]["pip"] * pos.q2usd                       # USD per pip for the whole position
    pips = lambda x: abs(x - pos.entry_mid) / config.PAIRS[p]["pip"]
    notional = pos.units * unit_usd(p, pos.entry_mid)
    per_unit = pipv / pos.units if pos.units else 0.0
    t1_part = per_unit * pips(pos.tp1) * pos.tp1_units if pos.tp1_units > 0 else 0.0                # banked at Target 1 (whole lots only)
    t2_total = t1_part + per_unit * pips(pos.tp2) * (pos.units - pos.tp1_units) if pos.tp1_units > 0 else pips(pos.tp2) * pipv
    return {"pipv": pipv, "notional": notional, "t1_part_usd": t1_part, "t2_total_usd": t2_total, "margin": notional / config.MARGIN_LEVERAGE,
            "stop_pips": pips(pos.sl_init), "t1_pips": pips(pos.tp1), "t2_pips": pips(pos.tp2),
            "stop_usd": pos.risk_usd, "t1_usd": pips(pos.tp1) * pipv, "t2_usd": pips(pos.tp2) * pipv}


def fmt_entry(pos, now: pd.Timestamp, why: list) -> str:
    p, s = pos.pair, pos.side
    banner = "🟩🟩🟩 <b>BUY SIGNAL</b> 🟩🟩🟩" if s > 0 else "🟥🟥🟥 <b>SELL SIGNAL</b> 🟥🟥🟥"
    word = "BUY" if s > 0 else "SELL"
    m = money_block(pos)
    lots = pos.units / 100_000
    rows = [("TARGET 2", pos.tp2, f"+{m['t2_pips']:.1f} pips", f"+₹{m['t2_usd'] * config.INR_PER_USD:,.0f}"),
            ("TARGET 1", pos.tp1, f"+{m['t1_pips']:.1f} pips", f"+₹{m['t1_usd'] * config.INR_PER_USD:,.0f}"),
            ("ENTRY   ", pos.entry_mid, "", ""),
            ("STOPLOSS", pos.sl_init, f"-{m['stop_pips']:.1f} pips", f"-₹{m['stop_usd'] * config.INR_PER_USD:,.0f}")]
    if s < 0:
        rows = rows[::-1]
    ladder = "\n".join(f"{n}  {_px(p, v):>9}  {a:>11}  {b:>8}" for n, v, a, b in rows)
    if pos.tp1_units == 0:
        t1_rule = (f"At Target 1: move your stop to entry (worst case from then ≈ ₹0) and let it run to Target 2, "
                   f"or close everything and bank ≈ +{fm(m['t1_usd'])}")
        money_lines = (f"• Max loss at the stop ≈ {fm(m['stop_usd'])} (costs included)\n"
                       f"• Target 1 ≈ +{fm(m['t1_usd'])}   |   Target 2 (maximum) ≈ +{fm(m['t2_usd'])}\n")
    elif pos.tp1_units > 0:
        t1_rule = (f"At Target 1: close {pos.tp1_units / 100_000:.2f} of {lots:.2f} lots and move the stop to entry; "
                   f"from then your worst case is the ≈ +{fm(m['t1_part_usd'])} you banked")
        money_lines = (f"• Max loss at the stop ≈ {fm(m['stop_usd'])} (costs included)\n"
                       f"• At Target 1: bank ≈ +{fm(m['t1_part_usd'])} (the {pos.tp1_units / 100_000:.2f} lot you close) = your MINIMUM profit once Target 1 is reached\n"
                       f"• At Target 2: the rest closes, total ≈ +{fm(m['t2_total_usd'])} = your MAXIMUM profit\n")
    else:
        t1_rule = f"At Target 1: close {pos.params['tp1_frac']:.0%}, move the stop to entry"
        money_lines = (f"• Max loss at the stop ≈ {fm(m['stop_usd'])} (costs included)\n"
                       f"• Target 1 ≈ +{fm(m['t1_usd'])}   |   Target 2 (maximum) ≈ +{fm(m['t2_usd'])}\n")
    late = (pos.context or {}).get("late_min", 0)
    late_line = ""
    if late and late >= config.LATE_NOTE_MIN:
        late_line = (f"⏱ <i>The signal candle closed at {pd.Timestamp((pos.context or {}).get('signal_time')):%H:%M} UTC; this alert is {late:.0f} min later. "
                     f"Signal price {_px(p, (pos.context or {}).get('signal_close', pos.entry_mid))}, price now {_px(p, pos.entry_mid)}: the levels below are from the price now.</i>\n\n")
    return (f"{banner}\n"
            f"{'🟢' if s > 0 else '🔴'} <b>{word} {p}</b> at {_px(p, pos.entry_mid)}   ⏰ {now:%H:%M} UTC ({_ist(now)})\n"
            f"{late_line if late_line else chr(10)}"
            f"<pre>{ladder}</pre>\n"
            + ("<i>Ladder amounts = the whole position closed at that level; the partial exit at Target 1 is explained below.</i>\n" if pos.tp1_units > 0 else "") +
            f"💰 <b>In money</b> - {lots:.2f} lot ({pos.units:,.0f} units)\n"
            f"{money_lines}"
            f"• Position value ≈ {fm(m['notional'])}; margin needed ≈ {fm(m['margin'])} at 1:{config.MARGIN_LEVERAGE} leverage (your broker decides)\n"
            f"• {t1_rule}\n"
            f"• After Target 2 or a stop the trade is done; nothing is held over the weekend\n\n"
            f"📊 Score {pos.score:.0f}/100 | strategy: {pos.strat.replace('_', ' ')}\n"
            f"💡 Why: {'; '.join(why)}\n\n"
            f"<i>Score = how many conditions line up, not a win probability.</i>"
            + ("" if config.VALIDATED else "\n\n🧪 <b>EXPERIMENTAL</b> - this strategy has not passed the out-of-sample test (about break-even in the backtest). "
               "Paper trading / forward test only: do not risk real money on it yet."))


def fmt_missed(pair, side, strat, score, sig_time, sig_price, now_price, why, now) -> str:
    word = "BUY" if side > 0 else "SELL"
    return (f"⏱ <b>MISSED CALL - {pair} {word}</b> (score {score:.0f}, {strat.replace('_', ' ')})\n"
            f"The signal from the {sig_time:%H:%M} UTC candle was found too late to take: {why}.\n"
            f"Signal price {_px(pair, sig_price)} → now {_px(pair, now_price)}. Not entered; it is tracked silently so the journal shows what lateness costs.")


def fmt_watch(pair, side, score, strat, why) -> str:
    return (f"👀 <b>WATCH ONLY {'↑' if side > 0 else '↓'}</b> - {pair}\n"
            f"{'Bullish' if side > 0 else 'Bearish'} {strat.replace('_', ' ')} setup, score {score:.0f} - not an entry yet.\n"
            f"{'; '.join(why[:3])}")


def fmt_fill(pos, fill) -> str:
    emo, name = LEVEL_TXT.get(fill.reason, ("•", fill.reason))
    p = pos.pair
    pips = _pips(p, (fill.price - pos.entry) * pos.side)
    side = "LONG" if pos.side > 0 else "SHORT"
    if fill.reason == "TP1" and fill.units == 0:
        lines = [f"{emo} <b>Target 1 reached</b> - {p} {side} at {_px(p, fill.price)}",
                 f"Now +{pips:.1f} pips. Nothing to sell (single 0.01 lot).",
                 f"<b>Move your stop to break-even ({_px(p, pos.entry_mid)})</b>. The trade keeps running to Target 2 / trailing stop."]
        lines.append(f"Still open: {pos.units_left / 100_000:.2f} lots, stop now {_px(p, pos.sl)}")
        return "\n".join(lines)
    lines = [f"{emo} <b>{name}</b> - {p} {side} at {_px(p, fill.price)}",
             f"This exit: {pips:+.1f} pips = ₹{fill.pnl * config.INR_PER_USD:+,.0f} (${fill.pnl:+,.2f})"]
    if fill.reason == "TP1":
        lines.append(f"Stop moved to break-even ({_px(p, pos.entry_mid)}). Remaining {pos.units_left / 100_000:.2f} lots run to Target 2 / trail.")
    if pos.status == "CLOSED":
        lines.append(f"<b>Trade closed</b> | total ₹{pos.realized() * config.INR_PER_USD:+,.0f} (${pos.realized():+,.2f}) = {pos.result_r():+.2f}R")
    else:
        lines.append(f"Still open: {pos.units_left / 100_000:.2f} lots, stop now {_px(p, pos.sl)}")
    return "\n".join(lines)


def fmt_trades(acct, prices: dict, rates: dict) -> str:
    from account import quote_to_usd
    real = acct.real_open()
    if not real:
        return "📭 No open paper trades."
    lines = ["📂 <b>Open paper trades</b>"]
    tot = 0.0
    for p in real:
        px = prices.get(p.pair)
        if px is None:
            continue
        o = p.open_pnl(px, quote_to_usd(p.pair, rates))
        tot += o + p.realized()
        lines.append(f"{'🟢' if p.side > 0 else '🔴'} {p.pair} {'LONG' if p.side > 0 else 'SHORT'} @ {_px(p.pair, p.entry_mid)} → {_px(p.pair, px)} | "
                     f"{_pips(p.pair, (px - p.entry_mid) * p.side):+.1f} pips | open ${o:+,.2f}"
                     f"{' | booked $%+.2f' % p.realized() if abs(p.realized()) > 0 else ''} | stop {_px(p.pair, p.sl)}{' (BE+)' if p.tp1_hit else ''}")
    lines.append(f"Net of open trades: ${tot:+,.2f}")
    return "\n".join(lines)


def fmt_pnl(acct, today_closed: list) -> str:
    wins = [p for p in today_closed if p.realized() > 0]
    return (f"💰 <b>Paper account</b>\nEquity ${acct.equity:,.2f} ({(acct.equity / acct.start_equity - 1) * 100:+.2f}% since start) | "
            f"drawdown {acct.drawdown_pct():.1f}%\nToday: {len(today_closed)} closed, {len(wins)} won, ${sum(p.realized() for p in today_closed):+,.2f}\n"
            f"Open: {len(acct.real_open())} trades, {acct.open_risk_pct():.2f}% of equity at risk"
            + (f"\n⏸ New trades paused until {acct.paused_until[:16]} UTC" if acct.paused_until and pd.Timestamp(acct.paused_until) > pd.Timestamp.now(tz='UTC') else ""))


def fmt_summary(acct, day: str, closed_today: list, shadow_today: list, skipped: dict, signals: int) -> str:
    real = [p for p in closed_today if not p.shadow]
    lines = [f"🔚 <b>Daily summary {day}</b>"]
    if real:
        for p in real:
            lines.append(f"{'✅' if p.realized() > 0 else '❌'} {p.pair} {'LONG' if p.side > 0 else 'SHORT'} ({p.strat.replace('_', ' ')}, score {p.score:.0f}): "
                         f"${p.realized():+,.2f} ({p.result_r():+.2f}R) via {p.fills[-1].reason}")
        pnl = sum(p.realized() for p in real)
        lines.append(f"<b>Day total ${pnl:+,.2f}</b> ({pnl / acct.day_start * 100:+.2f}%) | wins {sum(p.realized() > 0 for p in real)}/{len(real)}")
    else:
        lines.append("No trades closed today.")
    lines.append(f"Equity ${acct.equity:,.2f} | open now {len(acct.real_open())} | drawdown {acct.drawdown_pct():.1f}%")
    if shadow_today:
        lines.append(f"🔇 Silent tracking: {len(shadow_today)} closed, {sum(p.result_r() for p in shadow_today):+.1f}R (journal only)")
    if skipped:
        lines.append("⛔ Skipped: " + ", ".join(f"{k} ×{v}" for k, v in sorted(skipped.items(), key=lambda kv: -kv[1])[:5]))
    lines.append(f"Signals seen today: {signals}")
    return "\n".join(lines)


HELP = ("<b>Commands</b>\n/status - bot health\n/trades - open paper trades\n/pnl - account and today's result\n"
        "/summary - today so far\n/basket - the monthly carry+momentum basket\n/close PAIR - close a paper trade at the latest price\n/help - this list")
