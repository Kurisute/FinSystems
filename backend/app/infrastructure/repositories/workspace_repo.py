from __future__ import annotations

import copy
from datetime import datetime, timedelta
import json
import sqlite3
from typing import Any
import uuid

from app.core.config import settings
from app.domains.workspace.entities import AlertRecord, WatchlistEntry, WatchlistGroup
from app.infrastructure.db.sqlite_manager import SqliteConnectionManager, sqlite_manager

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

# Pure watchlist membership seeds (zero valuation fields — valuation targets belong solely to `valuation` domain)
DEFAULT_WATCHLIST_SEEDS: list[tuple[str, str, str, str, str]] = [
    ("600519.SH", "贵州茅台", "CN", "核心消费", "高端白酒龙头，现金流充沛"),
    ("000858.SZ", "五粮液", "CN", "核心消费", "浓香龙头，高分红率"),
    ("300750.SZ", "宁德时代", "CN", "新能源制造", "全球动力与储能电池龙头"),
    ("600036.SH", "招商银行", "CN", "金融高股息", "零售银行标杆，DDM/PB-ROE跟踪"),
    ("00700.HK", "腾讯控股", "HK", "港股科技", "社交与游戏生态现金牛+持续回购"),
    ("03690.HK", "美团-W", "HK", "港股科技", "本地生活核心壁垒"),
    ("09988.HK", "阿里巴巴-W", "HK", "港股科技", "电商+云计算+高额股东回报"),
    ("00941.HK", "中国移动", "HK", "港股红利", "高股息防御性自由现金流标的"),
]

_VALID_GROUP_COLORS = {"indigo", "emerald", "amber", "rose", "sky", "purple"}
_RESERVED_GROUP_NAMES = {"全部", "__ALL__", "__BUY_ZONE__"}
_GROUP_PALETTE = ("indigo", "emerald", "amber", "rose", "sky", "purple")


