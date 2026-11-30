"""indicators.py - plain pandas indicators (no TA-Lib)."""
import numpy as np
import pandas as pd


def ema(s: pd.Series, span: int) -> pd.Series:
    return s.ewm(span=span, adjust=False).mean()


def rsi(s: pd.Series, period: int = 14) -> pd.Series:
    d = s.diff()
    up, dn = d.clip(lower=0), -d.clip(upper=0)
    ag = up.ewm(alpha=1 / period, adjust=False).mean()
    al = dn.ewm(alpha=1 / period, adjust=False).mean()
    rs = ag / al.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50)


def true_range(h, l, c) -> pd.Series:
    pc = c.shift(1)
    return pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)


def atr(h, l, c, period: int = 14) -> pd.Series:
    return true_range(h, l, c).ewm(alpha=1 / period, adjust=False).mean()


def adx(h, l, c, period: int = 14) -> pd.Series:
    """Wilder's ADX: trend STRENGTH (not direction). Below ~20 = ranging, above ~25 = trending."""
    up, dn = h.diff(), -l.diff()
    plus = np.where((up > dn) & (up > 0), up, 0.0)
    minus = np.where((dn > up) & (dn > 0), dn, 0.0)
    a = 1 / period
    tr = true_range(h, l, c).ewm(alpha=a, adjust=False).mean()
    pdi = 100 * pd.Series(plus, index=h.index).ewm(alpha=a, adjust=False).mean() / tr
    mdi = 100 * pd.Series(minus, index=h.index).ewm(alpha=a, adjust=False).mean() / tr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=a, adjust=False).mean().fillna(0)
