"""
live.py - ONE cycle of the live paper bot. Stateless between runs: everything lives in state/state.json.

Designed for a scheduler that fires every ~15 minutes (GitHub Actions). If a run is late or skipped nothing is lost:
open trades are replayed over every 15-minute candle since the last run, so stops and targets are never missed.

Cycle: load state -> fetch H1 + M15 candles -> manage open trades (fills -> Telegram + journal) -> read the last closed
H1 candle of every pair for a signal -> gates/risk -> alert + paper trade (or silent shadow trade) -> Telegram commands
-> daily summary -> save.
"""
import json
import os
import traceback
import pandas as pd

import config
import strategies as S
import journal as J
import telegram_notifier as T
import pulse as PU
import daily_journal as DJ
from account import Account, quote_to_usd
from trade import make_position



HEARTBEAT_KEYS = ("last_run", "seen")      # change every run: kept out of state.json so Git only sees real changes


def _read(path):
    if os.path.exists(path):
        with open(path) as fh:
            return json.load(fh)
    return {}


def _hb(path: str) -> str:
    return os.path.join(os.path.dirname(path) or ".", "heartbeat.json")


def load_state(path: str) -> dict:
    return {**_read(path), **_read(_hb(path))}


def save_state(path: str, st: dict, dirty: bool = True):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    hb = {k: st[k] for k in HEARTBEAT_KEYS if k in st}
    main = {k: v for k, v in st.items() if k not in HEARTBEAT_KEYS}
    for p, obj, do in ((path, main, dirty), (_hb(path), hb, True)):
        if do:
            tmp = p + ".tmp"
            with open(tmp, "w") as fh:
                json.dump(obj, fh, default=str, indent=1, sort_keys=True)
            os.replace(tmp, p)


def conversion_pairs(pair: str) -> list:
    q = pair[3:]
    c = {"JPY": "USDJPY", "CAD": "USDCAD", "CHF": "USDCHF"}.get(q, q + "USD" if q != "USD" else None)
    return [c] if c and c in config.PAIRS else []


def fetch_all(provider, pairs, now, need_h1=True, m15_pairs=None):
    """data[pair] = {"h1": ..., "m15": ...} with only what was asked for (a metered feed is asked for less)."""
    data, failed, tried = {}, [], 0
    for p in pairs:
        want_m15 = m15_pairs is None or p in m15_pairs
        if not need_h1 and not want_m15:
            continue
        tried += 1
        try:
            d = {}
            if need_h1:
                d["h1"] = provider.history(p, "1h", config.H1_HISTORY_DAYS, now=now)
                if len(d["h1"]) < 700:
                    raise RuntimeError(f"only {len(d['h1'])} H1 candles")
            if want_m15:
                d["m15"] = provider.history(p, "15m", config.M15_HISTORY_DAYS, now=now)
            data[p] = d
        except Exception as e:
            failed.append((p, str(e)[:80]))
    return data, failed, tried


