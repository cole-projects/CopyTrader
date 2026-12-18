"""Download a wallet's full public activity (all pages) to JSONL. Read-only."""
import json, sys, time, httpx
wallet, name = sys.argv[1], sys.argv[2]
out = open(f"{name}.jsonl", "w")
cursor, n, pages = None, 0, 0
with httpx.Client(headers={"User-Agent": "research-client"}, timeout=30) as c:
    while True:
        params = {"user": wallet, "limit": 500}
        if cursor: params["cursor"] = cursor
        for attempt in range(6):
            try:
                r = c.get("https://data-api.polymarket.com/v2/activity", params=params); r.raise_for_status(); break
            except Exception as e:
                time.sleep(2 * (attempt + 1))
        else:
            print("gave up", file=sys.stderr); break
        p = r.json(); rows = p.get("data") or p.get("activities") or (p if isinstance(p, list) else [])
        for row in rows: out.write(json.dumps(row) + "\n")
        n += len(rows); pages += 1
        pag = p.get("pagination") or {}
        cursor = pag.get("next_cursor")
        if pages % 20 == 0: print(name, pages, n, rows[-1].get("timestamp") if rows else None, flush=True)
        if not (pag.get("has_more") and cursor): break
print(name, "DONE pages", pages, "rows", n, flush=True)
