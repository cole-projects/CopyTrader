import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "worker"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import ExecutionMode
from app.database import Base
from app.models.order import Fill, Position
from app.models.paper_trading import PaperAccount, PaperPosition
from app.models.settings import StrategySettings
from app.models.trader import TrackedTrader
import main as worker_main
from executor import LiveExecutor

LIVE_ON = ExecutionMode(paper_mode=False, live_trading=True)
LIVE_OFF = ExecutionMode(paper_mode=True, live_trading=False)


class SourceExitTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(
            engine,
            tables=[
                Position.__table__,
                Fill.__table__,
                StrategySettings.__table__,
                PaperAccount.__table__,
                PaperPosition.__table__,
                TrackedTrader.__table__,
            ],
        )
        self.db = sessionmaker(bind=engine)()
        self.event = {"side": "SELL", "quantity": 5, "price": 0.6, "outcome": "Yes"}

    def add(self, live):
        p = Position(
            id=f"p-{live}",
            source_trader_wallet="0xabc",
            us_market_id="m1",
            outcome="Yes",
            side="BUY",
            quantity_held=10,
            entry_price=0.4,
            current_price=0.5,
            entry_cost_usd=4.0,
            current_value_usd=5.0,
            status="OPEN",
            is_live=live,
            opened_at=datetime.utcnow(),
        )
        self.db.add(p)
        self.db.commit()
        return p

    def test_source_sell_without_a_position_sends_nothing(self):
        with mock.patch.object(worker_main, "close_positions") as closer:
            worker_main.handle_source_exit(self.db, self.event, "0xabc", "m1", LIVE_ON)
        closer.assert_not_called()

    def test_source_sell_closes_held_paper_position(self):
        p = PaperPosition(
            id="paper-1",
            test_wallet="0xabc",
            market="m1",
            outcome="Yes",
            side="BUY",
            quantity=10,
            entry_price=0.4,
            current_price=0.5,
            entry_cost=4.0,
            current_value=5.0,
            status="OPEN",
            opened_at=datetime.utcnow(),
        )
        self.db.add(p)
        self.db.commit()
        worker_main.handle_source_exit(self.db, self.event, "0xabc", "m1", LIVE_OFF)
        self.assertEqual(p.status, "CLOSED")
        from app.services.fees import net_exit_value

        self.assertAlmostEqual(p.unrealized_pnl, net_exit_value(10 * 0.6) - 4.0)
        self.assertEqual(p.close_number, 1)

    def test_live_position_is_not_sold_while_live_trading_is_off(self):
        p = self.add(live=True)
        with mock.patch.object(worker_main, "close_positions") as closer:
            worker_main.handle_source_exit(self.db, self.event, "0xabc", "m1", LIVE_OFF)
        closer.assert_not_called()
        self.assertEqual(p.status, "OPEN")

    def test_live_position_is_closed_when_live_trading_is_on(self):
        p = self.add(live=True)
        with mock.patch.object(worker_main, "close_positions", return_value=[]) as closer:
            worker_main.handle_source_exit(self.db, self.event, "0xabc", "m1", LIVE_ON)
        closer.assert_called_once()
        self.assertEqual(closer.call_args[0][1], [p])

    def test_trader_set_to_hold_is_not_sold_on_his_exit(self):
        p = self.add(live=True)
        self.db.add(TrackedTrader(wallet_address="0xabc", is_active=True, copy_sells=False))
        self.db.commit()
        with mock.patch.object(worker_main, "close_positions", return_value=[]) as closer:
            worker_main.handle_source_exit(self.db, self.event, "0xabc", "m1", LIVE_ON)
        closer.assert_not_called()
        self.assertEqual(p.status, "OPEN")

    def test_trader_default_still_copies_sells(self):
        p = self.add(live=True)
        self.db.add(TrackedTrader(wallet_address="0xabc", is_active=True))
        self.db.commit()
        self.assertTrue(self.db.query(TrackedTrader).one().copy_sells)
        with mock.patch.object(worker_main, "close_positions", return_value=[]) as closer:
            worker_main.handle_source_exit(self.db, self.event, "0xabc", "m1", LIVE_ON)
        closer.assert_called_once()

    def test_live_executor_refuses_sell_orders(self):
        with mock.patch("executor.read_execution_mode", return_value=LIVE_ON):
            result = LiveExecutor(db=None).execute_signal(
                source_trader_wallet="0xabc",
                international_market_id="c",
                outcome="Yes",
                us_market_id="m1",
                side="SELL",
                source_price=0.6,
            )
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
