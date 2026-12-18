"""BreakTheBank only. Same sizing the live bot used for him (backup of Nov 24 settings):
stake = 0.25 x full Kelly x $70 bankroll, full Kelly = (p - price)/(1 - price),
p = his adaptive NBA/NFL win rate (Beta-Binomial, NBA prior 271 games @ 42.1%, NFL 283 @ 53.4%, +1 per resolved bet),
only NBA/NFL, skip when p <= price, $70 max open. New: entries only 38-42c, stake clamped to $2-$7, sell at 60c."""
import json, datetime as dt, random
from collections import defaultdict
import sim
FEE = sim.fee
mk = json.load(open("BreakTheBank_markets.json"))
paths = json.load(open("BreakTheBank_trades.json"))
rows = [json.loads(l) for l in open("BreakTheBank.jsonl")]
buys = sorted((r for r in rows if r.get("type") == "TRADE" and r.get("side") == "BUY" and r["slug"].split("-")[0] in ("nba", "nfl")), key=lambda r: r["timestamp"])

# adaptive model observations: one per (market outcome) he bought, known ~4h after tip-off
obs = []
seen = set()
for r in buys:
    k = r["token_id"]
    if k in seen: continue
    seen.add(k)
    m = mk.get(r["condition_id"]) or {}
    w = (m.get("tokens") or {}).get(k)
    g = sim.gs(m.get("game_start"))
    if w is None or g is None or not m.get("closed"): continue
    obs.append((g + 4 * 3600, r["slug"].split("-")[0], 1.0 if w else 0.0))
obs.sort()
PRIOR = {"nba": (114.091, 156.909), "nfl": (151.122, 131.878)}

def p_at(ts, sport):
    a, b = PRIOR[sport]
    for t, s, y in obs:
        if t > ts: break
        if s == sport: a += y; b += 1 - y
    return a / (a + b)

def run(lo=0.38, hi=0.42, exit_at=0.60, clamp=(2.0, 7.0), slip=0.0, sizing="kelly", cap=70.0, bankroll=70.0, frac=0.25):
    entries = {}
    for r in buys:
        if lo <= float(r["price"]) <= hi: entries.setdefault(r["token_id"], r)
    bets, skipped = [], defaultdict(int)
    open_ = []  # (exit_ts, stake)
    for r in sorted(entries.values(), key=lambda r: r["timestamp"]):
        info = paths.get(r["token_id"])
        if not info: skipped["no price data"] += 1; continue
        o = sim.outcome(r, info, exit_at, slip, False)
        if o is None: skipped["not settled"] += 1; continue
        ret, hit, won, xt = o
        sport = r["slug"].split("-")[0]
        price = float(r["price"]) + slip
        p = p_at(r["timestamp"], sport)
        if sizing == "kelly":
            full = (p - price) / (1 - price) if p > price else 0.0
            stake = frac * full * bankroll
            if stake <= 0: skipped["Kelly: no edge"] += 1; continue
            if clamp: stake = min(clamp[1], max(clamp[0], stake))
        else:
            stake = sizing
        open_ = [(x, s) for x, s in open_ if x > r["timestamp"]]
        if sum(s for _, s in open_) + stake > cap: skipped["$70 cap full"] += 1; continue
        open_.append((xt, stake))
        bets.append(dict(t=r["timestamp"], xt=xt, sport=sport, price=float(r["price"]), p=p, stake=stake, pnl=stake * ret, hit=hit, won=won, title=r["title"]))
    return bets, skipped

def report(label, bets, skipped):
    n = len(bets)
    if not n: print(f"{label}: no bets", dict(skipped)); return
    st = sum(b["stake"] for b in bets); pnl = sum(b["pnl"] for b in bets)
    random.seed(7); rr = [b["pnl"] for b in bets]
    boots = sorted(sum(random.choice(rr) for _ in rr) for _ in range(3000))
    eq = pk = dd = 0
    for b in sorted(bets, key=lambda b: b["xt"]): eq += b["pnl"]; pk = max(pk, eq); dd = min(dd, eq - pk)
    sp = defaultdict(lambda: [0, 0.0, 0.0])
    for b in bets: sp[b["sport"]][0] += 1; sp[b["sport"]][1] += b["pnl"]; sp[b["sport"]][2] += b["stake"]
    print(f"{label:44} bets {n:3} | staked ${st:7.2f} (avg ${st/n:.2f}) | P&L {pnl:+8.2f} ({pnl/st:+6.1%}) | 90% range {boots[150]:+.0f} to {boots[2850]:+.0f} | worst dip {dd:.0f} | "
          + " ".join(f"{k.upper()} {v[0]} bets {v[1]:+.2f}" for k, v in sorted(sp.items())) + f" | skipped {dict(skipped)}")
    return bets

if __name__ == "__main__":
    print("adaptive win rate now: NBA", round(p_at(2e9, "nba"), 3), "NFL", round(p_at(2e9, "nfl"), 3), f"({len(obs)} resolved NBA/NFL bets)")
    main = report("Kelly $2-$7, sell at 60c (your strategy)", *run())
    report("  same, but pay 1c more to get in", *run(slip=0.01))
    report("Kelly $2-$7, hold to the end", *run(exit_at=None))
    report("Kelly with no $2/$7 limits, sell at 60c", *run(clamp=None))
    report("Flat $4, sell at 60c (same filter)", *run(sizing=4.0))
    print("\nEvery bet (your strategy):")
    for b in main:
        print(f"  {dt.datetime.utcfromtimestamp(b['t']):%Y-%m-%d} {b['sport'].upper()} {b['title'][:34]:34} at {b['price']*100:4.1f}c  p={b['p']:.3f}  stake ${b['stake']:.2f}  "
              + ("sold at 60c" if b['hit'] else ("won at end" if b['won'] else "lost")) + f"  {b['pnl']:+.2f}")