def deep_merge_dict(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = deep_merge_dict(merged[k], v)
        elif v is not None:
            merged[k] = v
    return merged


class SqliteWatchlistRepository:
    """Repository for `WatchlistEntry` and `WatchlistGroup` (Workspace Bounded Context)."""

    def __init__(self, manager: SqliteConnectionManager | None = None) -> None:
        self._db = manager or sqlite_manager
        self._seed_defaults()

    def _seed_defaults(self) -> None:
        preset_colors = {
            "核心消费": "rose",
            "新能源制造": "emerald",
            "金融高股息": "amber",
            "港股科技": "sky",
            "港股红利": "purple",
            "默认自选": "indigo",
        }
        now = datetime.now().isoformat(timespec="seconds")
        with self._db.lock, self._db.connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0]
            if count == 0:
                for idx, (sym, name, mkt, grp, notes) in enumerate(DEFAULT_WATCHLIST_SEEDS):
                    conn.execute(
                        """
                        INSERT INTO watchlist (
                            symbol, name, market, group_name, groups_json, notes, sort_order, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (sym, name, mkt, grp, json.dumps([grp], ensure_ascii=False), notes, idx, now),
                    )

            rows = conn.execute(
                "SELECT symbol, group_name, groups_json FROM watchlist ORDER BY sort_order ASC"
            ).fetchall()
            discovered_groups: list[str] = []
            for r in rows:
                primary = (r["group_name"] or "默认自选").strip() or "默认自选"
                parsed_groups: list[str] = []
                if r["groups_json"]:
                    try:
                        raw_list = json.loads(r["groups_json"])
                        if isinstance(raw_list, list):
                            parsed_groups = [str(g).strip() for g in raw_list if str(g).strip()]
                    except Exception:
                        parsed_groups = []
                if not parsed_groups:
                    parsed_groups = [primary]
                    conn.execute(
                        "UPDATE watchlist SET group_name = ?, groups_json = ? WHERE symbol = ?",
                        (primary, json.dumps(parsed_groups, ensure_ascii=False), r["symbol"]),
                    )
                for g in parsed_groups:
                    if g not in discovered_groups:
                        discovered_groups.append(g)

            if not discovered_groups:
                discovered_groups.append("默认自选")

            max_grp_order = conn.execute(
                "SELECT COALESCE(MAX(sort_order), -1) FROM watchlist_groups"
            ).fetchone()[0]
            for g_name in discovered_groups:
                exists = conn.execute("SELECT 1 FROM watchlist_groups WHERE name = ?", (g_name,)).fetchone()
                if not exists:
                    max_grp_order += 1
                    color = preset_colors.get(g_name, _GROUP_PALETTE[max_grp_order % len(_GROUP_PALETTE)])
                    conn.execute(
                        "INSERT INTO watchlist_groups (name, color, sort_order, created_at) VALUES (?, ?, ?, ?)",
                        (g_name, color, max_grp_order, now),
                    )

    @staticmethod
    def _clean_group_list(groups: list[str] | None, fallback: str = "默认自选") -> list[str]:
        out: list[str] = []
        for raw in groups or []:
            g = str(raw).strip()
            if g and g not in _RESERVED_GROUP_NAMES and g not in out:
                out.append(g)
        if not out:
            fb = fallback.strip() if fallback and fallback.strip() not in _RESERVED_GROUP_NAMES else "默认自选"
            out.append(fb)
        return out

    @staticmethod
    def _ensure_groups_in_conn(conn: sqlite3.Connection, group_names: list[str], now: str) -> None:
        max_ord = conn.execute("SELECT COALESCE(MAX(sort_order), -1) FROM watchlist_groups").fetchone()[0]
        for g in group_names:
            exists = conn.execute("SELECT 1 FROM watchlist_groups WHERE name = ?", (g,)).fetchone()
            if not exists:
                max_ord += 1
                conn.execute(
                    "INSERT INTO watchlist_groups (name, color, sort_order, created_at) VALUES (?, ?, ?, ?)",
                    (g, _GROUP_PALETTE[max_ord % len(_GROUP_PALETTE)], max_ord, now),
                )

    @classmethod
    def _hydrate_entry(cls, row: sqlite3.Row) -> WatchlistEntry:
        d = dict(row)
        raw_json = d.get("groups_json")
        parsed: list[str] = []
        if raw_json:
            try:
                val = json.loads(raw_json)
                if isinstance(val, list):
                    parsed = [str(x).strip() for x in val if str(x).strip()]
            except Exception:
                parsed = []
        groups = cls._clean_group_list(parsed, fallback=d.get("group_name") or "默认自选")
        return WatchlistEntry(
            symbol=d["symbol"],
            name=d["name"],
            market=d["market"],
            group_name=groups[0],
            groups=groups,
            notes=d.get("notes") or "",
            sort_order=int(d.get("sort_order") or 0),
            created_at=d.get("created_at") or "",
        )

    def list_entries(self) -> list[WatchlistEntry]:
        with self._db.lock, self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM watchlist ORDER BY sort_order ASC, created_at ASC"
            ).fetchall()
            return [self._hydrate_entry(r) for r in rows]

    def upsert_entry(
        self,
        symbol: str,
        name: str,
        market: str,
        group_name: str = "默认自选",
        groups: list[str] | None = None,
        notes: str | None = None,
    ) -> WatchlistEntry:
        now = datetime.now().isoformat(timespec="seconds")
        with self._db.lock, self._db.connect() as conn:
            existing = conn.execute("SELECT * FROM watchlist WHERE symbol = ?", (symbol,)).fetchone()
            if existing:
                cur = self._hydrate_entry(existing)
                if groups is not None:
                    next_groups = self._clean_group_list(groups, fallback=group_name or cur.group_name)
                elif group_name and group_name != "默认自选" and group_name not in cur.groups:
                    next_groups = self._clean_group_list([*cur.groups, group_name])
                else:
                    next_groups = cur.groups
                self._ensure_groups_in_conn(conn, next_groups, now)
                conn.execute(
                    """
                    UPDATE watchlist
                    SET name = ?,
                        group_name = ?,
                        groups_json = ?,
                        notes = ?
                    WHERE symbol = ?
                    """,
                    (
                        name or cur.name,
                        next_groups[0],
                        json.dumps(next_groups, ensure_ascii=False),
                        notes if notes is not None else cur.notes,
                        symbol,
                    ),
                )
            else:
                next_groups = self._clean_group_list(groups or [group_name or "默认自选"])
                self._ensure_groups_in_conn(conn, next_groups, now)
                max_order = conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM watchlist").fetchone()[0]
                conn.execute(
                    """
                    INSERT INTO watchlist (
                        symbol, name, market, group_name, groups_json, notes, sort_order, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        symbol,
                        name,
                        market,
                        next_groups[0],
                        json.dumps(next_groups, ensure_ascii=False),
                        notes or "",
                        max_order + 1,
                        now,
                    ),
                )
            row = conn.execute("SELECT * FROM watchlist WHERE symbol = ?", (symbol,)).fetchone()
            return self._hydrate_entry(row)

    def remove_entry(self, symbol: str) -> bool:
        with self._db.lock, self._db.connect() as conn:
            cur = conn.execute("DELETE FROM watchlist WHERE symbol = ?", (symbol,))
            return cur.rowcount > 0

    def set_entry_groups(self, symbol: str, groups: list[str]) -> WatchlistEntry:
        cleaned = self._clean_group_list(groups)
        now = datetime.now().isoformat(timespec="seconds")
        with self._db.lock, self._db.connect() as conn:
            existing = conn.execute("SELECT * FROM watchlist WHERE symbol = ?", (symbol,)).fetchone()
            if not existing:
                raise ValueError(f"标的 {symbol} 不在自选池中")
            self._ensure_groups_in_conn(conn, cleaned, now)
            conn.execute(
                "UPDATE watchlist SET group_name = ?, groups_json = ? WHERE symbol = ?",
                (cleaned[0], json.dumps(cleaned, ensure_ascii=False), symbol),
            )
            updated = conn.execute("SELECT * FROM watchlist WHERE symbol = ?", (symbol,)).fetchone()
            return self._hydrate_entry(updated)

    def list_groups(self) -> list[WatchlistGroup]:
        with self._db.lock, self._db.connect() as conn:
            wl_rows = conn.execute("SELECT * FROM watchlist").fetchall()
            counts: dict[str, int] = {}
            for wr in wl_rows:
                item = self._hydrate_entry(wr)
                for g in item.groups:
                    counts[g] = counts.get(g, 0) + 1

            g_rows = conn.execute(
                "SELECT name, color, sort_order, created_at FROM watchlist_groups ORDER BY sort_order ASC, created_at ASC"
            ).fetchall()
            out: list[WatchlistGroup] = []
            seen: set[str] = set()
            for gr in g_rows:
                gd = dict(gr)
                seen.add(gd["name"])
                out.append(
                    WatchlistGroup(
                        name=gd["name"],
                        color=gd.get("color") or "indigo",
                        sort_order=int(gd.get("sort_order") or 0),
                        stock_count=counts.get(gd["name"], 0),
                        created_at=gd.get("created_at") or "",
                    )
                )

            for g_name, cnt in counts.items():
                if g_name not in seen:
                    out.append(
                        WatchlistGroup(
                            name=g_name,
                            color="indigo",
                            sort_order=len(out),
                            stock_count=cnt,
                            created_at="",
                        )
                    )
            return out

    def upsert_group(self, name: str, color: str | None = None) -> WatchlistGroup:
        clean_name = name.strip()
        if not clean_name or clean_name in _RESERVED_GROUP_NAMES:
            raise ValueError("分组名称无效或为系统保留词")
        chosen_color = color if color in _VALID_GROUP_COLORS else None
        now = datetime.now().isoformat(timespec="seconds")

        with self._db.lock, self._db.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM watchlist_groups WHERE name = ?", (clean_name,)
            ).fetchone()
            if existing:
                if chosen_color:
                    conn.execute(
                        "UPDATE watchlist_groups SET color = ? WHERE name = ?",
                        (chosen_color, clean_name),
                    )
            else:
                max_ord = conn.execute(
                    "SELECT COALESCE(MAX(sort_order), -1) FROM watchlist_groups"
                ).fetchone()[0]
                conn.execute(
                    "INSERT INTO watchlist_groups (name, color, sort_order, created_at) VALUES (?, ?, ?, ?)",
                    (clean_name, chosen_color or "indigo", max_ord + 1, now),
                )
        groups = self.list_groups()
        return next(
            (g for g in groups if g.name == clean_name),
            WatchlistGroup(name=clean_name, color=chosen_color or "indigo"),
        )

    def update_group(
        self,
        group_name: str,
        new_name: str | None = None,
        color: str | None = None,
        member_symbols: list[str] | None = None,
    ) -> list[WatchlistGroup]:
        old_clean = group_name.strip()
        if not old_clean:
            raise ValueError("原分组名称不能为空")
        target_name = (new_name.strip() if new_name is not None else old_clean) or old_clean
        if target_name in _RESERVED_GROUP_NAMES:
            raise ValueError("分组名称不能使用系统保留名称")

        now = datetime.now().isoformat(timespec="seconds")
        with self._db.lock, self._db.connect() as conn:
            self._ensure_groups_in_conn(conn, [old_clean], now)
            row = conn.execute("SELECT * FROM watchlist_groups WHERE name = ?", (old_clean,)).fetchone()
            cur_color = row["color"] if row else "indigo"
            next_color = color if color in _VALID_GROUP_COLORS else cur_color

            if target_name != old_clean:
                target_exists = conn.execute(
                    "SELECT 1 FROM watchlist_groups WHERE name = ?", (target_name,)
                ).fetchone()
                if target_exists:
                    conn.execute("DELETE FROM watchlist_groups WHERE name = ?", (old_clean,))
                    if color in _VALID_GROUP_COLORS:
                        conn.execute(
                            "UPDATE watchlist_groups SET color = ? WHERE name = ?",
                            (next_color, target_name),
                        )
                else:
                    conn.execute(
                        "UPDATE watchlist_groups SET name = ?, color = ? WHERE name = ?",
                        (target_name, next_color, old_clean),
                    )

                wl_rows = conn.execute("SELECT * FROM watchlist").fetchall()
                for wr in wl_rows:
                    item = self._hydrate_entry(wr)
                    if old_clean in item.groups:
                        replaced = self._clean_group_list(
                            [target_name if g == old_clean else g for g in item.groups]
                        )
                        conn.execute(
                            "UPDATE watchlist SET group_name = ?, groups_json = ? WHERE symbol = ?",
                            (replaced[0], json.dumps(replaced, ensure_ascii=False), item.symbol),
                        )
            elif color in _VALID_GROUP_COLORS:
                conn.execute(
                    "UPDATE watchlist_groups SET color = ? WHERE name = ?",
                    (next_color, target_name),
                )

            if member_symbols is not None:
                wanted_set = {s.strip().upper() for s in member_symbols if s.strip()}
                wl_rows = conn.execute("SELECT * FROM watchlist").fetchall()
                need_fallback_group = False
                for wr in wl_rows:
                    item = self._hydrate_entry(wr)
                    sym = item.symbol
                    cur_groups = list(item.groups)
                    if sym in wanted_set and target_name not in cur_groups:
                        cur_groups.append(target_name)
                    elif sym not in wanted_set and target_name in cur_groups:
                        cur_groups = [g for g in cur_groups if g != target_name]
                        if not cur_groups:
                            cur_groups = ["默认自选"]
                            need_fallback_group = True
                    cleaned = self._clean_group_list(cur_groups)
                    conn.execute(
                        "UPDATE watchlist SET group_name = ?, groups_json = ? WHERE symbol = ?",
                        (cleaned[0], json.dumps(cleaned, ensure_ascii=False), sym),
                    )
                if need_fallback_group:
                    self._ensure_groups_in_conn(conn, ["默认自选"], now)

        return self.list_groups()

    def reorder_groups(self, ordered_names: list[str]) -> list[WatchlistGroup]:
        with self._db.lock, self._db.connect() as conn:
            for idx, g_name in enumerate(ordered_names):
                conn.execute(
                    "UPDATE watchlist_groups SET sort_order = ? WHERE name = ?",
                    (idx, g_name.strip()),
                )
        return self.list_groups()

    def delete_group(self, group_name: str) -> list[WatchlistGroup]:
        target = group_name.strip()
        now = datetime.now().isoformat(timespec="seconds")
        with self._db.lock, self._db.connect() as conn:
            conn.execute("DELETE FROM watchlist_groups WHERE name = ?", (target,))
            wl_rows = conn.execute("SELECT * FROM watchlist").fetchall()
            need_default = False
            for wr in wl_rows:
                item = self._hydrate_entry(wr)
                if target in item.groups:
                    remaining = [g for g in item.groups if g != target]
                    if not remaining:
                        remaining = ["默认自选"]
                        need_default = True
                    conn.execute(
                        "UPDATE watchlist SET group_name = ?, groups_json = ? WHERE symbol = ?",
                        (remaining[0], json.dumps(remaining, ensure_ascii=False), item.symbol),
                    )
            remaining_grp_cnt = conn.execute("SELECT COUNT(*) FROM watchlist_groups").fetchone()[0]
            if need_default or remaining_grp_cnt == 0:
                self._ensure_groups_in_conn(conn, ["默认自选"], now)
        return self.list_groups()


