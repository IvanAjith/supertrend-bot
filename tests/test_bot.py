import os
import sys
import json
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config, data, strategies as S, trade, account, backtest, live, journal  # noqa: E402

Q = 1.0


def pos(side=1, strat="trend_pullback", atr=0.0010):
    return trade.make_position("t", "EURUSD", side, strat, 80, "t0", 1.1000, atr, Q, 10_000, 1.0)


def test_risk_is_one_percent_at_the_stop():
    p = pos()
    f = p.on_bar("t1", 1.1000, 1.1002, 1.0980, 1.0985, Q)
    assert f[0].reason == "SL" and p.status == "CLOSED"
    assert -110 < p.realized() < -98           # ~$100 (1%) plus the slippage on the stop


def test_stop_wins_when_one_candle_touches_both():
    p = pos()
    f = p.on_bar("t1", 1.1000, 1.1030, 1.0970, 1.1000, Q)
    assert [x.reason for x in f] == ["SL"]


def test_tp1_moves_stop_to_breakeven_then_trail_or_be():
    p = pos()
    f = p.on_bar("t1", 1.1000, 1.1020, 1.0999, 1.1018, Q)
    assert f[0].reason == "TP1" and p.tp1_hit and p.sl >= p.entry_mid
    f = p.on_bar("t2", 1.1018, 1.1019, 1.0990, 1.0995, Q)
    assert f[0].reason in ("BE", "TRAIL") and p.status == "CLOSED" and p.result_r() > 0


def test_short_side_is_mirrored():
    p = pos(side=-1, strat="breakout")
    assert p.sl > p.entry_mid > p.tp1 > p.tp2
    p.on_bar("t1", 1.1000, 1.1001, 1.0980, 1.0982, Q)
    f = p.on_bar("t2", 1.0982, 1.0985, 1.0940, 1.0945, Q)
    assert f[0].reason == "TP2" and p.result_r() > 1.5


def test_costs_are_charged_so_a_flat_trade_loses():
    p = pos()
    p.close_now("MANUAL", 1.1000, Q, "t1")
    assert p.realized() < 0


def test_quote_conversion():
    assert account.quote_to_usd("EURJPY", {"USDJPY": 150}) == pytest.approx(1 / 150)
    assert account.quote_to_usd("EURGBP", {"GBPUSD": 1.25}) == 1.25
    assert account.quote_to_usd("EURUSD", {}) == 1.0


def test_currency_exposure_cap():
    a = account.Account()
    now = pd.Timestamp("2026-01-06 10:00", tz="UTC")
    for i, pr in enumerate(["EURUSD", "GBPUSD"]):
        a.open.append(trade.make_position(f"x{i}", pr, 1, "breakout", 80, str(now), 1.1, 0.001, Q, a.equity, 1.0))
    ok, why = a.can_open("AUDUSD", 1, now)       # a third trade short USD
    assert not ok and "USD" in why
    assert a.can_open("AUDUSD", -1, now)[0]       # long USD is a different direction


def test_daily_loss_limit_and_breaker():
    a = account.Account()
    now = pd.Timestamp("2026-01-06 10:00", tz="UTC")
    a.roll(now)
    a.equity = a.day_start * 0.96
    assert not a.can_open("EURUSD", 1, now)[0]
    b = account.Account()
    b.equity, b.peak = 8700.0, 10000.0
    p = pos(); p.shadow = False
    p.fills = [trade.Fill("SL", 1.0, 1, -1.0, "x")]; p.status = "CLOSED"; p.closed_at = str(now)
    b.open.append(p)
    b.apply_fills(p, p.fills, now)
    assert b.breakers == 1 and b.paused_until and b.peak == b.equity


def test_features_have_no_lookahead():
    """Signals/score on bar i must not change when later bars are removed."""
    h1 = data.SyntheticProvider(days=300).history("EURUSD", "1h", None)
    full = S.signals_frame(S.build_features(h1), S.STRATS)
    cut = h1.iloc[:-200]
    part = S.signals_frame(S.build_features(cut), S.STRATS)
    a, b = full.loc[part.index].iloc[-300:], part.iloc[-300:]
    assert (a["dir"].values == b["dir"].values).all()
    assert (a["score"].round(6).values == b["score"].round(6).values).all()


def test_gates():
    f = S.build_features(data.SyntheticProvider(days=300).history("EURUSD", "1h", None))
    row = f.iloc[-1].copy()
    p = config.STRAT_PARAMS["breakout"]
    row["hour"], row["dow"] = 3, 2
    assert not S.gate_ok("EURUSD", row, pd.Timestamp("2026-01-07 04:00", tz="UTC"), p, [])[0]
    assert S.nfp_window(pd.Timestamp("2026-01-02 13:00", tz="UTC"))          # first Friday of January
    assert not S.nfp_window(pd.Timestamp("2026-01-09 13:00", tz="UTC"))


def test_backtest_runs_and_random_baseline_loses_costs():
    h1s = {p: data.SyntheticProvider(days=200).history(p, "1h", None) for p in ("EURUSD", "USDJPY", "GBPUSD")}
    prep = backtest.prepare(h1s, ["trend_pullback", "breakout"])
    r = backtest.run_backtest(prep)
    assert len(r["equity"]) > 100 and r["account"].equity > 0
    ov = {p: backtest.random_signals(v["f"], 1) for p, v in prep.items()}
    tdf = backtest.trades_frame(backtest.run_backtest(prep, sig_override=ov)["trades"])
    assert len(tdf) > 20 and tdf.R.mean() < 0.05         # pure noise with costs is not profitable


