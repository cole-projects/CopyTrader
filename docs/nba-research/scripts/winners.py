"""Winner + game start for every NBA/NFL market BreakTheBank bought (for the adaptive win-rate model)."""
import json, os, asyncio, httpx
rows = (json.loads(l) for l in open("BreakTheBank.jsonl"))
conds = {}
for r in rows:
    if r.get("type") == "TRADE" and r.get("side") == "BUY" and (r.get("slug") or "").split("-")[0] in ("nba", "nfl"):
        conds.setdefault(r["condition_id"], r["slug"])
f = "BreakTheBank_markets.json"
cache = json.load(open(f)) if os.path.exists(f) else {}
todo = [c for c in conds if c not in cache]
print("markets", len(conds), "to fetch", len(todo), flush=True)
sem = asyncio.Semaphore(10)
async def one(c, cid):
    async with sem:
        for a in range(5):
            try:
                r = await c.get(f"https://clob.polymarket.com/markets/{cid}")
                if r.status_code == 429 or r.status_code >= 500: raise RuntimeError
                m = r.json() if r.status_code == 200 else {}
                cache[cid] = {"closed": m.get("closed"), "game_start": m.get("game_start_time"),
                              "tokens": {str(t.get("token_id")): t.get("winner") for t in m.get("tokens", [])}}
                return
            except Exception:
                await asyncio.sleep(1.5 * (a + 1))
async def main():
    async with httpx.AsyncClient(timeout=30) as c:
        await asyncio.gather(*(one(c, x) for x in todo))
    json.dump(cache, open(f, "w")); print("done", len(cache))
asyncio.run(main())
