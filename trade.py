"""
trade.py - ONE trade manager used by both the backtest and the live paper trader.

Exit plan (per strategy, config.STRAT_PARAMS):
   entry -> stop at sl_atr x ATR            (R = that distance)
   TP1 at tp1_r x R : close tp1_frac of the position, stop moves to break-even
   remainder        : trails trail_atr x ATR behind the best price, final target tp2_r x R, time stop max_bars
Pessimistic bar rules: if one candle touches both the stop and a target, the STOP is assumed to come first.
Costs: buys fill at mid + half-spread (+ slippage), sells at mid - half-spread (stops also slip). Swap is ignored
(positions are closed before the weekend and held at most a few days).
"""
from dataclasses import dataclass, field, asdict
import config


@dataclass
class Fill:
    reason: str          # TP1 / TP2 / SL / BE / TRAIL / TIME / FRIDAY / MANUAL
    price: float
    units: float
    pnl: float           # USD, after costs
    at: str


@dataclass
class Position:
    id: str
    pair: str
    side: int                # +1 long, -1 short
    strat: str
    score: float
    opened_at: str
    entry: float             # fill price incl. costs
    entry_mid: float
    sl: float                # current stop (mid terms)
    sl_init: float
    tp1: float
    tp2: float
    units: float
    units_left: float
    risk_usd: float          # USD lost if the initial stop is hit
    atr: float
    hs: float                # half spread in price
    slip: float
    params: dict
    shadow: bool = False     # silent tracking: no account risk, journal only
    tp1_hit: bool = False
    best: float = 0.0        # best mid price since entry
    hours_held: float = 0.0
    mfe_r: float = 0.0
    mae_r: float = 0.0
    last_bar: str = ""       # last processed candle open time (live bot)
    fills: list = field(default_factory=list)
    status: str = "OPEN"
    reasons: list = field(default_factory=list)
    context: dict = field(default_factory=dict)
    alerted: bool = False
    closed_at: str = ""
    q2usd: float = 1.0        # USD value of one unit of the quote currency at entry (for money amounts in alerts)
    tp1_units: float = -1.0   # units sold at Target 1 (0 = single minimum lot: nothing is sold, the stop just moves to break-even); -1 = use tp1_frac

    # --- helpers -----------------------------------------------------------------------------------
    @property
    def r_price(self) -> float:
        return abs(self.entry_mid - self.sl_init)

    def realized(self) -> float:
        return sum(f.pnl for f in self.fills)

    def open_pnl(self, mid: float, q2usd: float) -> float:
        px = mid - self.side * self.hs
        return (px - self.entry) * self.side * self.units_left * q2usd

    def risk_left_usd(self) -> float:
        if self.tp1_hit:
            return 0.0
        return self.risk_usd * self.units_left / self.units

    def result_r(self) -> float:
        return self.realized() / self.risk_usd if self.risk_usd else 0.0

    def _fill(self, reason: str, mid: float, units: float, stop: bool, q2usd: float, at: str) -> Fill:
        px = mid - self.side * (self.hs + (self.slip if stop else 0.0))
        f = Fill(reason, round(px, 6), units, round((px - self.entry) * self.side * units * q2usd, 2), at)
        self.fills.append(f)
        self.units_left = round(self.units_left - units, 8)
        if self.units_left <= 1e-9:
            self.units_left, self.status, self.closed_at = 0.0, "CLOSED", at
        return f

    def close_now(self, reason: str, mid: float, q2usd: float, at: str) -> list:
        if self.status == "CLOSED":
            return []
        return [self._fill(reason, mid, self.units_left, False, q2usd, at)]

    # --- the bar loop ----------------------------------------------------------------------------
    def on_bar(self, at: str, o: float, h: float, l: float, c: float, q2usd: float, bar_hours: float = 1.0) -> list:
        """Advance the trade by one candle. Returns the fills it caused (possibly empty)."""
        if self.status == "CLOSED":
            return []
        s = self.side
        adverse, fav = (l, h) if s > 0 else (h, l)
        out = []
        self.hours_held += bar_hours
        # excursion statistics (in R)
        r = self.r_price or 1e-12
        self.mfe_r = max(self.mfe_r, s * (fav - self.entry_mid) / r)
        self.mae_r = max(self.mae_r, -s * (adverse - self.entry_mid) / r)

        # 1) stop first (pessimistic)
        if s * (adverse - self.sl) <= 0:
            px = o if s * (o - self.sl) <= 0 else self.sl            # gap through the stop fills at the open
            reason = "SL" if not self.tp1_hit else ("BE" if abs(self.sl - self.entry_mid) < 1e-9 else "TRAIL")
            out.append(self._fill(reason, px, self.units_left, True, q2usd, at))
            return out
        # 2) first target
        if not self.tp1_hit and s * (fav - self.tp1) >= 0:
            px = o if s * (o - self.tp1) >= 0 else self.tp1
            u = self.tp1_units if self.tp1_units >= 0 else round(self.units * self.params["tp1_frac"], 8)
            if u > 0:
                out.append(self._fill("TP1", px, u, False, q2usd, at))
            else:                                                    # a single minimum lot cannot be split: record the event only
                fl = Fill("TP1", round(px, 6), 0.0, 0.0, at)
                self.fills.append(fl)
                out.append(fl)
            self.tp1_hit = True
            self.sl = self.entry_mid                                 # break-even
            self.best = self.tp1 if s > 0 else self.tp1
        # 3) final target
        if self.tp1_hit and self.status == "OPEN" and s * (fav - self.tp2) >= 0:
            px = o if s * (o - self.tp2) >= 0 else self.tp2
            out.append(self._fill("TP2", px, self.units_left, False, q2usd, at))
            return out
        # 4) trail the stop (applies from the NEXT candle)
        if self.tp1_hit and self.status == "OPEN":
            self.best = fav if self.best == 0 else (max(self.best, fav) if s > 0 else min(self.best, fav))
            trail = self.best - s * self.params["trail_atr"] * self.atr
            if s * (trail - self.sl) > 0:
                self.sl = trail
        # 5) time stop
        if self.status == "OPEN" and self.hours_held >= self.params["max_bars"]:
            out.append(self._fill("TIME", c, self.units_left, False, q2usd, at))
        return out

    # --- persistence ----------------------------------------------------------------------------------
    def to_dict(self) -> dict:
        d = asdict(self)
        return d

    @staticmethod
    def from_dict(d: dict) -> "Position":
        d = dict(d)
        d["fills"] = [Fill(**x) for x in d.get("fills", [])]
        return Position(**d)


