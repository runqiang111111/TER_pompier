"""Incendie."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .geometry import Cell

if TYPE_CHECKING:  # évite l'import circulaire
    from .robot import Robot


class Fire:
    """Un foyer situé sur une case.

    ``intensity`` est la « puissance » du feu, exprimée en litres d'eau
    nécessaires pour l'éteindre ; ``remaining`` diminue à mesure que les
    robots projettent de l'eau. Plusieurs robots peuvent s'attaquer au même feu.
    """

    EPSILON = 1e-9

    def __init__(self, fire_id: int, cell: Cell, intensity: float):
        if intensity <= 0:
            raise ValueError("L'intensité d'un feu doit être strictement positive.")
        self.id = fire_id
        self.cell = Cell(*cell)
        self.intensity = float(intensity)
        self.remaining = float(intensity)
        self.assigned_robots: list["Robot"] = []

    @property
    def name(self) -> str:
        return f"F{self.id}"

    @property
    def is_out(self) -> bool:
        return self.remaining <= self.EPSILON

    @property
    def committed_water(self) -> float:
        """Eau que les robots actuellement affectés à ce feu peuvent encore apporter."""
        return sum(r.tank_level for r in self.assigned_robots)

    def apply_water(self, liters: float) -> float:
        """Projette de l'eau ; retourne la quantité réellement utile."""
        used = min(max(liters, 0.0), self.remaining)
        self.remaining -= used
        if self.remaining <= self.EPSILON:
            self.remaining = 0.0
        return used

    def register(self, robot: "Robot") -> None:
        if robot not in self.assigned_robots:
            self.assigned_robots.append(robot)

    def unregister(self, robot: "Robot") -> None:
        if robot in self.assigned_robots:
            self.assigned_robots.remove(robot)

    def __repr__(self) -> str:
        return f"Fire({self.name}, {tuple(self.cell)}, {self.remaining:.0f}/{self.intensity:.0f} L)"