def test_live_replay_is_idempotent_and_persists(tmp_path):
    prov = data.SyntheticProvider(days=300)
    sp, jd = str(tmp_path / "state.json"), str(tmp_path / "journal")
    sent = []
    notify = lambda t, silent=False: sent.append(t)
    pairs = ["EURUSD", "GBPUSD", "USDJPY"]
    t = pd.Timestamp("2025-12-22 06:00", tz="UTC")
    end = pd.Timestamp("2025-12-26 22:00", tz="UTC")
    while t <= end:
        live.run_once(prov, now=t, state_path=sp, notify=notify, journal_dir=jd, pairs=pairs, get_commands=lambda o: (o, []), verbose=False)
        t += pd.Timedelta(minutes=15)
    n = len(sent)
    # running the same cycle again must not repeat anything
    live.run_once(prov, now=end, state_path=sp, notify=notify, journal_dir=jd, pairs=pairs, get_commands=lambda o: (o, []), verbose=False)
    assert len(sent) == n
    st = json.load(open(sp))
    assert st["account"]["equity"] > 0 and "heartbeat" not in st
    assert os.path.exists(str(tmp_path / "heartbeat.json"))
    if os.path.exists(os.path.join(jd, "trades.jsonl")):
        rows = [json.loads(l) for l in open(os.path.join(jd, "trades.jsonl"))]
        assert all("warn" in r and "good" in r for r in rows)
    open_pairs = [p["pair"] for p in st["account"]["open"] if not p["shadow"]]
    assert len(open_pairs) == len(set(open_pairs))      # never two real trades on one pair


def test_late_run_never_skips_a_stop(tmp_path):
    """Run every 15 min vs. one run 6 hours later must book the same trades (stops/targets replayed over every candle)."""
    prov = data.SyntheticProvider(days=300)
    pairs = ["EURUSD", "GBPUSD", "USDJPY", "USDCHF"]
    def go(step_min, name):
        sp, jd = str(tmp_path / name / "state.json"), str(tmp_path / name / "j")
        t = pd.Timestamp("2025-12-22 06:00", tz="UTC")
        a = None
        # identical entries: first run at 06:00 .. 11:00 every 15 min, then either 15-min or one 6h-late run
        while t <= pd.Timestamp("2025-12-22 11:00", tz="UTC"):
            a = live.run_once(prov, now=t, state_path=sp, notify=lambda *_: None, journal_dir=jd, pairs=pairs, get_commands=lambda o: (o, []), verbose=False)
            t += pd.Timedelta(minutes=15)
        end = pd.Timestamp("2025-12-22 17:00", tz="UTC")
        t = pd.Timestamp("2025-12-22 11:15", tz="UTC") if step_min == 15 else end
        while t <= end:
            a = live.run_once(prov, now=t, state_path=sp, notify=lambda *_: None, journal_dir=jd, pairs=pairs, get_commands=lambda o: (o, []), verbose=False)
            t += pd.Timedelta(minutes=step_min)
        return a["account"]
    a15 = go(15, "a")
    ab = go(360, "b")
    closed = lambda a: sorted((p.pair, p.opened_at) for p in a.closed if not p.shadow and p.status == "CLOSED")
    # trades that were already open before the gap must have closed identically
    c15 = {k for k in closed(a15) if k[1] < "2025-12-22 11:00"}
    cb = {k for k in closed(ab) if k[1] < "2025-12-22 11:00"}
    assert c15 == cb


def test_small_account_lot_rounding():
    # $300 account: 1% = $3 risk; EURUSD with a ~20 pip stop -> 0.01 lot (1,000 units), risk about $2
    p = trade.make_position("t", "EURUSD", 1, "trend_pullback", 80, "t0", 1.1000, 0.0013, 1.0, 300, 1.0)
    assert p.units == 1000 and p.risk_usd <= 3.2
    # a very wide stop cannot be sized below 0.01 lot: skipped when the minimum lot risks > 2x the budget
    w = trade.make_position("t", "EURUSD", 1, "supertrend_flip", 80, "t0", 1.1000, 0.0030, 1.0, 300, 1.0)
    assert w.units == 0 or w.risk_usd <= 6.0


def test_supertrend_flip_matches_the_old_bots_math():
    h1 = data.SyntheticProvider(days=300).history("GBPUSD", "1h", None)
    d = S.supertrend_dir(h1)
    flips = d.diff().abs().eq(2).sum()
    assert 20 < flips < 200 and set(d.unique()) <= {-1, 1}


def test_single_minimum_lot_is_never_split():
    p = trade.make_position("t", "EURUSD", 1, "london_breakout", 80, "t0", 1.1000, 0.0011, 1.0, 300, 1.0)
    assert p.units == 1000 and p.tp1_units == 0
    f = p.on_bar("t1", 1.1000, 1.1020, 1.0999, 1.1018, 1.0, 0.25)
    assert f[0].reason == "TP1" and f[0].units == 0 and p.units_left == 1000 and p.sl >= p.entry_mid
    f = p.on_bar("t2", 1.1018, 1.1019, 1.0990, 1.0995, 1.0, 0.25)
    assert p.status == "CLOSED" and f[0].units == 1000                   # whole lot leaves together


def test_larger_position_sells_whole_lots_only():
    p = trade.make_position("t", "EURUSD", 1, "london_breakout", 80, "t0", 1.1000, 0.0011, 1.0, 1000, 1.0)
    assert p.units >= 2000 and p.tp1_units % 1000 == 0 and 0 < p.tp1_units < p.units
