"""
basket_study.py - the pre-declared test of the carry + momentum basket.
Development 2008-09..2019-12, untouched test 2020-01..2026-11 (each period starts with the same capital).
Variants (all reported, none selected after the fact): mode {combo, carry, momentum} x K {1,2} x disaster stop {6 ATR, none}.
Baseline: the same machinery with RANDOM currencies chosen each month (80 seeds).
Also the real case: Rs 50,000 (about $568), where the 0.01-lot minimum limits the basket to one long and one short leg.
"""
import os
import numpy as np
import pandas as pd
import basket as B
import config

SPLIT = pd.Timestamp("2020-01-01", tz="UTC")
START = pd.Timestamp("2008-09-01", tz="UTC")
INR = config.INR_PER_USD


def md(df):
    df = df.reset_index() if not isinstance(df.index, pd.RangeIndex) else df
    cols = [str(c) for c in df.columns]
    L = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        L.append("| " + " | ".join(f"{v:.2f}" if isinstance(v, (float, np.floating)) else str(v) for v in r.values) + " |")
    return "\n".join(L) + "\n"


def run(d, r, equity0, per, **kw):
    a, b = {"IS": (START, SPLIT), "OOS": (SPLIT, None), "ALL": (START, None)}[per]
    res = B.backtest(d, r, start=a, end=b, equity0=equity0, **kw)
    m = B.metrics(res)
    eq = res["equity"].resample("MS").last().pct_change().dropna()
    m["worstM%"] = round(100 * eq.min(), 1) if len(eq) else 0
    return m, res


def main():
    d, r = B.load_daily(), B.load_rates()
    L = ["# Carry + momentum basket study (7 USD pairs, monthly, 2008-2026)\n",
         f"Development {START:%Y-%m} to 2019-12, untouched test 2020-01 to 2026-11. Rates: FRED short-term rates (see data_rates/coverage.txt). Costs: ECN-level spreads + the broker's 0.75%/yr swap markup. "
         "Money = price change + daily swap (interest-rate gap) - spreads - markup.\n"]
    # ---------------------------------------------------------------- grid at a size where the sizing rules are not distorted
    eq0 = 5_000_000 / INR * 0.1      # Rs 5 lakh
    rows = []
    for mode in ("combo", "carry", "momentum"):
        for k in (1, 2):
            for stop in ("cfg", None):
                row = {"mode": mode, "K": k, "stop": "6ATR" if stop == "cfg" else "none"}
                for per in ("IS", "OOS"):
                    m, _ = run(d, r, eq0, per, mode=mode, k=k, stop_atr=stop)
                    row[f"{per} CAGR%"] = m["CAGR%"]; row[f"{per} sharpe"] = m["sharpe"]; row[f"{per} maxDD%"] = m["maxDD%"]
                rows.append(row)
    g = pd.DataFrame(rows)
    L += ["## 1. All variants at Rs 5 lakh (sizing rules not distorted by the 0.01-lot minimum)\n", md(g)]
    # ---------------------------------------------------------------- random baseline vs the primary
    L.append("## 2. Is it better than random currency picks? (combo, with stop; 80 random seeds)\n")
    out = []
    for k in (1, 2):
        for per in ("IS", "OOS"):
            m, _ = run(d, r, eq0, per, mode="combo", k=k)
            rnd = []
            for sd in range(80):
                mm, _ = run(d, r, eq0, per, mode="combo", k=k, rng=np.random.default_rng(sd))
                rnd.append(mm["total%"])
            rnd = np.array(rnd, float)
            out.append({"K": k, "period": per, "strategy total%": m["total%"], "random median%": round(float(np.median(rnd)), 1),
                        "random 5-95%": f"{np.percentile(rnd, 5):.0f} .. {np.percentile(rnd, 95):.0f}", "strategy percentile": f"{100 * (rnd < m['total%']).mean():.0f}"})
    L.append(md(pd.DataFrame(out)))
    # ---------------------------------------------------------------- what drives the money (attribution)
    L.append("## 3. Where the money comes from (combo K=2, Rs 5 lakh, whole period)\n")
    att = []
    for mode in ("combo", "carry", "momentum"):
        m, _ = run(d, r, eq0, "ALL", mode=mode, k=2)
        att.append({"mode": mode, "spot price P&L $": m["spot$"], "swap (interest) $": m["swap$"], "costs $": m["cost$"], "end equity $": m["end$"], "start $": round(eq0)})
    L.append(md(pd.DataFrame(att)))
    L.append("Carry earns interest every day but its price moves lose it back in crashes; momentum pays or receives the interest gap in the 'wrong' direction when it picks the cheap-funding currencies.\n")
    # ---------------------------------------------------------------- the real case
    L.append(f"## 4. Your case: Rs {config.BASKET_CAPITAL_INR:,} (about ${config.BASKET_CAPITAL_INR / INR:,.0f} at {INR:g} INR/USD)\n")
    real = []
    for mode in ("combo", "carry"):
        for stop in ("cfg", None):
            for per in ("IS", "OOS", "ALL"):
                m, res = run(d, r, config.BASKET_CAPITAL_INR / INR, per, mode=mode, k=1, stop_atr=stop)
                real.append({"mode": mode, "stop": "6ATR" if stop == "cfg" else "none", "period": per, "years": m["years"], "end Rs": round(m["end$"] * INR),
                             "total%": m["total%"], "CAGR%": m["CAGR%"], "maxDD%": m["maxDD%"], "worst month%": m["worstM%"], "months up%": m["months+%"], "stops": m["stops"]})
    L.append(md(pd.DataFrame(real)))
    # ---------------------------------------------------------------- sizing table
    L.append("## 5. How many lots for your capital (one 0.01 lot = 1,000 units = one NSE currency-futures lot)\n")
    prices = {p: float(d[p].close.iloc[-1]) for p, _ in B.PAIR.values()}
    vols = {p: float(np.log(d[p].close).diff().tail(60).std() * np.sqrt(252)) for p in prices}
    tab = []
    for cap in (25_000, 50_000, 100_000, 200_000, 500_000, 1_000_000):
        eq = cap / INR
        n_side, _, notes = B.size_legs(eq, prices, vols, 2)
        row = {"capital Rs": f"{cap:,}", "capital $": round(eq), "legs per side": n_side}
        if n_side:
            u, ideal = B.units_for("EURUSD", eq, prices["EURUSD"], vols["EURUSD"], 2 * n_side)
            row["lots per leg"] = round(u / 100_000, 2)
            row["ideal lots (vol target)"] = round(ideal / 100_000, 3)
            tot = 2 * n_side * u * np.mean([B.unit_usd(p, prices[p]) for p in prices])
            row["total leverage x"] = round(tot / eq, 1)
        tab.append(row)
    L.append(md(pd.DataFrame(tab)))
    os.makedirs("results", exist_ok=True)
    open("results/basket_study.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
