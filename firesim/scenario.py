"""Lecture / écriture des scénarios (fichiers JSON).

Exemple ::

    {
      "name": "Démo",
      "map": {"image": "../maps/demo.png", "max_size": 100},
      "base": [2, 2],
      "strategy": "nearest",
      "pathfinder": "astar",
      "robots": [{"name": "R1", "robot_type": "tracked"},
                 {"name": "R2", "robot_type": "wheeled", "speed": 2.5}],
      "fires": [{"x": 30, "y": 20, "intensity": 80}]
    }

La clé ``map`` accepte ``image`` (chemin relatif au fichier de scénario),
``generate`` (largeur, hauteur, graine) ou ``ascii`` (liste de lignes).
"""

from __future__ import annotations

import json
import os
from typing import Any

from .geometry import Cell
from .manager import STRATEGIES
from .pathfinding import PATHFINDERS
from .robot import RobotProfile
from .simulation import Simulation
from .terrain import Terrain


class ScenarioError(ValueError):
    """Fichier de scénario invalide."""


def build_terrain(spec: dict[str, Any], base_dir: str = ".") -> tuple[Terrain, dict]:
    """Construit la carte décrite par ``spec`` ; retourne aussi la source
    normalisée (chemin d'image absolu) pour pouvoir la réenregistrer."""
    if "image" in spec:
        path = spec["image"]
        if not os.path.isabs(path):
            path = os.path.normpath(os.path.join(base_dir, path))
        max_size = int(spec.get("max_size", 100))
        return Terrain.from_image(path, max_size), {"image": path, "max_size": max_size}
    if "generate" in spec:
        g = spec["generate"]
        norm = {
            "width": int(g.get("width", 60)),
            "height": int(g.get("height", 40)),
            "seed": int(g.get("seed", 0)),
        }
        return Terrain.generate(**norm), {"generate": norm}
    if "ascii" in spec:
        return Terrain.from_ascii(spec["ascii"]), {"ascii": list(spec["ascii"])}
    raise ScenarioError("La clé 'map' doit contenir 'image', 'generate' ou 'ascii'.")


def load_scenario(path: str) -> Simulation:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ScenarioError(f"Impossible de lire le scénario '{path}' : {exc}") from exc
    return scenario_from_dict(data, os.path.dirname(os.path.abspath(path)))


def scenario_from_dict(data: dict[str, Any], base_dir: str = ".") -> Simulation:
    if "map" not in data:
        raise ScenarioError("Le scénario doit décrire une carte (clé 'map').")
    terrain, source = build_terrain(data["map"], base_dir)

    strategy_key = data.get("strategy", "nearest")
    if strategy_key not in STRATEGIES:
        raise ScenarioError(f"Stratégie inconnue : {strategy_key!r} ({', '.join(STRATEGIES)})")
    finder_key = data.get("pathfinder", "astar")
    if finder_key not in PATHFINDERS:
        raise ScenarioError(f"Algorithme inconnu : {finder_key!r} ({', '.join(PATHFINDERS)})")

    base = Cell(*data["base"]) if "base" in data else None
    sim = Simulation(
        terrain,
        base,
        strategy=STRATEGIES[strategy_key](seed=int(data.get("seed", 0))),
        path_finder=PATHFINDERS[finder_key](),
        terrain_source=source,
    )
    if "frequency" in data:
        sim.clock.base_frequency = float(data["frequency"])
    for r in data.get("robots", []):
        try:
            sim.add_robot(RobotProfile(**r))
        except TypeError as exc:
            raise ScenarioError(f"Robot invalide {r!r} : {exc}") from exc
    for f in data.get("fires", []):
        try:
            sim.add_fire(Cell(int(f["x"]), int(f["y"])), float(f["intensity"]))
        except KeyError as exc:
            raise ScenarioError(f"Feu invalide {f!r} : clé manquante {exc}") from exc
    return sim


def scenario_to_dict(sim: Simulation, base_dir: str = ".") -> dict[str, Any]:
    source = dict(sim.terrain_source)
    if "image" in source:
        source["image"] = os.path.relpath(source["image"], base_dir)
    elif not source:  # carte inconnue : on la sérialise en ascii pour ne rien perdre
        source = {"ascii": [
            "".join("#" if sim.terrain.is_obstacle(Cell(x, y))
                    else str(min(9, int(sim.terrain.difficulty_at(Cell(x, y)) * 10)) or ".")
                    for x in range(sim.terrain.width))
            for y in range(sim.terrain.height)
        ]}
    return {
        "map": source,
        "base": list(sim.base),
        "strategy": sim.manager.strategy.key,
        "pathfinder": sim.path_finder.name,
        "frequency": sim.clock.base_frequency,
        "robots": [p.to_dict() for p in sim._profiles],
        "fires": [{"x": c.x, "y": c.y, "intensity": i} for c, i in sim._fire_specs],
    }


def save_scenario(sim: Simulation, path: str) -> None:
    base_dir = os.path.dirname(os.path.abspath(path))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(scenario_to_dict(sim, base_dir), fh, indent=2, ensure_ascii=False)
