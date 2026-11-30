"""
fetch_basket_data.py - run by the 'Fetch basket data' GitHub workflow (the runner has open internet).
  * daily candles (up to ~19 years) for the 7 USD pairs from Twelve Data   -> data_daily/<PAIR>_D1.csv
  * short-term interest rates per currency from FRED (public CSV, no key)   -> data_rates/rates_monthly.csv + data_rates/coverage.txt
The rates are the 'carry' input. FRED's OECD series are monthly and can be stale; coverage.txt says exactly how fresh each one is.
"""
import io
import os
import sys
import time
import requests
import pandas as pd

PAIRS = ["EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDJPY", "USDCAD", "USDCHF"]
# candidate FRED series per currency, best first (3-month interbank, then immediate/call-money, then policy rates)
FRED = {
    "USD": ["DFF", "IR3TIB01USM156N", "IRSTCI01USM156N"],
    "EUR": ["ECBDFR", "IR3TIB01EZM156N", "IRSTCI01EZM156N"],
    "GBP": ["IUDSOIA", "IR3TIB01GBM156N", "IRSTCI01GBM156N", "BOERUKM"],
    "JPY": ["IR3TIB01JPM156N", "IRSTCI01JPM156N"],
    "AUD": ["IR3TIB01AUM156N", "IRSTCI01AUM156N"],
    "CAD": ["IR3TIB01CAM156N", "IRSTCI01CAM156N"],
    "CHF": ["IR3TIB01CHM156N", "IRSTCI01CHM156N"],
    "NZD": ["IR3TIB01NZM156N", "IRSTCI01NZM156N"],
}
UA = {"User-Agent": "Mozilla/5.0 (compatible; research-bot)"}


def fetch_daily(key):
    os.makedirs("data_daily", exist_ok=True)
    for p in PAIRS:
        for attempt in range(3):
            try:
                r = requests.get("https://api.twelvedata.com/time_series", params={"symbol": f"{p[:3]}/{p[3:]}", "interval": "1day", "outputsize": 5000, "timezone": "UTC", "apikey": key}, timeout=60)
                j = r.json()
                if j.get("status") == "error":
                    raise RuntimeError(j.get("message"))
                df = pd.DataFrame(j["values"])
                df["time"] = pd.to_datetime(df["datetime"], utc=True)
                df = df.set_index("time").sort_index()[["open", "high", "low", "close"]].astype(float)
                df.to_csv(f"data_daily/{p}_D1.csv")
                print(f"{p}: {len(df)} daily candles {df.index[0]:%Y-%m-%d} -> {df.index[-1]:%Y-%m-%d}")
                break
            except Exception as e:
                print(f"{p} attempt {attempt + 1} failed: {e}")
                time.sleep(10)
        time.sleep(8)   # free plan: 8 requests a minute


def fred(series):
    r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": series}, headers=UA, timeout=60)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    df.columns = ["date", "v"]
    df["date"] = pd.to_datetime(df["date"])
    df["v"] = pd.to_numeric(df["v"], errors="coerce")
    return df.dropna().set_index("date")["v"]


def fetch_rates():
    os.makedirs("data_rates", exist_ok=True)
    out, report = {}, []
    today = pd.Timestamp.now().normalize()
    for ccy, cands in FRED.items():
        best = None
        for sid in cands:
            try:
                s = fred(sid)
                s = s.resample("MS").last().ffill()
                age = (today - s.index[-1]).days
                report.append(f"{ccy} {sid}: {len(s)} months {s.index[0]:%Y-%m} -> {s.index[-1]:%Y-%m} (last obs {age} days old), last value {s.iloc[-1]:.2f}")
                if best is None or (age < best[1] - 60) or (age <= best[1] + 60 and len(s) > len(best[0])):
                    best = (s, age, sid)
            except Exception as e:
                report.append(f"{ccy} {sid}: FAILED {e}")
            time.sleep(1)
        if best is not None:
            out[ccy] = best[0]
            report.append(f"==> {ccy}: using {best[2]}\n")
    if out:
        df = pd.DataFrame(out)
        df.to_csv("data_rates/rates_monthly.csv", index_label="month")
    open("data_rates/coverage.txt", "w").write("\n".join(report))
    print("\n".join(report))


if __name__ == "__main__":
    key = os.environ.get("TWELVE_DATA_KEY", "")
    if key:
        fetch_daily(key)
    else:
        print("no TWELVE_DATA_KEY: skipping candles")
    fetch_rates()
