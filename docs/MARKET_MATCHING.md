# Market Matching Guide

## Overview

Market matching is the process of finding equivalent markets on Polymarket US that correspond to source trades detected on the international Polymarket.

**Critical constraint**: The two platforms are **completely separate**. Same event titles don't guarantee equivalent markets. We use a **curated mapping approach**.

---

## How It Works

### 1. Source Trade Detected

Worker detects: "BUY 100 @ 0.75 (Yes) on market 0xabc123..."

```
International Market ID: 0xabc123...
Outcome: Yes
```

### 2. Check Mapping Database

```python
mapping = db.query(MarketMapping).filter_by(
    international_market_id="0xabc123",
    outcome="Yes",
    is_verified=True
).first()
```

### 3. Match Found (or Not)

**If verified mapping exists:**
```
✓ Found US equivalent: "trump-2024-win"
→ Next step: Risk checks, then order execution
```

**If no mapping:**
```
✗ No verified US mapping
→ Skip signal (reason: NO_MARKET_MATCH)
```

---

## Creating Market Mappings

### Prerequisites

Know:
- International market ID (from source trade)
- International market title & outcome
- Corresponding US market slug
- US market title & outcomes

### Via API (Recommended)

**Add a new mapping:**
```bash
curl -X POST http://localhost:8000/api/markets/mappings \
  -H "Content-Type: application/json" \
  -d '{
    "international_market_id": "0xabc123...",
    "us_market_id": "trump-2024-win",
    "event_name": "Will Trump Win 2024?",
    "outcome": "Yes",
    "verification_notes": "Title, outcome, settlement rules match exactly"
  }'
```

**Check a mapping:**
```bash
curl http://localhost:8000/api/markets/mappings/0xabc123.../Yes
```

**List all mappings:**
```bash
curl http://localhost:8000/api/markets/mappings
```

### Via Script

```bash
python3 scripts/add_market_mappings.py
```

Edit `EXAMPLE_MAPPINGS` in the script with real market data, then run.

---

## Verification Checklist

Before marking a mapping `is_verified=true`, confirm:

- [ ] **Event name** — Exact match or very similar (e.g., both ask "Will Trump win 2024?")
- [ ] **Outcome** — Identical (both have "Yes", "No", or other outcomes)
- [ ] **Settlement rules** — Exact match (same resolution source, timeline, etc.)
- [ ] **Market liquidity** — US market has enough order book depth for $3–$5 orders
- [ ] **Prices** — Reasonable (not wildly divergent, suggests same market)

---

## Database Schema

```sql
CREATE TABLE market_mappings (
    international_market_id VARCHAR(255) PRIMARY KEY,
    us_market_id VARCHAR(255),
    event_name VARCHAR(500),
    outcome VARCHAR(255),
    is_verified BOOLEAN DEFAULT FALSE,
    verification_notes VARCHAR(1000),
    created_at TIMESTAMP,
    updated_at TIMESTAMP
);
```

**Key fields:**
- `international_market_id` — Polymarket International market ID
- `us_market_id` — Polymarket US market slug
- `outcome` — "Yes", "No", or other outcome text
- `is_verified` — Only verified mappings are used by the matcher
- `verification_notes` — Why this mapping is safe to copy

---

## Matching Strategy

### Conservative (Recommended for MVP)

1. Only copy if **verified mapping exists**
2. Skip ambiguous or unknown markets
3. Manual review before adding new mappings
4. Log all skipped signals with reason: `NO_MARKET_MATCH`

### Auto-Detection (Future)

Future enhancement: Fuzzy matching of titles + outcomes to suggest candidates (requires manual verification before use).

---

## Example: Adding a Real Mapping

**Scenario:** You see a BUY signal on international Polymarket for "Will Trump win 2024?", outcome "Yes".

**Steps:**

1. **Get source trade details from worker logs:**
   ```
   BUY 100 @ 0.73 (Yes) [market_id: 0x123abc...]
   ```

2. **Find equivalent on Polymarket US:**
   - Search US site for "trump 2024"
   - Find market "will-trump-win-2024" with outcomes [Yes, No]
   - Verify settlement rules match

3. **Create mapping via API:**
   ```bash
   curl -X POST http://localhost:8000/api/markets/mappings \
     -H "Content-Type: application/json" \
     -d '{
       "international_market_id": "0x123abc...",
       "us_market_id": "will-trump-win-2024",
       "event_name": "Will Trump Win 2024?",
       "outcome": "Yes",
       "verification_notes": "Title & outcomes identical; settlement rules match; liquidity sufficient for $3 trades"
     }'
   ```

4. **Next source trade on this market will copy automatically.**

---

## Troubleshooting

**Worker logs "No verified US mapping" for every trade:**
- You haven't created any mappings yet. Start by manually adding a few.

**Trade skipped with reason NO_MARKET_MATCH:**
- Mapping doesn't exist in database, OR exists but `is_verified=false`.
- Create or verify the mapping, then re-run.

**"Mapping created" but trades still skip:**
- Check `is_verified` is `true` in database.
- Check international_market_id & outcome match exactly.

---

## See Also

- `docs/API_FEASIBILITY.md` — Polymarket API capabilities & constraints
- `/api/markets/mappings` — API documentation (visit http://localhost:8000/docs)