def make_position(pid, pair, side, strat, score, at, mid, atr, q2usd, equity, risk_pct, shadow=False,
                  reasons=None, context=None) -> Position:
    """Open a position at the (mid) price `mid`: applies spread + slippage and sizes it from the risk budget."""
    cfg, params = config.PAIRS[pair], config.STRAT_PARAMS[strat]
    pip = cfg["pip"]
    hs, slip = cfg["spread_pips"] * pip / 2, config.SLIPPAGE_PIPS * pip
    entry = mid + side * (hs + slip)
    r_price = params["sl_atr"] * atr
    sl = mid - side * r_price
    dist = abs(entry - sl) + hs                                # stop distance incl. the cost of exiting
    risk_usd = equity * risk_pct / 100.0
    units = risk_usd / (dist * q2usd) if dist > 0 and q2usd > 0 else 0.0
    step = getattr(config, "UNIT_STEP", 0)
    if step and units > 0:
        units = (units // step) * step
        if units < step:                                   # below the smallest lot: take it only if not much over budget
            units = step if step * dist * q2usd <= config.MAX_OVERRISK_AT_MIN_LOT * risk_usd else 0.0
        risk_usd = units * dist * q2usd                    # the REAL risk of the rounded size
    tp1_units = -1.0
    if step:                                                       # exits must be placeable at the broker's lot step
        if units >= 2 * step:
            tp1_units = max(step, (units * params["tp1_frac"] // step) * step)
        else:
            tp1_units = 0.0
    return Position(
        tp1_units=tp1_units, q2usd=q2usd, id=pid, pair=pair, side=side, strat=strat, score=round(float(score), 1), opened_at=at,
        entry=entry, entry_mid=mid, sl=sl, sl_init=sl,
        tp1=mid + side * params["tp1_r"] * r_price, tp2=mid + side * params["tp2_r"] * r_price,
        units=units, units_left=units, risk_usd=risk_usd, atr=atr, hs=hs, slip=slip, params=dict(params),
        shadow=shadow, best=mid, reasons=reasons or [], context=context or {})
