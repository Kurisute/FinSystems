from __future__ import annotations

import copy
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta
from typing import Any

from app.core.config import settings


DEFAULT_USER_SETTINGS: dict[str, Any] = {
    "ui": {
        "theme": "dark",            # "dark" | "light" | "system"
        "up_down_color": "cn",      # "cn" (红涨绿跌) | "intl" (绿涨红跌)
        "compact_mode": False,
    },
    "market": {
        "primary_provider": "tencent",  # "tencent" | "eastmoney" | "sina" | "akshare" | "offline"
        "auto_fallback": True,
        "request_timeout_sec": 6.0,
        "tushare_token": "",
        "fred_api_key": "",
        "custom_http_proxy": "",
    },
    "polling": {
        "quote_poll_interval_sec": settings.quote_poll_interval_sec,
        "background_refresh_interval_sec": 30,
        "only_trading_hours": False,
    },
    "notifications": {
        "enabled": True,
        "desktop_native_enabled": True,
        "in_app_banner_enabled": True,
        "sound_enabled": True,
        "webhook_enabled": False,
        "webhook_provider": "feishu",   # "feishu" | "dingtalk" | "wecom" | "bark" | "telegram" | "custom"
        "webhook_url": "",
        "webhook_secret": "",
        "cooldown_minutes": 30,
        "rules": {
            "below_target_buy": True,
            "reach_intrinsic_value": True,
            "pct_change_alert": True,
            "pct_change_threshold": 5.0,
        },
    },
}


