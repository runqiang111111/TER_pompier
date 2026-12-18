"""Robots pompiers : profil, types de robots, machine à états.

Machine à états d'un robot
--------------------------
::

    IDLE ──accept──────────▶ EN_ROUTE ──arrivé──▶ EXTINGUISHING
     ▲                         ▲   │                  │
     │                         │   │ feu éteint       │ feu éteint / réservoir vide
     │ à la base               │   ▼ (par un autre)    ▼
     └──────── RETURNING ◀─────┴───┴──────────────────┘
                  │  ▲
                  └──┘ accept (nouvelle mission pendant le retour) -> EN_ROUTE
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Deque, Optional, Union

from .events import FIRE, PROTOCOL, STATE, EventLog
from .fire import Fire
from .geometry import SQRT2, Cell
from .pathfinding import Path, PathFinder
from .terrain import Terrain


class RobotError(Exception):
    """Violation d'une règle de la machine à états."""


class RobotState(Enum):
    IDLE = "Prêt (à la base)"
    EN_ROUTE = "En route vers un feu"
    EXTINGUISHING = "Extinction"
    RETURNING = "Retour à la base"


#: transitions autorisées de la machine à états
ALLOWED_TRANSITIONS: dict[RobotState, set[RobotState]] = {
    RobotState.IDLE: {RobotState.EN_ROUTE},
    RobotState.EN_ROUTE: {RobotState.EXTINGUISHING, RobotState.RETURNING},
    RobotState.EXTINGUISHING: {RobotState.RETURNING},
    RobotState.RETURNING: {RobotState.IDLE, RobotState.EN_ROUTE},
}


# ---------------------------------------------------------------------- #
# Messages du protocole manager <-> robots
# ---------------------------------------------------------------------- #
@dataclass(frozen=True)
class Proposal:
    """Le manager propose d'éteindre ``fire``."""

    fire: Fire
    tick: int


@dataclass(frozen=True)
class Bid:
    """Réponse positive : plus court chemin trouvé par le robot."""

    robot: "Robot"
    fire: Fire
    path: Path

    @property
    def cost(self) -> float:
        """Coût du plus court chemin (longueur pondérée par la difficulté)."""
        return self.path.cost

    @property
    def eta(self) -> float:
        """Durée estimée du trajet en ticks (coût / vitesse du robot)."""
        return self.path.cost / self.robot.speed


@dataclass(frozen=True)
class Refusal:
    """Réponse négative (robot occupé, réservoir vide, feu inaccessible...)."""

    robot: "Robot"
    fire: Fire
    reason: str


Response = Union[Bid, Refusal]


# ---------------------------------------------------------------------- #
# Profil
# ---------------------------------------------------------------------- #
@dataclass
class RobotProfile:
    """Description d'un robot, telle que saisie par l'utilisateur.

    Les champs ``None`` prennent la valeur par défaut du type de robot."""

    name: str
    robot_type: str = "tracked"
    speed: Optional[float] = None          # vitesse moyenne (coût-1 par tick)
    tank_capacity: Optional[float] = None  # litres
    flow_rate: Optional[float] = None      # litres projetés par tick
    icon: Optional[str] = None             # chemin d'une image (facultatif)

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}


