import asyncio
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.paper_trading import PaperAccount, PaperPosition
from app.routers.paper_trading import close_all_paper_positions, close_paper_position
from app.services.fees import net_exit_value


class PaperCloseTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        self.db.add(
            PaperAccount(
                id="singleton",
                test_wallet="0x1234567890abcdef1234567890abcdef12345678",
                initial_balance=10000,
                current_balance=9990,
                realized_pnl=0.0,
            )
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def add(self, pid, qty=20.0, entry=0.50, mark=0.55, market="Hawks vs. Wizards"):
        cost = qty * entry
        position = PaperPosition(
            id=pid,
            test_wallet="0x1234567890abcdef1234567890abcdef12345678",
            market=market,
            condition_id="0xgame",
            outcome="Hawks",
            side="BUY",
            quantity=qty,
            entry_price=entry,
            current_price=mark,
            entry_cost=cost,
            current_value=qty * mark,
            unrealized_pnl=qty * mark - cost,
            status="OPEN",
            opened_at=datetime.utcnow(),
        )
        self.db.add(position)
        self.db.commit()
        return position

    def test_close_one_position_leaves_the_other_open(self):
        self.add("keep")
        self.add("close-me", market="Heat vs. Celtics")
        result = asyncio.run(close_paper_position(position_id="close-me", exit_price=0.60, db=self.db))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(self.db.query(PaperPosition).filter_by(id="close-me").one().status, "CLOSED")
        self.assertEqual(self.db.query(PaperPosition).filter_by(id="keep").one().status, "OPEN")

    def test_close_one_credits_exit_value_not_just_pnl(self):
        self.add("lot", qty=20.0, entry=0.50, mark=0.55)
        result = asyncio.run(close_paper_position(position_id="lot", exit_price=0.55, db=self.db))
        account = self.db.query(PaperAccount).one()
        expected_exit = net_exit_value(20.0 * 0.55)
        expected_pnl = expected_exit - 10.0
        self.assertAlmostEqual(result["pnl"], expected_pnl)
        self.assertAlmostEqual(account.current_balance, 9990 + expected_exit)
        self.assertAlmostEqual(account.realized_pnl, expected_pnl)

    def test_close_one_uses_current_mark_when_price_omitted(self):
        self.add("lot", qty=10.0, entry=0.40, mark=0.50)
        with patch("app.routers.paper_trading.mark_paper_positions"):
            result = asyncio.run(close_paper_position(position_id="lot", exit_price=None, db=self.db))
        self.assertEqual(result["status"], "ok")
        self.assertAlmostEqual(result["exit_price"], 0.50)
        self.assertAlmostEqual(result["pnl"], net_exit_value(10.0 * 0.50) - 4.0)

    def test_close_missing_position_is_an_error(self):
        result = asyncio.run(close_paper_position(position_id="missing", exit_price=0.5, db=self.db))
        self.assertEqual(result["status"], "error")

    @patch("app.routers.paper_trading.mark_paper_positions")
    def test_close_all_credits_proceeds_for_each_lot(self, _mark):
        self.add("a", qty=10.0, entry=0.50, mark=0.50, market="A")
        self.add("b", qty=10.0, entry=0.50, mark=0.60, market="B")
        result = asyncio.run(close_all_paper_positions(db=self.db))
        account = self.db.query(PaperAccount).one()
        self.assertEqual(result["closed"], 2)
        proceeds = net_exit_value(10.0 * 0.50) + net_exit_value(10.0 * 0.60)
        self.assertAlmostEqual(result["total_pnl"], proceeds - 10.0)
        self.assertAlmostEqual(account.current_balance, 9990 + proceeds)
        self.assertEqual(self.db.query(PaperPosition).filter_by(status="OPEN").count(), 0)


if __name__ == "__main__":
    unittest.main()
