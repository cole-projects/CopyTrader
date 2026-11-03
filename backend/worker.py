#!/usr/bin/env python3
"""
CopyTrader Worker Process

Continuously monitors tracked traders for new trades and processes them
through the risk engine. Runs independently from the FastAPI server.

Run with: python worker.py
"""
import asyncio
import logging
import sys
from datetime import datetime

import httpx
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.services.trade_processor import TradeProcessor

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

API_BASE = "http://localhost:8000"
POLL_INTERVAL_SECONDS = 10  # Poll every 10 seconds


async def poll_detect_trades():
    """Call the detect-trades endpoint via the API."""
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(f"{API_BASE}/api/source/detect-trades")
            result = response.json()
            return result
    except Exception as e:
        logger.error(f"Error polling detect-trades: {e}")
        return {"status": "error", "message": str(e)}


async def execute_paper_trades():
    """Call the paper execution endpoint to fill ready trades."""
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(f"{API_BASE}/api/paper-execution/execute-ready-trades")
            result = response.json()
            return result
    except Exception as e:
        logger.error(f"Error executing paper trades: {e}")
        return {"status": "error", "message": str(e)}


def process_detected_trades_local(db: Session):
    """Process trades locally using the TradeProcessor service."""
    try:
        result = TradeProcessor.process_detected_trades(db)
        return result
    except Exception as e:
        logger.error(f"Error processing trades: {e}")
        return {"status": "error", "message": str(e)}


async def worker_loop():
    """Main worker loop - runs continuously."""
    logger.info("CopyTrader Worker started")
    logger.info(f"Poll interval: {POLL_INTERVAL_SECONDS} seconds")

    iteration = 0

    while True:
        iteration += 1
        timestamp = datetime.utcnow().isoformat()

        try:
            # 1. Detect new trades from tracked traders
            logger.info(f"[{iteration}] Polling for new trades...")
            detect_result = await poll_detect_trades()

            if detect_result.get("status") == "ok":
                traders_checked = detect_result.get("traders_checked", 0)
                new_trades = detect_result.get("new_trades_detected", 0)
                logger.info(f"Checked {traders_checked} traders, found {new_trades} new trades")
            else:
                logger.warning(f"Detect-trades failed: {detect_result.get('message')}")

            # 2. Process detected trades through risk engine
            db = SessionLocal()
            try:
                logger.info("Processing detected trades...")
                process_result = process_detected_trades_local(db)

                if process_result.get("status") == "ok":
                    checked = process_result.get("trades_checked", 0)
                    ready = process_result.get("opportunities_created", 0)
                    skipped = process_result.get("skipped", 0)
                    logger.info(
                        f"Processed {checked} trades: {ready} ready, {skipped} skipped"
                    )
                else:
                    logger.warning(f"Process failed: {process_result.get('message')}")

            finally:
                db.close()

            # 3. Execute ready trades in paper mode
            logger.info("Executing ready trades...")
            exec_result = await execute_paper_trades()

            if exec_result.get("status") == "ok":
                executed = exec_result.get("trades_executed", 0)
                failed = exec_result.get("trades_failed", 0)
                if executed > 0:
                    logger.info(f"Executed {executed} paper trades")
                if failed > 0:
                    logger.warning(f"{failed} trades failed to execute")
            else:
                logger.debug(f"No trades ready to execute")

        except Exception as e:
            logger.error(f"Worker iteration {iteration} failed: {e}")

        # Wait before next poll
        logger.debug(f"Sleeping for {POLL_INTERVAL_SECONDS} seconds...")
        await asyncio.sleep(POLL_INTERVAL_SECONDS)


async def main():
    """Entry point."""
    try:
        await worker_loop()
    except KeyboardInterrupt:
        logger.info("Worker interrupted by user")
        sys.exit(0)
    except Exception as e:
        logger.error(f"Worker crashed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
