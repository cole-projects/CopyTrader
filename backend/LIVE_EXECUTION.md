# Live Polymarket US Execution Implementation Plan

## Overview
This document outlines the complete implementation plan for connecting CopyTrader to Polymarket US for real-money live trading. The system will trade with a $100 initial account, using copy-trading signals from monitored wallets.

---

## Phase 1: Credential Setup & Security

### 1.1 Account Preparation
- [ ] Create Polymarket US account at https://polymarket.com
- [ ] Fund account with $100 USD
- [ ] Verify identity (if required by Polymarket)
- [ ] Enable API access in account settings

### 1.2 API Key Generation
**From Polymarket US:**
1. Log into Polymarket account
2. Navigate to Settings → API Keys
3. Generate new API key
4. Copy API key and API secret
5. Store in secure location (DO NOT commit to git)

**Required Credentials:**
- `POLYMARKET_API_KEY` - Your API key
- `POLYMARKET_API_SECRET` - Your API secret
- `POLYMARKET_WALLET_ADDRESS` - Your account wallet address
- `POLYMARKET_PRIVATE_KEY` - Ed25519 private key for signing transactions

### 1.3 Environment Configuration
Update `.env` file:
```bash
# Live Trading Credentials
POLYMARKET_API_KEY=your_api_key_here
POLYMARKET_API_SECRET=your_api_secret_here
POLYMARKET_WALLET_ADDRESS=0xyour_wallet_address
POLYMARKET_PRIVATE_KEY=your_ed25519_private_key

# Trading Configuration
LIVE_TRADING_ENABLED=true
PAPER_MODE=false
INITIAL_ACCOUNT_BALANCE=100.00
```

**SECURITY:** Never commit `.env` to git. Add to `.gitignore`.

---

## Phase 2: Backend Implementation

### 2.1 Polymarket US API Client
**File:** `/app/adapters/polymarket_us_client.py`

**Features to implement:**
```python
class PolymarketUSClient:
    # Authentication
    - authenticate(api_key, api_secret)
    
    # Market Data
    - get_market_by_id(market_id)
    - get_market_order_book(market_id)
    - get_best_bid_ask(market_id, outcome)
    
    # Account
    - get_account_balance()
    - get_account_info()
    - get_open_orders()
    - get_order_status(order_id)
    
    # Order Placement
    - place_limit_order(market_id, outcome, side, quantity, price)
    - place_market_order(market_id, outcome, side, quantity)
    - cancel_order(order_id)
    
    # Transaction Signing
    - sign_order(order_data, private_key)
    - submit_signed_order(signed_order)
```

**Dependencies:**
- `httpx` - HTTP client for API calls
- `ed25519` - For transaction signing
- `pydantic` - Request/response validation

### 2.2 Live Order Executor Service
**File:** `/app/services/live_executor.py`

**Features to implement:**
```python
class LiveExecutor:
    def __init__(self, api_client, signer):
        self.client = api_client
        self.signer = signer
    
    # Main execution flow
    - execute_trade(opportunity: CopyOpportunity) -> Order
    
    # Order management
    - monitor_order(order_id) -> Order status updates
    - handle_partial_fills(order_id)
    - cancel_expired_orders()
    
    # Risk safeguards
    - check_account_balance(required_amount) -> bool
    - validate_market_exists(market_id) -> bool
    - calculate_actual_slippage(order)
```

### 2.3 Live Trade Route
**File:** `/app/routers/live_executor.py`

**Endpoints:**
```
POST /api/live/orders/place
  Input: CopyOpportunity
  Output: Order confirmation
  Risk checks:
    - Sufficient balance
    - Not exceeding max exposure
    - Account connected

POST /api/live/orders/{order_id}/cancel
  Input: order_id
  Output: Cancellation confirmation

GET /api/live/account/balance
  Output: Current USD balance

GET /api/live/orders/open
  Output: List of open orders
  
GET /api/live/orders/history
  Output: Closed orders with P&L
```

### 2.4 Worker Integration
**Update:** `/worker.py`

Add live execution step:
```python
async def worker_loop():
    while True:
        # 1. Detect trades
        await poll_detect_trades()
        
        # 2. Process through risk engine
        process_detected_trades_local()
        
        # 3a. Execute PAPER trades
        await execute_paper_trades()
        
        # 3b. Execute LIVE trades (NEW)
        if settings.live_trading_enabled:
            await execute_live_trades()
        
        # Wait before next iteration
        await asyncio.sleep(POLL_INTERVAL)
```

