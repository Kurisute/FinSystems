from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.infrastructure.db.sqlite_manager import SqliteConnectionManager, sqlite_manager
from app.infrastructure.repositories.quant_repo import (
    BUILTIN_STRATEGIES,
    SqliteBacktestSessionRepository,
    SqliteStrategyRepository,
    backtest_session_repo,
    strategy_repo,
)
from app.infrastructure.repositories.valuation_repo import (
    SqliteValuationRepository,
    valuation_repo,
)
from app.infrastructure.repositories.workspace_repo import (
    DEFAULT_USER_SETTINGS,
    DEFAULT_WATCHLIST_SEEDS,
    SqliteAlertRepository,
    SqlitePreferencesRepository,
    SqliteWatchlistRepository,
    alert_repo,
    deep_merge_dict as _deep_merge_dict,
    preferences_repo,
    watchlist_repo,
)

__all__ = [
    "BUILTIN_STRATEGIES",
    "DEFAULT_USER_SETTINGS",
    "DEFAULT_WATCHLIST_SEEDS",
    "SQLiteStore",
    "_deep_merge_dict",
    "sqlite_store",
]


class SQLiteStore:
    """Compatibility Facade delegating to DDD SQLite Repositories (`workspace`, `quant`, `valuation`)."""

    def __init__(self, db_path: str | None = None) -> None:
        if db_path is None or str(db_path) == str(settings.sqlite_path):
            self._mgr = sqlite_manager
            self._wl_repo = watchlist_repo
            self._pref_repo = preferences_repo
            self._alert_repo = alert_repo
            self._strat_repo = strategy_repo
            self._bt_repo = backtest_session_repo
            self._val_repo = valuation_repo
        else:
            self._mgr = SqliteConnectionManager(db_path)
            self._wl_repo = SqliteWatchlistRepository(self._mgr)
            self._pref_repo = SqlitePreferencesRepository(self._mgr)
            self._alert_repo = SqliteAlertRepository(self._mgr)
            self._strat_repo = SqliteStrategyRepository(self._mgr)
            self._bt_repo = SqliteBacktestSessionRepository(self._mgr)
            self._val_repo = SqliteValuationRepository(self._mgr)
        self.db_path = self._mgr.db_path

    # --- Workspace: Watchlist & Groups ---
    def list_watchlist(self) -> list[dict[str, Any]]:
        return [e.to_dict() for e in self._wl_repo.list_entries()]

    def list_watchlist_groups(self) -> list[dict[str, Any]]:
        return [g.to_dict() for g in self._wl_repo.list_groups()]

    def upsert_watchlist_group(self, name: str, color: str | None = None) -> dict[str, Any]:
        return self._wl_repo.upsert_group(name, color).to_dict()

    def update_watchlist_group(
        self,
        group_name: str,
        new_name: str | None = None,
        color: str | None = None,
        member_symbols: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        return [
            g.to_dict()
            for g in self._wl_repo.update_group(group_name, new_name, color, member_symbols)
        ]

    def reorder_watchlist_groups(self, ordered_names: list[str]) -> list[dict[str, Any]]:
        return [g.to_dict() for g in self._wl_repo.reorder_groups(ordered_names)]

    def delete_watchlist_group(self, group_name: str) -> list[dict[str, Any]]:
        return [g.to_dict() for g in self._wl_repo.delete_group(group_name)]

    def set_watchlist_item_groups(self, symbol: str, groups: list[str]) -> dict[str, Any]:
        return self._wl_repo.set_entry_groups(symbol, groups).to_dict()

    def upsert_watchlist_item(
        self,
        symbol: str,
        name: str,
        market: str,
        group_name: str = "默认自选",
        groups: list[str] | None = None,
        target_buy_price: float | None = None,  # Deprecated & ignored (DDD: Valuation owns anchors)
        intrinsic_value: float | None = None,   # Deprecated & ignored (DDD: Valuation owns anchors)
        notes: str | None = None,
    ) -> dict[str, Any]:
        _ = (target_buy_price, intrinsic_value)
        return self._wl_repo.upsert_entry(
            symbol=symbol,
            name=name,
            market=market,
            group_name=group_name,
            groups=groups,
            notes=notes,
        ).to_dict()

    def remove_watchlist_item(self, symbol: str) -> bool:
        return self._wl_repo.remove_entry(symbol)

    # --- Quant: Strategies & Backtests ---
    def list_strategies(self) -> list[dict[str, Any]]:
        return [s.to_dict() for s in self._strat_repo.list_strategies()]

    def get_strategy(self, strategy_id: str) -> dict[str, Any] | None:
        s = self._strat_repo.get_strategy(strategy_id)
        return s.to_dict() if s else None

    def save_strategy(
        self,
        name: str,
        code: str,
        description: str = "",
        default_params: dict[str, Any] | None = None,
        strategy_id: str | None = None,
    ) -> dict[str, Any]:
        return self._strat_repo.save_strategy(
            name=name,
            code=code,
            description=description,
            default_params=default_params,
            strategy_id=strategy_id,
        ).to_dict()

    def delete_strategy(self, strategy_id: str) -> bool:
        return self._strat_repo.delete_strategy(strategy_id)

    def save_backtest_run(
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
    ) -> dict[str, Any]:
        return self._bt_repo.save_session(
            strategy_id=strategy_id,
            strategy_name=strategy_name,
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            initial_cash=initial_cash,
            params=params,
            metrics=metrics,
            equity_curve=equity_curve,
            trades=trades,
        ).to_dict()

    def list_backtest_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        return self._bt_repo.list_sessions_summary(limit)

    # --- Valuation: Snapshots & Active Anchors ---
    def save_valuation_snapshot(
        self,
        symbol: str,
        name: str,
        model_type: str,
        params: dict[str, Any],
        result: dict[str, Any],
        notes: str = "",
        sync_to_watchlist: bool = True,
    ) -> dict[str, Any]:
        return self._val_repo.save(
            symbol=symbol,
            name=name,
            model_type=model_type,
            params=params,
            result=result,
            notes=notes,
            pin_as_anchor=sync_to_watchlist,
        ).to_dict()

    def list_valuation_snapshots(self, symbol: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        return [r.to_dict() for r in self._val_repo.list_records(symbol, limit)]

    def delete_valuation_snapshot(self, snap_id: str) -> bool:
        deleted, _sym, _promoted = self._val_repo.delete_record(snap_id)
        return deleted

    def clear_valuation_snapshots(self, symbol: str | None = None) -> int:
        return self._val_repo.clear_records(symbol)

    # --- Workspace: User Settings & Alert History ---
    def get_user_settings(self) -> dict[str, Any]:
        return self._pref_repo.get_settings()

    def update_user_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        return self._pref_repo.update_settings(patch)

    def reset_user_settings(self) -> dict[str, Any]:
        return self._pref_repo.reset_settings()

    def has_recent_alert(self, symbol: str, rule_type: str, cooldown_minutes: int) -> bool:
        return self._alert_repo.has_recent_alert(symbol, rule_type, cooldown_minutes)

    def insert_alert_record(
        self,
        symbol: str,
        name: str,
        rule_type: str,
        severity: str,
        title: str,
        message: str,
        price: float | None = None,
        threshold_value: float | None = None,
        channels: list[str] | None = None,
    ) -> dict[str, Any]:
        return self._alert_repo.insert_alert(
            symbol=symbol,
            name=name,
            rule_type=rule_type,
            severity=severity,
            title=title,
            message=message,
            price=price,
            threshold_value=threshold_value,
            channels=channels,
        ).to_dict()

    def list_alert_history(self, limit: int = 40, unread_only: bool = False) -> list[dict[str, Any]]:
        return [a.to_dict() for a in self._alert_repo.list_alerts(limit, unread_only)]

    def count_unread_alerts(self) -> int:
        return self._alert_repo.count_unread()

    def mark_alerts_read(self, alert_id: str | None = None) -> int:
        return self._alert_repo.mark_read(alert_id)

    def clear_alert_history(self) -> int:
        return self._alert_repo.clear_all()


sqlite_store = SQLiteStore()
