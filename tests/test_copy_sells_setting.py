import asyncio
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
import app.models  # noqa: F401  (registers every table)
from app.models.trader import TrackedTrader
from app.routers import source_monitoring as sm

WALLET = "0x2c866881290c2197960f06448d3a236d9f20d939"


class CopySellsSettingTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine, autoflush=False)()
        self.db.add(TrackedTrader(wallet_address=WALLET, is_active=True))
        self.db.commit()

    def test_turn_off_and_back_on(self):
        out = asyncio.run(sm.set_trader_copy_sells(WALLET, False, db=self.db))
        self.assertEqual(out["status"], "ok")
        self.assertFalse(self.db.query(TrackedTrader).one().copy_sells)
        asyncio.run(sm.set_trader_copy_sells(WALLET, True, db=self.db))
        self.assertTrue(self.db.query(TrackedTrader).one().copy_sells)

    def test_unknown_wallet_is_an_error(self):
        out = asyncio.run(sm.set_trader_copy_sells("0x" + "1" * 40, False, db=self.db))
        self.assertEqual(out["status"], "error")
        self.assertTrue(self.db.query(TrackedTrader).one().copy_sells)

    def test_list_shows_the_setting(self):
        asyncio.run(sm.set_trader_copy_sells(WALLET, False, db=self.db))
        listed = asyncio.run(sm.list_tracked_traders(db=self.db))
        self.assertIs(listed["traders"][0]["copy_sells"], False)

    def test_re_adding_an_inactive_wallet_keeps_hold(self):
        trader = self.db.query(TrackedTrader).one()
        trader.copy_sells, trader.is_active = False, False
        self.db.commit()
        with mock.patch.object(sm, "seed_wallet_rates", lambda db, wallet, nba, nfl: {"nba": nba, "nfl": nfl}):
            asyncio.run(sm.add_tracked_trader(WALLET, nba_win_rate=55.0, nfl_win_rate=55.0, db=self.db))
        trader = self.db.query(TrackedTrader).one()
        self.assertTrue(trader.is_active)
        self.assertFalse(trader.copy_sells)


if __name__ == "__main__":
    unittest.main()
