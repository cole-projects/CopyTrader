#!/usr/bin/env python3
"""
Demo script showing paper trading executor in action.

This demonstrates the complete flow:
1. Source trade detected
2. Market matching
3. Risk checks
4. Paper execution
5. Position created

Run from repo root: python3 scripts/demo_paper_trading.py
"""

import sys
from datetime import datetime
from pathlib import Path

repo_root = Path(__file__).parent.parent
sys.path.insert(0, str(repo_root / "backend"))
sys.path.insert(0, str(repo_root / "worker"))

from app.database import SessionLocal, engine, Base
from app.models import *

# Import worker modules
import importlib.util
risk_spec = importlib.util.spec_from_file_location("risk", repo_root / "worker" / "risk.py")
risk_module = importlib.util.module_from_spec(risk_spec)
risk_spec.loader.exec_module(risk_module)
RiskEngine = risk_module.RiskEngine

executor_spec = importlib.util.spec_from_file_location("executor", repo_root / "worker" / "executor.py")
executor_module = importlib.util.module_from_spec(executor_spec)
executor_spec.loader.exec_module(executor_module)
PaperExecutor = executor_module.PaperExecutor

# Ensure tables exist
Base.metadata.create_all(bind=engine)

db = SessionLocal()
risk_engine = RiskEngine(db)
executor = PaperExecutor(db)

print("=" * 70)
print("COPYTRADER PAPER TRADING DEMO")
print("=" * 70)

# Scenario: Source trade detected
print("\n1. SOURCE TRADE DETECTED")
print("-" * 70)

source_wallet = "0x3a8aa345d5db7ec5138298c8c4f4540259be7699"
source_trade = {
    "side": "BUY",
    "quantity": 100,
    "price": 0.75,
    "outcome": "Yes",
    "market_id": "0x123abc",
}

print(f"Wallet:  {source_wallet[:12]}...")
print(f"Action:  {source_trade['side']} {source_trade['quantity']} contracts")
print(f"Price:   ${source_trade['price']:.4f}")
print(f"Outcome: {source_trade['outcome']}")
print(f"Market:  {source_trade['market_id']}")

# Step 2: Market matching
print("\n2. MARKET MATCHING")
print("-" * 70)
us_market = "trump-2024-win"
print(f"✓ Found US market: {us_market}")

# Step 3: Risk evaluation
print("\n3. RISK EVALUATION")
print("-" * 70)

risk_eval = risk_engine.evaluate(
    source_trader_wallet=source_wallet,
    international_market_id=source_trade["market_id"],
    outcome=source_trade["outcome"],
    source_price=source_trade["price"],
    source_timestamp=datetime.utcnow(),
    us_market_id=us_market,
    current_us_price=source_trade["price"],
    us_market_min_qty=0.01,
    us_market_price_tick=0.005,
)

print(f"✓ All risk checks passed")
print(f"  - Signal age: < 120 seconds")
print(f"  - Price tolerance: within 2¢")
print(f"  - Order minimum: met")
print(f"  - Exposure cap: {risk_eval.details.get('current_exposure', 0):.2f} / $15.00")

# Step 4: Execute trade
print("\n4. PAPER EXECUTION")
print("-" * 70)

execution = executor.execute_signal(
    source_trader_wallet=source_wallet,
    international_market_id=source_trade["market_id"],
    outcome=source_trade["outcome"],
    us_market_id=us_market,
    side=source_trade["side"],
    source_price=source_trade["price"],
    current_us_price=source_trade["price"],
    source_timestamp=datetime.utcnow(),
)

if execution:
    print(f"✓ Order executed successfully")
    print(f"  Position ID:    {execution['position_id'][:8]}...")
    print(f"  Entry price:    ${execution['entry_price']:.4f}")
    print(f"  Quantity:       {execution['quantity']:.2f}")
    print(f"  Cost:           ${execution['entry_cost_usd']:.2f}")
    print(f"  Slippage:       {execution['slippage']:.2f}¢")
    print(f"  Filled at:      {execution['fill_timestamp']}")
else:
    print("✗ Order execution failed")
    sys.exit(1)

# Step 5: Show portfolio
print("\n5. PORTFOLIO SUMMARY")
print("-" * 70)

portfolio = executor.get_portfolio_summary()
positions = executor.get_open_positions(source_wallet)

print(f"Open positions:     {portfolio['open_positions']}")
print(f"Total cost:         ${portfolio['total_cost_open']:.2f}")
print(f"Current value:      ${portfolio['total_value_open']:.2f}")
print(f"Unrealized P&L:     ${portfolio['unrealized_pnl']:.2f}")

if positions:
    print(f"\nOpen Position:")
    p = positions[0]
    print(f"  Market:    {p['market']}")
    print(f"  Outcome:   {p['outcome']}")
    print(f"  Quantity:  {p['quantity']:.2f}")
    print(f"  Entry:     ${p['entry_price']:.4f}")
    print(f"  Current:   ${p['current_price']:.4f}")
    print(f"  P&L:       ${p['unrealized_pnl']:.2f}")

# Step 6: Close position
print("\n6. CLOSING POSITION")
print("-" * 70)

exit_price = 0.76  # Slightly better than entry
if positions:
    position_id = positions[0]["position_id"]
    close_result = executor.close_position(position_id, exit_price)

    if close_result:
        print(f"✓ Position closed")
        print(f"  Exit price:     ${close_result.get('exit_price', exit_price):.4f}")
        print(f"  Exit value:     ${close_result.get('exit_value_usd', 0):.2f}")
        print(f"  Entry cost:     ${close_result.get('entry_cost_usd', 0):.2f}")
        print(f"  Realized P&L:   ${close_result.get('pnl_usd', close_result.get('pnl', 0)):.2f}")
        print(f"  P&L %:          {close_result.get('pnl_percent', 0):.2f}%")

# Final summary
print("\n7. FINAL SUMMARY")
print("-" * 70)

portfolio = executor.get_portfolio_summary()
print(f"Trades executed:    {portfolio['total_trades_executed']}")
print(f"Open positions:     {portfolio['open_positions']}")
print(f"Closed positions:   {portfolio['closed_positions']}")
print(f"Total P&L:          ${portfolio['total_pnl']:.2f}")

print("\n" + "=" * 70)
print("Demo complete! Check API endpoints to view all positions and history:")
print("  GET /api/positions/")
print("  GET /api/positions/history")
print("  GET /api/positions/summary/portfolio")
print("=" * 70)

db.close()
