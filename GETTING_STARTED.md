# CopyTrader: Getting Started

This guide walks you through setting up and running CopyTrader end-to-end.

---

## 1. Prerequisites

- **Docker** (for PostgreSQL)
- **Python 3.12+**
- **Node.js 22+** & **npm 10+**
- **PostgreSQL connection** (via Docker or local install)

Check your versions:
```bash
docker --version
python3 --version
node --version
npm --version
```

---

## 2. Initial Setup

### Clone or navigate to the project:
```bash
cd /Users/colewannemacher/CopyTrader
```

### Install backend dependencies:
```bash
pip install -r backend/requirements.txt
```

### Install frontend dependencies:
```bash
cd frontend && npm install && cd ..
```

### Create database tables:
```bash
python3 << 'EOF'
import sys
sys.path.insert(0, 'backend')
from app.database import engine, Base
from app.models import *
Base.metadata.create_all(bind=engine)
print("✓ Database tables created")
EOF
```

---

## 3. Run the Application

You need **3 terminal windows** to run the system:

### Terminal 1: Database
```bash
docker compose up -d
docker compose ps  # Verify Postgres is healthy
```

### Terminal 2: Backend API (port 8000)
```bash
cd backend
./start.sh
```

You should see:
```
INFO:     Uvicorn running on http://0.0.0.0:8000
```

Visit http://localhost:8000/docs for interactive API docs.

### Terminal 3: Frontend (port 3000)
```bash
cd frontend
npm run dev
```

You should see:
```
▲ Next.js 15.1.5
  - Local:        http://localhost:3000
```

### Terminal 4: Worker (optional, but recommended)
In a new terminal:
```bash
python3 worker/main.py
```

You should see:
```
CopyTrader Worker starting
Paper mode: True
Live trading: False
Worker heartbeat #1
```

---

## 4. Access the Dashboard

Open **http://localhost:3000** in your browser.

You'll see three pages:

### 📊 Account
- **Open positions** — List of active trades
- **Portfolio summary** — Total P&L, exposure, trades executed
- **P&L breakdown** — Realized vs. unrealized

### ⚙️ Settings
- **Risk parameters** — Adjust trading thresholds
  - Fixed stake (default $3)
  - Max exposure (default $15)
  - Price tolerance (default 2¢)
  - Signal age limit (default 120 sec)
- **Mode indicators** — Paper/Live status

### 📈 Diagnostics
- **Skipped signals** — Why trades were rejected
- **Risk checks explained** — What each rejection means
- **Signal breakdown** — By rejection reason

---

## 5. Run a Demo

Test the complete flow end-to-end:

```bash
python3 scripts/demo_paper_trading.py
```

This will:
1. ✓ Detect a source trade
2. ✓ Match to US market
3. ✓ Run risk checks
4. ✓ Execute paper trade
5. ✓ Create position
6. ✓ Close position
7. ✓ Report P&L

Expected output:
```
======================================================================
COPYTRADER PAPER TRADING DEMO
======================================================================

1. SOURCE TRADE DETECTED
   Wallet:  0x3a8aa345d5...
   Action:  BUY 100 contracts
   Price:   $0.7500

2. MARKET MATCHING
   ✓ Found US market: trump-2024-win

3. RISK EVALUATION
   ✓ All risk checks passed

4. PAPER EXECUTION
   ✓ Order executed successfully
   Entry price: $0.7512
   Quantity:   4.00
   Cost:       $3.02

5. PORTFOLIO SUMMARY
   Open positions: 1
   Total P&L:      $0.00

6. CLOSING POSITION
   ✓ Position closed
   Realized P&L: $0.12 (3.8%)

7. FINAL SUMMARY
   Total P&L: $0.12
```

---

## 6. API Endpoints

### Health
```bash
curl http://localhost:8000/health
```

### Positions
```bash
# List open positions
curl http://localhost:8000/api/positions/

# View trade history
curl http://localhost:8000/api/positions/history

# Get portfolio summary
curl http://localhost:8000/api/positions/summary/portfolio
```

### Settings
```bash
# Get current strategy settings
curl http://localhost:8000/api/diagnostics/strategy-settings

# Update a setting
curl -X PUT http://localhost:8000/api/diagnostics/strategy-settings \
  -H "Content-Type: application/json" \
  -d '{"fixed_stake_usd": 5.0}'
```

### Risk Diagnostics
```bash
# Get all risk decisions
curl http://localhost:8000/api/diagnostics/risk-decisions

# Get skipped signals
curl http://localhost:8000/api/diagnostics/risk-decisions/skipped

# Get exposure summary
curl http://localhost:8000/api/diagnostics/exposure
```

