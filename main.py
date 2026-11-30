"""
main.py - entry points.

  python main.py --once                       one live cycle (what GitHub Actions runs every 15 minutes), Yahoo data
  python main.py --once --mock                same with synthetic data (testing)
  python main.py --replay 10 --mock           replay the LIVE code over 10 simulated days, every 15 minutes (end-to-end test)
  python main.py --replay 20 --provider csv   replay on your own downloaded history (data_cache/)
"""
import argparse
import os
import shutil
import tempfile
import pandas as pd

import config
import data as datamod
import live


def replay(provider, days: int, pairs, quiet=False):
    """Run live.run_once every 15 minutes over the last `days` days of the provider's data, into a throw-away state dir."""
    tmp = tempfile.mkdtemp(prefix="fxreplay_")
    sp, jd = os.path.join(tmp, "state.json"), os.path.join(tmp, "journal")
    p0 = pairs[0]
    h1 = provider.history(p0, "1h", None) if isinstance(provider, datamod.SyntheticProvider) else provider.history(p0, "1h", days + 160)
    end = h1.index[-1] + pd.Timedelta(hours=1)
    t = end - pd.Timedelta(days=days)
    t = t.ceil("15min")
    sent = []
    notify = lambda text, silent=False: sent.append(text)
    res = None
    while t <= end:
        if t.dayofweek < 5 or (t.dayofweek == 6 and t.hour >= 22):
            res = live.run_once(provider, now=t, state_path=sp, notify=notify, journal_dir=jd, pairs=pairs,
                                get_commands=lambda o: (o, []), verbose=False)
        t += pd.Timedelta(minutes=15)
    kinds = {}
    for m in sent:
        k = m.split("\n")[0][:34]
        kinds[k] = kinds.get(k, 0) + 1
    print(f"Replay finished: {len(sent)} Telegram messages.")
    for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])[:12]:
        print(f"   {v:4d} x {k}")
    if res and res.get("account"):
        a = res["account"]
        print(f"Equity ${a.equity:,.2f} | closed real trades {len([p for p in a.closed if not p.shadow])} | open {len(a.real_open())}")
    print("State and journal written to", tmp)
    return tmp, sent, res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--replay", type=int, default=0, help="days to replay")
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--provider", default="auto", choices=["auto", "twelvedata", "yahoo", "csv", "mock"])
    ap.add_argument("--pairs", default="")
    ap.add_argument("--state", default=os.path.join(config.STATE_DIR, "state.json"))
    a = ap.parse_args(argv)
    prov = datamod.get_provider("mock" if a.mock else a.provider)
    pairs = [x.strip().upper() for x in a.pairs.split(",") if x.strip()] or list(config.TRADE_PAIRS)
    if a.replay:
        replay(prov, a.replay, pairs)
    elif a.once:
        r = live.run_once(prov, state_path=a.state, pairs=pairs)
        print({k: v for k, v in r.items() if k != "account"})
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
