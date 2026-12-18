"""Carte du terrain : grille de cases munies d'une difficulté.

Convention de lecture d'une image en niveaux de gris
----------------------------------------------------
Chaque pixel devient une case. Le niveau de gris ``g`` (0 = noir, 255 = blanc)
est converti en *difficulté* ``d = 1 - g / 255`` dans [0, 1] :

* blanc  -> d = 0   : terrain facile ;
* gris   -> d ~ 0.5 : terrain difficile ;
* noir   -> d = 1   : obstacle infranchissable (d >= ``OBSTACLE_THRESHOLD``).

Chaque type de robot réagit différemment à la difficulté (voir ``robot.py``).
"""

from __future__ import annotations

import math
import random
from typing import Iterator, Optional, Sequence

from .geometry import Cell


class TerrainError(ValueError):
    """Erreur de description de carte."""


class Terrain:
    """Grille rectangulaire de difficultés dans [0, 1]."""

    #: au-delà de ce seuil la case est un obstacle pour tous les robots
    OBSTACLE_THRESHOLD = 0.95

    def __init__(self, difficulty: Sequence[Sequence[float]]):
        if not difficulty or not difficulty[0]:
            raise TerrainError("La carte est vide.")
        width = len(difficulty[0])
        if any(len(row) != width for row in difficulty):
            raise TerrainError("Toutes les lignes de la carte doivent avoir la même longueur.")
        self._rows: list[list[float]] = [
            [min(1.0, max(0.0, float(v))) for v in row] for row in difficulty
        ]
        self.width: int = width
        self.height: int = len(self._rows)

    # ------------------------------------------------------------------ #
    # Constructeurs
    # ------------------------------------------------------------------ #
    @classmethod
    def from_image(cls, path: str, max_size: int = 100) -> "Terrain":
        """Lit une image (niveaux de gris) ; l'image est réduite si sa plus
        grande dimension dépasse ``max_size`` cases."""
        from PIL import Image  # import local : Pillow n'est requis que pour cela

        try:
            img = Image.open(path).convert("L")
        except OSError as exc:
            raise TerrainError(f"Impossible de lire la carte '{path}' : {exc}") from exc
        w, h = img.size
        if max(w, h) > max_size:
            ratio = max_size / max(w, h)
            img = img.resize((max(1, round(w * ratio)), max(1, round(h * ratio))), Image.LANCZOS)
            w, h = img.size
        px = img.load()
        rows = [[1.0 - px[x, y] / 255.0 for x in range(w)] for y in range(h)]
        return cls(rows)

    @classmethod
    def from_ascii(cls, rows: Sequence[str]) -> "Terrain":
        """Carte textuelle (pratique pour les tests).

        ``.`` terrain facile, ``1``..``9`` difficulté 0.1..0.9, ``#`` obstacle."""
        out: list[list[float]] = []
        for line in rows:
            row = []
            for ch in line:
                if ch == ".":
                    row.append(0.0)
                elif ch == "#":
                    row.append(1.0)
                elif ch.isdigit():
                    row.append(int(ch) / 10.0)
                else:
                    raise TerrainError(f"Caractère de carte inconnu : {ch!r}")
            out.append(row)
        return cls(out)

    @classmethod
    def generate(
        cls, width: int = 60, height: int = 40, seed: int = 0, lakes: int = 4
    ) -> "Terrain":
        """Génère une carte plausible : relief doux + quelques lacs/rochers."""
        rng = random.Random(seed)
        step = 8
        gw, gh = width // step + 2, height // step + 2
        lattice = [[rng.random() for _ in range(gw)] for _ in range(gh)]

        def smooth(x: float, y: float) -> float:
            gx, gy = x / step, y / step
            x0, y0 = int(gx), int(gy)
            fx, fy = gx - x0, gy - y0
            fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
            a = lattice[y0][x0] * (1 - fx) + lattice[y0][x0 + 1] * fx
            b = lattice[y0 + 1][x0] * (1 - fx) + lattice[y0 + 1][x0 + 1] * fx
            return a * (1 - fy) + b * fy

        rows = [[0.62 * smooth(x, y) ** 1.3 for x in range(width)] for y in range(height)]
        for _ in range(lakes):
            cx, cy = rng.uniform(0, width), rng.uniform(0, height)
            rx, ry = rng.uniform(2, width / 8), rng.uniform(2, height / 6)
            for y in range(height):
                for x in range(width):
                    if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0:
                        rows[y][x] = 1.0
        # zone dégagée dans le coin supérieur gauche (emplacement par défaut de la base)
        for y in range(min(4, height)):
            for x in range(min(4, width)):
                rows[y][x] = 0.0
        return cls(rows)

    # ------------------------------------------------------------------ #
    # Requêtes
    # ------------------------------------------------------------------ #
    def in_bounds(self, cell: Cell) -> bool:
        return 0 <= cell[0] < self.width and 0 <= cell[1] < self.height

    def difficulty_at(self, cell: Cell) -> float:
        if not self.in_bounds(cell):
            raise TerrainError(f"Case hors de la carte : {tuple(cell)}")
        return self._rows[cell[1]][cell[0]]

    def is_obstacle(self, cell: Cell) -> bool:
        return self.difficulty_at(cell) >= self.OBSTACLE_THRESHOLD

    def neighbors(self, cell: Cell) -> Iterator[Cell]:
        """Les (au plus) 8 cases voisines situées dans la carte."""
        x, y = cell
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                n = Cell(x + dx, y + dy)
                if self.in_bounds(n):
                    yield n

    def adjacent_cells(self, cell: Cell) -> list[Cell]:
        """Cases depuis lesquelles on peut agir sur ``cell`` (voisinage 8)."""
        return list(self.neighbors(cell))

    def free_cell_near(self, cell: Cell) -> Optional[Cell]:
        """Case non-obstacle la plus proche de ``cell`` (utile pour placer la base)."""
        best, best_d = None, math.inf
        for y in range(self.height):
            for x in range(self.width):
                c = Cell(x, y)
                if not self.is_obstacle(c):
                    d = c.octile_distance(Cell(*cell))
                    if d < best_d:
                        best, best_d = c, d
        return best

    # ------------------------------------------------------------------ #
    # Export
    # ------------------------------------------------------------------ #
    def save_image(self, path: str) -> None:
        """Écrit la carte en niveaux de gris (1 pixel = 1 case)."""
        from PIL import Image

        img = Image.new("L", (self.width, self.height))
        img.putdata([round((1.0 - d) * 255) for row in self._rows for d in row])
        img.save(path)
