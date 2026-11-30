import os, sys, json
import numpy as np, pandas as pd
import pytest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import basket as B, basket_bot as BB, config  # noqa: E402

D, R = B.load_daily(), B.load_rates()
VALS = B.ccy_values(D)


def test_leg_mapping_long_jpy_is_sell_usdjpy():
    pair, base_sign = B.PAIR["JPY"]
    assert pair == "USDJPY" and 1 * base_sign == -1            # long JPY = sell USDJPY
    pair, base_sign = B.PAIR["EUR"]
    assert pair == "EURUSD" and 1 * base_sign == 1              # long EUR = buy EURUSD


def test_scores_use_only_past_data():
    t = pd.Timestamp("2015-06-01", tz="UTC")
    a = B.scores(VALS, R, t)
    v2 = VALS.copy(); v2.loc[v2.index >= t] *= 1.5             # wreck everything from t on
    b = B.scores(v2, R, t)
    assert np.allclose(a["score"].values, b["score"].values)


def test_carry_sign_and_ranking():
    sc = B.scores(VALS, R, pd.Timestamp("2010-03-01", tz="UTC"), mode="carry")
    longs, shorts = B.pick_legs(sc, 1)
    assert longs == ["AUD"] and shorts[0] in ("GBP", "EUR", "CHF", "JPY")      # 2010: AUD had by far the highest rate


def test_sizing_for_small_accounts():
    prices = {p: float(D[p].close.iloc[-1]) for p, _ in B.PAIR.values()}
    vols = {p: 0.08 for p in prices}
    assert B.size_legs(284, prices, vols, 2)[0] == 0           # Rs 25k: too small
    assert B.size_legs(568, prices, vols, 2)[0] == 1           # Rs 50k: one long + one short
    assert B.size_legs(5680, prices, vols, 2)[0] == 2
    u, ideal = B.units_for("EURUSD", 568, prices["EURUSD"], 0.08, 2)
    assert u == 1000 and ideal < 1000                          # minimum lot is bigger than the volatility target


def test_swap_sign_long_high_yield_earns():
    # AUD (high rate) long vs a USD near zero rate in 2010 must earn swap; shorting it must pay
    res_long = B.backtest(D, R, start=pd.Timestamp("2010-01-04", tz="UTC"), end=pd.Timestamp("2010-12-31", tz="UTC"), mode="carry", k=1, equity0=5680, stop_atr=None)
    assert res_long["components"]["swap"] > 0


def test_backtest_runs_and_equity_is_finite():
    res = B.backtest(D, R, start=pd.Timestamp("2018-01-01", tz="UTC"), end=pd.Timestamp("2019-12-31", tz="UTC"), equity0=5680)
    assert np.isfinite(res["equity"]).all() and len(res["trades"]) > 3


class DailyCsv:
    def history(self, pair, interval, days, now=None):
        df = D[pair]; df = df[df.index + pd.Timedelta(days=1) <= now]
        return df[df.index >= now - pd.Timedelta(days=days)]


def test_live_bot_rebalances_once_a_month_and_is_idempotent(tmp_path):
    sp = str(tmp_path / "basket.json"); msgs = []
    notify = lambda m, silent=False: msgs.append(m)
    now = pd.Timestamp("2024-03-04 01:10", tz="UTC")
    BB.run_once(DailyCsv(), now=now, state_path=sp, notify=notify, rates=R, journal_dir=str(tmp_path / "j"))
    n = len(msgs)
    assert n == 1 and "MONTHLY BASKET UPDATE" in msgs[0]
    BB.run_once(DailyCsv(), now=now + pd.Timedelta(minutes=15), state_path=sp, notify=notify, rates=R, journal_dir=str(tmp_path / "j"))
    assert len(msgs) == n                                       # same day: nothing repeated
    BB.run_once(DailyCsv(), now=pd.Timestamp("2024-03-18 01:10", tz="UTC"), state_path=sp, notify=notify, rates=R, journal_dir=str(tmp_path / "j"))
    assert len([m for m in msgs if "MONTHLY" in m]) == 1        # same month: no second rebalance
    st = json.load(open(sp))
    assert len(st["legs"]) == 2 and {L["role"] for L in st["legs"]} == {1, -1}
    assert "Basket" in BB.status_text(str(tmp_path))
