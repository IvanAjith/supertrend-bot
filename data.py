"""
data.py - candle sources. All times are UTC. Every provider returns a DataFrame indexed by the
candle OPEN time with columns open, high, low, close (no volume: spot FX has no central volume).

  TwelveDataProvider your TWELVE_DATA_KEY (free plan, 800 requests/day) - the live default when the key is set
  YahooProvider      free, no key. 1h history up to ~730 days, 15m up to ~60 days. Mid prices.
  CsvProvider        your own files data_cache/<PAIR>_<H1|M15>.csv (e.g. exported from Dukascopy/MT5) for longer tests
  SyntheticProvider  regime-switching random walk. ONLY for testing the code - results mean nothing.
"""
import os
import time
import datetime as dt
import numpy as np
import pandas as pd
import requests

import config

OHLC = ["open", "high", "low", "close"]
IV_SECONDS = {"1h": 3600, "15m": 900, "1d": 86400}


def closed_only(df: pd.DataFrame, interval: str, now: pd.Timestamp = None) -> pd.DataFrame:
    """Drop the candle that is still forming (its open time + length is in the future)."""
    if df.empty:
        return df
    now = now or pd.Timestamp.now(tz="UTC")
    return df[df.index + pd.Timedelta(seconds=IV_SECONDS[interval]) <= now]


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df[OHLC].apply(pd.to_numeric, errors="coerce").dropna()
    df = df[(df["high"] >= df["low"]) & (df["close"] > 0)]
    return df[~df.index.duplicated(keep="last")].sort_index()


class YahooProvider:
    URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}"

    def __init__(self, cache_dir: str = None):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "Mozilla/5.0 (compatible; paper-trading-research)"
        self.cache_dir = cache_dir

    def history(self, pair: str, interval: str = "1h", days: int = 30, now=None) -> pd.DataFrame:
        sym = config.PAIRS[pair]["yahoo"]
        rng = f"{min(days, 729 if interval == '1h' else 59)}d"
        last = None
        for attempt in range(4):
            try:
                r = self.s.get(self.URL.format(sym=sym), params={"interval": interval, "range": rng}, timeout=25)
                if r.status_code == 429:
                    time.sleep(2 + attempt * 3)
                    continue
                r.raise_for_status()
                res = r.json()["chart"]["result"][0]
                q = res["indicators"]["quote"][0]
                idx = pd.to_datetime(res["timestamp"], unit="s", utc=True)
                df = _clean(pd.DataFrame({k: q[k] for k in OHLC}, index=idx))
                return closed_only(df, interval, now)
            except Exception as e:  # network / parse problem: retry, then raise
                last = e
                time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"Yahoo download failed for {pair} {interval}: {last}")


class TwelveDataProvider:
    """Twelve Data (the feed the supertrend-bot already uses). Free plan: 800 requests/day, 8/minute, so this provider is
    `metered`: live.py then downloads H1 candles once per hour and 15-minute candles only for pairs with an open trade."""
    metered = True
    URL = "https://api.twelvedata.com/{ep}"
    IV = {"1h": ("1h", 3600, 24), "15m": ("15min", 900, 96), "1d": ("1day", 86400, 1)}

    def __init__(self, key: str = None):
        self.key = key or os.environ.get("TWELVE_DATA_KEY", "")
        if not self.key:
            raise RuntimeError("TWELVE_DATA_KEY is not set")
        self._last = 0.0

    def _get(self, ep, params):
        wait = 7.8 - (time.time() - self._last)         # stay under 8 requests a minute
        if wait > 0:
            time.sleep(wait)
        self._last = time.time()
        q = dict(params) if self.key == "proxy-injected" else {**params, "apikey": self.key}   # sandbox: the proxy adds the key header
        r = requests.get(self.URL.format(ep=ep), params=q, timeout=25)
        r.raise_for_status()
        j = r.json()
        if isinstance(j, dict) and j.get("status") == "error":
            raise RuntimeError(j.get("message", "Twelve Data error"))
        return j

    @staticmethod
    def _sym(pair):
        return pair[:3] + "/" + pair[3:]

    def history(self, pair: str, interval: str = "1h", days: int = 30, now=None) -> pd.DataFrame:
        """Newest `days` of candles; asks for several 5,000-candle pages when more is needed (backtests)."""
        iv, secs, per_day = self.IV[interval]
        want = int(max(50, days * per_day * 5 / 7 * 1.05))          # weekdays only -> about 5/7 of the calendar hours
        frames, end = [], None
        while want > 0:
            size = min(5000, want)
            params = {"symbol": self._sym(pair), "interval": iv, "outputsize": size, "timezone": "UTC", "format": "JSON"}
            if end:
                params["end_date"] = end
            last = None
            for attempt in range(3):
                try:
                    j = self._get("time_series", params)
                    df = pd.DataFrame(j["values"])
                    df.index = pd.to_datetime(df["datetime"], utc=True)
                    frames.append(_clean(df))
                    break
                except Exception as e:
                    last = e
                    time.sleep(3 * (attempt + 1))
            else:
                if not frames:
                    raise RuntimeError(f"Twelve Data failed for {pair} {interval}: {last}")
                break
            got = len(frames[-1])
            want -= got
            if got < size or got == 0:
                break
            end = (frames[-1].index.min() - pd.Timedelta(seconds=secs)).strftime("%Y-%m-%d %H:%M:%S")
        df = pd.concat(frames).sort_index()
        df = df[~df.index.duplicated(keep="last")]
        return closed_only(df, interval, now)

    def price(self, pair: str) -> float:
        return float(self._get("price", {"symbol": self._sym(pair)})["price"])