### Market Mappings
```bash
# List mappings
curl http://localhost:8000/api/markets/mappings

# Create a mapping
curl -X POST http://localhost:8000/api/markets/mappings \
  -H "Content-Type: application/json" \
  -d '{
    "international_market_id": "0x123abc...",
    "us_market_id": "trump-2024-win",
    "event_name": "Will Trump Win 2024?",
    "outcome": "Yes"
  }'
```

---

## 7. Stopping the Application

### Stop frontend (Terminal 3):
```
Ctrl+C
```

### Stop backend (Terminal 2):
```
Ctrl+C
```

### Stop worker (Terminal 4):
```
Ctrl+C
```

### Stop database:
```bash
docker compose down
```

### Fully reset (delete all data):
```bash
docker compose down -v
```

---

## 8. Key Concepts

### Paper Mode
- **Enabled by default** — All trades are simulated
- **No real money** — Safe to experiment
- **Realistic slippage** — Simulates 0-2¢ price movement
- **95% fill rate** — Some orders fail like real markets

### Risk Checks
Every signal must pass all 5 gates:
1. **Signal age** — Must be < 120 seconds old
2. **Price tolerance** — US price within 2¢ of source
3. **Order minimum** — Stake meets market minimum
4. **Exposure cap** — Won't exceed $15 total
5. **Duplicate check** — Only one position per market/outcome

### Market Matching
- **Manual curation** — No auto-matching yet
- **Verified only** — Must create mapping before copying
- **API-driven** — Add mappings via endpoint

### Positions
- **Paper trades create real positions** in the database
- **P&L calculated instantly** — Unrealized at current price, realized at close
- **History persisted** — View closed trades any time

---

## 9. Troubleshooting

### "Connection refused" on database:
```bash
# Verify Docker is running
docker ps

# Restart if needed
docker compose down && docker compose up -d
```

### Backend won't start ("module app not found"):
```bash
# Make sure you're in backend directory
cd backend
./start.sh  # NOT just `python3 main.py`
```

### Frontend won't connect to backend:
```bash
# Check NEXT_PUBLIC_API_URL in frontend
# Should default to http://localhost:8000

# If it's wrong, create .env.local in frontend/:
echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > frontend/.env.local
npm run dev
```

### Worker detects no trades:
```bash
# Worker uses a test wallet address
# It will only execute if you create a market mapping for those trades
python3 scripts/add_market_mappings.py
```

---

## 10. Next Steps

- [ ] Read `docs/MARKET_MATCHING.md` — How to add market mappings
- [ ] Read `docs/RISK_ENGINE.md` — Risk configuration
- [ ] Read `docs/PAPER_TRADING.md` — How positions work
- [ ] Create your first market mapping
- [ ] Watch signals execute on the dashboard
- [ ] Review Diagnostics page to understand skipped signals
- [ ] Adjust risk parameters to suit your strategy

---

## 11. Architecture Reminder

```
┌─────────────────────────────────────┐
│ Frontend (Next.js)                  │
│ http://localhost:3000               │
└─────────────────────────────────────┘
                ↓
┌─────────────────────────────────────┐
│ Backend API (FastAPI)               │
│ http://localhost:8000/api/*         │
└─────────────────────────────────────┘
       ↑                      ↑
       └──────────────────────┘
              Shared DB
┌─────────────────────────────────────┐
│ Database (PostgreSQL)               │
│ localhost:5432                      │
│ (Docker)                            │
└─────────────────────────────────────┘

Worker (Python) 
Polls API → Runs risk checks → Executes trades
Runs independently (background process)
```

---

## 12. Common Tasks

### View all open positions:
```bash
curl http://localhost:8000/api/positions/ | jq .positions
```

### Update fixed stake to $5:
```bash
curl -X PUT http://localhost:8000/api/diagnostics/strategy-settings \
  -H "Content-Type: application/json" \
  -d '{"fixed_stake_usd": 5.0}'
```

### Close a specific position:
```bash
curl -X POST http://localhost:8000/api/positions/{POSITION_ID}/close \
  -H "Content-Type: application/json" \
  -d '{"current_price": 0.76}'
```

### Check why a signal was skipped:
Visit http://localhost:3000 → Diagnostics tab → See "Skipped Signals by Reason"

---

## 13. Documentation

- **Full spec:** `CopyTrader.md` — Complete product requirements
- **API feasibility:** `docs/API_FEASIBILITY.md` — What Polymarket APIs support
- **Market matching:** `docs/MARKET_MATCHING.md` — How to add market mappings
- **Risk engine:** `docs/RISK_ENGINE.md` — Risk parameters & checks
- **Paper trading:** `docs/PAPER_TRADING.md` — Position lifecycle

---

Ready? Start the 3 terminal windows above and open http://localhost:3000! 🚀
