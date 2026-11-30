import os, sys, json, re
import numpy as np, pandas as pd
import pytest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config, data, pulse as PU, daily_journal as DJ, weekly_review as W, telegram_notifier as T, strategies as S  # noqa: E402
from trade import make_position  # noqa: E402

REAL = os.path.exists("data_cache/EURUSD_H1.csv")


def test_entry_alert_has_banner_ladder_and_money():
    config.UNIT_STEP = 1000
    now = pd.Timestamp("2026-12-02 08:00", tz="UTC")
    buy = make_position("a", "EURUSD", 1, "london_breakout", 78, str(now), 1.0906, 0.0011, 1.0, 300, 1.0)
    sell = make_position("b", "GBPUSD", -1, "london_breakout", 78, str(now), 1.3066, 0.0014, 1.0, 300, 1.0)
    mb, ms = T.fmt_entry(buy, now, ["why"]), T.fmt_entry(sell, now, ["why"])
    assert "BUY SIGNAL" in mb and "🟩" in mb and "SELL SIGNAL" in ms and "🟥" in ms
    for m in (mb, ms):
        assert "<pre>" in m and "TARGET 1" in m and "TARGET 2" in m and "STOPLOSS" in m
        assert "₹" in m and "$" in m and "margin needed" in m and "Max loss at the stop" in m
    # the sell ladder is upside down: stop first, targets below the entry
    assert ms.index("STOPLOSS") < ms.index("ENTRY") < ms.index("TARGET 1") < ms.index("TARGET 2")
    assert mb.index("TARGET 2") < mb.index("TARGET 1") < mb.index("ENTRY") < mb.index("STOPLOSS")
    m = T.money_block(buy)
    assert m["t2_usd"] > m["t1_usd"] > 0 and m["stop_usd"] > 0 and abs(m["notional"] - 1090.6) < 1


@pytest.mark.skipif(not REAL, reason="needs data_cache")
def test_pulse_and_daily_study_on_real_candles(tmp_path):
    prov = data.CsvProvider()
    h1s = {p: prov.history(p, "1h", 100000) for p in config.TRADE_PAIRS}
    now = pd.Timestamp("2026-11-26 09:05", tz="UTC")
    cut = {p: d[d.index + pd.Timedelta(hours=1) <= now] for p, d in h1s.items()}
    msg = PU.fmt_pulse([PU.pair_pulse(p, cut[p], now) for p in cut], now, "Next pulse 12:00 UTC.")
    assert "MARKET PULSE" in msg and "EURUSD" in msg and "GBPUSD" in msg and "Dollar tone" in msg and "not a trade call" in msg
    now2 = pd.Timestamp("2026-11-26 21:05", tz="UTC")
    cut2 = {p: d[d.index + pd.Timedelta(hours=1) <= now2] for p, d in h1s.items()}
    tg = DJ.run(cut2, now2, str(tmp_path), "activity line")
    assert "DAILY JOURNAL" in tg and "activity line" in tg
    rows = DJ.load_rows(str(tmp_path))
    assert len(rows) == 2 and all(r["day_type"] and r["range_pips"] > 0 for r in rows)
    DJ.run(cut2, now2, str(tmp_path), "again")                       # same day twice: no duplicate rows
    assert len(DJ.load_rows(str(tmp_path))) == 2
    assert os.path.exists(tmp_path / "daily" / "2026-11-26.md")