# ---------------------------------------------------------------------- #
# Robot (classe abstraite) et ses trois spécialisations
# ---------------------------------------------------------------------- #
class Robot:
    """Pompier élémentaire. Ne pas instancier directement : utiliser
    ``RobotFactory.create`` ou l'une des sous-classes."""

    TYPE_KEY = "abstract"
    TYPE_LABEL = "Robot"
    COLOR = (120, 120, 120)

    DEFAULT_SPEED = 1.0
    DEFAULT_CAPACITY = 80.0
    DEFAULT_FLOW = 5.0
    #: surcoût du terrain : coût d'un pas = 1 + TERRAIN_FACTOR * difficulté
    TERRAIN_FACTOR = 3.0
    #: difficulté maximale franchissable par ce type de robot
    MAX_DIFFICULTY = 0.9

    def __init__(
        self,
        profile: RobotProfile,
        terrain: Terrain,
        base: Cell,
        path_finder: PathFinder,
        log: Optional[EventLog] = None,
    ):
        self.profile = profile
        self.name = profile.name
        self.terrain = terrain
        self.base = Cell(*base)
        self.path_finder = path_finder
        self.log = log or EventLog()

        self.speed = float(profile.speed if profile.speed is not None else self.DEFAULT_SPEED)
        self.tank_capacity = float(
            profile.tank_capacity if profile.tank_capacity is not None else self.DEFAULT_CAPACITY
        )
        self.flow_rate = float(
            profile.flow_rate if profile.flow_rate is not None else self.DEFAULT_FLOW
        )
        if self.speed <= 0 or self.tank_capacity <= 0 or self.flow_rate <= 0:
            raise ValueError("Vitesse, capacité et débit doivent être strictement positifs.")

        self.position: Cell = self.base
        self.tank_level: float = self.tank_capacity
        self.state: RobotState = RobotState.IDLE
        self.target: Optional[Fire] = None
        self.path: Deque[Cell] = deque()
        self._move_budget = 0.0
        self._now = 0
        self._unreachable: set[int] = set()  # mémo : feux sans chemin pour ce robot

        # statistiques
        self.distance_travelled = 0.0
        self.water_delivered = 0.0
        self.missions_done = 0

    # ------------------------------------------------------------------ #
    # Caractéristiques de déplacement
    # ------------------------------------------------------------------ #
    def move_cost(self, a: Cell, b: Cell) -> Optional[float]:
        """Coût pour passer de ``a`` à la case voisine ``b`` (None = impossible).

        Les diagonales coûtent √2 fois plus et ne peuvent « couper » un coin
        occupé par un obstacle."""
        d = self.terrain.difficulty_at(b)
        if d > self.MAX_DIFFICULTY or d >= Terrain.OBSTACLE_THRESHOLD:
            return None
        if a.is_diagonal_to(b):
            for c in (Cell(a.x, b.y), Cell(b.x, a.y)):
                dc = self.terrain.difficulty_at(c)
                if dc > self.MAX_DIFFICULTY or dc >= Terrain.OBSTACLE_THRESHOLD:
                    return None
            return (1.0 + self.TERRAIN_FACTOR * d) * SQRT2
        return 1.0 + self.TERRAIN_FACTOR * d

    def shortest_path(self, start: Cell, goals) -> Optional[Path]:
        return self.path_finder.find_path(self.terrain, start, goals, self.move_cost)

    # ------------------------------------------------------------------ #
    # Requêtes d'état
    # ------------------------------------------------------------------ #
    @property
    def is_available(self) -> bool:
        """Libre = prêt à la base ou en train de rentrer (avec de l'eau)."""
        return self.state in (RobotState.IDLE, RobotState.RETURNING) and self.tank_level > 0

    @property
    def at_base(self) -> bool:
        return self.position == self.base

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.name}, {tuple(self.position)}, {self.state.name})"

    # ------------------------------------------------------------------ #
    # Protocole avec le manager
    # ------------------------------------------------------------------ #
    def propose(self, proposal: Proposal) -> Response:
        """Réagit à la proposition du manager (étape 2 du protocole)."""
        self._now = proposal.tick
        fire = proposal.fire
        if self.state in (RobotState.EN_ROUTE, RobotState.EXTINGUISHING):
            return Refusal(self, fire, f"occupé ({self.state.value.lower()})")
        if self.tank_level <= 0:
            return Refusal(self, fire, "réservoir vide")
        if fire.is_out:
            return Refusal(self, fire, "feu déjà éteint")
        if fire.id in self._unreachable:
            return Refusal(self, fire, "aucun chemin")
        path = self.shortest_path(self.position, self.terrain.adjacent_cells(fire.cell))
        if path is None:
            self._unreachable.add(fire.id)
            return Refusal(self, fire, "aucun chemin")
        return Bid(self, fire, path)

    def accept(self, bid: Bid, now: Optional[int] = None) -> None:
        """Le manager retient l'offre : le robot part vers le feu."""
        if now is not None:
            self._now = now
        if not self.is_available:
            raise RobotError(f"{self.name} ne peut pas accepter de mission en état {self.state.name}.")
        self._release_target()
        self.target = bid.fire
        bid.fire.register(self)
        self.path = deque(bid.path.steps)
        self._move_budget = 0.0
        self._set_state(RobotState.EN_ROUTE)
        self._emit(
            f"part vers {bid.fire.name} {tuple(bid.fire.cell)} "
            f"(coût {bid.cost:.1f}, durée estimée {bid.eta:.1f} ticks)",
            PROTOCOL,
        )

    # ------------------------------------------------------------------ #
    # Évolution à chaque tick
    # ------------------------------------------------------------------ #
    def tick(self, now: int) -> None:
        """Un pas de simulation : exécute le comportement de l'état courant."""
        self._now = now
        if self.state is RobotState.IDLE:
            return
        if self.state is RobotState.EN_ROUTE:
            self._tick_en_route()
        elif self.state is RobotState.EXTINGUISHING:
            self._tick_extinguishing()
        elif self.state is RobotState.RETURNING:
            self._tick_returning()

    def _tick_en_route(self) -> None:
        fire = self.target
        assert fire is not None
        if fire.is_out:
            self._emit(f"{fire.name} déjà éteint : mission annulée")
            self._begin_return()
            return
        self._advance()
        if not self.path and self.position.is_adjacent(fire.cell):
            self._set_state(RobotState.EXTINGUISHING)
            self._emit(f"arrivé en {tuple(self.position)}, attaque {fire.name}", FIRE)

    def _tick_extinguishing(self) -> None:
        fire = self.target
        assert fire is not None
        used = fire.apply_water(min(self.flow_rate, self.tank_level))
        self.tank_level -= used
        self.water_delivered += used
        if fire.is_out:
            self.missions_done += 1
            self._emit(f"{fire.name} ÉTEINT (réservoir {self.tank_level:.0f}/{self.tank_capacity:.0f} L)", FIRE)
            self._begin_return()
        elif self.tank_level <= Fire.EPSILON:
            self.tank_level = 0.0
            self._emit(f"réservoir vide, {fire.name} brûle encore ({fire.remaining:.0f} L)", FIRE)
            self._begin_return()

    def _tick_returning(self) -> None:
        if not self.at_base:
            self._advance()
        if self.at_base:
            self.tank_level = self.tank_capacity
            self.path.clear()
            self._set_state(RobotState.IDLE)
            self._emit("à la base, réservoir rempli : prêt")

    # ------------------------------------------------------------------ #
    # Mécanique interne
    # ------------------------------------------------------------------ #
    def _advance(self) -> None:
        """Avance le long du chemin avec un « budget de mouvement » qui se
        remplit de ``speed`` à chaque tick et se dépense du coût de chaque case."""
        self._move_budget += self.speed
        while self.path:
            nxt = self.path[0]
            cost = self.move_cost(self.position, nxt)
            if cost is None:  # ne devrait pas arriver (terrain statique)
                self.path.clear()
                break
            if self._move_budget + 1e-9 < cost:
                break
            self._move_budget -= cost
            self.distance_travelled += cost
            self.position = self.path.popleft()
        if not self.path:
            self._move_budget = 0.0

    def _begin_return(self) -> None:
        self._release_target()
        self._set_state(RobotState.RETURNING)
        self._move_budget = 0.0
        back = None if self.at_base else self.shortest_path(self.position, [self.base])
        self.path = deque(back.steps) if back else deque()

    def _release_target(self) -> None:
        if self.target is not None:
            self.target.unregister(self)
            self.target = None

    def _set_state(self, new: RobotState) -> None:
        if new not in ALLOWED_TRANSITIONS[self.state]:
            raise RobotError(f"{self.name} : transition interdite {self.state.name} -> {new.name}")
        self.state = new

    def _emit(self, message: str, category: str = STATE) -> None:
        self.log.log(self._now, self.name, message, category)


