from __future__ import annotations

from datetime import datetime
import json
import sqlite3
from typing import Any
import uuid

from app.domains.quant.entities import BacktestSession, StrategyDefinition
from app.infrastructure.db.sqlite_manager import SqliteConnectionManager, sqlite_manager

BUILTIN_STRATEGIES: list[dict[str, Any]] = [
    {
        "id": "sma_crossover",
        "name": "双均线趋势跟踪策略 (SMA Crossover)",
        "description": "当短期均线金叉长期均线且成交量放大时满仓买入，死叉时清仓。自动适配 A 股 T+1 与港股 T+0 制度。",
        "default_params": {"fast_window": 10, "slow_window": 30, "position_pct": 0.95},
        "code": '''class CustomStrategy(Strategy):
    """双均线趋势跟踪策略"""

    def on_init(self):
        self.fast_window = int(self.params.get("fast_window", 10))
        self.slow_window = int(self.params.get("slow_window", 30))
        self.position_pct = float(self.params.get("position_pct", 0.95))

    def on_bar(self, bar):
        closes = self.history("close", self.slow_window + 1)
        if len(closes) < self.slow_window + 1:
            return

        prev_fast = sum(closes[-self.fast_window - 1 : -1]) / self.fast_window
        prev_slow = sum(closes[-self.slow_window - 1 : -1]) / self.slow_window
        curr_fast = sum(closes[-self.fast_window :]) / self.fast_window
        curr_slow = sum(closes[-self.slow_window :]) / self.slow_window

        # 金叉买入
        if prev_fast <= prev_slow and curr_fast > curr_slow and self.position == 0:
            self.order_target_percent(self.position_pct, reason=f"SMA{self.fast_window} 上穿 SMA{self.slow_window}")
        # 死叉卖出
        elif prev_fast >= prev_slow and curr_fast < curr_slow and self.position > 0:
            self.order_target_percent(0.0, reason=f"SMA{self.fast_window} 下穿 SMA{self.slow_window}")
''',
    },
    {
        "id": "rsi_mean_reversion",
        "name": "RSI 超跌均值回归策略 (RSI Reversion)",
        "description": "利用相对强弱指标 RSI 捕捉优质蓝筹阶段性超卖买点（RSI < 30 分批或满仓介入，RSI > 70 止盈兑现）。",
        "default_params": {"rsi_period": 14, "oversold": 30, "overbought": 70, "position_pct": 0.90},
        "code": '''class CustomStrategy(Strategy):
    """RSI 超跌均值回归策略"""

    def on_init(self):
        self.period = int(self.params.get("rsi_period", 14))
        self.oversold = float(self.params.get("oversold", 30))
        self.overbought = float(self.params.get("overbought", 70))
        self.position_pct = float(self.params.get("position_pct", 0.90))

    def on_bar(self, bar):
        closes = self.history("close", self.period + 1)
        if len(closes) < self.period + 1:
            return

        gains, losses = [], []
        for i in range(1, len(closes)):
            diff = closes[i] - closes[i - 1]
            gains.append(max(diff, 0.0))
            losses.append(max(-diff, 0.0))

        avg_gain = sum(gains) / self.period
        avg_loss = sum(losses) / self.period
        rsi = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))

        if rsi < self.oversold and self.position == 0:
            self.order_target_percent(self.position_pct, reason=f"RSI={rsi:.1f} 进入超卖区间(<{self.oversold})")
        elif rsi > self.overbought and self.position > 0:
            self.order_target_percent(0.0, reason=f"RSI={rsi:.1f} 进入超买区间(>{self.overbought})")
''',
    },
    {
        "id": "donchian_volume_breakout",
        "name": "唐奇安通道放量突破策略 (Volume Breakout)",
        "description": "价格突破过去 N 日最高价且当日成交量高于过去 20 日均量 1.3 倍时追入，跌破 M 日最低价或触发跟踪止损退出。",
        "default_params": {"entry_lookback": 20, "exit_lookback": 10, "vol_mult": 1.25, "stop_loss_pct": 0.08},
        "code": '''class CustomStrategy(Strategy):
    """唐奇安通道 + 量比确认突破策略"""

    def on_init(self):
        self.entry_n = int(self.params.get("entry_lookback", 20))
        self.exit_n = int(self.params.get("exit_lookback", 10))
        self.vol_mult = float(self.params.get("vol_mult", 1.25))
        self.stop_loss_pct = float(self.params.get("stop_loss_pct", 0.08))
        self.entry_price = 0.0

    def on_bar(self, bar):
        highs = self.history("high", self.entry_n + 1)
        lows = self.history("low", self.exit_n + 1)
        vols = self.history("volume", 21)
        if len(highs) < self.entry_n + 1 or len(vols) < 21:
            return

        prev_highest = max(highs[:-1])
        prev_lowest = min(lows[:-1])
        avg_vol = sum(vols[:-1]) / 20.0

        if self.position == 0:
            if bar["close"] > prev_highest and bar["volume"] >= avg_vol * self.vol_mult:
                self.entry_price = bar["close"]
                self.order_target_percent(0.95, reason=f"放量突破{self.entry_n}日高点({prev_highest:.2f})")
        else:
            if bar["close"] < prev_lowest:
                self.order_target_percent(0.0, reason=f"跌破{self.exit_n}日通道下轨({prev_lowest:.2f})")
            elif self.entry_price > 0 and bar["close"] <= self.entry_price * (1.0 - self.stop_loss_pct):
                self.order_target_percent(0.0, reason=f"触发{self.stop_loss_pct*100:.1f}%固定止损")
''',
    },
]