def test_evidence_and_weekly_study(tmp_path):
    rows = []
    for i in range(24):
        with_trend = i % 2 == 0
        outcome = "followed through (+1R first)" if (with_trend and i % 4 != 0) or (not with_trend and i % 6 == 1) else "failed (stop first)"
        rows.append({"date": f"2026-11-{(i % 24) + 1:02d}", "pair": "EURUSD", "day_type": "range day", "range_vs_avg": 1.0, "asia_width_atr": 2.0,
                     "london": {"side": 1, "hour": 8, "with_h4": with_trend, "outcome": outcome, "mfe_R": 1, "mae_R": 1, "close_R": 0}})
    DJ.save_rows(str(tmp_path), rows)
    ev = DJ.evidence(rows)
    assert ev["with"]["n"] == 12 and ev["against"]["n"] == 12 and ev["with"]["pct"] > ev["against"]["pct"]
    md, tg = W.study_section(str(tmp_path), pd.Timestamp("2026-11-30", tz="UTC"))
    text = "\n".join(md)
    assert "Market study of the week" in text and "What worked" in text and "H4 trend is supported" in text
    assert tg and "London breakouts" in tg[0]


@pytest.mark.skipif(not REAL, reason="needs data_cache")
def test_near_trigger_fires_on_real_candles_and_is_consistent():
    prov = data.CsvProvider()
    found = []
    for pair in config.TRADE_PAIRS:
        h1 = prov.history(pair, "1h", 100000)
        for day in pd.bdate_range("2026-11-23", "2026-11-27", tz="UTC"):
            for hour in range(8, 12):
                now = day + pd.Timedelta(hours=hour)
                cut = h1[h1.index + pd.Timedelta(hours=1) <= now]
                f = S.build_features(cut)
                near = PU.near_trigger(pair, f, now)
                if near:
                    side, level, away, atr_p = near
                    price = float(f["close"].iloc[-1])
                    pip = config.PAIRS[pair]["pip"]
                    assert away > 0 and away <= config.NEAR_TRIGGER_ATR * atr_p + 1e-9            # really within 0.3 ATR
                    assert (level > price) if side == "up" else (level < price)                    # the trigger is still ahead of price
                    assert abs(abs(level - price) / pip - away) < 1e-6
                    found.append((pair, now, side))
    assert found                                                                                  # the replay week did have approaches


def test_live_replay_sends_each_pulse_once(tmp_path):
    import live
    prov = data.SyntheticProvider(days=300)
    sent = []
    notify = lambda m, silent=False: sent.append(m)
    t = pd.Timestamp("2025-12-15 05:00", tz="UTC"); end = pd.Timestamp("2025-12-16 22:00", tz="UTC")
    while t <= end:
        live.run_once(prov, now=t, state_path=str(tmp_path / "state.json"), notify=notify, journal_dir=str(tmp_path / "j"),
                      pairs=config.TRADE_PAIRS, get_commands=lambda o: (o, []), verbose=False)
        t += pd.Timedelta(minutes=15)
    pulses = [m for m in sent if "MARKET PULSE" in m]
    assert len(pulses) == 8 and len(set(pulses)) == 8                      # 4 slots x 2 days, each once
    assert len([m for m in sent if "DAILY JOURNAL" in m]) == 2
    assert os.path.exists(tmp_path / "j" / "daily_studies.jsonl")


def test_alert_for_a_50000_rupee_account_uses_three_lots_and_explains_partial_exit():
    config.UNIT_STEP = 1000
    now = pd.Timestamp("2026-12-02 08:00", tz="UTC")
    p = make_position("a", "EURUSD", 1, "london_breakout", 78, str(now), 1.0906, 0.0011, 1.0, config.START_EQUITY, 1.0)
    assert p.units == 3000 and p.tp1_units == 1000                         # 1% of Rs 50,000 = 0.03 lot, 0.01 sold at Target 1
    m = T.fmt_entry(p, now, ["why"])
    assert "0.03 lot" in m and "close 0.01 of 0.03 lots" in m and "MINIMUM profit" in m and "MAXIMUM profit" in m
    mb = T.money_block(p)
    assert mb["t2_total_usd"] > mb["t1_part_usd"] > 0 and mb["stop_usd"] > 4.5          # about $5.3 of the $5.68 budget
    assert abs(config.START_EQUITY - 50000 / config.INR_PER_USD) < 1e-9