class TrackedRobot(Robot):
    """Robot à chenilles : lent mais robuste, grand réservoir."""

    TYPE_KEY = "tracked"
    TYPE_LABEL = "Robot à chenilles"
    COLOR = (200, 40, 40)
    DEFAULT_SPEED = 1.0
    DEFAULT_CAPACITY = 120.0
    DEFAULT_FLOW = 6.0
    TERRAIN_FACTOR = 2.0
    MAX_DIFFICULTY = 0.9


class LeggedRobot(Robot):
    """Robot à pattes : peu gêné par le relief, capacité moyenne."""

    TYPE_KEY = "legged"
    TYPE_LABEL = "Robot à pattes"
    COLOR = (130, 60, 170)
    DEFAULT_SPEED = 1.3
    DEFAULT_CAPACITY = 70.0
    DEFAULT_FLOW = 5.0
    TERRAIN_FACTOR = 1.0
    MAX_DIFFICULTY = 0.94


class WheeledRobot(Robot):
    """Robot à roues : très rapide sur terrain plat, mal à l'aise sur terrain
    difficile, petit réservoir."""

    TYPE_KEY = "wheeled"
    TYPE_LABEL = "Robot à roues"
    COLOR = (30, 90, 200)
    DEFAULT_SPEED = 2.2
    DEFAULT_CAPACITY = 40.0
    DEFAULT_FLOW = 4.0
    TERRAIN_FACTOR = 6.0
    MAX_DIFFICULTY = 0.6


class RobotFactory:
    """Fabrique : crée le bon sous-type de robot à partir d'un profil."""

    REGISTRY: dict[str, type[Robot]] = {
        cls.TYPE_KEY: cls for cls in (TrackedRobot, LeggedRobot, WheeledRobot)
    }
    ALIASES = {
        "chenilles": "tracked", "chenille": "tracked",
        "pattes": "legged", "patte": "legged",
        "roues": "wheeled", "roue": "wheeled",
    }

    @classmethod
    def normalize(cls, robot_type: str) -> str:
        key = robot_type.strip().lower()
        key = cls.ALIASES.get(key, key)
        if key not in cls.REGISTRY:
            raise ValueError(
                f"Type de robot inconnu : {robot_type!r} (attendu : {', '.join(cls.REGISTRY)})"
            )
        return key

    @classmethod
    def create(
        cls,
        profile: RobotProfile,
        terrain: Terrain,
        base: Cell,
        path_finder: PathFinder,
        log: Optional[EventLog] = None,
    ) -> Robot:
        key = cls.normalize(profile.robot_type)
        profile.robot_type = key
        return cls.REGISTRY[key](profile, terrain, base, path_finder, log)
