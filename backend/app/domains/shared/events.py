from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable


@dataclass(frozen=True)
class DomainEvent:
    occurred_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))


@dataclass(frozen=True)
class ValuationAnchorChanged(DomainEvent):
    symbol: str = ""
    active_snapshot_id: str | None = None
    intrinsic_value: float | None = None
    target_buy_price: float | None = None


class InProcessEventBus:
    """Lightweight synchronous domain event dispatcher decoupling bounded contexts."""

    def __init__(self) -> None:
        self._subscribers: dict[type[DomainEvent], list[Callable[[Any], None]]] = {}

    def subscribe(self, event_type: type[DomainEvent], handler: Callable[[Any], None]) -> None:
        self._subscribers.setdefault(event_type, []).append(handler)

    def publish(self, event: DomainEvent) -> None:
        for handler in self._subscribers.get(type(event), []):
            handler(event)


event_bus = InProcessEventBus()
