"""
account.py - paper account + the risk rules (the same object runs in the backtest and the live bot).

Rules enforced before any new (non-shadow) trade:
  risk per trade (halved in a drawdown), max open trades, max total open risk, max trades leaning the same way
  on one currency, daily and weekly loss limits, loss-streak pause, hard drawdown stop.
"""
import datetime as dt
from dataclasses import dataclass, field
import pandas as pd

import config
from trade import Position


def quote_to_usd(pair: str, rates: dict) -> float:
    """USD value of ONE unit of the pair's quote currency, from the latest prices in `rates` ({pair: last close})."""
    q = pair[3:]
    if q == "USD":
        return 1.0
    if q in ("JPY", "CAD", "CHF"):
        r = rates.get("USD" + q)
        return 1.0 / r if r else 0.0
    r = rates.get(q + "USD")
    return r if r else 0.0


def ccy_legs(pair: str, side: int) -> dict:
    return {pair[:3]: side, pair[3:]: -side}


@dataclass
class Account:
    equity: float = config.START_EQUITY
    peak: float = config.START_EQUITY
    start_equity: float = config.START_EQUITY
    day_key: str = ""
    day_start: float = config.START_EQUITY
    week_key: str = ""
    week_start: float = config.START_EQUITY
    loss_streak: int = 0
    paused_until: str = ""
    open: list = field(default_factory=list)       # list[Position] (shadow trades included, flagged)
    closed: list = field(default_factory=list)     # list[Position] recent history (kept short in live state)
    last_close: dict = field(default_factory=dict) # pair -> ISO time its last trade closed (cooldown)
    breakers: int = 0                              # how many times the drawdown circuit breaker tripped

    # --- time bookkeeping ---------------------------------------------------------------------------
    def roll(self, now: pd.Timestamp):
        dk, wk = now.strftime("%Y-%m-%d"), f"{now.isocalendar().year}-W{now.isocalendar().week:02d}"
        if dk != self.day_key:
            self.day_key, self.day_start = dk, self.equity
        if wk != self.week_key:
            self.week_key, self.week_start = wk, self.equity

    def drawdown_pct(self) -> float:
        return (1 - self.equity / self.peak) * 100 if self.peak else 0.0

    def risk_pct_now(self) -> float:
        k = config.RISK_SCALE_IN_DRAWDOWN if self.drawdown_pct() >= config.DD_SOFT_PCT else 1.0
        return config.RISK_PER_TRADE_PCT * k

    def real_open(self) -> list:
        return [p for p in self.open if not p.shadow]

    def open_risk_pct(self) -> float:
        return sum(p.risk_left_usd() for p in self.real_open()) / self.equity * 100

    # --- the gate ------------------------------------------------------------------------------------
    def can_open(self, pair: str, side: int, now: pd.Timestamp, shadow: bool = False):
        """(ok, reason). Shadow trades only need the pair to be free."""
        mine = [p for p in self.open if p.pair == pair and p.shadow == shadow]
        if mine:
            return False, "already in this pair"
        lc = self.last_close.get(pair)
        if lc and (now - pd.Timestamp(lc)) < pd.Timedelta(hours=config.COOLDOWN_BARS_AFTER_CLOSE):
            return False, "cooldown after the last trade on this pair"
        if shadow:
            return True, ""
        self.roll(now)
        if (self.equity / self.day_start - 1) * 100 <= -config.DAILY_LOSS_LIMIT_PCT:
            return False, "daily loss limit reached"
        if (self.equity / self.week_start - 1) * 100 <= -config.WEEKLY_LOSS_LIMIT_PCT:
            return False, "weekly loss limit reached"
        if self.paused_until and now < pd.Timestamp(self.paused_until):
            return False, "paused after a losing streak"
        ro = self.real_open()
        if len(ro) >= config.MAX_OPEN_TRADES:
            return False, "max open trades"
        if self.open_risk_pct() + self.risk_pct_now() > config.MAX_OPEN_RISK_PCT + 1e-9:
            return False, "total open risk limit"
        new = ccy_legs(pair, side)
        for ccy, sign in new.items():
            same = sum(1 for p in ro if ccy_legs(p.pair, p.side).get(ccy) == sign)
            if same >= config.MAX_SAME_CCY_DIRECTION:
                return False, f"already {config.MAX_SAME_CCY_DIRECTION} trades leaning the same way on {ccy}"
        return True, ""

    # --- bookkeeping -----------------------------------------------------------------------------------
    def apply_fills(self, pos: Position, fills: list, now: pd.Timestamp):
        """Book realised P&L of new fills (real trades only) and handle the close."""
        if not pos.shadow:
            self.equity = round(self.equity + sum(f.pnl for f in fills), 2)
            self.peak = max(self.peak, self.equity)
        if pos.status == "CLOSED":
            self.open = [p for p in self.open if p.id != pos.id]
            self.closed.append(pos)
            self.last_close[pos.pair] = str(pos.closed_at)
            if not pos.shadow:
                if pos.realized() < 0:
                    self.loss_streak += 1
                    if self.loss_streak >= config.LOSS_STREAK_PAUSE:
                        self.paused_until = str(now + pd.Timedelta(hours=config.LOSS_STREAK_PAUSE_HOURS))
                        self.loss_streak = 0
                elif pos.realized() > 0:
                    self.loss_streak = 0
        if not pos.shadow and self.drawdown_pct() >= config.DD_HARD_PCT:        # circuit breaker
            until = now + pd.Timedelta(hours=config.DD_PAUSE_HOURS)
            self.paused_until = str(max(until, pd.Timestamp(self.paused_until)) if self.paused_until else until)
            self.peak = self.equity
            self.breakers += 1

    def mark_to_market(self, prices: dict, rates: dict) -> float:
        """Equity including the open P&L of real trades."""
        eq = self.equity
        for p in self.real_open():
            if p.pair in prices:
                eq += p.open_pnl(prices[p.pair], quote_to_usd(p.pair, rates))
        return eq

    def to_dict(self) -> dict:
        d = {k: getattr(self, k) for k in ("equity", "peak", "start_equity", "day_key", "day_start", "week_key",
                                           "week_start", "loss_streak", "paused_until", "last_close", "breakers")}
        d["open"] = [p.to_dict() for p in self.open]
        d["closed"] = [p.to_dict() for p in self.closed[-60:]]
        return d

    @staticmethod
    def from_dict(d: dict) -> "Account":
        a = Account(**{k: v for k, v in d.items() if k not in ("open", "closed")})
        a.open = [Position.from_dict(x) for x in d.get("open", [])]
        a.closed = [Position.from_dict(x) for x in d.get("closed", [])]
        return a