---

## Phase 3: Transaction Signing & Security

### 3.1 Ed25519 Implementation
**File:** `/app/security/ed25519_signer.py`

Polymarket uses Ed25519 for order signing. Implementation:
```python
class Ed25519Signer:
    def __init__(self, private_key: str):
        # Load private key from environment
        self.private_key = self._load_key(private_key)
    
    def sign_order(self, order_data: dict) -> str:
        # Sign with Ed25519
        # Return signature for submission
    
    def verify_signature(self, message: str, signature: str) -> bool:
        # Verify signature (for testing)
```

### 3.2 Order Structure
Orders sent to Polymarket must follow format:
```python
{
    "market_id": "0x...",
    "outcome": "outcome_0",  # or outcome_1, etc
    "side": "BUY",  # or SELL
    "quantity": 10.0,
    "price": 0.45,
    "nonce": 12345,  # Timestamp-based
    "wallet_address": "0x...",
    "signature": "ed25519_signature_here"
}
```

---

## Phase 4: Risk Management & Safeguards

### 4.1 Live Trading Limitations
```python
# Hard limits (enforced in code)
- Max stake per trade: $20 (from settings, but cap at $20)
- Max open exposure: min(settings.max_exposure, $80)
- Max order value: $100 (account size)
- Min order value: $1

# Monitoring
- Check account balance before each trade
- Monitor for rapid losses
- Alert if account drops below $25
- Auto-pause if below $10
```

### 4.2 Emergency Controls
**Manual kill switches in `/app/routers/account_actions.py`:**
```
POST /api/account/emergency-stop
  - Immediately cancel all live orders
  - Disable live trading
  - Notify user
  
POST /api/account/pause-trading
  - Pause automation but keep existing positions
```

### 4.3 Slippage Management
Real Polymarket trades may execute at different prices:
```python
def handle_execution(order, actual_fill_price):
    # Record actual vs expected
    slippage = actual_fill_price - expected_price
    
    if slippage > settings.max_price_difference_cents:
        # Log as price tolerance violation
        # This shouldn't happen due to pre-checks
        alert_user("Unexpected slippage: {slippage}¢")
```

---

## Phase 5: Frontend Integration

### 5.1 Account Page Updates
**Changes to `/app/account/page.tsx`:**
```
Connection Status:
- "Not Connected" → "Connected to Polymarket US"
- Show wallet address
- Show real-time balance from API

Position Tracking:
- Real positions from live orders
- Live P&L updates
- Order status indicators

Controls:
- "Pause Trading" button
- "Emergency Stop" button
- Manual balance refresh
```

### 5.2 Settings Addition
**New fields in Settings → Live Trading:**
```
Account Health:
- Current Balance: $XX.XX (live)
- Open Positions Value: $XX.XX
- Available Margin: $XX.XX

Live Trading Toggle:
- Radio button: Paper Mode / Live Mode
- Warning when switching to Live
- Require confirmation
```

### 5.3 New Dashboard Metrics
Add to Account page:
```
- "Live Account Connected" badge
- Real-time balance ticker
- Order execution count (today)
- Realized P&L (today)
- Account health percentage
```

---

## Phase 6: Testing & Validation

### 6.1 Pre-Live Checklist
- [ ] API keys working (test with GET /account)
- [ ] Ed25519 signing working (sign test order)
- [ ] Market data retrieval working
- [ ] Order placement works (place $1 test trade)
- [ ] Order cancellation works
- [ ] Balance updates correctly
- [ ] Paper and Live modes don't interfere

### 6.2 Validation Tests
```bash
# Test 1: API Connection
curl -H "Authorization: Bearer $API_KEY" \
  https://api.polymarket.com/account

# Test 2: Sign Test Order
python3 -m scripts.test_signing

# Test 3: Place $1 Test Trade
python3 -m scripts.test_live_order --amount=1

# Test 4: Check Position
curl https://api.polymarket.com/positions

# Test 5: Cancel Order
python3 -m scripts.test_cancel_order
```

### 6.3 Live Rollout Plan
1. **Day 1:** Connect API, verify balance reads correctly
2. **Day 2:** Place 3 small test trades ($1-2 each), verify fills
3. **Day 3:** Run with actual copy signals, watch closely for 1 hour
4. **Day 4+:** Monitor for 1 week, increase confidence