def run_once(provider, now: pd.Timestamp = None, state_path: str = None, notify=T.send, journal_dir: str = None,
             pairs=None, get_commands=T.get_commands, verbose=True, quick: bool = False) -> dict:
    now = (now or pd.Timestamp.now(tz="UTC")).floor("s")
    state_path = state_path or os.path.join(config.STATE_DIR, "state.json")
    journal_dir = journal_dir or config.JOURNAL_DIR
    pairs = pairs or list(config.PAIRS)
    st = load_state(state_path)
    acct_reset = False
    acct = Account.from_dict(st["account"]) if "account" in st else Account()
    if not acct.open and not acct.closed and abs(acct.start_equity - config.START_EQUITY) > 1e-6:
        acct = Account()                       # capital setting changed before any trade existed: start the paper account from the new capital
        acct_reset = True
    st.setdefault("acted", {}); st.setdefault("seen", {}); st.setdefault("heads_up", {}); st.setdefault("uid", 0)
    st.setdefault("cmd_offset", 0)
    today = now.strftime("%Y-%m-%d")
    day = st.get("day") or {}
    if day.get("date") != today:
        day = {"date": today, "signals": 0, "skipped": {}}
    st["day"] = day
    acct.roll(now)
    dirty = acct_reset
    log = (lambda *a: print(f"[{now:%m-%d %H:%M}]", *a)) if verbose else (lambda *a: None)
    events = {"entries": 0, "fills": 0, "shadow": 0, "alerts": 0}

    metered = getattr(provider, "metered", False)
    this_hour = now.strftime("%Y-%m-%d %H")
    need_h1 = False if quick else ((not metered) or (now.minute < 30 and st.get("h1_hour") != this_hour))
    m15_pairs = None
    if metered:
        # 15-minute candles only for pairs whose open trade has a newly closed candle to process (about every 15 minutes), never in a quick pass
        last_closed = now.floor("15min") - pd.Timedelta(minutes=15)
        open_pairs = set() if quick else {p.pair for p in acct.open if last_closed > pd.Timestamp(p.last_bar or p.opened_at)}
        m15_pairs = set(open_pairs) | {c for p in open_pairs for c in conversion_pairs(p)}
    data, failed, tried = fetch_all(provider, pairs, now, need_h1, m15_pairs)
    if tried and len(failed) > tried // 2:
        if not st.get("feed_down"):
            notify("⚠️ <b>Data feed down</b> - candles could not be downloaded for " + ", ".join(p for p, _ in failed[:6]) +
                   ". Open trades are NOT being managed until it recovers.")
            st["feed_down"], dirty = True, True
        st["account"] = acct.to_dict()
        save_state(state_path, st, dirty)
        return {"dirty": dirty, "events": events, "feed_down": True}
    if st.get("feed_down"):
        notify("✅ Data feed recovered.")
        st["feed_down"], dirty = False, True
    for p, why in failed:
        log("data problem", p, why)

    rates, prices = dict(st.get("rates", {})), {}
    for p, d in data.items():
        m15, h1 = d.get("m15"), d.get("h1")
        last = m15["close"].iloc[-1] if m15 is not None and len(m15) else h1["close"].iloc[-1]
        rates[p] = prices[p] = float(last)
    if rates != st.get("rates"):
        st["rates"] = rates
        dirty = dirty or bool(data)

    # --- morning online message -------------------------------------------------------------------
    if now.dayofweek < 5 and now.hour >= 6 and st.get("online_day") != today and not (now.dayofweek == 0 and now.hour < 7):
        notify(f"🟢 <b>Forex paper bot online</b> - watching {len(data)} pairs | equity ${acct.equity:,.2f} | "
               f"open {len(acct.real_open())} | risk {acct.risk_pct_now():g}% per trade"
               + (f"\n⏸ New trades paused until {acct.paused_until[:16]} UTC" if acct.paused_until and now < pd.Timestamp(acct.paused_until) else ""))
        st["online_day"], dirty = today, True

    # --- 1) manage open trades -----------------------------------------------------------------------
    closed_now = []
    def book(pos, fills):
        nonlocal dirty
        acct.apply_fills(pos, fills, now)
        dirty = True
        events["fills"] += len(fills)
        for fl in fills:
            if not pos.shadow:
                notify(T.fmt_fill(pos, fl))
        if pos.status == "CLOSED":
            J.record_trade(pos, journal_dir)
            closed_now.append(pos)

    flat_time = (now.dayofweek == 4 and now.hour >= config.FRIDAY_FLAT_HOUR) or now.dayofweek >= 5
    for pos in list(acct.open):
        d = data.get(pos.pair)
        if d is None or "m15" not in d:
            continue
        start = pd.Timestamp(pos.last_bar) if pos.last_bar else pd.Timestamp(pos.opened_at)
        for ts, r in d["m15"][d["m15"].index > start].iterrows():
            q = quote_to_usd(pos.pair, rates)
            if ts.dayofweek == 4 and ts.hour >= config.FRIDAY_FLAT_HOUR:
                fills = pos.close_now("FRIDAY", r["open"], q, str(ts))
            else:
                fills = pos.on_bar(str(ts), r["open"], r["high"], r["low"], r["close"], q, 0.25)
            pos.last_bar = str(ts)
            if fills:
                book(pos, fills)
            if pos.status == "CLOSED":
                break
        if pos.status == "OPEN" and flat_time and pos.pair in prices:
            book(pos, pos.close_now("FRIDAY", prices[pos.pair], quote_to_usd(pos.pair, rates), str(now)))
        elif pos.status == "OPEN":
            dirty = True        # last_bar moved

    if hasattr(provider, "price"):                       # intrabar: stops and targets against the live price, so T1/T2/stop messages are not 15 minutes late
        for pos in [x for x in acct.open if not x.shadow and x.status == "OPEN"]:
            try:
                lp = float(provider.price(pos.pair))
            except Exception:
                continue
            prices[pos.pair] = rates[pos.pair] = lp
            fills = pos.on_bar(str(now), lp, lp, lp, lp, quote_to_usd(pos.pair, rates), 0.0)
            if fills:
                book(pos, fills)

    # --- 2) look for new signals on the last closed H1 candle --------------------------------------------
    news = S.load_news()
    cands = []
    for p, d in data.items():
        if "h1" not in d:
            continue
        h1 = d["h1"]
        ts = h1.index[-1]
        if st["seen"].get(p) == str(ts):
            continue
        st["seen"][p] = str(ts)
        f = S.build_features(h1)
        sf = S.signals_frame(f, config.ACTIVE_STRATEGIES)
        row, sg = f.iloc[-1], sf.iloc[-1]
        near = PU.near_trigger(p, f, now)
        if near and f"{p}:{near[0]}" not in st.setdefault("near", {}).get(today, []):
            notify(PU.fmt_near(p, near[0], near[1], near[2], row, now))
            st["near"].setdefault(today, []).append(f"{p}:{near[0]}")
            st["near"] = {k: v for k, v in st["near"].items() if k >= (now - pd.Timedelta(days=2)).strftime("%Y-%m-%d")}
            dirty = True
        if sg["dir"] == 0 or sg["score"] < config.SHADOW_SCORE:
            continue
        if st["acted"].get(p) == str(ts):
            continue
        st["acted"][p] = str(ts)          # handled exactly once, whatever the outcome below
        dirty = True
        close_time = ts + pd.Timedelta(hours=1)
        params = config.STRAT_PARAMS[sg["strat"]]
        ok, why = S.gate_ok(p, row, close_time, params, news)
        day["signals"] += 1
        if not ok:
            day["skipped"]["gate: " + why] = day["skipped"].get("gate: " + why, 0) + 1
            continue
        age = (now - close_time).total_seconds() / 60
        sig_close, atr_v, side_ = float(row["close"]), float(row["atr"]), int(sg["dir"])
        mid = prices.get(p, sig_close)
        if hasattr(provider, "price"):                       # metered feed: one extra request, only for a real candidate
            try:
                mid = rates[p] = prices[p] = float(provider.price(p))
            except Exception:
                pass
        too_late = age > config.MAX_SIGNAL_AGE_MIN
        moved = abs(mid - sig_close) > config.MAX_DRIFT_ATR * atr_v
        ctx0 = {**S.context_from_row(row, p, params), "n_agree": int(sg["n_agree"]), "signal_time": str(close_time), "signal_close": sig_close,
                "late_min": round(age)}
        if too_late or moved:
            why_m = f"the signal is {age:.0f} minutes old" if too_late else f"price has already moved {abs(mid - sig_close) / atr_v:.1f} ATR"
            day["skipped"]["missed (" + ("late" if too_late else "price ran") + ")"] = day["skipped"].get("missed (" + ("late" if too_late else "price ran") + ")", 0) + 1
            if float(sg["score"]) >= config.ALERT_SCORE:
                notify(T.fmt_missed(p, side_, sg["strat"], float(sg["score"]), close_time, sig_close, mid, why_m, now))
            cands.append({"pair": p, "ts": str(ts), "dir": side_, "strat": sg["strat"], "score": float(sg["score"]), "atr": atr_v, "mid": sig_close,
                          "ctx": ctx0, "why": S.explain(row, sg["strat"], side_), "missed": "missed: " + why_m})
            continue
        ctx = ctx0
        cands.append({"pair": p, "ts": str(ts), "dir": int(sg["dir"]), "strat": sg["strat"], "score": float(sg["score"]),
                      "atr": float(row["atr"]), "mid": mid, "ctx": ctx, "why": S.explain(row, sg["strat"], int(sg["dir"]))})
    cands.sort(key=lambda c: -c["score"])
    alerts = 0
    for c in cands:
        p, side = c["pair"], c["dir"]
        st["acted"][p] = c["ts"]
        dirty = True
        q = quote_to_usd(p, rates)
        if q <= 0:
            continue
        last_m15 = now.floor("15min") - pd.Timedelta(minutes=15)      # candles after this one belong to the trade
        real = c["score"] >= config.ALERT_SCORE and not c.get("missed")
        block = c.get("missed", "")
        if real:
            if alerts >= config.MAX_ALERTS_PER_RUN:
                block = "alert cap per run"
            else:
                ok, block = acct.can_open(p, side, now, shadow=False)
                block = "" if ok else block
        if real and not block:
            st["uid"] += 1
            pos = make_position(f"F{st['uid']}", p, side, c["strat"], c["score"], str(now), c["mid"], c["atr"], q, acct.equity,
                                acct.risk_pct_now(), reasons=c["why"], context=c["ctx"])
            if pos.units <= 0:
                continue
            pos.last_bar, pos.alerted = str(last_m15), True
            acct.open.append(pos)
            notify(T.fmt_entry(pos, now, c["why"]))
            alerts += 1
            events["entries"] += 1
            log("ENTRY", p, side, c["strat"], c["score"])
            continue
        # not a real trade: heads-up (65-70) and/or silent shadow trade for the journal
        if real and block:
            day["skipped"][block] = day["skipped"].get(block, 0) + 1
        if config.WATCH_SCORE <= c["score"] < config.ALERT_SCORE and not c.get("missed") and p not in st["heads_up"].get(today, []) \
                and not any(x.pair == p and not x.shadow for x in acct.open):
            notify(T.fmt_watch(p, side, c["score"], c["strat"], c["why"]))
            st["heads_up"].setdefault(today, []).append(p)
        ok, _ = acct.can_open(p, side, now, shadow=True)
        if ok:
            st["uid"] += 1
            ctx = dict(c["ctx"])
            if block:
                ctx["blocked_by"] = block
            pos = make_position(f"S{st['uid']}", p, side, c["strat"], c["score"], str(now), c["mid"], c["atr"], q, acct.equity,
                                config.RISK_PER_TRADE_PCT, shadow=True, reasons=c["why"], context=ctx)
            if pos.units > 0:
                pos.last_bar = str(last_m15)
                acct.open.append(pos)
                events["shadow"] += 1
    h1_fresh = True
    if need_h1 and tried and data and all("h1" in d for d in data.values()) and not failed:
        expected = now.floor("h") - pd.Timedelta(hours=1)           # the candle that just closed
        tradeable = now.dayofweek in (1, 2, 3) or (now.dayofweek == 0 and now.hour >= 2) or (now.dayofweek == 4 and now.hour < 21)
        h1_fresh = (not tradeable) or all(d["h1"].index[-1] >= expected for d in data.values())
        if h1_fresh:                                                  # only when the new candle is really there; otherwise try again on the next pass
            st["h1_hour"], dirty = this_hour, True
    st["heads_up"] = {k: v for k, v in st["heads_up"].items() if k >= (now - pd.Timedelta(days=3)).strftime("%Y-%m-%d")}

    # --- 2b) market pulse: what the chart looks like, a few times a day
    if now.dayofweek < 5 and data and now.hour >= min(config.PULSE_HOURS_UTC):
        pp = [p for p in config.TRADE_PAIRS if p in data and "h1" in data[p]]
        slots = [h for h in config.PULSE_HOURS_UTC if h <= now.hour]
        key = f"{today}-{slots[-1]:02d}" if slots else ""
        if pp and key and key not in st.setdefault("pulses", []):
            try:
                blocks = [PU.pair_pulse(p, data[p]["h1"], now) for p in pp]
                nxt = next((h for h in config.PULSE_HOURS_UTC if h > now.hour), None)
                notify(PU.fmt_pulse(blocks, now, f"Next pulse {nxt:02d}:00 UTC." if nxt else f"Next: the daily journal at {config.DAILY_SUMMARY_HOUR_UTC}:00 UTC."))
            except Exception as e:                      # a description must never stop trading
                log("pulse failed", e)
            st["pulses"] = (st["pulses"] + [key])[-12:]
            dirty = True

    # --- 3) Telegram commands (answered at the next run, so within ~15 min) -----------------------------
    st["cmd_offset"], cmds = get_commands(st["cmd_offset"])
    for text in cmds:
        dirty = True
        cmd, *args = text.replace("/", "", 1).split()
        cmd = cmd.lower().split("@")[0]
        closed_today = [p for p in acct.closed if not p.shadow and (p.closed_at or "")[:10] == today]
        if cmd == "help" or cmd == "start":
            notify(T.HELP)
        elif cmd == "status":
            notify(f"🤖 Online | last run {now:%H:%M} UTC | pairs ok {len(data)}/{len(pairs)} | open {len(acct.real_open())} "
                   f"(+{len([x for x in acct.open if x.shadow])} silent) | signals today {day['signals']} | equity ${acct.equity:,.2f}")
        elif cmd == "trades":
            notify(T.fmt_trades(acct, prices, rates))
        elif cmd == "pnl":
            notify(T.fmt_pnl(acct, closed_today))
        elif cmd == "basket":
            try:
                import basket_bot
                notify(basket_bot.status_text())
            except Exception as e:
                notify(f"Basket status unavailable: {e}")
        elif cmd == "summary":
            notify(T.fmt_summary(acct, today, closed_today, [p for p in acct.closed if p.shadow and (p.closed_at or "")[:10] == today],
                                 day["skipped"], day["signals"]))
        elif cmd == "close" and args:
            pair = args[0].upper()
            tgt = [x for x in acct.open if x.pair == pair and not x.shadow]
            if not tgt:
                notify(f"No open paper trade on {pair}.")
            for pos in tgt:
                book(pos, pos.close_now("MANUAL", prices.get(pair, pos.entry_mid), quote_to_usd(pair, rates), str(now)))
        else:
            notify("Unknown command. " + T.HELP)

    # --- 4) daily summary + learning note --------------------------------------------------------------------
    if now.dayofweek < 5 and now.hour >= config.DAILY_SUMMARY_HOUR_UTC and st.get("summary_day") != today:
        closed_today = [p for p in acct.closed if not p.shadow and (p.closed_at or "")[:10] == today]
        shadow_today = [p for p in acct.closed if p.shadow and (p.closed_at or "")[:10] == today]
        notify(T.fmt_summary(acct, today, closed_today, shadow_today, day["skipped"], day["signals"]))
        losers = [p for p in closed_today if p.realized() < 0]
        if losers:
            from collections import Counter
            cnt = Counter(k for p in losers for k in J.diagnose(J.facts(p))["warn"])
            if cnt:
                notify("🧪 <b>Nightly learning</b>\nMost common warning factors in today's losers: " +
                       ", ".join(f"{J.WARN[k][0]} ×{n}" for k, n in cnt.most_common(3)) +
                       "\n<i>Hints from a few trades - the weekly review checks them over many trades before any rule changes.</i>")
        try:
            h1s = {p: data[p]["h1"] for p in config.TRADE_PAIRS if p in data and "h1" in data[p]}
            for p in config.TRADE_PAIRS:
                if p in pairs and p not in h1s:
                    h1s[p] = provider.history(p, "1h", config.H1_HISTORY_DAYS, now=now)
            opened = [x for x in acct.closed + acct.open if not x.shadow and x.opened_at[:10] == today]
            activity = (f"{day['signals']} signals seen, {len(opened)} entries, {len(closed_today)} trades closed today "
                        f"({sum(x.realized() for x in closed_today):+.2f} USD)" + (f"; skipped: {', '.join(f'{k} x{v}' for k, v in list(day['skipped'].items())[:3])}" if day["skipped"] else ""))
            tg = DJ.run(h1s, now, journal_dir, activity)
            if tg:
                notify(tg)
        except Exception as e:
            log("daily journal failed", e)
        st["summary_day"], dirty = today, True

    acct.closed = acct.closed[-60:]
    st["account"] = acct.to_dict()
    st["last_run"] = str(now)
    save_state(state_path, st, dirty)
    return {"dirty": dirty, "events": events, "equity": acct.equity, "open": len(acct.real_open()), "account": acct,
            "real_open": len(acct.real_open()), "h1_fresh": h1_fresh}
