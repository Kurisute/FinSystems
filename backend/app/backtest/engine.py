from __future__ import annotations

from typing import Any

from app.application.quant_service import quant_service
from app.domains.quant.matcher import BacktestMatcherEngine, PendingOrder, Strategy, compile_strategy_class

__all__ = [
    "BacktestMatcherEngine",
    "PendingOrder",
    "Strategy",
    "compile_strategy_class",
    "run_backtest",
]


def run_backtest(
    symbol: str,
    code: str,
    params: dict[str, Any] | None = None,
    start_date: str = "2023-01-01",
    end_date: str = "2026-12-31",
    initial_cash: float = 1_000_000.0,
    commission_rate: float | None = None,
    slippage_bps: float = 5.0,
    adjust: str = "hfq",
) -> dict[str, Any]:
    """Compatibility wrapper delegating to `quant_service.execute_backtest_only`."""
    return quant_service.execute_backtest_only(
        raw_symbol=symbol,
        code=code,
        params=params,
        start_date=start_date,
        end_date=end_date,
        initial_cash=initial_cash,
        commission_rate=commission_rate,
        slippage_bps=slippage_bps,
        adjust=adjust,
    )
