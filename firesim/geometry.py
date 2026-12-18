"""Géométrie discrète de la carte (grille 8-connexe)."""

from __future__ import annotations

import math
from typing import NamedTuple

SQRT2 = math.sqrt(2.0)


class Cell(NamedTuple):
    """Une case de la grille. Compatible avec un tuple ``(x, y)``."""

    x: int
    y: int

    def is_adjacent(self, other: "Cell") -> bool:
        """Vrai si ``other`` est l'une des 8 cases voisines (et pas la même case)."""
        return self != other and max(abs(self.x - other.x), abs(self.y - other.y)) == 1

    def is_diagonal_to(self, other: "Cell") -> bool:
        """Vrai si les deux cases sont voisines en diagonale."""
        return abs(self.x - other.x) == 1 and abs(self.y - other.y) == 1

    def octile_distance(self, other: "Cell") -> float:
        """Distance minimale entre deux cases sur une grille 8-connexe
        si chaque pas orthogonal coûte 1 et chaque pas diagonal √2."""
        dx = abs(self.x - other.x)
        dy = abs(self.y - other.y)
        return (dx + dy) + (SQRT2 - 2.0) * min(dx, dy)
