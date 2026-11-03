import os
from pydantic_settings import BaseSettings
from pathlib import Path

# Find .env by walking up from current module
def find_env_file():
    current = Path(__file__).parent
    while current != current.parent:
        env_file = current.parent.parent / ".env"
        if env_file.exists():
            return env_file
        current = current.parent
    return None

class Settings(BaseSettings):
    database_url: str
    anthropic_api_key: str = ""
    brave_api_key: str = ""
    serpapi_key: str = ""
    polymarket_key_id: str = ""
    polymarket_secret_key: str = ""
    polymarket_wallet_address: str = ""

    paper_mode: bool = True
    live_trading: bool = False

    fixed_stake_usd: float = 3.0
    max_open_exposure_usd: float = 15.0
    max_price_difference_cents: float = 2.0
    max_signal_age_seconds: int = 120

    class Config:
        env_file = find_env_file()
        case_sensitive = False


settings = Settings()


class ExecutionMode:
    """Fresh paper/live flags. Live orders require paper off and live on."""

    def __init__(self, paper_mode: bool, live_trading: bool):
        self.paper_mode = paper_mode
        self.live_trading = live_trading

    @property
    def allows_live_orders(self) -> bool:
        return self.paper_mode is False and self.live_trading is True


def _flag_value(text: str, default: bool) -> bool:
    cleaned = text.strip().strip('"').strip("'")
    if cleaned == "":
        return default
    return cleaned.lower() in {"1", "true", "yes", "on"}


def read_execution_mode() -> ExecutionMode:
    """Re-read PAPER_MODE and LIVE_TRADING from .env, or from the process environment when hosted."""
    paper_mode = True
    live_trading = False
    env_file = find_env_file()
    if env_file is None or not env_file.exists():
        paper_mode = _flag_value(os.environ.get("PAPER_MODE", ""), True)
        live_trading = _flag_value(os.environ.get("LIVE_TRADING", ""), False)
        return ExecutionMode(paper_mode, live_trading)

    for raw_line in env_file.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key == "PAPER_MODE":
            paper_mode = _flag_value(value, True)
        elif key == "LIVE_TRADING":
            live_trading = _flag_value(value, False)
    return ExecutionMode(paper_mode, live_trading)
