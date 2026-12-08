from __future__ import annotations

from typing import Any

from app.domains.quant.matcher import BacktestMatcherEngine
from app.domains.shared.value_objects import DateRange, SymbolId
from app.infrastructure.repositories.quant_repo import backtest_session_repo, strategy_repo
from app.providers.market_provider import market_provider


class QuantApplicationService:
    """Application Use-Case Service orchestrating Strategy management and Backtest execution."""

    def list_strategies(self) -> list[dict[str, Any]]:
        return [s.to_dict() for s in strategy_repo.list_strategies()]

    def save_strategy(
        self,
        name: str,
        code: str,
        description: str = "",
        default_params: dict[str, Any] | None = None,
        strategy_id: str | None = None,
    ) -> dict[str, Any]:
        saved = strategy_repo.save_strategy(
            name=name,
            code=code,
            description=description,
            default_params=default_params,
            strategy_id=strategy_id,
        )
        return saved.to_dict()

    def delete_strategy(self, strategy_id: str) -> bool:
        return strategy_repo.delete_strategy(strategy_id)

    def execute_backtest_only(
        self,
        raw_symbol: str,
        code: str,
        params: dict[str, Any] | None = None,
        start_date: str = "2023-01-01",
        end_date: str = "2026-12-31",
        initial_cash: float = 1_000_000.0,
        commission_rate: float | None = None,
        slippage_bps: float = 5.0,
        adjust: str = "hfq",
    ) -> dict[str, Any]:
        sym = SymbolId.parse(raw_symbol)
        dr = DateRange(start_date=start_date, end_date=end_date)
        bars = market_provider.fetch_klines(
            symbol=sym.symbol,
            period="day",
            adjust=adjust,
            count=1500,
            start_date=dr.start_date,
            end_date=dr.end_date,
        )
        bars = [b for b in bars if dr.start_date <= b["trade_date"] <= dr.end_date]
        return BacktestMatcherEngine.execute(
            symbol_id=sym,
            bars=bars,
            code=code,
            params=params,
            initial_cash=initial_cash,
            commission_rate=commission_rate,
            slippage_bps=slippage_bps,
        )

    def run_and_record_backtest(
        self,
        strategy_id: str | None,
        strategy_name: str,
        raw_symbol: str,
        code: str,
        params: dict[str, Any] | None = None,
        start_date: str = "2023-01-01",
        end_date: str = "2026-12-31",
        initial_cash: float = 1_000_000.0,
        commission_rate: float | None = None,
        slippage_bps: float = 5.0,
        adjust: str = "hfq",
    ) -> dict[str, Any]:
        res = self.execute_backtest_only(
            raw_symbol=raw_symbol,
            code=code,
            params=params,
            start_date=start_date,
            end_date=end_date,
            initial_cash=initial_cash,
            commission_rate=commission_rate,
            slippage_bps=slippage_bps,
            adjust=adjust,
        )
        session = backtest_session_repo.save_session(
            strategy_id=strategy_id,
            strategy_name=strategy_name,
            symbol=res["symbol"],
            start_date=start_date,
            end_date=end_date,
            initial_cash=initial_cash,
            params=params or {},
            metrics=res["metrics"],
            equity_curve=res["equity_curve"],
            trades=res["trades"],
        )
        return session.to_dict()

    def list_recent_sessions(self, limit: int = 20) -> list[dict[str, Any]]:
        return backtest_session_repo.list_sessions_summary(limit)


quant_service = QuantApplicationService()
