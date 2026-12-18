"""Journal d'évènements de la simulation (protocole, états, feux...)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

#: catégories d'évènements
PROTOCOL = "protocole"
STATE = "etat"
FIRE = "feu"
SIM = "simulation"


@dataclass(frozen=True)
class Event:
    tick: int
    source: str
    message: str
    category: str = SIM

    def __str__(self) -> str:
        return f"[t={self.tick:04d}] {self.source:<10} {self.message}"


class EventLog:
    """Liste d'évènements + abonnés (l'interface graphique, la console...)."""

    def __init__(self) -> None:
        self.events: list[Event] = []
        self._listeners: list[Callable[[Event], None]] = []

    def subscribe(self, listener: Callable[[Event], None]) -> None:
        self._listeners.append(listener)

    def log(self, tick: int, source: str, message: str, category: str = SIM) -> Event:
        event = Event(tick, source, message, category)
        self.events.append(event)
        for listener in list(self._listeners):
            listener(event)
        return event

    def clear(self) -> None:
        self.events.clear()

    def filter(self, category: Optional[str] = None) -> list[Event]:
        if category is None:
            return list(self.events)
        return [e for e in self.events if e.category == category]
