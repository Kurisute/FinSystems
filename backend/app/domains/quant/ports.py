from __future__ import annotations

from typing import Any, Protocol

from app.domains.quant.entities import BacktestSession, StrategyDefinition


class StrategyRepository(Protocol):
    def list_strategies(self) -> list[StrategyDefinition]: ...
    def get_strategy(self, strategy_id: str) -> StrategyDefinition | None: ...
    def save_strategy(
        self,
        name: str,
        code: str,
        description: str = "",
        default_params: dict[str, Any] | None = None,
        strategy_id: str | None = None,
    ) -> StrategyDefinition: ...
    def delete_strategy(self, strategy_id: str) -> bool: ...


class BacktestSessionRepository(Protocol):
    def save_session(
        self,
        strategy_id: str | None,
        strategy_name: str,
        symbol: str,
        start_date: str,
        end_date: str,
        initial_cash: float,
        params: dict[str, Any],
        metrics: dict[str, Any],
        equity_curve: list[dict[str, Any]],
        trades: list[dict[str, Any]],
    ) -> BacktestSession: ...

    def list_sessions_summary(self, limit: int = 20) -> list[dict[str, Any]]: ...