class SqliteStrategyRepository:
    """Repository for `StrategyDefinition` Aggregate Root (Quant Bounded Context)."""

    def __init__(self, manager: SqliteConnectionManager | None = None) -> None:
        self._db = manager or sqlite_manager
        self._seed_builtins()

    def _seed_builtins(self) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with self._db.lock, self._db.connect() as conn:
            for tpl in BUILTIN_STRATEGIES:
                exists = conn.execute("SELECT 1 FROM strategies WHERE id = ?", (tpl["id"],)).fetchone()
                if not exists:
                    conn.execute(
                        """
                        INSERT INTO strategies (id, name, description, code, default_params_json, is_builtin, updated_at)
                        VALUES (?, ?, ?, ?, ?, 1, ?)
                        """,
                        (
                            tpl["id"],
                            tpl["name"],
                            tpl["description"],
                            tpl["code"],
                            json.dumps(tpl["default_params"], ensure_ascii=False),
                            now,
                        ),
                    )

    @staticmethod
    def _hydrate(row: sqlite3.Row) -> StrategyDefinition:
        d = dict(row)
        return StrategyDefinition(
            id=d["id"],
            name=d["name"],
            description=d.get("description") or "",
            code=d["code"],
            default_params=json.loads(d.get("default_params_json") or "{}"),
            is_builtin=bool(d.get("is_builtin", 0)),
            updated_at=d["updated_at"],
        )

    def list_strategies(self) -> list[StrategyDefinition]:
        with self._db.lock, self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM strategies ORDER BY is_builtin DESC, updated_at DESC"
            ).fetchall()
            return [self._hydrate(r) for r in rows]

    def get_strategy(self, strategy_id: str) -> StrategyDefinition | None:
        with self._db.lock, self._db.connect() as conn:
            row = conn.execute("SELECT * FROM strategies WHERE id = ?", (strategy_id,)).fetchone()
            return self._hydrate(row) if row else None

    def save_strategy(
        self,
        name: str,
        code: str,
        description: str = "",
        default_params: dict[str, Any] | None = None,
        strategy_id: str | None = None,
    ) -> StrategyDefinition:
        now = datetime.now().isoformat(timespec="seconds")
        sid = strategy_id or f"custom_{uuid.uuid4().hex[:8]}"
        params_json = json.dumps(default_params or {}, ensure_ascii=False)
        with self._db.lock, self._db.connect() as conn:
            existing = conn.execute("SELECT is_builtin FROM strategies WHERE id = ?", (sid,)).fetchone()
            is_builtin = existing["is_builtin"] if existing else 0
            conn.execute(
                """
                INSERT INTO strategies (id, name, description, code, default_params_json, is_builtin, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = EXCLUDED.name,
                    description = EXCLUDED.description,
                    code = EXCLUDED.code,
                    default_params_json = EXCLUDED.default_params_json,
                    updated_at = EXCLUDED.updated_at
                """,
                (sid, name, description, code, params_json, is_builtin, now),
            )
        saved = self.get_strategy(sid)
        assert saved is not None
        return saved

    def delete_strategy(self, strategy_id: str) -> bool:
        with self._db.lock, self._db.connect() as conn:
            cur = conn.execute(
                "DELETE FROM strategies WHERE id = ? AND is_builtin = 0", (strategy_id,)
            )
            return cur.rowcount > 0


class SqliteBacktestSessionRepository:
    """Repository for `BacktestSession` Aggregate Root (Quant Bounded Context)."""

    def __init__(self, manager: SqliteConnectionManager | None = None) -> None:
        self._db = manager or sqlite_manager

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
    ) -> BacktestSession:
        run_id = f"bt_{uuid.uuid4().hex[:10]}"
        now = datetime.now().isoformat(timespec="seconds")
        with self._db.lock, self._db.connect() as conn:
            conn.execute(
                """
                INSERT INTO backtest_runs (
                    id, strategy_id, strategy_name, symbol, start_date, end_date,
                    initial_cash, params_json, metrics_json, equity_curve_json, trades_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    strategy_id,
                    strategy_name,
                    symbol,
                    start_date,
                    end_date,
                    initial_cash,
                    json.dumps(params, ensure_ascii=False),
                    json.dumps(metrics, ensure_ascii=False),
                    json.dumps(equity_curve, ensure_ascii=False),
                    json.dumps(trades, ensure_ascii=False),
                    now,
                ),
            )
        return BacktestSession(
            id=run_id,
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
            created_at=now,
        )

    def list_sessions_summary(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._db.lock, self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, strategy_id, strategy_name, symbol, start_date, end_date,
                       initial_cash, params_json, metrics_json, created_at
                FROM backtest_runs
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["params"] = json.loads(d.pop("params_json") or "{}")
                d["metrics"] = json.loads(d.pop("metrics_json") or "{}")
                out.append(d)
            return out


strategy_repo = SqliteStrategyRepository()
backtest_session_repo = SqliteBacktestSessionRepository()
