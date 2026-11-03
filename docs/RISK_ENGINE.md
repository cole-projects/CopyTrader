# Risk Engine Guide

## Overview

The Risk Engine is the gatekeeper between signal detection and order execution. It validates that each signal meets risk constraints before proceeding to the executor.

**Pipeline:** Source Trade → Market Matching → **Risk Checks** → Order Execution

---

## Risk Checks

### 1. Signal Expiration (Time Gate)

**Rule:** Skip if source trade is older than `max_signal_age_seconds` (default: 120 sec)

**Why:** Old signals may be stale; original trader may have exited

**Example:**
```
Source trade timestamp: 14:00:05 UTC
Detection time: 14:00:08 UTC
Age: 3 seconds ✓ PASS

Source trade timestamp: 13:59:00 UTC
Detection time: 14:01:05 UTC
Age: 125 seconds ✗ FAIL (> 120 sec max)
Reason code: SIGNAL_EXPIRED
```

---

### 2. Price Tolerance (Price Gate)

**Rule:** Current US market price must be within `max_price_difference_cents` of source price (default: 2¢)

**Why:** Large price divergence suggests different market or stale prices

**Example:**
```
Source price: $0.75
Max tolerance: 2¢
Current US price: $0.76 ✓ PASS (1¢ difference)
Current US price: $0.78 ✗ FAIL (3¢ difference)
Reason code: PRICE_TOLERANCE
```

**Note:** Checks actual executable price (ask side for buys, bid for sells), not just last trade.

---

### 3. Order Minimum (Size Gate)

**Rule:** Fixed stake ($3 default) must meet market minimum trade quantity

**Why:** Can't execute if order size is too small

**Example:**
```
Fixed stake: $3.00
Current US price: $0.50
Min trade qty on market: 10 contracts
Min cost: 10 × $0.50 = $5.00
$5.00 > $3.00 ✗ FAIL
Reason code: ORDER_MINIMUM_NOT_MET
```

---

### 4. Global Exposure Cap (Exposure Gate)

**Rule:** Total open exposure (positions + pending orders) must stay under `max_open_exposure_usd` (default: $15)

**Why:** Limits risk; prevents over-leveraging

**Calculation:**
```
Exposure = (open position costs) + (pending order reservations)

Example:
  Position 1: $3.00 (open)
  Position 2: $5.00 (open)
  Pending order: $3.00 (reserved)
  Total exposure: $11.00

  Max allowed: $15.00
  Remaining capacity: $4.00

  New signal requires: $3.00
  $3.00 <= $4.00 ✓ PASS
```

---

### 5. Duplicate Position Check

**Rule:** Only one open position per trader/market/outcome combination

**Why:** Prevents accidental doubling down while position is open

**Example:**
```
Signal 1: BUY Trump YES → Position opened
Signal 2: BUY Trump YES (same market/outcome) → SKIP
Reason code: POSITION_ALREADY_OPEN

After position closes:
Signal 3: BUY Trump YES (same market) → Can execute again
```

---

## Configuration

All risk parameters are stored in `strategy_settings` table and configurable via API:

| Setting | Default | Range | API Endpoint |
|---------|---------|-------|--------------|
| `fixed_stake_usd` | $3.00 | $0.01–$100 | `/api/diagnostics/strategy-settings` |
| `max_open_exposure_usd` | $15.00 | $1–$1000 | PUT to update |
| `max_price_difference_cents` | 2¢ | 0–10¢ | |
| `max_signal_age_seconds` | 120 | 15–600 | |

---

## API Endpoints

### Get Current Settings
```bash
curl http://localhost:8000/api/diagnostics/strategy-settings
```

Response:
```json
{
  "status": "ok",
  "settings": {
    "fixed_stake_usd": 3.0,
    "max_open_exposure_usd": 15.0,
    "max_price_difference_cents": 2.0,
    "max_signal_age_seconds": 120,
    "paper_mode": true,
    "live_trading_enabled": false,
    "automation_paused": false
  }
}
```

### Update Settings
```bash
curl -X PUT http://localhost:8000/api/diagnostics/strategy-settings \
  -H "Content-Type: application/json" \
  -d '{
    "fixed_stake_usd": 5.0,
    "max_price_difference_cents": 1.0
  }'
```

### View Risk Decisions
```bash
curl http://localhost:8000/api/diagnostics/risk-decisions
```

### View Skipped Signals by Reason
```bash
curl http://localhost:8000/api/diagnostics/risk-decisions/skipped
curl http://localhost:8000/api/diagnostics/risk-decisions/SIGNAL_EXPIRED
curl http://localhost:8000/api/diagnostics/risk-decisions/PRICE_TOLERANCE
```

### Check Current Exposure
```bash
curl http://localhost:8000/api/diagnostics/exposure
```

Response:
```json
{
  "total_exposure": 8.5,
  "positions_value": 6.0,
  "position_count": 2,
  "reserved_in_orders": 2.5,
  "pending_order_count": 1,
  "max_allowed": 15.0,
  "remaining_capacity": 6.5,
  "utilization_percent": 56.67
}
```

---

## Reason Codes

When a signal is skipped, a reason code is recorded:

| Code | Meaning | Example |
|------|---------|---------|
| `SIGNAL_EXPIRED` | Older than max age | 125 sec old, 120 sec max |
| `PRICE_TOLERANCE` | Price divergence too high | US ask $0.78, source $0.75, max 2¢ |
| `ORDER_MINIMUM_NOT_MET` | Stake too small for market | Min $5, stake $3 |
| `EXPOSURE_LIMIT` | Would exceed global cap | Current $12, new $3, max $15 |
| `POSITION_ALREADY_OPEN` | Duplicate position | Already own Trump YES |
| `NO_MARKET_MATCH` | No verified US mapping | (Sent from matcher, not risk engine) |

---

## Diagnostics

### Example: Why Was This Signal Skipped?

Worker logs:
```
✗ BUY 100 @ $0.73 (Yes) → PRICE_TOLERANCE
```

Check details:
```bash
curl http://localhost:8000/api/diagnostics/risk-decisions/skipped | jq '.signals[] | select(.reason == "PRICE_TOLERANCE")'
```

Output:
```json
{
  "id": "signal_abc123",
  "outcome": "Yes",
  "reason": "PRICE_TOLERANCE",
  "source_price": 0.73,
  "details": {
    "source_price": 0.73,
    "current_us_price": 0.76,
    "difference_cents": 3.0,
    "max_allowed_cents": 2.0,
    "message": "US price $0.76 is 3.0¢ higher; max 2.0¢"
  }
}
```

---

## Best Practices

1. **Start conservative:** Keep $3 stake and $15 cap for MVP
2. **Monitor skips:** Review skipped signals daily to catch configuration issues
3. **Adjust incrementally:** Change one setting at a time and measure impact
4. **Test on paper first:** Run in paper mode before enabling live trading
5. **Document mappings:** Add verification notes to market mappings

---

## Future Enhancements

- **Dynamic stake scaling:** Adjust stake based on market liquidity
- **Per-trader limits:** Different exposure caps per source trader
- **Historical slippage:** Account for typical price movement before execution
- **Volatility gates:** Skip high-vol markets to reduce slippage risk
