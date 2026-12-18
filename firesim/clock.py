"""Horloge de simulation : produit des ticks réguliers à fréquence réglable."""

from __future__ import annotations

import time
from typing import Callable, Optional, Protocol


class TickListener(Protocol):
    """Tout objet cadencé par l'horloge (patron Observer)."""

    def on_tick(self, tick: int) -> None: ...


class Clock:
    """Compte les ticks et prévient ses abonnés.

    La fréquence réelle est ``base_frequency * speed`` ticks par seconde : pour
    accélérer la simulation on augmente ``speed``. L'horloge ne dort pas
    elle-même dans ``advance`` ; c'est le pilote (interface graphique avec
    ``after``, ou ``run`` en console) qui respecte ``period_seconds``."""

    MIN_SPEED = 0.1
    MAX_SPEED = 200.0

    def __init__(self, base_frequency: float = 5.0, speed: float = 1.0):
        self.base_frequency = float(base_frequency)
        self.speed = 1.0
        self.tick_count = 0
        self.running = False
        self._listeners: list[TickListener] = []
        self.set_speed(speed)

    # -- abonnements --------------------------------------------------- #
    def subscribe(self, listener: TickListener) -> None:
        if listener not in self._listeners:
            self._listeners.append(listener)

    def unsubscribe(self, listener: TickListener) -> None:
        if listener in self._listeners:
            self._listeners.remove(listener)

    # -- contrôle ------------------------------------------------------ #
    def start(self) -> None:
        self.running = True

    def stop(self) -> None:
        self.running = False

    def reset(self) -> None:
        self.running = False
        self.tick_count = 0

    def set_speed(self, speed: float) -> None:
        self.speed = min(self.MAX_SPEED, max(self.MIN_SPEED, float(speed)))

    @property
    def frequency(self) -> float:
        """Ticks par seconde (réels)."""
        return self.base_frequency * self.speed

    @property
    def period_seconds(self) -> float:
        return 1.0 / self.frequency

    # -- production de ticks ------------------------------------------- #
    def advance(self) -> int:
        """Produit un tick et le notifie à tous les abonnés."""
        self.tick_count += 1
        for listener in list(self._listeners):
            listener.on_tick(self.tick_count)
        return self.tick_count

    def run(
        self,
        max_ticks: int,
        realtime: bool = False,
        on_frame: Optional[Callable[[int], None]] = None,
    ) -> int:
        """Boucle de pilotage synchrone : avance tant que ``running``.
        Retourne le nombre de ticks produits."""
        self.start()
        produced = 0
        while self.running and produced < max_ticks:
            t0 = time.perf_counter()
            self.advance()
            produced += 1
            if on_frame:
                on_frame(self.tick_count)
            if realtime:
                time.sleep(max(0.0, self.period_seconds - (time.perf_counter() - t0)))
        return produced
