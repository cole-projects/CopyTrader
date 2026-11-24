"""Every detected signal gets one decision row; logging failures never raise."""

import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "worker"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.audit import SignalDecision
from app.models.order import OrderRequest, Position
import decision_log
from decision_log import classify, log_decision

EVENT = {
    "transaction_hash": "0xtx", "international_market_id": "0xc", "outcome": "Lakers", "side": "BUY",
    "price": 0.55, "quantity": 20, "source_timestamp": datetime(2026, 11, 24, 1, 0, 0),
    "detected_at": datetime(2026, 11, 24, 1, 0, 13), "slug": "nba-lal-phx-2026-11-24-spread-home-2pt5",
    "title": "Spread: Suns (-2.5)",
}


class DecisionLogTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine, tables=[SignalDecision.__table__, Position.__table__, OrderRequest.__table__])
        self.Session = sessionmaker(bind=engine)
        self.patch = patch.object(decision_log, "SessionLocal", self.Session)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def test_classify(self):
        self.assertEqual(classify("nba-lal-phx-2026-11-24"), ("nba", "moneyline", "nba-lal-phx-2026-11-24"))
        self.assertEqual(classify("nfl-kc-atl-2026-11-15-spread-home-1pt5")[:2], ("nfl", "spread"))
        self.assertEqual(classify("nfl-kc-atl-2026-11-15-total-44pt5")[:2], ("nfl", "total"))
        self.assertEqual(classify("will-x-happen")[:2], ("other", "other"))

    def test_skip_then_fill_updates_one_row_and_keeps_detection_exposure(self):
        db = self.Session()
        db.add(Position(id="p0", source_trader_wallet="0xw", status="OPEN", is_live=True, entry_cost_usd=12.5))
        db.commit()
        log_decision(EVENT, "0xw", "WAITING", "PRICE_TOLERANCE", us_quote=0.58)
        log_decision(EVENT, "0xw", "EXECUTED", None, stake=3.0,
                     execution={"position_id": "p1", "entry_price": 0.56, "fill_timestamp": "2026-11-24T01:00:40"})
        rows = self.Session().query(SignalDecision).all()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row.decision, row.reason_code), ("EXECUTED", None))
        self.assertEqual((row.sport, row.market_type), ("nba", "spread"))
        self.assertAlmostEqual(row.exposure_at_detection, 12.5)
        self.assertAlmostEqual(row.us_quote, 0.58)
        self.assertAlmostEqual(row.fill_price, 0.56)
        self.assertEqual(row.position_id, "p1")

    def test_database_error_is_swallowed(self):
        def broken():
            raise RuntimeError("db down")
        with patch.object(decision_log, "SessionLocal", broken):
            log_decision(EVENT, "0xw", "SKIPPED", "EXPOSURE_LIMIT")  # must not raise

    def test_event_without_tx_hash_is_not_logged(self):
        log_decision({**EVENT, "transaction_hash": None}, "0xw", "SKIPPED", "X")
        self.assertEqual(self.Session().query(SignalDecision).count(), 0)


if __name__ == "__main__":
    unittest.main()
