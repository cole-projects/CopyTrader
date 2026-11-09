from datetime import datetime
from sqlalchemy import Column, String, Float, Integer, Boolean, DateTime, Text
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

    paper_mode = Column(Boolean, default=True)
    live_trading_enabled = Column(Boolean, default=False)

    price_recovery_monitoring_enabled = Column(Boolean, default=True)
    copy_mode = Column(String(50), default="single_trader")
    copy_source_exits = Column(Boolean, default=True)
    automation_paused = Column(Boolean, default=True)
    paper_automation_paused = Column(Boolean, default=True)

    active_trader_wallet = Column(String(255), nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    notes = Column(Text, nullable=True)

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
