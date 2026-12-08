from __future__ import annotations

from datetime import datetime
import json
import sqlite3
from typing import Any
import uuid

from app.domains.shared.events import ValuationAnchorChanged, event_bus
from app.domains.valuation.entities import ValuationRecord
from app.infrastructure.db.sqlite_manager import SqliteConnectionManager, sqlite_manager


class SqliteValuationRepository:
    """Repository for `ValuationRecord` Aggregate Root.

    Enforces single-active-anchor invariant per symbol and automatic promotion of
    the latest remaining historical snapshot when an active anchor is deleted.
    """

    def __init__(self, manager: SqliteConnectionManager | None = None) -> None:
        self._db = manager or sqlite_manager

    @staticmethod
    def _hydrate(row: sqlite3.Row) -> ValuationRecord:
        d = dict(row)
        return ValuationRecord(
            id=d["id"],
            symbol=d["symbol"],
            name=d["name"],
            model_type=d["model_type"],
            params=json.loads(d.get("params_json") or "{}"),
            result=json.loads(d.get("result_json") or "{}"),
            notes=d.get("notes") or "",
            is_active_anchor=bool(d.get("is_active_anchor", 0)),
            created_at=d["created_at"],
        )

    def save(
        self,
        symbol: str,
        name: str,
        model_type: str,
        params: dict[str, Any],
        result: dict[str, Any],
        notes: str = "",
        pin_as_anchor: bool = True,
    ) -> ValuationRecord:
        snap_id = f"val_{uuid.uuid4().hex[:10]}"
        now = datetime.now().isoformat(timespec="seconds")
        with self._db.lock, self._db.connect() as conn:
            if pin_as_anchor:
                conn.execute(
                    "UPDATE valuation_snapshots SET is_active_anchor = 0 WHERE symbol = ?",
                    (symbol,),
                )
            conn.execute(
                """
                INSERT INTO valuation_snapshots (
                    id, symbol, name, model_type, params_json, result_json, notes, is_active_anchor, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snap_id,
                    symbol,
                    name,
                    model_type,
                    json.dumps(params, ensure_ascii=False),
                    json.dumps(result, ensure_ascii=False),
                    notes,
                    1 if pin_as_anchor else 0,
                    now,
                ),
            )
        record = ValuationRecord(
            id=snap_id,
            symbol=symbol,
            name=name,
            model_type=model_type,
            params=params,
            result=result,
            notes=notes,
            is_active_anchor=pin_as_anchor,
            created_at=now,
        )
        if pin_as_anchor:
            event_bus.publish(
                ValuationAnchorChanged(
                    symbol=symbol,
                    active_snapshot_id=record.id,
                    intrinsic_value=record.intrinsic_value_per_share,
                    target_buy_price=record.margin_of_safety_price,
                )
            )
        return record

    def list_records(self, symbol: str | None = None, limit: int = 50) -> list[ValuationRecord]:
        with self._db.lock, self._db.connect() as conn:
            if symbol:
                rows = conn.execute(
                    """
                    SELECT * FROM valuation_snapshots
                    WHERE symbol = ?
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                    """,
                    (symbol, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM valuation_snapshots
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            return [self._hydrate(r) for r in rows]

    def get_active_anchor(self, symbol: str) -> ValuationRecord | None:
        with self._db.lock, self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM valuation_snapshots
                WHERE symbol = ? AND is_active_anchor = 1
                ORDER BY created_at DESC, rowid DESC
                LIMIT 1
                """,
                (symbol,),
            ).fetchone()
            return self._hydrate(row) if row else None

    def get_active_anchors_map(self, symbols: list[str] | None = None) -> dict[str, ValuationRecord]:
        with self._db.lock, self._db.connect() as conn:
            if symbols is not None:
                if not symbols:
                    return {}
                placeholders = ",".join("?" for _ in symbols)
                rows = conn.execute(
                    f"""
                    SELECT * FROM valuation_snapshots
                    WHERE is_active_anchor = 1 AND symbol IN ({placeholders})
                    ORDER BY created_at ASC, rowid ASC
                    """,
                    symbols,
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM valuation_snapshots WHERE is_active_anchor = 1 ORDER BY created_at ASC, rowid ASC"
                ).fetchall()
            out: dict[str, ValuationRecord] = {}
            for r in rows:
                rec = self._hydrate(r)
                out[rec.symbol] = rec
            return out

    def set_active_anchor(self, snap_id: str) -> ValuationRecord | None:
        with self._db.lock, self._db.connect() as conn:
            target = conn.execute(
                "SELECT * FROM valuation_snapshots WHERE id = ?", (snap_id,)
            ).fetchone()
            if not target:
                return None
            sym = target["symbol"]
            conn.execute(
                "UPDATE valuation_snapshots SET is_active_anchor = 0 WHERE symbol = ?",
                (sym,),
            )
            conn.execute(
                "UPDATE valuation_snapshots SET is_active_anchor = 1 WHERE id = ?",
                (snap_id,),
            )
            updated = conn.execute(
                "SELECT * FROM valuation_snapshots WHERE id = ?", (snap_id,)
            ).fetchone()
            rec = self._hydrate(updated)

        event_bus.publish(
            ValuationAnchorChanged(
                symbol=rec.symbol,
                active_snapshot_id=rec.id,
                intrinsic_value=rec.intrinsic_value_per_share,
                target_buy_price=rec.margin_of_safety_price,
            )
        )
        return rec

    def delete_record(self, snap_id: str) -> tuple[bool, str | None, ValuationRecord | None]:
        promoted: ValuationRecord | None = None
        affected_symbol: str | None = None
        was_active = False

        with self._db.lock, self._db.connect() as conn:
            row = conn.execute(
                "SELECT symbol, is_active_anchor FROM valuation_snapshots WHERE id = ?",
                (snap_id,),
            ).fetchone()
            if not row:
                return False, None, None

            affected_symbol = str(row["symbol"])
            was_active = bool(row["is_active_anchor"])
            conn.execute("DELETE FROM valuation_snapshots WHERE id = ?", (snap_id,))

            if was_active:
                # Automatically promote the latest remaining snapshot of this stock as anchor!
                next_latest = conn.execute(
                    """
                    SELECT id FROM valuation_snapshots
                    WHERE symbol = ?
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT 1
                    """,
                    (affected_symbol,),
                ).fetchone()
                if next_latest:
                    conn.execute(
                        "UPDATE valuation_snapshots SET is_active_anchor = 1 WHERE id = ?",
                        (next_latest["id"],),
                    )
                    promoted_row = conn.execute(
                        "SELECT * FROM valuation_snapshots WHERE id = ?",
                        (next_latest["id"],),
                    ).fetchone()
                    promoted = self._hydrate(promoted_row)

        if was_active and affected_symbol:
            event_bus.publish(
                ValuationAnchorChanged(
                    symbol=affected_symbol,
                    active_snapshot_id=promoted.id if promoted else None,
                    intrinsic_value=promoted.intrinsic_value_per_share if promoted else None,
                    target_buy_price=promoted.margin_of_safety_price if promoted else None,
                )
            )
        return True, affected_symbol, promoted

    def clear_records(self, symbol: str | None = None) -> int:
        affected_symbols: list[str] = []
        with self._db.lock, self._db.connect() as conn:
            if symbol:
                affected_symbols = [symbol]
                cur = conn.execute("DELETE FROM valuation_snapshots WHERE symbol = ?", (symbol,))
            else:
                affected_symbols = [
                    str(r["symbol"])
                    for r in conn.execute("SELECT DISTINCT symbol FROM valuation_snapshots").fetchall()
                ]
                cur = conn.execute("DELETE FROM valuation_snapshots")
            deleted_count = cur.rowcount

        for sym in affected_symbols:
            event_bus.publish(
                ValuationAnchorChanged(
                    symbol=sym,
                    active_snapshot_id=None,
                    intrinsic_value=None,
                    target_buy_price=None,
                )
            )
        return deleted_count


valuation_repo = SqliteValuationRepository()
