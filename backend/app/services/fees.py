"""Taker fee on close. docs/PAPER_TRADING.md: real Polymarket charges 2%."""

TAKER_FEE_RATE = 0.02


def net_exit_value(gross: float) -> float:
    """Exit notional after the 2% taker fee."""
    return float(gross) * (1.0 - TAKER_FEE_RATE)
