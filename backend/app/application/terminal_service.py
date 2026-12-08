from __future__ import annotations

from typing import Any

from app.domains.shared.events import ValuationAnchorChanged, event_bus
from app.domains.shared.value_objects import SymbolId
from app.infrastructure.repositories.duckdb_repos import macro_repo
from app.infrastructure.repositories.valuation_repo import valuation_repo
from app.infrastructure.repositories.workspace_repo import watchlist_repo
from app.providers.market_provider import market_provider
from app.services.notification_service import notification_service


class TerminalApplicationService:
    """Application Use-Case & Read-Model Composition Service for the Market & Watchlist Terminal.

    Follows DDD Context Mapping:
    - `Workspace` domain (`watchlist_repo`) owns ONLY watchlist membership, groups, sorting, and notes.
    - `Market` domain (`market_provider`) owns real-time quotes, indices, and OHLCV K-lines.
    - `Valuation` domain (`valuation_repo`) is the SINGLE SOURCE OF TRUTH for `intrinsic_value`
      and `target_buy_price` via each symbol's active valuation anchor (`is_active_anchor=1`).
    - `Macro` domain (`macro_repo`) provides macro policy events overlaid onto K-line charts.
    """

    def __init__(self) -> None:
        event_bus.subscribe(ValuationAnchorChanged, self._on_valuation_anchor_changed)

    @staticmethod
    def _on_valuation_anchor_changed(event: ValuationAnchorChanged) -> None:
        notification_service.broadcast_event(
            {
                "type": "valuation_anchor_changed",
                "symbol": event.symbol,
                "active_snapshot_id": event.active_snapshot_id,
                "intrinsic_value": event.intrinsic_value,
                "target_buy_price": event.target_buy_price,
            }
        )

    def fetch_major_indices(self) -> list[dict[str, Any]]:
        return market_provider.fetch_major_indices()

    def build_enriched_watchlist(self) -> list[dict[str, Any]]:
        entries = watchlist_repo.list_entries()
        symbols = [e.symbol for e in entries]
        quotes = market_provider.fetch_quotes(symbols)
        quote_map = {q["symbol"]: q for q in quotes}
        anchors_map = valuation_repo.get_active_anchors_map(symbols)

        enriched: list[dict[str, Any]] = []
        for entry in entries:
            q = quote_map.get(entry.symbol, {})
            px = float(q.get("price") or 0.0)
            anchor = anchors_map.get(entry.symbol)

            iv = anchor.intrinsic_value_per_share if anchor else None
            target_buy = anchor.margin_of_safety_price if anchor else None

            below_buy_target = bool(px > 0 and target_buy is not None and px <= float(target_buy))
            upside_pct = (
                round(((float(iv) - px) / px * 100.0), 2)
                if (px > 0 and iv is not None)
                else None
            )

            enriched.append(
                {
                    **entry.to_dict(),
                    "intrinsic_value": iv,
                    "target_buy_price": target_buy,
                    "active_valuation_id": anchor.id if anchor else None,
                    "quote": q,
                    "below_target_buy": below_buy_target,
                    "upside_to_iv_pct": upside_pct,
                }
            )
        return enriched

    def get_kline_view(
        self,
        raw_symbol: str,
        period: str = "day",
        adjust: str = "qfq",
        count: int = 300,
    ) -> dict[str, Any]:
        sym = SymbolId.parse(raw_symbol)
        bars = market_provider.fetch_klines(sym.symbol, period, adjust, count)
        quotes = market_provider.fetch_quotes([sym.symbol])
        events = macro_repo.get_macro_events(None, 30)
        anchor = valuation_repo.get_active_anchor(sym.symbol)

        bar_dates = {b["trade_date"] for b in bars}
        min_date = bars[0]["trade_date"] if bars else "9999-99-99"
        max_date = bars[-1]["trade_date"] if bars else "0000-00-00"
        sorted_dates = [b["trade_date"] for b in bars]

        markers: list[dict[str, Any]] = []
        for ev in events:
            ev_dt = ev["event_date"]
            if not (min_date <= ev_dt <= max_date):
                continue
            matched_dt = (
                ev_dt if ev_dt in bar_dates else next((d for d in sorted_dates if d >= ev_dt), None)
            )
            if matched_dt:
                markers.append(
                    {
                        "trade_date": matched_dt,
                        "event_date": ev_dt,
                        "region": ev["region"],
                        "category": ev["category"],
                        "title": ev["title"],
                        "surprise": ev["surprise"],
                    }
                )

        active_val_dto: dict[str, Any] | None = None
        if anchor is not None:
            active_val_dto = {
                "id": anchor.id,
                "intrinsic_value": anchor.intrinsic_value_per_share,
                "target_buy_price": anchor.margin_of_safety_price,
                "verdict_label": anchor.result.get("verdict_label", ""),
                "created_at": anchor.created_at,
            }

        return {
            "symbol": sym.symbol,
            "market": sym.market,
            "currency": sym.currency,
            "period": period,
            "adjust": adjust,
            "quote": quotes[0] if quotes else None,
            "bars": bars,
            "macro_markers": markers,
            "active_valuation": active_val_dto,
        }

    def upsert_watchlist_stock(
        self,
        raw_symbol: str,
        name: str | None = None,
        group_name: str = "默认自选",
        groups: list[str] | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        sym = SymbolId.parse(raw_symbol)
        quotes = market_provider.fetch_quotes([sym.symbol])
        live_name = quotes[0]["name"] if quotes else (name or sym.symbol)
        entry = watchlist_repo.upsert_entry(
            symbol=sym.symbol,
            name=name or live_name,
            market=sym.market,
            group_name=group_name,
            groups=groups,
            notes=notes,
        )
        anchor = valuation_repo.get_active_anchor(sym.symbol)
        all_groups = [g.to_dict() for g in watchlist_repo.list_groups()]
        return {
            "item": {
                **entry.to_dict(),
                "intrinsic_value": anchor.intrinsic_value_per_share if anchor else None,
                "target_buy_price": anchor.margin_of_safety_price if anchor else None,
                "active_valuation_id": anchor.id if anchor else None,
            },
            "quote": quotes[0] if quotes else None,
            "groups": all_groups,
        }

    def update_stock_groups(self, raw_symbol: str, groups: list[str]) -> dict[str, Any]:
        sym = SymbolId.parse(raw_symbol)
        entry = watchlist_repo.set_entry_groups(sym.symbol, groups)
        anchor = valuation_repo.get_active_anchor(sym.symbol)
        return {
            "item": {
                **entry.to_dict(),
                "intrinsic_value": anchor.intrinsic_value_per_share if anchor else None,
                "target_buy_price": anchor.margin_of_safety_price if anchor else None,
                "active_valuation_id": anchor.id if anchor else None,
            },
            "groups": [g.to_dict() for g in watchlist_repo.list_groups()],
        }

    def remove_watchlist_stock(self, raw_symbol: str) -> dict[str, Any]:
        sym = SymbolId.parse(raw_symbol)
        removed = watchlist_repo.remove_entry(sym.symbol)
        return {
            "removed": removed,
            "symbol": sym.symbol,
            "groups": [g.to_dict() for g in watchlist_repo.list_groups()],
        }

    def list_groups(self) -> list[dict[str, Any]]:
        return [g.to_dict() for g in watchlist_repo.list_groups()]

    def create_group(self, name: str, color: str | None = None) -> dict[str, Any]:
        grp = watchlist_repo.upsert_group(name, color)
        return {"group": grp.to_dict(), "groups": self.list_groups()}

    def update_group(
        self,
        group_name: str,
        new_name: str | None = None,
        color: str | None = None,
        member_symbols: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        return [
            g.to_dict()
            for g in watchlist_repo.update_group(group_name, new_name, color, member_symbols)
        ]

    def reorder_groups(self, ordered_names: list[str]) -> list[dict[str, Any]]:
        return [g.to_dict() for g in watchlist_repo.reorder_groups(ordered_names)]

    def delete_group(self, group_name: str) -> list[dict[str, Any]]:
        return [g.to_dict() for g in watchlist_repo.delete_group(group_name)]


terminal_service = TerminalApplicationService()