class SqlitePreferencesRepository:
    """Repository for global user workspace settings (with in-memory cache)."""

    def __init__(self, manager: SqliteConnectionManager | None = None) -> None:
        self._db = manager or sqlite_manager
        self._cache: dict[str, Any] | None = None

    def get_settings(self) -> dict[str, Any]:
        with self._db.lock:
            if self._cache is not None:
                return copy.deepcopy(self._cache)
            with self._db.connect() as conn:
                row = conn.execute(
                    "SELECT value_json FROM user_settings WHERE key = 'global'"
                ).fetchone()
                stored = json.loads(row["value_json"]) if row and row["value_json"] else {}
                merged = deep_merge_dict(DEFAULT_USER_SETTINGS, stored)
                self._cache = merged
                return copy.deepcopy(merged)

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now().isoformat(timespec="seconds")
        with self._db.lock:
            current = self.get_settings()
            merged = deep_merge_dict(current, patch)
            with self._db.connect() as conn:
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
            self._cache = merged
            return copy.deepcopy(merged)

    def reset_settings(self) -> dict[str, Any]:
        now = datetime.now().isoformat(timespec="seconds")
        with self._db.lock:
            fresh = copy.deepcopy(DEFAULT_USER_SETTINGS)
            with self._db.connect() as conn:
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
            self._cache = fresh
            return copy.deepcopy(fresh)


