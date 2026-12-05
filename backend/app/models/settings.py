from datetime import datetime
from sqlalchemy import Column, String, Float, Integer, Boolean, DateTime, Text, true as sa_true
from app.database import Base


class StrategySettings(Base):
    __tablename__ = "strategy_settings"

    id = Column(String(36), primary_key=True, default="singleton")

    fixed_stake_usd = Column(Float, default=3.0)
    max_open_exposure_usd = Column(Float, default=15.0)
    max_price_difference_cents = Column(Float, default=2.0)
    max_signal_age_seconds = Column(Integer, default=120)

    paper_fixed_stake_usd = Column(Float, default=5.0)
    paper_max_open_exposure_usd = Column(Float, default=50.0)
    paper_max_price_difference_cents = Column(Float, default=5.0)
    paper_max_signal_age_seconds = Column(Integer, default=180)

    sizing_mode = Column(String(32), default="kelly")
    kelly_fraction = Column(Float, default=0.25)
    kelly_bankroll_usd = Column(Float, default=15.0)
    kelly_probability_source = Column(String(32), default="manual")
    kelly_edge = Column(Float, default=0.30)
    kelly_one_bet_per_game = Column(Boolean, default=True)

    paper_sizing_mode = Column(String(32), default="kelly")
    paper_kelly_fraction = Column(Float, default=0.25)
    paper_kelly_bankroll_usd = Column(Float, default=50.0)
    paper_kelly_probability_source = Column(String(32), default="manual")
    paper_kelly_edge = Column(Float, default=0.30)
    paper_kelly_one_bet_per_game = Column(Boolean, default=True)

    backtest_fixed_stake_usd = Column(Float, default=5.0)
    backtest_max_open_exposure_usd = Column(Float, default=50.0)
    backtest_max_price_difference_cents = Column(Float, default=5.0)
    backtest_max_signal_age_seconds = Column(Integer, default=180)
    backtest_sizing_mode = Column(String(32), default="kelly")
    backtest_kelly_fraction = Column(Float, default=0.25)
    backtest_kelly_bankroll_usd = Column(Float, default=50.0)
    backtest_kelly_probability_source = Column(String(32), default="manual")
    backtest_kelly_edge = Column(Float, default=0.30)
    backtest_kelly_one_bet_per_game = Column(Boolean, default=True)

    # Skip his buys priced under this many cents. 0 = off. Longshots under ~30¢ lost money in his history.
    min_entry_price_cents = Column(Float, default=0.0)
    paper_min_entry_price_cents = Column(Float, default=0.0)
    backtest_min_entry_price_cents = Column(Float, default=0.0)

    paper_mode = Column(Boolean, default=True)
    live_trading_enabled = Column(Boolean, default=False)

    price_recovery_monitoring_enabled = Column(Boolean, default=True)
    copy_mode = Column(String(50), default="single_trader")
    copy_source_exits = Column(Boolean, default=True)
    # Paper book: sell when the paper wallet sells (True) or hold every paper copy to settlement.
    paper_copy_source_exits = Column(Boolean, default=True, server_default=sa_true(), nullable=False)
    automation_paused = Column(Boolean, default=True)
    paper_automation_paused = Column(Boolean, default=True)

    active_trader_wallet = Column(String(255), nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    notes = Column(Text, nullable=True)

    def min_entry_price(self, live: bool = True, book: str | None = None) -> float:
        """Lowest price (0-1) this book will copy a buy at. 0.0 means no floor."""
        text = (book or "").strip().lower()
        if text not in ("live", "paper", "backtest"):
            text = "live" if live else "paper"
        cents = {
            "live": self.min_entry_price_cents,
            "paper": self.paper_min_entry_price_cents,
            "backtest": self.backtest_min_entry_price_cents,
        }[text]
        return max(0.0, min(float(cents or 0.0), 99.0)) / 100.0

    def below_min_entry_price(self, price, live: bool = True, book: str | None = None) -> bool:
        floor = self.min_entry_price(live=live, book=book)
        if floor <= 0 or price is None:
            return False
        try:
            return float(price) < floor - 1e-9
        except (TypeError, ValueError):
            return False

    def copy_limits(self, live: bool = True, book: str | None = None) -> tuple[float, float, float, int]:
        """Stake, exposure, price-difference cents, and max age for this book."""
        text = (book or "").strip().lower()
        if text not in ("live", "paper", "backtest"):
            text = "live" if live else "paper"
        if text == "live":
            return (
                self.fixed_stake_usd or 3.0,
                self.max_open_exposure_usd or 15.0,
                self.max_price_difference_cents or 2.0,
                self.max_signal_age_seconds or 120,
            )
        if text == "backtest":
            return (
                self.backtest_fixed_stake_usd or 5.0,
                self.backtest_max_open_exposure_usd or 50.0,
                self.backtest_max_price_difference_cents or 5.0,
                self.backtest_max_signal_age_seconds or 180,
            )
        return (
            self.paper_fixed_stake_usd or 5.0,
            self.paper_max_open_exposure_usd or 50.0,
            self.paper_max_price_difference_cents or 5.0,
            self.paper_max_signal_age_seconds or 180,
        )
