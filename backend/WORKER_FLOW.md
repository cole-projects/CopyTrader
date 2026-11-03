# CopyTrader Worker Flow

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  Polymarket International (Public Wallet Activity)          │
└────────────────────┬────────────────────────────────────────┘
                     │
                     ▼
┌─────────────────────────────────────────────────────────────┐
│  Worker Process (Every 10 seconds)                          │
│  ┌──────────────────────────────────────────────────────┐   │
│  │ 1. Detect New Trades (Source Monitoring)             │   │
│  │    - Poll tracked traders for new buys/sells         │   │
│  │    - Store in SourceTradeEvent                       │   │
│  └──────────────────────────────────────────────────────┘   │
│  ┌──────────────────────────────────────────────────────┐   │
│  │ 2. Process Trades (TradeProcessor)                   │   │
│  │    a. Find US market mapping (Market Mapping)        │   │
│  │    b. Check signal not expired (max age)             │   │
│  │    c. Check price tolerance (max spread)             │   │
│  │    d. Check exposure capacity (max open)             │   │
│  │    e. Check no duplicate position                    │   │
│  │    → Create CopyOpportunity (READY or SKIPPED)       │   │
│  └──────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
                     │
        ┌────────────┴────────────┐
        │                         │
        ▼ (READY trades)          ▼ (SKIPPED trades)
   ┌──────────────────┐      ┌──────────────────┐
   │ Paper Fill        │      │ Diagnostics      │
   │ (Next phase)      │      │ (Latency Lab)    │
   │ - Execute order   │      │ - Reason codes   │
   │ - Simulate fill   │      │ - Debug logs     │
   └──────────────────┘      └──────────────────┘
```

## Flow Details

### 1. Trade Detection (Source Monitoring)

**Endpoint:** `POST /api/source/detect-trades`

**Process:**
- Get all active tracked traders
- For each trader, poll Polymarket International API
- Use cursor to avoid reprocessing old trades
- Store new trades as `SourceTradeEvent` records

**Fields:**
- `source_trader_wallet`: e.g., "0x3a8aa345d5db7ec5138298c8c4f4540259be7699"
- `international_market_id`: Polymarket International market UUID
- `outcome`: e.g., "outcome_0" for YES/NO
- `side`: "BUY" or "SELL"
- `quantity`: Number of contracts
- `price`: Entry price (e.g., 0.45 for 45¢)
- `source_timestamp`: When the trade occurred

### 2. Trade Processing (Risk Engine)

**Service:** `TradeProcessor.process_detected_trades()`

**5-Gate Risk Check:**

#### Gate 1: Market Mapping
```
Check: Is there a verified US Polymarket equivalent?
Failure: NO_MARKET_MATCH
```

#### Gate 2: Signal Expiration
```
Check: Is the source trade still within max age?
Rule: max_signal_age_seconds (default 120s)
Failure: SIGNAL_EXPIRED
Example: "Source trade 125s old, max allowed 120s"
```

#### Gate 3: Price Tolerance
```
Check: Can we execute at an acceptable price?
Rule: source_price + max_price_difference_cents
Failure: PRICE_TOLERANCE
Example: "Source 45¢, best US ask 48¢, max 47¢ → reject"
```

#### Gate 4: Exposure Capacity
```
Check: Do we have room for this stake?
Rule: current_exposure + fixed_stake ≤ max_open_exposure
Failure: EXPOSURE_LIMIT
Example: "Current $12, new $3 = $15, max $15 → accept (full)"
         "Current $13, new $3 = $16, max $15 → reject"
```

#### Gate 5: Duplicate Position
```
Check: Don't we already own this market/outcome?
Failure: POSITION_ALREADY_OPEN
Example: "Already own YES on Trump 2024 → reject"
```

### 3. Outcome

If **all 5 gates pass**: Create `CopyOpportunity` with status `READY_TO_SUBMIT`
```
{
  "source_trade_event_id": "uuid",
  "us_market_id": "polymarket_us_contract_id",
  "status": "READY_TO_SUBMIT",
  "reason_code": null,
  "diagnostic_log": null
}
```

If **any gate fails**: Create `CopyOpportunity` with status `SKIPPED`
```
{
  "source_trade_event_id": "uuid",
  "us_market_id": null,
  "status": "SKIPPED",
  "reason_code": "PRICE_TOLERANCE",
  "diagnostic_log": "Source 45¢, best US 48¢, tolerance 2¢"
}
```

## Running the Worker

### Terminal 1: Backend API
```bash
cd backend
python -m uvicorn app.main:app --reload --port 8000
```

### Terminal 2: Worker Process
```bash
cd backend
bash start-worker.sh
# Or directly:
python worker.py
```

The worker will start polling and log output like:
```
INFO - [1] Polling for new trades...
INFO - Checked 1 traders, found 2 new trades
INFO - Processing detected trades...
INFO - Processed 2 trades: 1 ready, 1 skipped
```

## API Flow Example

### 1. Add a Trader to Monitor
```bash
curl -X POST http://localhost:8000/api/source/traders/add \
  -d "wallet_address=0x3a8aa345d5db7ec5138298c8c4f4540259be7699" \
  -d "nickname=Trader Alice"
```

### 2. Add Market Mapping (International → US)
```bash
curl -X POST http://localhost:8000/api/markets/mappings/add \
  -d "international_market_id=intl-trump-2024" \
  -d "us_market_id=us-trump-2024" \
  -d "event_name=Will Trump win 2024?" \
  -d "outcome=YES"
```

### 3. Worker Detects & Processes (Automatic)
Worker automatically:
- Detects Alice's new trades
- Maps them to US markets
- Runs risk checks
- Creates CopyOpportunities

### 4. View Results
```bash
# Detected source events
curl http://localhost:8000/api/source/events

# Copy opportunities (ready to fill)
curl http://localhost:8000/api/diagnostics/risk-decisions

# Skipped signals with reasons
curl http://localhost:8000/api/diagnostics/risk-decisions/skipped
```

## Next Phase: Paper Trading Fill Simulation

Once a trade reaches `READY_TO_SUBMIT`:
1. Simulate order placement
2. Simulate fill at best available price
3. Create Position record
4. Update portfolio P&L
5. Log execution latency for Latency Lab

This bridges from "eligible trade detected" to "position in account" in paper mode.