def _deep_merge_dict(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge_dict(merged[k], v)
        elif v is not None:
            merged[k] = v
    return merged


DEFAULT_WATCHLIST = [
    ("600519.SH", "贵州茅台", "CN", "核心消费", 1350.0, 1680.0, "高端白酒龙头，现金流充沛"),
    ("000858.SZ", "五粮液", "CN", "核心消费", 115.0, 152.0, "浓香龙头，高分红率"),
    ("300750.SZ", "宁德时代", "CN", "新能源制造", 210.0, 275.0, "全球动力与储能电池龙头"),
    ("600036.SH", "招商银行", "CN", "金融高股息", 33.0, 42.5, "零售银行标杆，DDM/PB-ROE跟踪"),
    ("00700.HK", "腾讯控股", "HK", "港股科技", 330.0, 460.0, "社交与游戏生态现金牛+持续回购"),
    ("03690.HK", "美团-W", "HK", "港股科技", 115.0, 158.0, "本地生活核心壁垒"),
    ("09988.HK", "阿里巴巴-W", "HK", "港股科技", 78.0, 112.0, "电商+云计算+高额股东回报"),
    ("00941.HK", "中国移动", "HK", "港股红利", 66.0, 86.0, "高股息防御性自由现金流标的"),
]


BUILTIN_STRATEGIES = [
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


class SQLiteStore:
    """Thread-safe SQLite store for user watchlists, strategies, backtest runs, and DCF snapshots."""

    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = str(db_path or settings.sqlite_path)
        self._lock = threading.RLock()
        self._settings_cache: dict[str, Any] | None = None
        self._init_schema()
        self._seed_defaults()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS watchlist (
                    symbol TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    market TEXT NOT NULL,
                    group_name TEXT DEFAULT '默认自选',
                    target_buy_price REAL,
                    intrinsic_value REAL,
                    notes TEXT DEFAULT '',
                    sort_order INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS strategies (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    code TEXT NOT NULL,
                    default_params_json TEXT DEFAULT '{}',
                    is_builtin INTEGER DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS backtest_runs (
                    id TEXT PRIMARY KEY,
                    strategy_id TEXT,
                    strategy_name TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    start_date TEXT NOT NULL,
                    end_date TEXT NOT NULL,
                    initial_cash REAL NOT NULL,
                    params_json TEXT DEFAULT '{}',
                    metrics_json TEXT NOT NULL,
                    equity_curve_json TEXT NOT NULL,
                    trades_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS valuation_snapshots (
                    id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    name TEXT NOT NULL,
                    model_type TEXT NOT NULL,
                    params_json TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS user_settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS alert_history (
                    id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    name TEXT NOT NULL,
                    rule_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    price REAL,
                    threshold_value REAL,
                    channels_json TEXT DEFAULT '[]',
                    is_read INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                """
            )

    def _seed_defaults(self) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0]
            if count == 0:
                for idx, (sym, name, mkt, grp, target_px, iv, notes) in enumerate(DEFAULT_WATCHLIST):
                    conn.execute(
                        """
                        INSERT INTO watchlist (
                            symbol, name, market, group_name, target_buy_price, intrinsic_value, notes, sort_order, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (sym, name, mkt, grp, target_px, iv, notes, idx, now),
                    )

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

    # --- Watchlist CRUD ---
    def list_watchlist(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM watchlist ORDER BY sort_order ASC, created_at ASC").fetchall()
            return [dict(r) for r in rows]

    def upsert_watchlist_item(
        self,
        symbol: str,
        name: str,
        market: str,
        group_name: str = "默认自选",
        target_buy_price: float | None = None,
        intrinsic_value: float | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT * FROM watchlist WHERE symbol = ?", (symbol,)).fetchone()
            if existing:
                cur = dict(existing)
                conn.execute(
                    """
                    UPDATE watchlist
                    SET name = ?,
                        group_name = ?,
                        target_buy_price = ?,
                        intrinsic_value = ?,
                        notes = ?
                    WHERE symbol = ?
                    """,
                    (
                        name or cur["name"],
                        group_name or cur["group_name"],
                        target_buy_price if target_buy_price is not None else cur["target_buy_price"],
                        intrinsic_value if intrinsic_value is not None else cur["intrinsic_value"],
                        notes if notes is not None else cur["notes"],
                        symbol,
                    ),
                )
            else:
                max_order = conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM watchlist").fetchone()[0]
                conn.execute(
                    """
                    INSERT INTO watchlist (
                        symbol, name, market, group_name, target_buy_price, intrinsic_value, notes, sort_order, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (symbol, name, market, group_name, target_buy_price, intrinsic_value, notes or "", max_order + 1, now),
                )
            row = conn.execute("SELECT * FROM watchlist WHERE symbol = ?", (symbol,)).fetchone()
            return dict(row)

    def remove_watchlist_item(self, symbol: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM watchlist WHERE symbol = ?", (symbol,))
            return cur.rowcount > 0

    # --- Strategies & Backtests ---
    def list_strategies(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM strategies ORDER BY is_builtin DESC, updated_at DESC").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["default_params"] = json.loads(d.pop("default_params_json") or "{}")
                d["is_builtin"] = bool(d["is_builtin"])
                out.append(d)
            return out

    def get_strategy(self, strategy_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM strategies WHERE id = ?", (strategy_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["default_params"] = json.loads(d.pop("default_params_json") or "{}")
            d["is_builtin"] = bool(d["is_builtin"])
            return d

    def save_strategy(
        self,
        name: str,
        code: str,
        description: str = "",
        default_params: dict[str, Any] | None = None,
        strategy_id: str | None = None,
    ) -> dict[str, Any]:
        now = datetime.now().isoformat(timespec="seconds")
        sid = strategy_id or f"custom_{uuid.uuid4().hex[:8]}"
        params_json = json.dumps(default_params or {}, ensure_ascii=False)
        with self._lock, self._connect() as conn:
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
        return self.get_strategy(sid)  # type: ignore[return-value]

    def delete_strategy(self, strategy_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM strategies WHERE id = ? AND is_builtin = 0", (strategy_id,))
            return cur.rowcount > 0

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
        run_id = f"bt_{uuid.uuid4().hex[:10]}"
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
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
        return {
            "id": run_id,
            "strategy_id": strategy_id,
            "strategy_name": strategy_name,
            "symbol": symbol,
            "start_date": start_date,
            "end_date": end_date,
            "initial_cash": initial_cash,
            "params": params,
            "metrics": metrics,
            "equity_curve": equity_curve,
            "trades": trades,
            "created_at": now,
        }

    def list_backtest_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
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
            out = []
            for r in rows:
                d = dict(r)
                d["params"] = json.loads(d.pop("params_json") or "{}")
                d["metrics"] = json.loads(d.pop("metrics_json") or "{}")
                out.append(d)
            return out

    # --- Valuation Snapshots ---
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
        snap_id = f"val_{uuid.uuid4().hex[:10]}"
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO valuation_snapshots (
                    id, symbol, name, model_type, params_json, result_json, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snap_id,
                    symbol,
                    name,
                    model_type,
                    json.dumps(params, ensure_ascii=False),
                    json.dumps(result, ensure_ascii=False),
                    notes,
                    now,
                ),
            )
            if sync_to_watchlist:
                iv = result.get("intrinsic_value_per_share")
                buy_px = result.get("margin_of_safety_price")
                conn.execute(
                    """
                    UPDATE watchlist
                    SET intrinsic_value = COALESCE(?, intrinsic_value),
                        target_buy_price = COALESCE(?, target_buy_price)
                    WHERE symbol = ?
                    """,
                    (iv, buy_px, symbol),
                )
        return {
            "id": snap_id,
            "symbol": symbol,
            "name": name,
            "model_type": model_type,
            "params": params,
            "result": result,
            "notes": notes,
            "created_at": now,
        }

    def list_valuation_snapshots(self, symbol: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if symbol:
                rows = conn.execute(
                    "SELECT * FROM valuation_snapshots WHERE symbol = ? ORDER BY created_at DESC LIMIT ?",
                    (symbol, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM valuation_snapshots ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["params"] = json.loads(d.pop("params_json") or "{}")
                d["result"] = json.loads(d.pop("result_json") or "{}")
                out.append(d)
            return out

    def delete_valuation_snapshot(self, snap_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM valuation_snapshots WHERE id = ?", (snap_id,))
            return cur.rowcount > 0

    def clear_valuation_snapshots(self, symbol: str | None = None) -> int:
        with self._lock, self._connect() as conn:
            if symbol:
                cur = conn.execute("DELETE FROM valuation_snapshots WHERE symbol = ?", (symbol,))
            else:
                cur = conn.execute("DELETE FROM valuation_snapshots")
            return cur.rowcount

    # --- User Settings & Alert History ---
    def get_user_settings(self) -> dict[str, Any]:
        with self._lock:
            if self._settings_cache is not None:
                return copy.deepcopy(self._settings_cache)
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT value_json FROM user_settings WHERE key = 'global'"
                ).fetchone()
                stored = json.loads(row["value_json"]) if row and row["value_json"] else {}
                merged = _deep_merge_dict(DEFAULT_USER_SETTINGS, stored)
                self._settings_cache = merged
                return copy.deepcopy(merged)

    def update_user_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock:
            current = self.get_user_settings()
            merged = _deep_merge_dict(current, patch)
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO user_settings (key, value_json, updated_at)
                    VALUES ('global', ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value_json = EXCLUDED.value_json,
                        updated_at = EXCLUDED.updated_at
                    """,
                    (json.dumps(merged, ensure_ascii=False), now),
                )
            self._settings_cache = merged
            return copy.deepcopy(merged)

    def reset_user_settings(self) -> dict[str, Any]:
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock:
            fresh = copy.deepcopy(DEFAULT_USER_SETTINGS)
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO user_settings (key, value_json, updated_at)
                    VALUES ('global', ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value_json = EXCLUDED.value_json,
                        updated_at = EXCLUDED.updated_at
                    """,
                    (json.dumps(fresh, ensure_ascii=False), now),
                )
            self._settings_cache = fresh
            return copy.deepcopy(fresh)

    def has_recent_alert(self, symbol: str, rule_type: str, cooldown_minutes: int) -> bool:
        if cooldown_minutes <= 0:
            return False
        cutoff = (datetime.now() - timedelta(minutes=cooldown_minutes)).isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM alert_history
                WHERE symbol = ? AND rule_type = ? AND created_at >= ?
                LIMIT 1
                """,
                (symbol, rule_type, cutoff),
            ).fetchone()
            return row is not None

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
        alert_id = f"alt_{uuid.uuid4().hex[:10]}"
        now = datetime.now().isoformat(timespec="seconds")
        ch_list = channels or []
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO alert_history (
                    id, symbol, name, rule_type, severity, title, message,
                    price, threshold_value, channels_json, is_read, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    alert_id,
                    symbol,
                    name,
                    rule_type,
                    severity,
                    title,
                    message,
                    price,
                    threshold_value,
                    json.dumps(ch_list, ensure_ascii=False),
                    now,
                ),
            )
            # Keep alert_history bounded to latest 300 entries
            conn.execute(
                """
                DELETE FROM alert_history
                WHERE id NOT IN (
                    SELECT id FROM alert_history ORDER BY created_at DESC LIMIT 300
                )
                """
            )
        return {
            "id": alert_id,
            "symbol": symbol,
            "name": name,
            "rule_type": rule_type,
            "severity": severity,
            "title": title,
            "message": message,
            "price": price,
            "threshold_value": threshold_value,
            "channels": ch_list,
            "is_read": False,
            "created_at": now,
        }

    def list_alert_history(self, limit: int = 40, unread_only: bool = False) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if unread_only:
                rows = conn.execute(
                    "SELECT * FROM alert_history WHERE is_read = 0 ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM alert_history ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["channels"] = json.loads(d.pop("channels_json") or "[]")
                d["is_read"] = bool(d["is_read"])
                out.append(d)
            return out

    def count_unread_alerts(self) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM alert_history WHERE is_read = 0").fetchone()
            return int(row[0]) if row else 0

    def mark_alerts_read(self, alert_id: str | None = None) -> int:
        with self._lock, self._connect() as conn:
            if alert_id:
                cur = conn.execute("UPDATE alert_history SET is_read = 1 WHERE id = ?", (alert_id,))
            else:
                cur = conn.execute("UPDATE alert_history SET is_read = 1 WHERE is_read = 0")
            return cur.rowcount

    def clear_alert_history(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM alert_history")
            return cur.rowcount


sqlite_store = SQLiteStore()