class SqliteAlertRepository:
    """Repository for `AlertRecord` notifications log (bounded to 300 entries)."""

    def __init__(self, manager: SqliteConnectionManager | None = None) -> None:
        self._db = manager or sqlite_manager

    @staticmethod
    def _hydrate(row: sqlite3.Row) -> AlertRecord:
        d = dict(row)
        return AlertRecord(
            id=d["id"],
            symbol=d["symbol"],
            name=d["name"],
            rule_type=d["rule_type"],
            severity=d["severity"],
            title=d["title"],
            message=d["message"],
            price=d.get("price"),
            threshold_value=d.get("threshold_value"),
            channels=json.loads(d.get("channels_json") or "[]"),
            is_read=bool(d.get("is_read", 0)),
            created_at=d["created_at"],
        )

    def has_recent_alert(self, symbol: str, rule_type: str, cooldown_minutes: int) -> bool:
        if cooldown_minutes <= 0:
            return False
        cutoff = (datetime.now() - timedelta(minutes=cooldown_minutes)).isoformat(timespec="seconds")
        with self._db.lock, self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM alert_history
                WHERE symbol = ? AND rule_type = ? AND created_at >= ?
                LIMIT 1
                """,
                (symbol, rule_type, cutoff),
            ).fetchone()
            return row is not None

    def insert_alert(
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
    ) -> AlertRecord:
        alert_id = f"alt_{uuid.uuid4().hex[:10]}"
        now = datetime.now().isoformat(timespec="seconds")
        ch_list = channels or []
        with self._db.lock, self._db.connect() as conn:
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
            conn.execute(
                """
                DELETE FROM alert_history
                WHERE id NOT IN (
                    SELECT id FROM alert_history ORDER BY created_at DESC LIMIT 300
                )
                """
            )
        return AlertRecord(
            id=alert_id,
            symbol=symbol,
            name=name,
            rule_type=rule_type,
            severity=severity,
            title=title,
            message=message,
            price=price,
            threshold_value=threshold_value,
            channels=ch_list,
            is_read=False,
            created_at=now,
        )

    def list_alerts(self, limit: int = 40, unread_only: bool = False) -> list[AlertRecord]:
        with self._db.lock, self._db.connect() as conn:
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
            return [self._hydrate(r) for r in rows]

    def count_unread(self) -> int:
        with self._db.lock, self._db.connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM alert_history WHERE is_read = 0").fetchone()
            return int(row[0]) if row else 0

    def mark_read(self, alert_id: str | None = None) -> int:
        with self._db.lock, self._db.connect() as conn:
            if alert_id:
                cur = conn.execute("UPDATE alert_history SET is_read = 1 WHERE id = ?", (alert_id,))
            else:
                cur = conn.execute("UPDATE alert_history SET is_read = 1 WHERE is_read = 0")
            return cur.rowcount

    def clear_all(self) -> int:
        with self._db.lock, self._db.connect() as conn:
            cur = conn.execute("DELETE FROM alert_history")
            return cur.rowcount


watchlist_repo = SqliteWatchlistRepository()
preferences_repo = SqlitePreferencesRepository()
alert_repo = SqliteAlertRepository()