---

## Polymarket API Reference

### Authentication
**Endpoint:** `https://api.polymarket.com`

All requests require header:
```
Authorization: Bearer {api_key}
X-Signature: {ed25519_signature}
```

### Key Endpoints
- `GET /account` - Account info & balance
- `GET /markets/{id}` - Market details
- `GET /markets/{id}/order-book` - Current bids/asks
- `POST /orders` - Place order
- `GET /orders/{id}` - Check order status
- `DELETE /orders/{id}` - Cancel order

**Documentation:** https://docs.polymarket.com/api

---

## Credential Delivery Process

### How to Safely Share Credentials

**DO NOT:**
- Email credentials
- Post in chat
- Commit to git
- Share complete key in one message

**DO:**
1. Create separate `.env` file locally (not in repo)
2. Share ONE credential at a time via secure channel
3. Verify each credential works before sharing next
4. Use environment variables only, never hardcode

**Example delivery sequence:**
1. Wallet address (public) - share freely
2. API key (semi-sensitive) - share in encrypted message
3. API secret (sensitive) - share separately in different message
4. Private key (CRITICAL) - share only if absolutely necessary

---

## Implementation Checklist

### Before Starting
- [ ] Polymarket account created and funded with $100
- [ ] API keys generated in Polymarket dashboard
- [ ] Wallet address copied
- [ ] Private key exported (Ed25519)
- [ ] Environment file created locally

### Backend Implementation
- [ ] PolymarketUSClient class (Phase 2.1)
- [ ] LiveExecutor service (Phase 2.2)
- [ ] Live order router (Phase 2.3)
- [ ] Worker integration (Phase 2.4)
- [ ] Ed25519 signer (Phase 3.1)
- [ ] Risk safeguards (Phase 4)

### Frontend Updates
- [ ] Account page connection status (Phase 5.1)
- [ ] Settings live trading section (Phase 5.2)
- [ ] Dashboard metrics (Phase 5.3)

### Testing
- [ ] API connection verified
- [ ] Signing working
- [ ] Test trade executed ($1)
- [ ] Balance updates
- [ ] Paper mode unaffected

### Go-Live
- [ ] All tests passing
- [ ] Emergency stops working
- [ ] Monitoring in place
- [ ] User confirmation given
- [ ] Go/no-go decision

---

## Monitoring & Alerts

### Daily Checks
- Account balance vs expected
- Open positions vs database
- Order execution times
- Slippage tracking
- Realized P&L

### Alerts to Implement
- Account balance drops below $25
- Trade execution takes >30s
- Slippage exceeds tolerance
- Order placed but not filled
- Unexpected position change

---

## Rollback Plan

If issues occur during live trading:

1. **Immediate:** Hit "Emergency Stop" button
2. **Within 5 min:** Cancel all open orders
3. **Within 15 min:** Review what went wrong
4. **Within 1 hour:** Fix issue and write test case
5. **Next day:** Resume with smaller stake sizes

---

## Next Steps

When ready to proceed:

1. **Provide credentials** (following secure process above)
2. **I'll implement** Phases 1-3 (Backend core)
3. **You'll test** Phase 6 (Validation)
4. **I'll build** Phase 5 (Frontend)
5. **Final review** before going live

---

## Estimated Timeline

| Phase | Duration | Status |
|-------|----------|--------|
| Credential Setup | 1 hour | Ready when you are |
| Backend Core | 4-6 hours | Will implement |
| Ed25519 & Signing | 2-3 hours | Will implement |
| Risk Management | 2-3 hours | Will implement |
| Frontend Updates | 2-3 hours | Will implement |
| Testing & Validation | 2-4 hours | Joint effort |
| **Total** | **~15-20 hours** | **1-2 days of work** |

---

## Questions & Clarifications

Before we begin, let me know:

1. **Wallet Address:** Ready to provide?
2. **API Approach:** REST API vs WebSocket? (REST recommended for stability)
3. **Order Type:** Limit orders only? Or market orders?
4. **Emergency Limits:** What's your max loss tolerance per day?
5. **Monitoring:** Email/Slack alerts when major events occur?

---

**Once you're ready with credentials, reply with:**
- ✅ Account funded with $100
- ✅ API keys generated
- ✅ Wallet address obtained
- ✅ Ready to proceed

Then we'll implement live execution! 🚀
