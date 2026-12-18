"""Backtest: copy his buys at LO-HI, sell at EXIT (resting limit) or hold to settlement. Flat $4 and walk-forward half-Kelly."""
import json, sys, math, random, datetime as dt
from collections import defaultdict
FEE = 0.0695
def fee(p): return FEE * p * (1 - p)

def load(name, lo=0.38, hi=0.42):
    rows = [json.loads(l) for l in open(f"{name}.jsonl")]
    cache = json.load(open(f"{name}_trades.json"))
    buys = sorted((r for r in rows if r.get("type") == "TRADE" and r.get("side") == "BUY" and lo <= float(r["price"]) <= hi and r.get("token_id")), key=lambda r: r["timestamp"])
    first = {}
    for r in buys: first.setdefault(r["token_id"], r)
    return rows, cache, buys, list(first.values())

def gs(s):
    if not s: return None
    s = s.replace("Z", "+00:00").replace(" ", "T", 1)
    if s.endswith(("+00", "-00")): s += ":00"
    try: return dt.datetime.fromisoformat(s).timestamp()
    except ValueError: return None

def outcome(pos, info, exit_at, slip, exit_taker):
    """(return per $ staked, exited_at_target, won_at_settlement, exit_ts) or None if unresolved."""
    c = float(pos["price"]) + slip
    cost = c + fee(c)
    won = info.get("winner")
    if exit_at is not None:
        t = (info.get("first_at") or {}).get(str(exit_at))
        if t is not None:
            proceeds = exit_at - (fee(exit_at) if exit_taker else 0.0)
            return (proceeds - cost) / cost, True, None, t
    if won is None or not info.get("closed"): return None
    return ((1.0 if won else 0.0) - cost) / cost, False, won, info.get("last_ts") or pos["timestamp"]

def run(name, lo=0.38, hi=0.42, exit_at=0.60, slip=0.0, exit_taker=False, pregame_only=False, verbose=True, bank0=200.0, flat=4.0):
    rows, cache, buys, pos = load(name, lo, hi)
    trades = []
    for p in pos:
        info = cache.get(p["token_id"])
        if not info: continue
        g = gs(info.get("game_start"))
        pre = g is not None and p["timestamp"] < g
        if pregame_only and not pre: continue
        o = outcome(p, info, exit_at, slip, exit_taker)
        if o is None: continue
        r, hit, won, xt = o
        trades.append(dict(t=p["timestamp"], xt=xt, r=r, hit=hit, won=won, pre=pre, sport=(p.get("slug") or "?").split("-")[0], price=float(p["price"]), title=p.get("title")))
    n = len(trades)
    if not n: return None
    rs = [x["r"] for x in trades]
    pnl = flat * sum(rs); staked = flat * n
    # bootstrap the average return per $ (90%)
    random.seed(1)
    boots = sorted(sum(random.choice(rs) for _ in rs) / n for _ in range(2000))
    lo90, hi90 = boots[100], boots[1900]
    # flat $4 drawdown in exit order
    eq = 0; peak = 0; mdd = 0
    for x in sorted(trades, key=lambda x: x["xt"]):
        eq += flat * x["r"]; peak = max(peak, eq); mdd = min(mdd, eq - peak)
    # walk-forward half-Kelly: f chosen from trades that had already exited before this entry
    events = sorted([(x["t"], 0, i) for i, x in enumerate(trades)] + [(x["xt"], 1, i) for i, x in enumerate(trades)])
    bank = bank0; known = []; open_bets = {}; kpeak = bank0; kmdd = 0; kbets = 0
    def kelly(hist):
        if len(hist) < 50: return 0.0
        best, bf = -1e9, 0.0
        for k in range(0, 41):
            f = k / 100
            if any(1 + f * r <= 0 for r in hist): break
            g = sum(math.log(1 + f * r) for r in hist) / len(hist)
            if g > best: best, bf = g, f
        return bf / 2
    for ts, kind, i in events:
        if kind == 0:
            f = kelly(known)
            stake = f * bank
            if stake >= 1: open_bets[i] = stake; bank -= stake; kbets += 1
        else:
            known.append(trades[i]["r"])
            if i in open_bets:
                s = open_bets.pop(i); bank += s * (1 + trades[i]["r"])
                total = bank + sum(open_bets.values()); kpeak = max(kpeak, total); kmdd = min(kmdd, (total - kpeak) / kpeak)
    bank += sum(open_bets.values())
    res = dict(name=name, n=n, fills_in_band=len(buys), hit_rate=sum(x["hit"] for x in trades) / n,
               avg_price=sum(x["price"] for x in trades) / n, flat_pnl=pnl, roi=pnl / staked, ci=(lo90, hi90), flat_mdd=mdd,
               kelly_final=bank, kelly_bets=kbets, kelly_mdd=kmdd,
               first=dt.datetime.utcfromtimestamp(min(x["t"] for x in trades)).date(), last=dt.datetime.utcfromtimestamp(max(x["t"] for x in trades)).date(),
               pre_share=sum(x["pre"] for x in trades) / n, trades=trades)
    if verbose:
        print(f"{name:13} {res['first']}..{res['last']}  bets {n:5} (fills {len(buys)})  hit {exit_at} {res['hit_rate']:.1%}  "
              f"flat $4: {pnl:+9.2f} ROI {res['roi']:+.2%} [90%: {lo90:+.2%},{hi90:+.2%}] maxDD {mdd:.0f}  "
              f"half-Kelly $200 -> {bank:,.2f} ({kbets} bets, maxDD {kmdd:.0%})")
    return res

if __name__ == "__main__":
    import warnings; warnings.filterwarnings("ignore")
    for nm in sys.argv[1:]:
        run(nm)
