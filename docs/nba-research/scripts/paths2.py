"""Per (market, outcome) he bought at LO-HI: highest traded price for that outcome after his entry
(from every trade in the market, both sides), the time it first reached each exit level, and the winner."""
import json, sys, os, asyncio, httpx
name = sys.argv[1]; LO, HI = float(os.getenv("LO", 0.30)), float(os.getenv("HI", 0.50))
LEVELS = [0.50, 0.55, 0.60, 0.65, 0.70]
rows = [json.loads(l) for l in open(f"{name}.jsonl")]
buys = sorted((r for r in rows if r.get("type") == "TRADE" and r.get("side") == "BUY" and LO <= float(r.get("price") or 0) <= HI and r.get("token_id")), key=lambda r: r["timestamp"])
first = {}
for r in buys: first.setdefault(r["token_id"], r)
cache_f = f"{name}_trades.json"
cache = json.load(open(cache_f)) if os.path.exists(cache_f) else {}
todo = [r for tok, r in first.items() if tok not in cache]
print(name, "buys", len(buys), "positions", len(first), "to fetch", len(todo), flush=True)
sem = asyncio.Semaphore(int(os.getenv("CONC", 6)))
async def get(c, url, params):
    for attempt in range(6):
        try:
            r = await c.get(url, params=params)
            if r.status_code == 429 or r.status_code >= 500: raise RuntimeError(r.status_code)
            return r
        except Exception:
            await asyncio.sleep(1.5 * (attempt + 1))
    return None
async def one(c, pos):
    async with sem:
        t0, out, cur, pages = pos["timestamp"], [], None, 0
        while True:
            p = {"condition_id": pos["condition_id"], "limit": 500}
            if cur: p["cursor"] = cur
            r = await get(c, "https://data-api.polymarket.com/v2/trades", p)
            if r is None or r.status_code != 200: return
            j = r.json(); data = j.get("data", []); pages += 1
            for x in data:
                if x["timestamp"] < t0: continue
                px = float(x["price"])
                mine = x.get("token_id") == pos["token_id"] if x.get("token_id") else x.get("outcome") == pos["outcome"]
                out.append((x["timestamp"], px if mine else 1 - px))
            pg = j.get("pagination", {}); cur = pg.get("next_cursor")
            if not data or data[-1]["timestamp"] < t0 or not (pg.get("has_more") and cur) or pages > 400: break
        m = await get(c, f"https://clob.polymarket.com/markets/{pos['condition_id']}", None)
        mk = m.json() if m is not None and m.status_code == 200 else {}
        out.sort()
        first_at = {str(L): next((t for t, px in out if px >= L - 1e-9), None) for L in LEVELS}
        cache[pos["token_id"]] = {"n_after": len(out), "max_after": max((px for t, px in out), default=None), "first_at": first_at,
                                  "last_ts": out[-1][0] if out else None, "pages": pages,
                                  "winner": next((tk.get("winner") for tk in mk.get("tokens", []) if str(tk.get("token_id")) == pos["token_id"]), None),
                                  "closed": mk.get("closed"), "game_start": mk.get("game_start_time")}
async def main():
    async with httpx.AsyncClient(timeout=40, headers={"User-Agent": "research-client"}) as c:
        for i in range(0, len(todo), 200):
            await asyncio.gather(*(one(c, r) for r in todo[i:i + 200]))
            json.dump(cache, open(cache_f, "w")); print(name, "fetched", min(i + 200, len(todo)), "/", len(todo), flush=True)
asyncio.run(main())
