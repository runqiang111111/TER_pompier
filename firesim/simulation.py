"""Simulation : assemble carte, base, robots, feux, manager et horloge."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional

from .clock import Clock
from .events import FIRE, SIM, EventLog
from .fire import Fire
from .geometry import Cell
from .manager import STRATEGIES, AssignmentStrategy, Manager, NearestRobotStrategy
from .pathfinding import PATHFINDERS, PathFinder
from .robot import Robot, RobotFactory, RobotProfile
from .terrain import Terrain


class SimulationError(Exception):
    """Opération impossible dans l'état courant de la simulation."""


class SimulationStatus(Enum):
    READY = "Prête"
    RUNNING = "En cours"
    PAUSED = "En pause"
    FINISHED = "Terminée"


@dataclass
class Statistics:
    ticks: int
    fires_total: int
    fires_out: int
    water_delivered: float
    distance_travelled: float
    assignments: int


class Simulation:
    """Façade du modèle : c'est elle que pilotent l'interface et la console.

    Elle est abonnée à l'horloge (``on_tick``) : à chaque tick, le manager
    attribue les feux, puis chaque robot évolue selon sa machine à états."""

    def __init__(
        self,
        terrain: Terrain,
        base: Optional[Cell] = None,
        strategy: Optional[AssignmentStrategy] = None,
        path_finder: Optional[PathFinder] = None,
        clock: Optional[Clock] = None,
        terrain_source: Optional[dict] = None,
    ):
        self.log = EventLog()
        self.clock = clock or Clock()
        self.clock.subscribe(self)
        self.path_finder = path_finder or PATHFINDERS["astar"]()
        self.manager = Manager(strategy or NearestRobotStrategy(), self.log)
        self.terrain_source = terrain_source or {}
        self.status = SimulationStatus.READY
        self.robots: list[Robot] = []
        self.fires: list[Fire] = []
        self._next_fire_id = 1
        self._profiles: list[RobotProfile] = []
        self._fire_specs: list[tuple[Cell, float]] = []
        self._listeners: list[Callable[[], None]] = []
        self._set_terrain(terrain, base)

    # ------------------------------------------------------------------ #
    # Préparation du scénario
    # ------------------------------------------------------------------ #
    def _set_terrain(self, terrain: Terrain, base: Optional[Cell]) -> None:
        self.terrain = terrain
        base = Cell(*base) if base is not None else Cell(0, 0)
        if not terrain.in_bounds(base) or terrain.is_obstacle(base):
            fallback = terrain.free_cell_near(base)
            if fallback is None:
                raise SimulationError("La carte ne contient aucune case libre pour la base.")
            base = fallback
        self.base = base

    def load_terrain(self, terrain: Terrain, source: Optional[dict] = None) -> None:
        """Remplace la carte (efface robots et feux)."""
        self._require_ready("charger une carte")
        self.terrain_source = source or {}
        self._set_terrain(terrain, self.base)
        self._profiles.clear()
        self._fire_specs.clear()
        self.robots.clear()
        self.fires.clear()
        self.manager.robots.clear()
        self._next_fire_id = 1
        self._changed()

    def set_base(self, cell: Cell) -> None:
        self._require_ready("déplacer la base")
        cell = Cell(*cell)
        if not self.terrain.in_bounds(cell) or self.terrain.is_obstacle(cell):
            raise SimulationError("La base ne peut pas être placée sur cet emplacement.")
        self.base = cell
        for robot in self.robots:
            robot.base = cell
            robot.position = cell
        self._changed()

    def add_robot(self, profile: RobotProfile) -> Robot:
        """Ajoute un robot à la base (permis aussi en cours de simulation)."""
        if any(r.name == profile.name for r in self.robots):
            raise SimulationError(f"Il existe déjà un robot nommé « {profile.name} ».")
        if not profile.name.strip():
            raise SimulationError("Le nom du robot ne peut pas être vide.")
        robot = RobotFactory.create(profile, self.terrain, self.base, self.path_finder, self.log)
        self.robots.append(robot)
        self.manager.register_robot(robot)
        if self.status is SimulationStatus.READY:
            self._profiles.append(profile)
        self.log.log(self.clock.tick_count, robot.name, f"ajouté ({robot.TYPE_LABEL})", SIM)
        self._changed()
        return robot

    def add_fire(self, cell: Cell, intensity: float) -> Fire:
        cell = Cell(*cell)
        if not self.terrain.in_bounds(cell):
            raise SimulationError("Le feu doit être placé sur la carte.")
        if any(f.cell == cell and not f.is_out for f in self.fires):
            raise SimulationError("Un feu brûle déjà sur cette case.")
        fire = Fire(self._next_fire_id, cell, intensity)
        self._next_fire_id += 1
        self.fires.append(fire)
        if self.status is SimulationStatus.READY:
            self._fire_specs.append((cell, float(intensity)))
        self.log.log(self.clock.tick_count, fire.name, f"départ de feu en {tuple(cell)} ({intensity:.0f} L)", FIRE)
        if self.status is SimulationStatus.FINISHED:
            self.status = SimulationStatus.PAUSED
        self._changed()
        return fire

    def remove_fire_at(self, cell: Cell) -> bool:
        self._require_ready("retirer un feu")
        cell = Cell(*cell)
        for i, fire in enumerate(self.fires):
            if fire.cell == cell:
                del self.fires[i]
                del self._fire_specs[i]
                self._changed()
                return True
        return False

    def set_strategy(self, key: str) -> None:
        if key not in STRATEGIES:
            raise SimulationError(f"Stratégie inconnue : {key}")
        self.manager.set_strategy(STRATEGIES[key]())
        self._changed()

    # ------------------------------------------------------------------ #
    # Contrôle
    # ------------------------------------------------------------------ #
    def start(self) -> None:
        if self.status is SimulationStatus.FINISHED:
            raise SimulationError("La simulation est terminée : réinitialisez-la.")
        if not self.robots:
            raise SimulationError("Ajoutez au moins un robot.")
        if not any(not f.is_out for f in self.fires):
            raise SimulationError("Placez au moins un feu.")
        self.status = SimulationStatus.RUNNING
        self.clock.start()
        self._changed()

    def pause(self) -> None:
        if self.status is SimulationStatus.RUNNING:
            self.status = SimulationStatus.PAUSED
            self.clock.stop()
            self._changed()

    def stop(self) -> None:
        """Arrête la simulation en cours (elle ne peut plus être reprise)."""
        if self.status in (SimulationStatus.RUNNING, SimulationStatus.PAUSED):
            self.status = SimulationStatus.FINISHED
            self.clock.stop()
            self.log.log(self.clock.tick_count, "Simulation", "arrêtée par l'utilisateur", SIM)
            self._changed()

    def reset(self) -> None:
        """Retour à l'état initial du scénario (mêmes robots, mêmes feux)."""
        self.clock.reset()
        self.log.clear()
        self.robots.clear()
        self.manager.robots.clear()
        self.fires.clear()
        self._next_fire_id = 1
        for profile in self._profiles:
            robot = RobotFactory.create(profile, self.terrain, self.base, self.path_finder, self.log)
            self.robots.append(robot)
            self.manager.register_robot(robot)
        for cell, intensity in self._fire_specs:
            self.fires.append(Fire(self._next_fire_id, cell, intensity))
            self._next_fire_id += 1
        self.manager.rounds = 0
        self.manager.assignments = 0
        self.status = SimulationStatus.READY
        self._changed()

    def set_speed(self, factor: float) -> None:
        self.clock.set_speed(factor)
        self._changed()

    def step(self) -> None:
        """Avance d'un seul tick (mode pas à pas)."""
        if self.status is SimulationStatus.FINISHED:
            return
        if self.status is SimulationStatus.READY:
            self.start()
            self.status = SimulationStatus.PAUSED
            self.clock.stop()
        self.clock.advance()

    def run_until_finished(self, max_ticks: int = 10_000) -> int:
        """Exécute sans temporisation jusqu'à extinction de tous les feux."""
        if self.status is not SimulationStatus.RUNNING:
            self.start()
        return self.clock.run(max_ticks)

    # ------------------------------------------------------------------ #
    # Cadence (abonné de l'horloge)
    # ------------------------------------------------------------------ #
    def on_tick(self, tick: int) -> None:
        self.manager.step(tick, self.fires)
        for robot in self.robots:
            robot.tick(tick)
        if self.fires and all(f.is_out for f in self.fires):
            self.status = SimulationStatus.FINISHED
            self.clock.stop()
            self.log.log(tick, "Simulation", "tous les feux sont éteints : fin", SIM)
        self._changed()

    # ------------------------------------------------------------------ #
    @property
    def is_finished(self) -> bool:
        return self.status is SimulationStatus.FINISHED

    def statistics(self) -> Statistics:
        return Statistics(
            ticks=self.clock.tick_count,
            fires_total=len(self.fires),
            fires_out=sum(1 for f in self.fires if f.is_out),
            water_delivered=sum(r.water_delivered for r in self.robots),
            distance_travelled=sum(r.distance_travelled for r in self.robots),
            assignments=self.manager.assignments,
        )

    def subscribe(self, listener: Callable[[], None]) -> None:
        """Prévient (vue, GUI) que le modèle a changé."""
        self._listeners.append(listener)

    def _changed(self) -> None:
        for listener in list(self._listeners):
            listener()

    def _require_ready(self, action: str) -> None:
        if self.status is not SimulationStatus.READY:
            raise SimulationError(f"Impossible de {action} : réinitialisez d'abord la simulation.")
