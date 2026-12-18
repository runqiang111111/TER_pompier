"""Calcul de plus court chemin (Dijkstra / A*) sur la grille du terrain.

Le coût d'un pas est fourni par l'appelant (``CostFunction``) car il dépend du
robot : un robot à roues ne subit pas le terrain comme un robot à pattes.
Contrat : un pas orthogonal coûte au moins ``MIN_STEP_COST`` (= 1), ce qui rend
l'heuristique octile admissible pour A*.
"""

from __future__ import annotations

import heapq
import itertools
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, Collection, Optional

from .geometry import Cell
from .terrain import Terrain

#: coût d'un pas dans la fonction de coût : None = pas impossible
CostFunction = Callable[[Cell, Cell], Optional[float]]

MIN_STEP_COST = 1.0


@dataclass(frozen=True)
class Path:
    """Chemin de ``cells[0]`` (départ) à ``cells[-1]`` (arrivée), coût cumulé ``cost``."""

    cells: tuple[Cell, ...]
    cost: float

    @property
    def start(self) -> Cell:
        return self.cells[0]

    @property
    def goal(self) -> Cell:
        return self.cells[-1]

    @property
    def steps(self) -> tuple[Cell, ...]:
        """Cases à parcourir (le départ est exclu)."""
        return self.cells[1:]

    def __len__(self) -> int:
        return len(self.cells) - 1


class PathFinder(ABC):
    """Patron de méthode : la boucle de recherche est commune, seule
    l'heuristique change entre Dijkstra (h = 0) et A*."""

    name = "abstract"

    @abstractmethod
    def heuristic(self, cell: Cell, goals: Collection[Cell]) -> float:
        """Minorant du coût restant entre ``cell`` et la plus proche cible."""

    def find_path(
        self,
        terrain: Terrain,
        start: Cell,
        goals: Collection[Cell],
        cost_fn: CostFunction,
    ) -> Optional[Path]:
        """Plus court chemin de ``start`` vers *l'une quelconque* des cases de
        ``goals`` ; ``None`` si aucune n'est atteignable."""
        start = Cell(*start)
        goal_set = {Cell(*g) for g in goals}
        if not goal_set:
            return None
        if start in goal_set:
            return Path((start,), 0.0)

        counter = itertools.count()  # départage les égalités de façon déterministe
        best_g: dict[Cell, float] = {start: 0.0}
        came_from: dict[Cell, Cell] = {}
        heap: list[tuple[float, int, Cell]] = [(self.heuristic(start, goal_set), next(counter), start)]
        closed: set[Cell] = set()

        while heap:
            _, _, current = heapq.heappop(heap)
            if current in closed:
                continue
            if current in goal_set:
                return self._rebuild(came_from, current, best_g[current])
            closed.add(current)
            g_cur = best_g[current]
            for nxt in terrain.neighbors(current):
                if nxt in closed:
                    continue
                step = cost_fn(current, nxt)
                if step is None:
                    continue
                g_new = g_cur + step
                if g_new < best_g.get(nxt, float("inf")):
                    best_g[nxt] = g_new
                    came_from[nxt] = current
                    heapq.heappush(
                        heap, (g_new + self.heuristic(nxt, goal_set), next(counter), nxt)
                    )
        return None

    @staticmethod
    def _rebuild(came_from: dict[Cell, Cell], goal: Cell, cost: float) -> Path:
        cells = [goal]
        while cells[-1] in came_from:
            cells.append(came_from[cells[-1]])
        cells.reverse()
        return Path(tuple(cells), cost)


class DijkstraPathFinder(PathFinder):
    name = "dijkstra"

    def heuristic(self, cell: Cell, goals: Collection[Cell]) -> float:
        return 0.0


class AStarPathFinder(PathFinder):
    name = "astar"

    def heuristic(self, cell: Cell, goals: Collection[Cell]) -> float:
        return MIN_STEP_COST * min(cell.octile_distance(g) for g in goals)


PATHFINDERS: dict[str, type[PathFinder]] = {
    "astar": AStarPathFinder,
    "dijkstra": DijkstraPathFinder,
}