class CsvProvider:
    """Reads data_cache/<PAIR>_H1.csv (columns: time,open,high,low,close; time in UTC)."""

    def __init__(self, folder: str = None):
        self.folder = folder or config.CACHE_DIR

    def history(self, pair: str, interval: str = "1h", days: int = 10_000, now=None) -> pd.DataFrame:
        tag = "H1" if interval == "1h" else "M15"
        df = pd.read_csv(os.path.join(self.folder, f"{pair}_{tag}.csv"), parse_dates=["time"], index_col="time")
        df.index = pd.to_datetime(df.index, utc=True)
        df = _clean(df)
        if days and len(df):
            df = df[df.index >= df.index[-1] - pd.Timedelta(days=days)]
        return closed_only(df, interval, now)


class SyntheticProvider:
    """Deterministic fake market: weekdays only, volatility by session, trending and ranging regimes.
    Used by the tests and the replay mode. NEVER use its results to judge a strategy."""

    BASE = {"EURUSD": 1.08, "GBPUSD": 1.27, "USDJPY": 150.0, "AUDUSD": 0.66, "USDCAD": 1.36,
            "USDCHF": 0.88, "NZDUSD": 0.61, "EURJPY": 162.0, "GBPJPY": 190.0, "EURGBP": 0.85}

    def __init__(self, days: int = 400, end: str = "2026-01-02 00:00", seed: int = 7):
        self.days, self.end, self.seed = days, pd.Timestamp(end, tz="UTC"), seed
        self._cache = {}

    def _h1(self, pair: str) -> pd.DataFrame:
        if pair in self._cache:
            return self._cache[pair]
        rng = np.random.default_rng(self.seed + sum(map(ord, pair)))
        idx = pd.date_range(end=self.end, periods=self.days * 24, freq="1h", tz="UTC")
        idx = idx[idx.dayofweek < 5]
        n = len(idx)
        pip = config.PAIRS[pair]["pip"]
        base = self.BASE[pair]
        hr = idx.hour.values
        sess = np.where((hr >= 7) & (hr < 17), 1.6, np.where((hr >= 17) & (hr < 21), 0.9, 0.55))
        vol = 9 * pip * sess                                 # ~ 9 pips/h in London/NY
        # regimes: blocks of 150-400 bars, drift +-, or none (range with mean reversion)
        drift = np.zeros(n)
        i = 0
        while i < n:
            L = int(rng.integers(150, 400))
            drift[i:i + L] = rng.choice([-1, 0, 0, 1]) * 0.18 * vol[i:i + L]
            i += L
        ret = drift + vol * rng.standard_normal(n)
        close = base + np.cumsum(ret)
        close = np.maximum(close, base * 0.5)
        open_ = np.r_[close[0], close[:-1]]
        wick = np.abs(rng.standard_normal((n, 2))) * 0.6 * vol[:, None]
        high = np.maximum(open_, close) + wick[:, 0]
        low = np.minimum(open_, close) - wick[:, 1]
        df = pd.DataFrame({"open": open_, "high": high, "low": low, "close": close}, index=idx)
        self._cache[pair] = df
        return df

    def history(self, pair: str, interval: str = "1h", days: int = 30, now=None) -> pd.DataFrame:
        h1 = self._h1(pair)
        now = now or h1.index[-1] + pd.Timedelta(hours=1)
        if interval == "1h":
            df = h1
        else:
            key = pair + "_m15"
            if key not in self._cache:
                self._cache[key] = self._m15(h1)
            df = self._cache[key]
        df = closed_only(df[df.index <= now], interval, now)
        if days:
            df = df[df.index >= now - pd.Timedelta(days=days)]
        return df

    @staticmethod
    def _m15(h1: pd.DataFrame) -> pd.DataFrame:
        """Split every H1 candle into four 15-minute candles along the path open -> first extreme -> second extreme -> close."""
        o, h, l, c = (h1[k].values for k in OHLC)
        up = c >= o
        p1, p2 = np.where(up, l, h), np.where(up, h, l)
        legs = [(o, p1), (p1, p2), (p2, c), (c, c)]
        parts = []
        for k, (a, b) in enumerate(legs):
            parts.append(pd.DataFrame({"open": a, "high": np.maximum(a, b), "low": np.minimum(a, b), "close": b},
                                      index=h1.index + pd.Timedelta(minutes=15 * k)))
        return pd.concat(parts).sort_index()


def get_provider(name: str):
    if name == "auto":      # Twelve Data when its key is set (what GitHub Actions has), else Yahoo
        name = "twelvedata" if os.environ.get("TWELVE_DATA_KEY") else "yahoo"
    return {"yahoo": YahooProvider, "csv": CsvProvider, "mock": SyntheticProvider, "twelvedata": TwelveDataProvider}[name]()
