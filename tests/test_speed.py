import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config, data, live, main, telegram_notifier as T  # noqa: E402
from trade import make_position  # noqa: E402


def now_at(h, m, s=0, day="2026-12-02"):                 # a Wednesday
    return pd.Timestamp(f"{day} {h:02d}:{m:02d}:{s:02d}", tz="UTC")


def test_poll_plan():
    f = main.next_poll_seconds
    assert f(now_at(10, 30), {"h1_fresh": True, "real_open": 0}, 0) is None                       # nothing to watch: stop
    assert f(now_at(10, 30), {"h1_fresh": True, "real_open": 1}, 0) == config.POSITION_POLL_SECONDS  # open real trade: keep watching
    assert f(now_at(11, 0, 20), {"h1_fresh": False, "real_open": 0}, 10) == config.TURN_POLL_SECONDS # candle not published yet: poll fast
    assert f(now_at(11, 0, 20), {"h1_fresh": True, "real_open": 0}, 10) is None                    # candle processed: done
    w = f(now_at(10, 58, 30), {"h1_fresh": True, "real_open": 0}, 0)                               # just before the close: wait for it
    assert w is not None and 60 < w < 150
    w2 = f(now_at(10, 54, 30), {"h1_fresh": True, "real_open": 0}, 0)                              # a run that arrives a few minutes early still waits
    assert w2 is not None and 300 < w2 <= config.WATCH_MAX_SECONDS
    assert f(now_at(10, 30), {"real_open": 1}, config.WATCH_MAX_SECONDS) is None                    # run budget used up
    assert f(now_at(11, 0, 20, day="2026-12-05"), {"h1_fresh": False}, 5) is None                    # Saturday: no polling


class Metered(data.SyntheticProvider):
    metered = True

    def __init__(self, *a, **k):
        super().__init__(*a, **k); self.calls = 0; self.hide_last = False

    def history(self, pair, interval="1h", days=30, now=None):
        self.calls += 1
        df = super().history(pair, interval, days, now)
        if self.hide_last and interval == "1h":
            df = df.iloc[:-1]
        return df

    def price(self, pair):
        self.calls += 1
        return float(super().history(pair, "15m", 2, now=self.now).close.iloc[-1])


def test_late_candle_is_retried_not_lost(tmp_path):
    prov = Metered(days=300)
    sp = str(tmp_path / "state.json")
    nowx = pd.Timestamp("2025-12-17 09:00:10", tz="UTC")                      # a Wednesday, just after a candle close
    prov.now = nowx
    kw = dict(state_path=sp, notify=lambda *a, **k: None, journal_dir=str(tmp_path / "j"), pairs=["EURUSD"], get_commands=lambda o: (o, []), verbose=False)
    prov.hide_last = True                                                     # the data provider has not published the 08:00 candle yet
    r1 = live.run_once(prov, now=nowx, **kw)
    assert r1["h1_fresh"] is False
    st = live.load_state(sp)
    assert st.get("h1_hour") != "2025-12-17 09"                                # the hour is NOT marked done: it will be retried
    prov.hide_last = False                                                    # 30 seconds later the candle is there
    r2 = live.run_once(prov, now=nowx + pd.Timedelta(seconds=30), **kw)
    assert r2["h1_fresh"] is True and live.load_state(sp)["h1_hour"] == "2025-12-17 09"


def test_quick_pass_costs_no_candle_requests_without_positions(tmp_path):
    prov = Metered(days=300)
    prov.now = pd.Timestamp("2025-12-17 10:30:00", tz="UTC")
    c0 = prov.calls
    live.run_once(prov, now=prov.now, state_path=str(tmp_path / "state.json"), notify=lambda *a, **k: None, journal_dir=str(tmp_path / "j"),
                  pairs=["EURUSD"], get_commands=lambda o: (o, []), verbose=False, quick=True)
    assert prov.calls == c0


def test_late_alert_says_so_and_missed_message():
    config.UNIT_STEP = 1000
    now = pd.Timestamp("2026-12-02 08:40", tz="UTC")
    p = make_position("a", "EURUSD", 1, "london_breakout", 78, str(now), 1.0910, 0.0011, 1.0, config.START_EQUITY, 1.0,
                      context={"late_min": 40, "signal_time": "2026-12-02 08:00:00+00:00", "signal_close": 1.0906})
    m = T.fmt_entry(p, now, ["why"])
    assert "40 min later" in m and "Signal price 1.09060" in m and "price now 1.09100" in m
    p2 = make_position("b", "EURUSD", 1, "london_breakout", 78, str(now), 1.0906, 0.0011, 1.0, config.START_EQUITY, 1.0)
    assert "later" not in T.fmt_entry(p2, now, ["why"]).split("BUY EURUSD")[1].split("TARGET")[0]
    mm = T.fmt_missed("EURUSD", 1, "london_breakout", 78, pd.Timestamp("2026-12-02 08:00", tz="UTC"), 1.0906, 1.0990, "price has already moved 0.8 ATR", now)
    assert "MISSED CALL" in mm and "tracked silently" in mm


def test_live_price_check_closes_a_real_trade_between_candles(tmp_path):
    """With a live-price feed, a stop hit between 15-minute candles is reported immediately."""
    prov = Metered(days=300)
    sp = str(tmp_path / "state.json")
    sent = []
    t0 = pd.Timestamp("2025-12-17 09:00:10", tz="UTC"); prov.now = t0
    kw = dict(state_path=sp, notify=lambda m, silent=False: sent.append(m), journal_dir=str(tmp_path / "j"), pairs=["EURUSD"], get_commands=lambda o: (o, []), verbose=False)
    live.run_once(prov, now=t0, **kw)
    st = live.load_state(sp)
    from account import Account
    acct = Account.from_dict(st["account"])
    price = float(prov.price("EURUSD"))
    pos = make_position("T1", "EURUSD", 1, "london_breakout", 80, str(t0), price, 0.0010, 1.0, acct.equity, 1.0)
    pos.last_bar = str(t0.floor("15min") - pd.Timedelta(minutes=15)); pos.alerted = True
    pos.sl = price + 0.01                                                      # a stop far ABOVE the market: any price check must stop the long out
    acct.open.append(pos)
    st["account"] = acct.to_dict(); live.save_state(sp, st, True)
    r = live.run_once(prov, now=t0 + pd.Timedelta(seconds=60), quick=True, **kw)
    assert any("Stoploss hit" in m for m in sent)
    assert Account.from_dict(live.load_state(sp)["account"]).real_open() == []
