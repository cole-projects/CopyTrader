# Paper Trading Guide

## Overview

Paper Trading simulates order execution without real money. Every signal that passes risk checks executes immediately in paper mode.

**Use for:** Testing strategy logic, tuning parameters, measuring latency before going live.

---

## How Paper Trading Works

### Execution Flow

```
Signal (Eligible) → Mock Order Creation → Simulate Fill → Create Position
                                              ↓
                                         95% fill rate
                                         Realistic slippage
                                         (0-2 cents)
```

### Order Fill Simulation

**Fill Rate:** 95% (5% orders fail to simulate real-world rejections)

**Slippage:** Random 0-2 cents
- **BUY orders:** Get slightly worse price (ask side)
- **SELL orders:** Get slightly better price (bid side)

**Example:**
```
Signal: BUY 100 contracts @ $0.75
  → Order created with limit $0.75
  → Simulated fill: $0.7512 (1.2¢ slippage)
  → Position created: 100 @ $0.7512
  → Cost: $75.12
```

### Position Lifecycle

1. **OPEN** → Signal executes
   - Position created with entry price
   - Quantity calculated: stake / entry price
   
2. **ACTIVE** → Can view, monitor
   - Current value = quantity × current price
   - Unrealized P&L = current value - entry cost
   
3. **CLOSED** → Manual close or source exit
   - Exit filled at current price
   - Realized P&L recorded
   - Move to history

---

## API Endpoints

### View Open Positions

```bash
curl http://localhost:8000/api/positions/
```

Response:
```json
{
  "count": 2,
  "positions": [
    {
      "id": "pos_abc123",
      "market": "trump-2024-win",
      "outcome": "Yes",
      "side": "BUY",
      "quantity": 133.33,
      "entry_price": 0.7512,
      "entry_cost": 100.16,
      "current_price": 0.74,
      "current_value": 98.66,
      "unrealized_pnl": -1.50,
      "opened_at": "2026-10-30T03:35:00Z"
    }
  ]
}
```

### View Position History (Closed)

```bash
curl http://localhost:8000/api/positions/history
```

### Get Position Details

```bash
curl http://localhost:8000/api/positions/{position_id}
```

### Close a Position

```bash
curl -X POST http://localhost:8000/api/positions/{position_id}/close \
  -H "Content-Type: application/json" \
  -d '{"current_price": 0.74}'
```

Response:
```json
{
  "status": "ok",
  "result": {
    "exit_price": 0.74,
    "exit_value": 98.66,
    "entry_cost": 100.16,
    "pnl": -1.50,
    "pnl_percent": -1.50
  }
}
```

### Get Portfolio Summary

```bash
curl http://localhost:8000/api/positions/summary/portfolio
```

Response:
```json
{
  "status": "ok",
  "summary": {
    "open_positions": 2,
    "closed_positions": 1,
    "total_trades_executed": 3,
    "total_cost_open": 150.00,
    "total_value_open": 148.50,
    "unrealized_pnl": -1.50,
    "unrealized_pnl_percent": -1.00,
    "realized_pnl": 5.25,
    "total_pnl": 3.75
  }
}
```

---

## Position State Diagram

```
         Signal Eligible
              ↓
        Order Created
              ↓
    Simulate Fill (95% success)
        ↙        ↘
   FILLED      REJECTED
      ↓             ↓
   Position      (Skipped)
   Created
      ↓
   OPEN (holding)
      ↓
  Manual Close OR Source Exit
      ↓
   CLOSED (in history)
      ↓
   P&L recorded
```

---

## Metrics Tracked

For each trade execution, we record:

| Metric | Purpose |
|--------|---------|
| `position_id` | Unique position identifier |
| `order_id` | Associated order request |
| `entry_price` | Fill price |
| `entry_cost_usd` | Quantity × entry price |
| `quantity` | Contracts held |
| `source_price` | Original trader's price |
| `slippage` | Cents difference (fill - source) |
| `fill_timestamp` | When fill occurred |
| `current_price` | Market price (updated as needed) |
| `current_value` | Quantity × current price |
| `pnl_usd` | Profit/loss in dollars |

---

## Example Workflow

### Step 1: Monitor Trades

Worker logs:
```
Worker heartbeat #5
Detected 3 trade(s); running risk checks...
  ✓ BUY 100 @ $0.75 (Yes) → trump-2024-win [ELIGIBLE]
    Position pos_abc... | Entry: $0.7512 | Cost: $75.12
  ✗ BUY 50 @ $0.65 (No) → SIGNAL_EXPIRED
  ✓ SELL 200 @ $0.85 (No) → tesla-stock-2024 [ELIGIBLE]
    Position pos_def... | Entry: $0.8504 | Cost: $170.08
```

### Step 2: Check Portfolio

```bash
curl http://localhost:8000/api/positions/summary/portfolio | jq .summary
```

Output:
```json
{
  "open_positions": 2,
  "total_cost_open": 245.20,
  "total_value_open": 245.00,
  "unrealized_pnl": -0.20,
  "realized_pnl": 0,
  "total_pnl": -0.20
}
```

### Step 3: View Details of One Position

```bash
curl http://localhost:8000/api/positions/pos_abc
```

### Step 4: Close When Ready

```bash
curl -X POST http://localhost:8000/api/positions/pos_abc/close \
  -d '{"current_price": 0.78}'
```

Worker logs exit:
```
Position pos_abc... closed | Exit: 100 @ $0.78 | P&L: $2.88 (3.8%)
```

---

## Testing Checklist

- [ ] Create market mapping
- [ ] Verify first signal executes (position created)
- [ ] Check position appears in API
- [ ] View portfolio summary
- [ ] Close one position via API
- [ ] Verify P&L calculation
- [ ] Check position in history
- [ ] Verify exposure cap blocks new signals
- [ ] Clear all positions for next test

---

## Limitations (Paper Mode)

- No fees (real Polymarket charges 2%)
- No slippage from market impact (large orders move price)
- No order book depth (can always execute full amount)
- Instant fills (real execution takes milliseconds to seconds)
- Deterministic fill rate (not real market dynamics)

**When ready for live:** Swap `PaperExecutor` with `PolymarketUSExecutor` to place real orders.

---

## See Also

- `docs/RISK_ENGINE.md` — Risk validation before execution
- `docs/MARKET_MATCHING.md` — Market mapping requirements
- `/api/positions/` — API documentation (visit http://localhost:8000/docs)
