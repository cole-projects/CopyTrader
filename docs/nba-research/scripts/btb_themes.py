"""What separates BreakTheBank's profitable NBA/NFL bets from the losing ones? One row per outcome he bought."""
import json, statistics, random, datetime as dt
from collections import defaultdict
import sim
FEE = sim.fee
mk = json.load(open("BreakTheBank_markets.json"))
rows = [json.loads(l) for l in open("BreakTheBank.jsonl")]
tr = [r for r in rows if r.get("type") == "TRADE" and r["slug"].split("-")[0] in ("nba", "nfl")]
by = defaultdict(list)
for r in tr: by[r["token_id"]].append(r)
bought_tokens_by_market = defaultdict(set)
for r in tr:
    if r["side"] == "BUY": bought_tokens_by_market[r["condition_id"]].add(r["token_id"])
pos = []
for tok, rs in by.items():
    rs.sort(key=lambda r: r["timestamp"])
    b = [r for r in rs if r["side"] == "BUY"]
    if not b: continue
    m = mk.get(b[0]["condition_id"]) or {}
    w = (m.get("tokens") or {}).get(tok); g = sim.gs(m.get("game_start"))
    if w is None or g is None or not m.get("closed"): continue
    first = b[0]; p0 = float(first["price"])
    shares = sum(float(r["size"]) for r in b); usd = sum(float(r["usdc_size"] or float(r["size"]) * float(r["price"])) for r in b)
    sells = [r for r in rs if r["side"] == "SELL" and r["timestamp"] < g + 6 * 3600]
    sold = sum(float(r["size"]) for r in sells)
    title = first["title"]; slug = first["slug"]
    kind = "spread" if title.startswith("Spread") else "total" if "O/U" in title else "moneyline"
    mins = (g - first["timestamp"]) / 60
    y = 1.0 if w else 0.0
    pos.append(dict(
        sport=slug.split("-")[0], kind=kind, price=p0, avg=usd / shares if shares else p0, usd=usd, fills=len(b),
        mins_before=mins, pregame=mins > 0, won=y,
        r=(y - p0 - FEE(p0)) / (p0 + FEE(p0)),  # copy his first buy, hold to the end, $ per $ staked
        sold_share=min(1, sold / shares) if shares else 0, both_sides=len(bought_tokens_by_market[first["condition_id"]]) > 1,
        added_later=len(b) > 1 and (b[-1]["timestamp"] - first["timestamp"]) > 300,
        weekday=dt.datetime.utcfromtimestamp(g - 5 * 3600).strftime("%a"), month=dt.datetime.utcfromtimestamp(g).month,
        hour_et=dt.datetime.utcfromtimestamp(first["timestamp"] - 5 * 3600).hour, t=first["timestamp"], title=title))
pos.sort(key=lambda x: x["t"])
med_usd = statistics.median(x["usd"] for x in pos)
for x in pos: x["big"] = x["usd"] >= 2 * med_usd
half = pos[len(pos) // 2]["t"]
def summ(xs):
    if len(xs) < 8: return None
    rs = [x["r"] for x in xs]; m = sum(rs) / len(rs)
    random.seed(3); bs = sorted(sum(random.choice(rs) for _ in rs) / len(rs) for _ in range(1500))
    return len(xs), sum(x["won"] for x in xs) / len(xs), sum(x["price"] for x in xs) / len(xs), m, bs[75], bs[1425]
def show(label, groups):
    print(f"\n{label}")
    for name, xs in groups:
        s = summ(xs); e = summ([x for x in xs if x["t"] < half]); l = summ([x for x in xs if x["t"] >= half])
        if not s: continue
        n, wr, ap, m, lo, hi = s
        flag = "  <-- holds up" if lo > 0 else ("  <-- clearly bad" if hi < 0 else "")
        print(f"  {name:34} {n:4} bets  won {wr:4.0%} at avg {ap*100:4.1f}c  return {m:+6.1%}  (90%: {lo:+.0%} to {hi:+.0%})  "
              f"earlier {e[3] if e else float('nan'):+.0%} / later {l[3] if l else float('nan'):+.0%}{flag}")
print(f"{len(pos)} resolved NBA/NFL bets, {dt.datetime.utcfromtimestamp(pos[0]['t']).date()} to {dt.datetime.utcfromtimestamp(pos[-1]['t']).date()}; median stake ${med_usd:.0f}")
show("ALL", [("everything", pos)])
show("Sport", [(s.upper(), [x for x in pos if x["sport"] == s]) for s in ("nba", "nfl")])
show("Bet type", [(k, [x for x in pos if x["kind"] == k]) for k in ("moneyline", "spread", "total")])
show("Sport x bet type", [(f"{s.upper()} {k}", [x for x in pos if x["sport"] == s and x["kind"] == k]) for s in ("nba", "nfl") for k in ("moneyline", "spread", "total")])
bands = [(0, .2), (.2, .3), (.3, .38), (.38, .43), (.43, .5), (.5, .6), (.6, .7), (.7, .8), (.8, 1)]
show("Price he paid", [(f"{a*100:.0f}-{b*100:.0f}c", [x for x in pos if a <= x["price"] < b]) for a, b in bands])
show("Timing", [("in-game (after tip-off)", [x for x in pos if not x["pregame"]]), ("0-30 min before", [x for x in pos if 0 < x["mins_before"] <= 30]),
                ("30 min-3 h before", [x for x in pos if 30 < x["mins_before"] <= 180]), ("3-24 h before", [x for x in pos if 180 < x["mins_before"] <= 1440]),
                ("1+ day before", [x for x in pos if x["mins_before"] > 1440])])
show("His conviction", [("small (under 2x his median $)", [x for x in pos if not x["big"]]), ("big (2x+ his median $)", [x for x in pos if x["big"]]),
                        ("one fill", [x for x in pos if x["fills"] == 1]), ("many fills", [x for x in pos if x["fills"] >= 5]),
                        ("added more 5+ min later", [x for x in pos if x["added_later"]])])
show("What he did after", [("held to the end", [x for x in pos if x["sold_share"] < 0.1]), ("sold most before the end", [x for x in pos if x["sold_share"] >= 0.5]),
                           ("bought both sides of the market", [x for x in pos if x["both_sides"]]), ("one side only", [x for x in pos if not x["both_sides"]])])
show("Favorite vs underdog", [("underdog (under 50c)", [x for x in pos if x["price"] < .5]), ("favorite (50c+)", [x for x in pos if x["price"] >= .5])])
json.dump(pos, open("btb_positions.json", "w"))
