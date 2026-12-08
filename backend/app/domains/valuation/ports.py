from __future__ import annotations

from typing import Any, Protocol

from app.domains.valuation.entities import ValuationRecord


class ValuationRepository(Protocol):
    def save(
        self,
        symbol: str,
        name: str,
        model_type: str,
        params: dict[str, Any],
        result: dict[str, Any],
        notes: str = "",
        pin_as_anchor: bool = True,
    ) -> ValuationRecord: ...

    def list_records(self, symbol: str | None = None, limit: int = 50) -> list[ValuationRecord]: ...

    def get_active_anchor(self, symbol: str) -> ValuationRecord | None: ...

    def get_active_anchors_map(self, symbols: list[str] | None = None) -> dict[str, ValuationRecord]: ...

    def set_active_anchor(self, snap_id: str) -> ValuationRecord | None: ...

    def delete_record(self, snap_id: str) -> tuple[bool, str | None, ValuationRecord | None]:
        """Delete a valuation snapshot.

        If the deleted snapshot was the active anchor for its symbol, automatically
        promotes the latest remaining snapshot of that symbol as the new active anchor!
        Returns `(deleted, affected_symbol, promoted_anchor)`.
        """
        ...

    def clear_records(self, symbol: str | None = None) -> int: ...
